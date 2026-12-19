"""8-dimension read-only Android storage scanner and safe text-head peek utility."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import posixpath
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from adb_core import AdbClient, DeviceInfo, REPORTS_DIR, shell_quote
from rules import (
    ALLOWED_THUMBNAIL_PATHS,
    CLOUD_RESETTABLE_PACKAGES,
    OEM_RECYCLE_BINS,
    canonicalize_android_path,
    classify_cache_subpath,
    identify_package,
    validate_delete_path,
    validate_peek_path,
    validate_pm_clear_package,
    validate_uninstall_package,
)


def make_item_id(kind: str, path: str) -> str:
    digest = hashlib.sha1(f"{kind}:{path}".encode("utf-8")).hexdigest()[:12]
    return f"{kind}_{digest}"


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    val = float(num_bytes)
    for unit in units:
        if val < 1024.0 or unit == units[-1]:
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.2f} TB"


def parse_df_output(text: str) -> Optional[Dict[str, Any]]:
    """Parse `df -k /data` or `df -k /storage/emulated` output."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in reversed(lines):
        if ln.lower().startswith("filesystem"):
            continue
        parts = ln.split()
        # Typical: Filesystem 1K-blocks Used Available Use% Mounted
        nums: List[int] = []
        pct: Optional[int] = None
        for token in parts:
            if token.endswith("%") and token[:-1].isdigit():
                pct = int(token[:-1])
            elif token.isdigit():
                nums.append(int(token))
        if len(nums) >= 3:
            total_b, used_b, avail_b = nums[0] * 1024, nums[1] * 1024, nums[2] * 1024
            if pct is None and total_b > 0:
                pct = round(used_b * 100 / total_b)
            return {
                "total_bytes": total_b,
                "used_bytes": used_b,
                "avail_bytes": avail_b,
                "use_percent": pct or 0,
                "total_human": format_bytes(total_b),
                "used_human": format_bytes(used_b),
                "avail_human": format_bytes(avail_b),
            }
    return None


def parse_diskstats(text: str) -> Dict[str, Any]:
    """Parse `dumpsys diskstats` summary metrics and per-package sizes."""
    summary: Dict[str, int] = {}
    metric_patterns = {
        "app_size_bytes": r"App Size:\s*(\d+)",
        "app_data_size_bytes": r"App Data Size:\s*(\d+)",
        "app_cache_size_bytes": r"App Cache Size:\s*(\d+)",
        "photos_size_bytes": r"Photos Size:\s*(\d+)",
        "videos_size_bytes": r"Videos Size:\s*(\d+)",
        "audio_size_bytes": r"Audio Size:\s*(\d+)",
        "downloads_size_bytes": r"Downloads Size:\s*(\d+)",
        "system_size_bytes": r"System Size:\s*(\d+)",
        "other_size_bytes": r"Other Size:\s*(\d+)",
    }
    for key, pat in metric_patterns.items():
        m = re.search(pat, text)
        if m:
            summary[key] = int(m.group(1))

    top_apps: List[Dict[str, Any]] = []
    pkg_m = re.search(r"Package Names:\s*(\[.*?\])", text, re.S)
    app_m = re.search(r"App Sizes:\s*(\[.*?\])", text, re.S)
    data_m = re.search(r"App Data Sizes:\s*(\[.*?\])", text, re.S)
    cache_m = re.search(r"Cache Sizes:\s*(\[.*?\])", text, re.S)

    if pkg_m and app_m and data_m and cache_m:
        try:
            pkgs = json.loads(pkg_m.group(1))
            app_sizes = json.loads(app_m.group(1))
            data_sizes = json.loads(data_m.group(1))
            cache_sizes = json.loads(cache_m.group(1))
            count = min(len(pkgs), len(app_sizes), len(data_sizes), len(cache_sizes))
            for i in range(count):
                total = int(app_sizes[i]) + int(data_sizes[i]) + int(cache_sizes[i])
                info = identify_package(pkgs[i])
                top_apps.append(
                    {
                        "package": pkgs[i],
                        "app_name": info["name"],
                        "category": info["category"],
                        "manual_tip": info["manual_tip"],
                        "app_bytes": int(app_sizes[i]),
                        "data_bytes": int(data_sizes[i]),
                        "cache_bytes": int(cache_sizes[i]),
                        "total_bytes": total,
                        "total_human": format_bytes(total),
                        "data_human": format_bytes(int(data_sizes[i])),
                        "cache_human": format_bytes(int(cache_sizes[i])),
                    }
                )
            top_apps.sort(key=lambda x: x["total_bytes"], reverse=True)
        except (ValueError, TypeError):
            pass

    return {
        "summary": summary,
        "top_apps": top_apps[:30],
    }


