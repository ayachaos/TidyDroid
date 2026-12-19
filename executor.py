"""Safe cleanup executor with L3 blacklist enforcement, pull-before-delete backup, and audit logs."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from adb_core import AdbClient, BACKUPS_DIR, REPORTS_DIR, shell_quote
from rules import (
    canonicalize_android_path,
    validate_delete_path,
    validate_pm_clear_package,
    validate_uninstall_package,
)
from scanner import format_bytes, parse_df_output


ProgressCallback = Callable[[Dict[str, Any]], None]


def _safe_folder_name(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")
    return cleaned or "device"


def _local_backup_target(backup_root: Path, remote_path: str) -> Path:
    canon = canonicalize_android_path(remote_path)
    rel = canon.lstrip("/")
    # Sanitize Windows-illegal filename chars in path segments
    parts = [re.sub(r'[<>:"|?*]', "_", seg) for seg in rel.split("/") if seg and seg != ".."]
    return backup_root.joinpath(*parts)


def _dir_total_bytes(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    if path.is_dir():
        for p in path.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    return total


class CleanupExecutor:
    """Executes user-approved cleanup actions with strict L3 server-side guardrails."""

    def __init__(self, client: AdbClient, serial: str, device_label: str = "device"):
        self.client = client
        self.serial = serial
        self.device_label = device_label

    def _sample_df(self) -> Dict[str, Any]:
        res = self.client.shell("df -k /data 2>/dev/null || df -k /storage/emulated", self.serial, timeout=20)
        return parse_df_output(res.stdout) or {"avail_bytes": 0, "used_bytes": 0, "total_bytes": 0}

    def execute_plan(
        self,
        actions: List[Dict[str, Any]],
        on_progress: Optional[ProgressCallback] = None,
    ) -> Dict[str, Any]:
        """Run approved actions: each item has {id, kind, path, action: delete|backup_and_delete}."""
        started_at = dt.datetime.now()
        ts = started_at.strftime("%Y%m%d_%H%M%S")
        backup_root = BACKUPS_DIR / f"{_safe_folder_name(self.device_label)}_{ts}"

        df_before = self._sample_df()
        results: List[Dict[str, Any]] = []
        total = len(actions)
        backup_used = False

        for idx, item in enumerate(actions, start=1):
            action = item.get("action", "keep")
            kind = item.get("kind", "path")
            path = item.get("path", "")
            item_id = item.get("id", f"item_{idx}")

            if action not in ("delete", "backup_and_delete"):
                continue

            entry_result: Dict[str, Any] = {
                "id": item_id,
                "kind": kind,
                "path": path,
                "action": action,
                "status": "pending",
                "message": "",
                "backup_path": "",
            }

            if on_progress:
                on_progress({
                    "phase": "running",
                    "current": idx,
                    "total": total,
                    "current_path": path,
                    "results": results,
                })

            # 1. Special system trim_caches
            if kind == "trim_caches":
                res = self.client.shell("pm trim-caches 999999999999", self.serial, timeout=90)
                if res.ok:
                    entry_result["status"] = "success"
                    entry_result["message"] = "已触发系统级全机安全缓存清理"
                else:
                    entry_result["status"] = "failed"
                    entry_result["message"] = res.stderr.strip() or res.stdout.strip() or "pm trim-caches 执行失败"
                results.append(entry_result)
                continue

            # 1b. Cloud app data reset via `pm clear <pkg>` (with strict L3 package blacklist)
            if kind == "pm_clear":
                pkg = (item.get("package") or path).strip()
                ok_pkg, reason_pkg = validate_pm_clear_package(pkg)
                if not ok_pkg:
                    entry_result["status"] = "blocked"
                    entry_result["message"] = f"安全拦截：{reason_pkg}"
                    results.append(entry_result)
                    continue
                res = self.client.shell(f"pm clear {shell_quote(pkg)}", self.serial, timeout=60)
                if res.ok and "success" in res.stdout.lower():
                    entry_result["status"] = "success"
                    entry_result["message"] = f"已重置应用数据 ({pkg})，下次打开需重新登录"
                else:
                    entry_result["status"] = "failed"
                    entry_result["message"] = res.stderr.strip() or res.stdout.strip() or "pm clear 执行失败"
                results.append(entry_result)
                continue

            # 1c. Uninstall app (third-party `pm uninstall` or reversible system-user uninstall)
            if kind == "pm_uninstall":
                pkg = (item.get("package") or path).strip()
                ok_pkg, reason_pkg = validate_uninstall_package(pkg)
                if not ok_pkg:
                    entry_result["status"] = "blocked"
                    entry_result["message"] = f"安全拦截：{reason_pkg}"
                    results.append(entry_result)
                    continue
                res = self.client.shell(f"pm uninstall {shell_quote(pkg)}", self.serial, timeout=60)
                if res.ok and "success" in res.stdout.lower():
                    entry_result["status"] = "success"
                    entry_result["message"] = f"已卸载应用 ({pkg})"
                else:
                    # Fallback for pre-installed apps: user-0 uninstall (reversible via install-existing)
                    res2 = self.client.shell(
                        f"pm uninstall -k --user 0 {shell_quote(pkg)}",
                        self.serial,
                        timeout=60,
                    )
                    if res2.ok and "success" in res2.stdout.lower():
                        entry_result["status"] = "success"
                        entry_result["message"] = f"已为当前用户移除预装应用 ({pkg})，可用一键恢复找回"
                    else:
                        entry_result["status"] = "failed"
                        entry_result["message"] = (
                            res2.stderr.strip() or res2.stdout.strip() or res.stdout.strip() or "卸载失败"
                        )
                results.append(entry_result)
                continue

            # 2. Reject info_only or any non-path item
            if kind != "path":
                entry_result["status"] = "blocked"
                entry_result["message"] = "只读警示项不支持自动删除"
                results.append(entry_result)
                continue

            # 3. Hardcoded L3 guardrail check (never trust client input)
            allowed, reason = validate_delete_path(path)
            if not allowed:
                entry_result["status"] = "blocked"
                entry_result["message"] = f"安全拦截：{reason}"
                results.append(entry_result)
                continue

            canon = canonicalize_android_path(path)

            # 4. Optional backup before delete
            if action == "backup_and_delete":
                local_target = _local_backup_target(backup_root, canon)
                remote_size = self.client.stat_size_bytes(canon, self.serial)
                pull_res = self.client.pull(canon, local_target, self.serial, timeout=600)
                if not pull_res.ok or not local_target.exists():
                    entry_result["status"] = "failed"
                    entry_result["message"] = (
                        f"备份失败，已中止删除以保护数据：{pull_res.stderr.strip() or pull_res.stdout.strip()}"
                    )
                    results.append(entry_result)
                    continue

                local_bytes = _dir_total_bytes(local_target)
                if remote_size and remote_size > 0 and local_bytes == 0:
                    entry_result["status"] = "failed"
                    entry_result["message"] = "备份校验失败（本地文件为空），已中止删除"
                    results.append(entry_result)
                    continue

                backup_used = True
                entry_result["backup_path"] = str(local_target)

            # 5. Execute safe delete
            rm_res = self.client.shell(f"rm -rf {shell_quote(canon)}", self.serial, timeout=120)
            if rm_res.ok:
                entry_result["status"] = "success"
                entry_result["message"] = (
                    "已备份至电脑并删除" if action == "backup_and_delete" else "已安全删除"
                )
            else:
                entry_result["status"] = "failed"
                entry_result["message"] = rm_res.stderr.strip() or "删除失败"

            results.append(entry_result)

        df_after = self._sample_df()
        freed_bytes = max(0, df_after.get("avail_bytes", 0) - df_before.get("avail_bytes", 0))

        audit = {
            "started_at": started_at.strftime("%Y-%m-%d %H:%M:%S"),
            "finished_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "serial": self.serial,
            "device_label": self.device_label,
            "df_before": df_before,
            "df_after": df_after,
            "freed_bytes": freed_bytes,
            "freed_human": format_bytes(freed_bytes),
            "backup_dir": str(backup_root) if backup_used else "",
            "summary": {
                "total": len(results),
                "success": sum(1 for r in results if r["status"] == "success"),
                "blocked": sum(1 for r in results if r["status"] == "blocked"),
                "failed": sum(1 for r in results if r["status"] == "failed"),
            },
            "results": results,
        }

        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        audit_path = REPORTS_DIR / f"audit_{_safe_folder_name(self.serial)}_{ts}.json"
        audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
        audit["audit_file"] = str(audit_path)

        if on_progress:
            on_progress({
                "phase": "done",
                "current": total,
                "total": total,
                "current_path": "",
                "audit": audit,
                "results": results,
            })

        return audit


def restore_package(client: AdbClient, serial: str, package_name: str) -> Dict[str, Any]:
    """Restore a user-0 uninstalled pre-installed package via `cmd package install-existing`."""
    ok, reason = validate_uninstall_package(package_name)
    if not ok and "非法包名" in reason:
        return {"ok": False, "package": package_name, "message": reason}
    pkg = package_name.strip()
    res = client.shell(f"cmd package install-existing {shell_quote(pkg)}", serial=serial, timeout=30)
    if res.ok and ("installed" in res.stdout.lower() or "success" in res.stdout.lower()):
        return {"ok": True, "package": pkg, "message": res.stdout.strip() or f"已恢复 {pkg}"}
    return {
        "ok": False,
        "package": pkg,
        "message": res.stderr.strip() or res.stdout.strip() or "恢复失败（仅支持系统预装包一键恢复）",
    }
