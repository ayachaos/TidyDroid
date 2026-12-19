"""Zero-dependency local HTTP console server (127.0.0.1 only) for visual cleanup approval."""

from __future__ import annotations

import json
import mimetypes
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from adb_core import AdbClient, PROJECT_ROOT, REPORTS_DIR, find_adb, get_local_lan_ips, shell_quote
from ai_bridge import (
    build_autopilot_plan,
    detect_ai_providers,
    get_cli_catalog_status,
    public_ai_config,
    run_auto_ai_diagnosis,
    save_ai_config,
    test_ai_provider,
)
from executor import CleanupExecutor, restore_package
from rules import (
    DANGEROUS_CHARS_RE,
    canonicalize_android_path,
    classify_cache_subpath,
    validate_delete_path,
    validate_pm_clear_package,
    validate_uninstall_package,
)
from scanner import AndroidScanner, format_bytes, parse_du_sk_output, save_report

WEB_DIR = PROJECT_ROOT / "web"


class ConsoleState:
    def __init__(self, report_path: Optional[Path] = None, dry_run: bool = False):
        self.report_path: Optional[Path] = report_path
        self.dry_run = dry_run
        self.lock = threading.Lock()
        self.tree_cache: Dict[str, tuple[float, Dict[str, Any]]] = {}
        self.rescan_job: Dict[str, Any] = {"phase": "idle", "message": "", "error": ""}
        self.ai_job: Dict[str, Any] = {"phase": "idle", "message": "", "provider": "", "updated_items": 0, "error": ""}
        self.job: Dict[str, Any] = {
            "phase": "idle",  # idle | running | done | error
            "current": 0,
            "total": 0,
            "current_path": "",
            "results": [],
            "audit": None,
            "error": "",
        }

    def load_report(self) -> Dict[str, Any]:
        if not self.report_path or not self.report_path.is_file():
            return {"loaded": False}
        data = json.loads(self.report_path.read_text(encoding="utf-8"))
        data["loaded"] = True
        data["report_file"] = self.report_path.name
        data["report_full_path"] = str(self.report_path.resolve())
        data["autopilot_plan"] = build_autopilot_plan(data)
        return data

    def get_env_info(self) -> Dict[str, Any]:
        adb_path = find_adb() or ""
        return {
            "ok": True,
            "adb_ready": bool(adb_path),
            "adb_path": adb_path,
            "local_ips": get_local_lan_ips(),
            "ai_providers": detect_ai_providers(),
            "cli_catalog": get_cli_catalog_status(),
            "ai_config": public_ai_config(),
            "dry_run": self.dry_run,
            "has_active_report": bool(self.report_path and self.report_path.is_file()),
            "history_reports": self.list_history_reports(),
        }

    def list_history_reports(self) -> List[Dict[str, Any]]:
        if not REPORTS_DIR.exists():
            return []
        out: List[Dict[str, Any]] = []
        for p in sorted(REPORTS_DIR.glob("scan_*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:12]:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                dev = data.get("device", {})
                df = data.get("overview", {}).get("df", {})
                out.append({
                    "file": p.name,
                    "generated_at": data.get("generated_at", ""),
                    "device_name": dev.get("display_name") or dev.get("serial") or "未知设备",
                    "device_form": dev.get("device_form", "phone"),
                    "serial": dev.get("serial", ""),
                    "use_percent": df.get("use_percent", 0),
                    "avail_human": df.get("avail_human", "--"),
                    "total_human": df.get("total_human", "--"),
                })
            except Exception:
                continue
        return out

    def open_history_report(self, filename: str) -> tuple[bool, str]:
        safe_name = Path(filename).name
        target = (REPORTS_DIR / safe_name).resolve()
        if not str(target).startswith(str(REPORTS_DIR.resolve())) or not target.is_file():
            return False, "历史报告不存在"
        with self.lock:
            self.report_path = target
            self.tree_cache.clear()
        return True, safe_name

    def pair_device(self, host_port: str, code: str) -> Dict[str, Any]:
        try:
            client = AdbClient()
            res = client.pair(host_port.strip(), code.strip())
            ok = res.ok and ("successfully paired" in res.stdout.lower() or not res.stderr.strip())
            msg = res.stdout.strip() or res.stderr.strip() or ("配对成功" if ok else "配对失败")
            return {"ok": ok, "message": msg}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def connect_device(self, host_port: str) -> Dict[str, Any]:
        try:
            client = AdbClient()
            res = client.connect(host_port.strip())
            out = res.stdout.strip()
            err = res.stderr.strip()
            ok = res.ok and ("connected to" in out.lower() or "already connected" in out.lower())
            msg = out or err or ("连接成功" if ok else "连接失败")
            return {"ok": ok, "message": msg}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def list_audits(self) -> List[Dict[str, Any]]:
        if not REPORTS_DIR.exists():
            return []
        audits: List[Dict[str, Any]] = []
        for p in sorted(REPORTS_DIR.glob("audit_*.json"), reverse=True)[:15]:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                audits.append({
                    "file": p.name,
                    "finished_at": data.get("finished_at", ""),
                    "device_label": data.get("device_label", ""),
                    "freed_human": data.get("freed_human", "0 B"),
                    "summary": data.get("summary", {}),
                    "backup_dir": data.get("backup_dir", ""),
                })
            except Exception:
                continue
        return audits

    def browse_tree(self, raw_path: str) -> Dict[str, Any]:
        """Read-only drill-down of a /sdcard directory for interactive Treemap visualization."""
        if not raw_path or DANGEROUS_CHARS_RE.search(raw_path) or "/.." in raw_path:
            return {"ok": False, "error": "非法路径"}
        canon = canonicalize_android_path(raw_path)
        if canon != "/sdcard" and not canon.startswith("/sdcard/"):
            return {"ok": False, "error": "仅支持浏览共享存储 (/sdcard) 目录"}

        # Return cached result within 60s
        cached = self.tree_cache.get(canon)
        if cached and (time.time() - cached[0]) < 60:
            return cached[1]

        report = self.load_report()
        if canon == "/sdcard" and self.dry_run:
            dirs = report.get("overview", {}).get("top_sdcard_dirs", [])
            result = {
                "ok": True,
                "path": canon,
                "entries": [
                    {
                        "name": d["path"].rsplit("/", 1)[-1],
                        "path": d["path"],
                        "size_bytes": d["size_bytes"],
                        "size_human": d["size_human"],
                        "is_dir": True,
                    }
                    for d in dirs
                ],
            }
            self.tree_cache[canon] = (time.time(), result)
            return result

        serial = report.get("device", {}).get("serial", "")
        if not serial:
            return {"ok": False, "error": "报告中缺少设备序列号"}

        try:
            client = AdbClient()
            if ":" in serial:
                client.connect(serial)
            q = shell_quote(canon)
            cmd = (
                f"for f in {q}/* {q}/.[!.]*; do "
                '[ -e "$f" ] || continue; '
                't=F; [ -d "$f" ] && t=D; '
                'sz=$(du -sk "$f" 2>/dev/null | awk \'{print $1}\'); '
                '[ -n "$sz" ] && printf "%s|%s|%s\\n" "$sz" "$t" "$f"; '
                "done | sort -t'|' -k1,1nr | head -n 45"
            )
            res = client.shell(cmd, serial=serial, timeout=45)
            entries: List[Dict[str, Any]] = []
            for line in res.stdout.splitlines():
                parts = line.strip().split("|", 2)
                if len(parts) != 3 or not parts[0].isdigit():
                    continue
                size_b = int(parts[0]) * 1024
                if size_b <= 0:
                    continue
                is_dir = parts[1] == "D"
                p = canonicalize_android_path(parts[2])
                deletable, _ = validate_delete_path(p)
                risk, _, _ = classify_cache_subpath(p)
                entries.append({
                    "name": p.rsplit("/", 1)[-1] or p,
                    "path": p,
                    "size_bytes": size_b,
                    "size_human": format_bytes(size_b),
                    "is_dir": is_dir,
                    "deletable": deletable,
                    "risk_level": risk,
                })
            result = {"ok": True, "path": canon, "entries": entries}
            self.tree_cache[canon] = (time.time(), result)
            return result
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def list_connected_devices(self) -> Dict[str, Any]:
        if self.dry_run:
            report = self.load_report()
            dev = report.get("device") if report.get("loaded") else None
            return {"ok": True, "devices": [dev] if dev else []}
        try:
            client = AdbClient()
            if self.report_path and self.report_path.is_file():
                cur_serial = self.load_report().get("device", {}).get("serial", "")
                if cur_serial and ":" in cur_serial:
                    # Silent best-effort reconnect only if port is reachable
                    client.connect(cur_serial)
            return {"ok": True, "devices": [d.to_dict() for d in client.list_devices()]}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "devices": []}

    def start_rescan(
        self,
        serial: Optional[str] = None,
        auto_ai: bool = False,
        ai_provider: str = "auto",
    ) -> tuple[bool, str]:
        with self.lock:
            if self.rescan_job["phase"] == "running":
                return False, "正在重新扫描中，请稍候"
            self.rescan_job = {"phase": "running", "message": "正在连接设备并执行 8 维度体检扫描...", "error": ""}

        def worker() -> None:
            try:
                if self.dry_run:
                    time.sleep(0.3)
                    with self.lock:
                        self.rescan_job = {"phase": "done", "message": "演练模式重扫完成", "error": ""}
                    return
                report = self.load_report()
                target_serial = (serial or report.get("device", {}).get("serial", "")).strip()
                if not target_serial:
                    raise RuntimeError("未指定设备序列号")
                client = AdbClient()
                if ":" in target_serial:
                    client.connect(target_serial)
                scanner = AndroidScanner(client, serial=target_serial)
                new_report = scanner.scan_all()
                new_path = save_report(new_report)
                with self.lock:
                    self.report_path = new_path
                    self.tree_cache.clear()
                    self.rescan_job = {"phase": "done", "message": f"扫描完成：{new_path.name}", "error": ""}
                if auto_ai and detect_ai_providers():
                    self.start_ai_diagnosis(provider_id=ai_provider)
            except Exception as exc:
                with self.lock:
                    self.rescan_job = {"phase": "error", "message": "", "error": str(exc)}

        threading.Thread(target=worker, daemon=True).start()
        return True, "started"

    def start_ai_diagnosis(self, provider_id: str = "auto") -> tuple[bool, str]:
        with self.lock:
            if self.ai_job["phase"] == "running":
                return False, "AI 正在深度辨认中，请稍候"
            if not self.report_path or not self.report_path.is_file():
                return False, "当前没有已加载的扫描报告"
            self.ai_job = {
                "phase": "running",
                "message": "正在调用本地 AI 引擎深度辨认未知包名与大目录...",
                "provider": provider_id,
                "updated_items": 0,
                "error": "",
            }

        def worker() -> None:
            try:
                report = self.load_report()
                if self.dry_run:
                    time.sleep(0.3)
                    with self.lock:
                        self.ai_job = {
                            "phase": "done",
                            "message": "[演练模式] 模拟 AI 深度辨认完成",
                            "provider": "dry-run",
                            "updated_items": 0,
                            "error": "",
                        }
                    return
                res = run_auto_ai_diagnosis(report, provider_id=provider_id)
                if not res.get("ok"):
                    raise RuntimeError(res.get("error", "AI 诊断失败"))
                updated_report = res["report"]
                if self.report_path:
                    self.report_path.write_text(
                        json.dumps(updated_report, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                with self.lock:
                    self.ai_job = {
                        "phase": "done",
                        "message": f"已完成深度辨认（引擎：{res.get('provider', '')}，更新 {res.get('updated_items', 0)} 项）",
                        "provider": res.get("provider", ""),
                        "updated_items": res.get("updated_items", 0),
                        "error": "",
                    }
            except Exception as exc:
                with self.lock:
                    self.ai_job = {
                        "phase": "error",
                        "message": "",
                        "provider": provider_id,
                        "updated_items": 0,
                        "error": str(exc),
                    }

        threading.Thread(target=worker, daemon=True).start()
        return True, "started"

    def start_execution(self, actions: List[Dict[str, Any]]) -> tuple[bool, str]:
        with self.lock:
            if self.job["phase"] == "running":
                return False, "已有清理任务正在执行中，请等待完成"
            self.job = {
                "phase": "running",
                "current": 0,
                "total": len(actions),
                "current_path": "准备执行...",
                "results": [],
                "audit": None,
                "error": "",
            }

        thread = threading.Thread(target=self._run_worker, args=(actions,), daemon=True)
        thread.start()
        return True, "started"

    def _run_worker(self, actions: List[Dict[str, Any]]) -> None:
        try:
            report = self.load_report()
            device = report.get("device", {})
            serial = device.get("serial", "")
            label = device.get("display_name") or device.get("model") or serial or "device"

            if self.dry_run:
                self._run_dry(actions, serial, label)
                return

            client = AdbClient()
            if ":" in serial:
                client.connect(serial)
            executor = CleanupExecutor(client, serial=serial, device_label=label)

            def on_progress(state: Dict[str, Any]) -> None:
                with self.lock:
                    self.job.update(state)

            audit = executor.execute_plan(actions, on_progress=on_progress)
            self._sync_report_after_audit(audit)
            with self.lock:
                self.job["phase"] = "done"
                self.job["audit"] = audit
        except Exception as exc:
            with self.lock:
                self.job["phase"] = "error"
                self.job["error"] = str(exc)

    def _sync_report_after_audit(self, audit: Dict[str, Any]) -> None:
        """Update report JSON with latest df_after, real-time diskstats adjustments, and remove deleted items."""
        try:
            report = self.load_report()
            overview = report.setdefault("overview", {})
            if audit.get("df_after") and audit["df_after"].get("total_bytes", 0) > 0:
                overview["df"] = audit["df_after"]

            deleted_ids = set()
            cleared_pkgs = set()
            uninstalled_pkgs = set()
            trimmed_caches = False
            for r in audit.get("results", []):
                if r.get("status") != "success":
                    continue
                if r.get("id"):
                    deleted_ids.add(r["id"])
                kind = r.get("kind")
                if kind == "pm_clear":
                    cleared_pkgs.add(r.get("path", ""))
                elif kind == "pm_uninstall":
                    uninstalled_pkgs.add(r.get("path", ""))
                elif kind == "trim_caches":
                    trimmed_caches = True

            # Real-time adjustment to compensate for Android dumpsys diskstats cache lag
            ds = overview.get("diskstats", {})
            if trimmed_caches and "app_cache_size_bytes" in ds:
                ds["app_cache_size_bytes"] = 0

            new_top_apps = []
            for app in overview.get("top_apps", []):
                pkg = app.get("package", "")
                if pkg in uninstalled_pkgs:
                    ds["app_size_bytes"] = max(0, ds.get("app_size_bytes", 0) - app.get("app_bytes", 0))
                    ds["app_data_size_bytes"] = max(0, ds.get("app_data_size_bytes", 0) - app.get("data_bytes", 0))
                    ds["app_cache_size_bytes"] = max(0, ds.get("app_cache_size_bytes", 0) - app.get("cache_bytes", 0))
                    continue
                if pkg in cleared_pkgs:
                    ds["app_data_size_bytes"] = max(0, ds.get("app_data_size_bytes", 0) - app.get("data_bytes", 0))
                    ds["app_cache_size_bytes"] = max(0, ds.get("app_cache_size_bytes", 0) - app.get("cache_bytes", 0))
                    app["data_bytes"] = 0
                    app["cache_bytes"] = 0
                    app["data_human"] = "0 B"
                    app["cache_human"] = "0 B"
                    app["total_bytes"] = app.get("app_bytes", 0)
                    app["total_human"] = format_bytes(app["total_bytes"])
                new_top_apps.append(app)
            overview["top_apps"] = new_top_apps

            if deleted_ids:
                report["items"] = [
                    it for it in report.get("items", []) if it.get("id") not in deleted_ids
                ]
            self.tree_cache.clear()
            self.report_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _run_dry(self, actions: List[Dict[str, Any]], serial: str, label: str) -> None:
        results: List[Dict[str, Any]] = []
        est_freed = 0
        total = len(actions)
        for idx, item in enumerate(actions, start=1):
            action = item.get("action", "keep")
            kind = item.get("kind", "path")
            path = item.get("path", "")
            if action not in ("delete", "backup_and_delete"):
                continue

            with self.lock:
                self.job.update({
                    "phase": "running",
                    "current": idx,
                    "total": total,
                    "current_path": f"[演练] {path}",
                    "results": list(results),
                })
            time.sleep(0.15)

            if kind == "trim_caches":
                results.append({
                    "id": item.get("id", ""),
                    "kind": kind,
                    "path": path,
                    "action": action,
                    "status": "success",
                    "message": "[演练模式] 模拟触发 pm trim-caches",
                    "backup_path": "",
                })
                est_freed += int(item.get("size_bytes", 0))
                continue

            if kind == "pm_clear":
                pkg = (item.get("package") or path).strip()
                ok_pkg, reason_pkg = validate_pm_clear_package(pkg)
                results.append({
                    "id": item.get("id", ""),
                    "kind": kind,
                    "path": pkg,
                    "action": action,
                    "status": "success" if ok_pkg else "blocked",
                    "message": f"[演练模式] 模拟重置应用数据 ({pkg})" if ok_pkg else f"安全拦截：{reason_pkg}",
                    "backup_path": "",
                })
                if ok_pkg:
                    est_freed += int(item.get("size_bytes", 0))
                continue

            if kind == "pm_uninstall":
                pkg = (item.get("package") or path).strip()
                ok_pkg, reason_pkg = validate_uninstall_package(pkg)
                results.append({
                    "id": item.get("id", ""),
                    "kind": kind,
                    "path": pkg,
                    "action": action,
                    "status": "success" if ok_pkg else "blocked",
                    "message": f"[演练模式] 模拟卸载应用 ({pkg})" if ok_pkg else f"安全拦截：{reason_pkg}",
                    "backup_path": "",
                })
                if ok_pkg:
                    est_freed += int(item.get("size_bytes", 0))
                continue

            if kind != "path":
                results.append({
                    "id": item.get("id", ""),
                    "kind": kind,
                    "path": path,
                    "action": action,
                    "status": "blocked",
                    "message": "只读警示项不支持自动删除",
                    "backup_path": "",
                })
                continue

            allowed, reason = validate_delete_path(path)
            if not allowed:
                results.append({
                    "id": item.get("id", ""),
                    "kind": kind,
                    "path": path,
                    "action": action,
                    "status": "blocked",
                    "message": f"安全拦截：{reason}",
                    "backup_path": "",
                })
                continue

            results.append({
                "id": item.get("id", ""),
                "kind": kind,
                "path": path,
                "action": action,
                "status": "success",
                "message": (
                    "[演练模式] 模拟备份并删除"
                    if action == "backup_and_delete"
                    else "[演练模式] 模拟安全删除"
                ),
                "backup_path": "(dry-run)" if action == "backup_and_delete" else "",
            })
            est_freed += int(item.get("size_bytes", 0))

        audit = {
            "dry_run": True,
            "serial": serial,
            "device_label": label,
            "freed_bytes": est_freed,
            "freed_human": format_bytes(est_freed),
            "backup_dir": "(dry-run 模式未写入真实备份)",
            "summary": {
                "total": len(results),
                "success": sum(1 for r in results if r["status"] == "success"),
                "blocked": sum(1 for r in results if r["status"] == "blocked"),
                "failed": sum(1 for r in results if r["status"] == "failed"),
            },
            "results": results,
        }
        with self.lock:
            self.job.update({
                "phase": "done",
                "current": total,
                "total": total,
                "current_path": "",
                "results": results,
                "audit": audit,
            })


def make_handler(state: ConsoleState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, payload: Any, status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _serve_static(self, rel_path: str) -> None:
            target = (WEB_DIR / rel_path.lstrip("/")).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
                return
            ctype, _ = mimetypes.guess_type(str(target))
            ctype = ctype or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype = f"{ctype}; charset=utf-8"
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/api/env":
                self._send_json(state.get_env_info())
                return
            if path == "/api/report":
                try:
                    data = state.load_report()
                    data["dry_run"] = state.dry_run
                    self._send_json(data)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=500)
                return
            if path == "/api/tree":
                qs = parse_qs(parsed.query)
                target = (qs.get("path") or ["/sdcard"])[0]
                res = state.browse_tree(target)
                self._send_json(res, status=200 if res.get("ok") else 400)
                return
            if path == "/api/status":
                with state.lock:
                    self._send_json(state.job)
                return
            if path == "/api/devices":
                self._send_json(state.list_connected_devices())
                return
            if path == "/api/rescan/status":
                with state.lock:
                    self._send_json(state.rescan_job)
                return
            if path == "/api/ai-diagnose/status":
                with state.lock:
                    self._send_json(state.ai_job)
                return
            if path == "/api/audits":
                self._send_json({"audits": state.list_audits()})
                return
            if path == "/":
                self._serve_static("index.html")
                return
            self._serve_static(path)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/api/execute":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    actions = payload.get("actions", [])
                    if not isinstance(actions, list) or not actions:
                        self._send_json({"ok": False, "error": "未选择任何清理项"}, status=400)
                        return
                    ok, msg = state.start_execution(actions)
                    self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return
            if path == "/api/pair":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    res = state.pair_device(payload.get("host_port", ""), payload.get("code", ""))
                    self._send_json(res, status=200 if res.get("ok") else 400)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                return
            if path == "/api/connect":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    res = state.connect_device(payload.get("host_port", ""))
                    self._send_json(res, status=200 if res.get("ok") else 400)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                return
            if path == "/api/open-report":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    ok, msg = state.open_history_report(payload.get("file", ""))
                    self._send_json({"ok": ok, "message": msg}, status=200 if ok else 404)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                return
            if path == "/api/rescan":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    ok, msg = state.start_rescan(
                        serial=payload.get("serial"),
                        auto_ai=bool(payload.get("auto_ai", False)),
                        ai_provider=str(payload.get("ai_provider", "auto")),
                    )
                    self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return
            if path == "/api/ai-diagnose":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    ok, msg = state.start_ai_diagnosis(provider_id=str(payload.get("provider", "auto")))
                    self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return
            if path == "/api/ai-config":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    save_ai_config(payload)
                    self._send_json({"ok": True, "ai_config": public_ai_config(), "ai_providers": detect_ai_providers()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return
            if path == "/api/ai-test":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    pid = str(payload.get("provider", "auto"))
                    if pid == "auto":
                        provs = detect_ai_providers()
                        pid = provs[0]["id"] if provs else ""
                    res = test_ai_provider(pid)
                    self._send_json(res, status=200 if res.get("ok") else 400)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                return
            if path == "/api/restore":
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(body.decode("utf-8"))
                    pkg = (payload.get("package") or "").strip()
                    report = state.load_report()
                    serial = report.get("device", {}).get("serial", "")
                    if state.dry_run:
                        self._send_json({"ok": True, "package": pkg, "message": f"[演练] 模拟恢复 {pkg}"})
                        return
                    client = AdbClient()
                    if ":" in serial:
                        client.connect(serial)
                    self._send_json(restore_package(client, serial=serial, package_name=pkg))
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    return Handler


def create_server(report_path: Optional[Path] = None, port: int = 8765, dry_run: bool = False) -> ThreadingHTTPServer:
    state = ConsoleState(report_path=report_path, dry_run=dry_run)
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))


def run_server(
    report_path: Optional[Path] = None,
    port: int = 8765,
    dry_run: bool = False,
    open_browser: bool = True,
) -> None:
    httpd = create_server(report_path=report_path, port=port, dry_run=dry_run)
    actual_port = httpd.server_address[1]
    url = f"http://127.0.0.1:{actual_port}"
    print(f"ADB Cleaner 控制台已启动：{url}")
    if dry_run:
        print("当前为演练模式 (--dry-run)，不会对真机执行实际删除。")
    print("按 Ctrl+C 停止服务。")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