def parse_users(text: str) -> List[Dict[str, str]]:
    """Parse `pm list users` output to detect multi-user / app cloning / private space."""
    users: List[Dict[str, str]] = []
    for m in re.finditer(r"UserInfo\{(\d+):([^:]*):([^}]*)\}", text):
        users.append({"id": m.group(1), "name": m.group(2), "flags": m.group(3)})
    return users


def parse_du_sk_output(text: str) -> List[Tuple[int, str]]:
    """Parse `du -sk` lines into [(bytes, path), ...]."""
    results: List[Tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            size_bytes = int(parts[0]) * 1024
            results.append((size_bytes, canonicalize_android_path(parts[1])))
    return results


def parse_stat_lines(text: str) -> List[Dict[str, Any]]:
    """Parse `stat -c '%s|%Y|%n'` lines."""
    items: List[Dict[str, Any]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or "|" not in line:
            continue
        parts = line.split("|", 2)
        if len(parts) != 3 or not parts[0].isdigit():
            continue
        size_b = int(parts[0])
        mtime = int(parts[1]) if parts[1].isdigit() else 0
        path = canonicalize_android_path(parts[2])
        items.append({"size_bytes": size_b, "mtime": mtime, "path": path})
    return items


def parse_usage_last_used(text: str) -> Dict[str, str]:
    """Extract package -> lastTimeUsed date string from `dumpsys usagestats`."""
    usage: Dict[str, str] = {}
    for m in re.finditer(r'package=([a-zA-Z0-9_.]+).*?lastTimeUsed="([^"]+)"', text):
        pkg, ts = m.group(1), m.group(2)
        if pkg not in usage or ts > usage[pkg]:
            usage[pkg] = ts
    return usage


class AndroidScanner:
    """Performs read-only 8-dimension diagnostics over ADB."""

    def __init__(self, client: AdbClient, serial: str):
        self.client = client
        self.serial = serial

    def _get_device_info(self) -> DeviceInfo:
        for dev in self.client.list_devices():
            if dev.serial == self.serial:
                return dev
        return DeviceInfo(serial=self.serial, state="device", connection_type="usb")

    def _list_installed_packages(self, third_party_only: bool = False) -> Set[str]:
        cmd = "pm list packages -3" if third_party_only else "pm list packages"
        res = self.client.shell(cmd, self.serial, timeout=30)
        pkgs: Set[str] = set()
        if res.ok:
            for line in res.stdout.splitlines():
                line = line.strip()
                if line.startswith("package:"):
                    pkgs.add(line[len("package:"):].strip())
        return pkgs

    def _scan_usage_stats(self) -> Dict[str, str]:
        res = self.client.shell("dumpsys usagestats | grep -i 'lastTimeUsed=' | head -n 400", self.serial, timeout=25)
        return parse_usage_last_used(res.stdout) if res.ok else {}

    def _scan_storage_overview(self) -> Dict[str, Any]:
        df_res = self.client.shell("df -k /data 2>/dev/null || df -k /storage/emulated", self.serial, timeout=20)
        df_info = parse_df_output(df_res.stdout) or {
            "total_bytes": 0,
            "used_bytes": 0,
            "avail_bytes": 0,
            "use_percent": 0,
            "total_human": "未知",
            "used_human": "未知",
            "avail_human": "未知",
        }

        ds_res = self.client.shell("dumpsys diskstats", self.serial, timeout=45)
        diskstats = parse_diskstats(ds_res.stdout) if ds_res.ok else {"summary": {}, "top_apps": []}

        users_res = self.client.shell("pm list users", self.serial, timeout=15)
        users = parse_users(users_res.stdout) if users_res.ok else []

        du_top_res = self.client.shell(
            "du -sk /sdcard/* /sdcard/.[!.]* 2>/dev/null | sort -rn | head -n 30",
            self.serial,
            timeout=90,
        )
        top_dirs = [
            {"path": p, "size_bytes": sz, "size_human": format_bytes(sz)}
            for sz, p in parse_du_sk_output(du_top_res.stdout)
        ]

        return {
            "df": df_info,
            "diskstats": diskstats["summary"],
            "top_apps": diskstats["top_apps"],
            "users": users,
            "multi_user_warning": len(users) > 1,
            "top_sdcard_dirs": top_dirs,
        }

    def _scan_app_caches(self, min_kb: int = 1024) -> List[Dict[str, Any]]:
        """Scan /sdcard/Android/data/*/cache and code_cache."""
        cmd = (
            "for d in /sdcard/Android/data/*/cache /sdcard/Android/data/*/code_cache; do "
            '[ -d "$d" ] && du -sk "$d" 2>/dev/null; '
            "done | sort -rn | head -n 60"
        )
        res = self.client.shell(cmd, self.serial, timeout=90)
        items: List[Dict[str, Any]] = []
        for size_b, path in parse_du_sk_output(res.stdout):
            if size_b < min_kb * 1024:
                continue
            parts = path.split("/")
            pkg = parts[4] if len(parts) > 4 else ""
            app = identify_package(pkg)
            risk, summary, consequence = classify_cache_subpath(path)
            items.append(
                {
                    "id": make_item_id("cache", path),
                    "category": "app_cache",
                    "kind": "path",
                    "path": path,
                    "package": pkg,
                    "app_name": app["name"],
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "risk_level": risk,
                    "ai_title": summary,
                    "ai_explanation": f"属于 {app['name']} ({pkg}) 的外部缓存目录。",
                    "ai_consequence": consequence,
                    "recommended_action": "delete" if risk == "L1" else "keep",
                    "can_peek": False,
                }
            )
        return items

    def _scan_thumbnails(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        quoted = " ".join(shell_quote(p) for p in sorted(ALLOWED_THUMBNAIL_PATHS))
        cmd = f"for d in {quoted}; do [ -d \"$d\" ] && du -sk \"$d\" 2>/dev/null; done"
        res = self.client.shell(cmd, self.serial, timeout=45)
        for size_b, path in parse_du_sk_output(res.stdout):
            if size_b < 512 * 1024:  # skip tiny < 512KB
                continue
            risk, summary, consequence = classify_cache_subpath(path)
            items.append(
                {
                    "id": make_item_id("thumb", path),
                    "category": "thumbnails",
                    "kind": "path",
                    "path": path,
                    "package": "",
                    "app_name": "系统相册",
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "risk_level": risk,
                    "ai_title": summary,
                    "ai_explanation": "系统相册自动生成的隐藏缩略图缓存，常因异常膨胀占用数 GB 至数十 GB。",
                    "ai_consequence": consequence,
                    "recommended_action": "delete",
                    "can_peek": False,
                }
            )
        return items

    def _scan_oem_recycle_bins(self, min_kb: int = 1024) -> List[Dict[str, Any]]:
        """Scan major Android OEM recycle bins (Honor/Huawei/Xiaomi/OPPO/vivo/Samsung)."""
        items: List[Dict[str, Any]] = []
        quoted = " ".join(shell_quote(p) for p in OEM_RECYCLE_BINS.keys())
        cmd = f'for d in {quoted}; do [ -d "$d" ] && du -sk "$d" 2>/dev/null; done'
        res = self.client.shell(cmd, self.serial, timeout=45)
        for size_b, path in parse_du_sk_output(res.stdout):
            if size_b < min_kb * 1024:
                continue
            allowed, reason = validate_delete_path(path)
            desc = OEM_RECYCLE_BINS.get(path, "系统回收站目录")
            items.append(
                {
                    "id": make_item_id("recycle", path),
                    "category": "recycle_bin",
                    "kind": "path",
                    "path": path,
                    "package": "",
                    "app_name": "系统回收站",
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "risk_level": "L2" if allowed else "L3",
                    "ai_title": f"{desc} ({format_bytes(size_b)})",
                    "ai_explanation": f"位于 {path} 的系统回收站，存放近期删除但尚未彻底释放空间的副本。",
                    "ai_consequence": (
                        "确认最近删除里没有需要找回的照片/文件后可直接清理；不确定可先备份再删。"
                        if allowed
                        else reason
                    ),
                    "recommended_action": "keep",
                    "can_peek": False,
                }
            )
        return items

    def _scan_large_app_dirs(self, installed_pkgs: Set[str], min_mb: int = 200) -> List[Dict[str, Any]]:
        """Catch installed apps hoarding large external directories (many small files in files/ or obb/)."""
        cmd = (
            "for base in /sdcard/Android/data /sdcard/Android/obb; do "
            'for d in "$base"/*; do [ -d "$d" ] && du -sk "$d" 2>/dev/null; done; '
            "done | sort -rn | head -n 40"
        )
        res = self.client.shell(cmd, self.serial, timeout=120)
        items: List[Dict[str, Any]] = []
        min_bytes = min_mb * 1024 * 1024
        for size_b, path in parse_du_sk_output(res.stdout):
            if size_b < min_bytes:
                continue
            pkg = posixpath.basename(path)
            if pkg not in installed_pkgs:
                continue  # handled by _scan_orphans
            allowed, reason = validate_delete_path(path)
            if not allowed:
                continue  # skip L3 protected roots like WeChat/QQ
            app = identify_package(pkg)
            is_obb = "/android/obb/" in path.lower()
            items.append(
                {
                    "id": make_item_id("appdir", path),
                    "category": "app_external_data",
                    "kind": "path",
                    "path": path,
                    "package": pkg,
                    "app_name": app["name"],
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "risk_level": "L2",
                    "ai_title": f"{app['name']} 外部{'数据包 (OBB)' if is_obb else '大目录'} ({format_bytes(size_b)})",
                    "ai_explanation": (
                        f"{app['name']} ({pkg}) 在共享存储下占用了 {format_bytes(size_b)}，"
                        "通常由大量碎文件（离线缓存、游戏资源包或下载媒体）堆积而成。"
                    ),
                    "ai_consequence": app["manual_tip"],
                    "recommended_action": "keep",
                    "can_peek": False,
                }
            )
        return items

    def _scan_orphans(self, installed_pkgs: Set[str], min_kb: int = 1024) -> List[Dict[str, Any]]:
        """Detect Android/data and Android/obb directories whose package is no longer installed."""
        if not installed_pkgs:
            return []
        cmd = (
            "for base in /sdcard/Android/data /sdcard/Android/obb; do "
            'for d in "$base"/*; do [ -d "$d" ] && du -sk "$d" 2>/dev/null; done; '
            "done | sort -rn | head -n 120"
        )
        res = self.client.shell(cmd, self.serial, timeout=120)
        items: List[Dict[str, Any]] = []
        for size_b, path in parse_du_sk_output(res.stdout):
            if size_b < min_kb * 1024:
                continue
            pkg = posixpath.basename(path)
            if "." not in pkg or pkg in installed_pkgs:
                continue
            allowed, reason = validate_delete_path(path)
            app = identify_package(pkg)
            items.append(
                {
                    "id": make_item_id("orphan", path),
                    "category": "orphan_residual",
                    "kind": "path",
                    "path": path,
                    "package": pkg,
                    "app_name": app["name"],
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "risk_level": "L2" if allowed else "L3",
                    "ai_title": f"已卸载应用残留：{app['name']}",
                    "ai_explanation": f"包名 {pkg} 已不在当前已安装应用列表中，此目录为卸载残留文件夹。",
                    "ai_consequence": (
                        "通常可安全删除；若担心里面有旧版导出文件/存档，建议勾选“先备份再删”。"
                        if allowed
                        else reason
                    ),
                    "recommended_action": "keep",
                    "can_peek": False,
                }
            )
        return items

    def _scan_large_files(self, min_mb: int = 50, limit: int = 60) -> List[Dict[str, Any]]:
        cmd = (
            f"find /sdcard -type f -size +{min_mb}M -exec stat -c '%s|%Y|%n' {{}} + 2>/dev/null "
            f"| sort -t'|' -k1,1nr | head -n {limit}"
        )
        res = self.client.shell(cmd, self.serial, timeout=120)
        items: List[Dict[str, Any]] = []
        for entry in parse_stat_lines(res.stdout):
            path = entry["path"]
            size_b = entry["size_bytes"]
            allowed, reason = validate_delete_path(path)
            risk, summary, consequence = classify_cache_subpath(path)
            if not allowed:
                risk = "L3"
                consequence = reason
            can_peek, _ = validate_peek_path(path)
            mtime_str = (
                dt.datetime.fromtimestamp(entry["mtime"]).strftime("%Y-%m-%d %H:%M")
                if entry["mtime"] > 0
                else ""
            )
            items.append(
                {
                    "id": make_item_id("large", path),
                    "category": "large_file",
                    "kind": "path",
                    "path": path,
                    "package": "",
                    "app_name": "",
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "mtime": mtime_str,
                    "risk_level": risk,
                    "ai_title": f"大文件：{posixpath.basename(path)}",
                    "ai_explanation": f"{summary}（修改时间：{mtime_str or '未知'}）。",
                    "ai_consequence": consequence,
                    "recommended_action": "delete" if risk == "L1" else "keep",
                    "can_peek": can_peek,
                }
            )
        return items

    def _scan_apks(self) -> List[Dict[str, Any]]:
        cmd = (
            "find /sdcard -type f \\( -iname '*.apk' -o -iname '*.apks' -o -iname '*.xapk' \\) "
            "-exec stat -c '%s|%Y|%n' {} + 2>/dev/null | sort -t'|' -k1,1nr | head -n 60"
        )
        res = self.client.shell(cmd, self.serial, timeout=90)
        items: List[Dict[str, Any]] = []
        for entry in parse_stat_lines(res.stdout):
            path = entry["path"]
            size_b = entry["size_bytes"]
            allowed, reason = validate_delete_path(path)
            items.append(
                {
                    "id": make_item_id("apk", path),
                    "category": "apk_installer",
                    "kind": "path",
                    "path": path,
                    "package": "",
                    "app_name": "安装包",
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "risk_level": "L2" if allowed else "L3",
                    "ai_title": f"安装包：{posixpath.basename(path)}",
                    "ai_explanation": "已下载或接收的安卓安装包文件。",
                    "ai_consequence": (
                        "如果对应软件已安装完成，删除安装包不影响正常使用；如需留存可先备份再删。"
                        if allowed
                        else reason
                    ),
                    "recommended_action": "keep",
                    "can_peek": False,
                }
            )
        return items

    def _scan_duplicates(self, min_mb: int = 5, max_groups: int = 40) -> List[Dict[str, Any]]:
        """Find exact duplicate files (>= min_mb) by grouping on byte size then hashing on device."""
        cmd = (
            f"find /sdcard -type f -size +{min_mb}M -exec stat -c '%s|%Y|%n' {{}} + 2>/dev/null"
        )
        res = self.client.shell(cmd, self.serial, timeout=120)
        by_size: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for entry in parse_stat_lines(res.stdout):
            by_size[entry["size_bytes"]].append(entry)

        # Pick largest candidate groups with >= 2 files
        candidate_groups = [
            (sz, files) for sz, files in by_size.items() if len(files) >= 2
        ]
        candidate_groups.sort(key=lambda x: x[0] * (len(x[1]) - 1), reverse=True)
        candidate_groups = candidate_groups[:max_groups]

        items: List[Dict[str, Any]] = []
        for sz, files in candidate_groups:
            quoted_files = " ".join(shell_quote(f["path"]) for f in files)
            hash_res = self.client.shell(f"md5sum {quoted_files} 2>/dev/null", self.serial, timeout=90)
            by_hash: Dict[str, List[str]] = defaultdict(list)
            for line in hash_res.stdout.splitlines():
                parts = line.strip().split(None, 1)
                if len(parts) == 2 and len(parts[0]) == 32:
                    by_hash[parts[0]].append(canonicalize_android_path(parts[1]))

            for digest, paths in by_hash.items():
                if len(paths) < 2:
                    continue
                # Keep the first path (prefer DCIM/Documents if any) and flag redundant copies
                paths.sort(key=lambda p: (0 if "/dcim/" in p.lower() or "/documents/" in p.lower() else 1, len(p)))
                original = paths[0]
                for dup_path in paths[1:]:
                    allowed, reason = validate_delete_path(dup_path)
                    items.append(
                        {
                            "id": make_item_id("dup", dup_path),
                            "category": "duplicate_file",
                            "kind": "path",
                            "path": dup_path,
                            "duplicate_of": original,
                            "md5": digest,
                            "package": "",
                            "app_name": "重复文件",
                            "size_bytes": sz,
                            "size_human": format_bytes(sz),
                            "risk_level": "L2" if allowed else "L3",
                            "ai_title": f"重复副本：{posixpath.basename(dup_path)}",
                            "ai_explanation": f"MD5 校验与 {original} 完全一致，属于重复存放的副本。",
                            "ai_consequence": (
                                f"保留原文件 {original}，删除此副本通常无影响；不确定可先备份再删。"
                                if allowed
                                else reason
                            ),
                            "recommended_action": "keep",
                            "can_peek": False,
                        }
                    )
        return items

    def scan_all(self, large_min_mb: int = 50, dup_min_mb: int = 5) -> Dict[str, Any]:
        """Run full read-only scan and return structured report dict."""
        device = self._get_device_info()
        overview = self._scan_storage_overview()
        installed_pkgs = self._list_installed_packages(third_party_only=False)
        third_party_pkgs = self._list_installed_packages(third_party_only=True)
        usage_map = self._scan_usage_stats()

        items: List[Dict[str, Any]] = []

        # Virtual L1 item: system-wide safe cache trim
        est_cache = overview["diskstats"].get("app_cache_size_bytes", 0)
        items.append(
            {
                "id": "sys_trim_caches",
                "category": "system_cache",
                "kind": "trim_caches",
                "path": "pm trim-caches (全机系统级安全清缓存)",
                "package": "",
                "app_name": "Android 系统",
                "size_bytes": est_cache,
                "size_human": format_bytes(est_cache) if est_cache > 0 else "按需释放",
                "risk_level": "L1",
                "ai_title": "全机 App 缓存一键安全清理 (pm trim-caches)",
                "ai_explanation": "调用 Android 原生包管理器指令，让系统安全回收所有 App 的内部与外部临时缓存。",
                "ai_consequence": "绝对安全：不会删除聊天记录、账号登录状态或个人文件。",
                "recommended_action": "delete",
                "can_peek": False,
            }
        )

        # Deduplicate paths across scanners (keep first/most-specific classification)
        seen_paths: Set[str] = set()
        for batch in (
            self._scan_thumbnails(),
            self._scan_app_caches(),
            self._scan_oem_recycle_bins(),
            self._scan_large_app_dirs(installed_pkgs, min_mb=200),
            self._scan_orphans(installed_pkgs),
            self._scan_apks(),
            self._scan_duplicates(min_mb=dup_min_mb),
            self._scan_large_files(min_mb=large_min_mb),
        ):
            for item in batch:
                p = item["path"]
                if p in seen_paths:
                    continue
                seen_paths.add(p)
                items.append(item)

        # Add private-data / cloud-reset / uninstall-candidate items from diskstats
        for app in overview["top_apps"]:
            pkg = app["package"]
            is_cloud = pkg in CLOUD_RESETTABLE_PACKAGES
            can_clear, _ = validate_pm_clear_package(pkg)
            can_uninstall, _ = validate_uninstall_package(pkg)
            is_third_party = pkg in third_party_pkgs
            last_used = usage_map.get(pkg, "")
            if last_used.startswith("1970-"):
                last_used = ""
            usage_note = f"（上次使用：{last_used}）" if last_used else ""

            if is_cloud and can_clear and (app["data_bytes"] + app["cache_bytes"]) >= 500 * 1024 * 1024:
                clearable_bytes = app["data_bytes"] + app["cache_bytes"]
                items.append(
                    {
                        "id": make_item_id("pmclear", pkg),
                        "category": "cloud_app_reset",
                        "kind": "pm_clear",
                        "path": pkg,
                        "package": pkg,
                        "app_name": app["app_name"],
                        "size_bytes": clearable_bytes,
                        "size_human": format_bytes(clearable_bytes),
                        "risk_level": "L2",
                        "ai_title": f"云端应用数据重置：{app['app_name']} ({format_bytes(clearable_bytes)})",
                        "ai_explanation": (
                            f"该应用核心账号与数据保存在云端，本地私有数据 ({app['data_human']}) + 缓存 ({app['cache_human']}) "
                            f"多为囤积的媒体/网页垃圾{usage_note}。支持通过 pm clear 一键重置。"
                        ),
                        "ai_consequence": "清完后需要重新登录账号（不丢云端账单/收藏/云盘文件；如有本地草稿请先保留）。",
                        "recommended_action": "keep",
                        "can_peek": False,
                    }
                )
            elif is_third_party and can_uninstall and app["total_bytes"] >= 500 * 1024 * 1024:
                items.append(
                    {
                        "id": make_item_id("uninstall", pkg),
                        "category": "large_app_uninstall",
                        "kind": "pm_uninstall",
                        "path": pkg,
                        "package": pkg,
                        "app_name": app["app_name"],
                        "size_bytes": app["total_bytes"],
                        "size_human": app["total_human"],
                        "risk_level": "L2",
                        "ai_title": f"大体积第三方应用（可卸载）：{app['app_name']} ({app['total_human']})",
                        "ai_explanation": (
                            f"包含应用本体 ({format_bytes(app['app_bytes'])}) + 数据 ({app['data_human']}){usage_note}。"
                            "若已不再使用，可直接卸载一次性释放全部空间。"
                        ),
                        "ai_consequence": f"卸载会移除该软件及其本地数据；{app['manual_tip']}",
                        "recommended_action": "keep",
                        "can_peek": False,
                    }
                )
            elif app["data_bytes"] >= 1024 * 1024 * 1024:  # >= 1GB
                items.append(
                    {
                        "id": make_item_id("privapp", pkg),
                        "category": "private_app_data",
                        "kind": "info_only",
                        "path": f"/data/data/{pkg} (应用私有数据)",
                        "package": pkg,
                        "app_name": app["app_name"],
                        "size_bytes": app["data_bytes"],
                        "size_human": app["data_human"],
                        "risk_level": "L3",
                        "ai_title": f"私有数据大户：{app['app_name']} ({app['data_human']})",
                        "ai_explanation": (
                            f"该应用在受保护的私有分区占用了 {app['data_human']}（总计 {app['total_human']}）{usage_note}，"
                            "含本地重要数据或系统组件，禁止自动清空，请在应用内定向清理。"
                        ),
                        "ai_consequence": app["manual_tip"],
                        "recommended_action": "keep",
                        "can_peek": False,
                    }
                )

        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        report = {
            "schema_version": 1,
            "generated_at": now,
            "ai_annotated": False,
            "device": device.to_dict(),
            "overview": overview,
            "items": items,
            "ai_summary": "",
        }
        report["ai_summary"] = build_auto_summary(report)
        return report


def build_auto_summary(report: Dict[str, Any]) -> str:
    """Generate a data-driven initial diagnostic summary before LLM deep annotation runs."""
    dev_name = report.get("device", {}).get("display_name", "当前设备")
    ov = report.get("overview", {})
    df = ov.get("df", {})
    items = report.get("items", [])
    top_apps = ov.get("top_apps", [])[:3]

    l1_bytes = sum(i.get("size_bytes", 0) for i in items if i.get("risk_level") == "L1")
    l2_count = sum(1 for i in items if i.get("risk_level") == "L2")
    unknown_count = sum(
        1 for i in items if i.get("package") and i.get("app_name") == i.get("package")
    )

    lines = [
        f"【{dev_name} · 引擎自动初筛】（总容量 {df.get('total_human', '--')}，已用 {df.get('used_human', '--')} / {df.get('use_percent', 0)}%，剩余 {df.get('avail_human', '--')}）",
    ]
    if top_apps:
        top_str = "、".join(f"{a.get('app_name') or a.get('package')} ({a.get('total_human')})" for a in top_apps)
        lines.append(f"• 空间占用前 3 名：{top_str}")
    lines.append(f"• L1 安全缓存约可一键释放：{format_bytes(l1_bytes)}；另有 {l2_count} 项 L2 需确认项。")
    if ov.get("multi_user_warning"):
        lines.append("• ⚠️ 检测到多用户/应用分身，可能是“系统/其他”空间偏大的重要原因。")
    if unknown_count > 0:
        lines.append(
            f"• 🤖 发现 {unknown_count} 个内置规则库未收录的未知包名/目录：点击右上角【复制给 AI 深度辨认】，贴给 AI 即可获取大白话逐项解读与防误删建议。"
        )
    return "\n".join(lines)


def peek_file(client: AdbClient, serial: str, path: str, max_bytes: int = 2048) -> Dict[str, Any]:
    """Safely read first 2KB of an unknown non-media text/log file to aid AI identification."""
    allowed, reason = validate_peek_path(path)
    if not allowed:
        return {"ok": False, "path": path, "error": reason}

    canon = canonicalize_android_path(path)
    res = client.shell(f"head -c {int(max_bytes)} {shell_quote(canon)}", serial=serial, timeout=15)
    if not res.ok:
        return {"ok": False, "path": canon, "error": res.stderr.strip() or "读取失败"}

    content = res.stdout
    non_printable = sum(1 for ch in content if ord(ch) < 32 and ch not in ("\n", "\r", "\t"))
    is_binary = len(content) > 0 and (non_printable / len(content)) > 0.25
    if is_binary:
        magic = content[:16].encode("utf-8", errors="replace").hex()
        return {
            "ok": True,
            "path": canon,
            "is_binary": True,
            "magic_hex": magic,
            "preview": f"[二进制文件，前16字节 hex: {magic}]",
        }
    return {
        "ok": True,
        "path": canon,
        "is_binary": False,
        "preview": content[:1500],
    }


def save_report(report: Dict[str, Any], filename: Optional[str] = None) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    if not filename:
        ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_serial = re.sub(r"[^A-Za-z0-9_-]", "_", report.get("device", {}).get("serial", "device"))
        filename = f"scan_{safe_serial}_{ts}.json"
    out = REPORTS_DIR / filename
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out
