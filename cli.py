"""Unified CLI entrypoint for adb-cleaner (designed for both human and Antigravity Skill usage)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

from adb_core import AdbClient, find_adb, setup_adb
from ai_bridge import apply_ai_patch, build_autopilot_plan, detect_ai_providers, run_auto_ai_diagnosis
from executor import CleanupExecutor, restore_package
from scanner import AndroidScanner, peek_file, save_report
from server import run_server


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_setup_adb(args: argparse.Namespace) -> int:
    path = setup_adb(force=args.force)
    client = AdbClient(adb_path=path)
    _print_json({"ok": True, "adb_path": path, "version": client.version()})
    return 0


def cmd_devices(_args: argparse.Namespace) -> int:
    adb = find_adb()
    if not adb:
        _print_json({
            "ok": False,
            "error": "未找到 adb，请先运行 `python cli.py setup-adb`。",
            "devices": [],
        })
        return 1
    client = AdbClient(adb_path=adb)
    devices = [d.to_dict() for d in client.list_devices()]
    _print_json({"ok": True, "adb_path": adb, "devices": devices})
    return 0


def cmd_pair(args: argparse.Namespace) -> int:
    client = AdbClient()
    res = client.pair(args.host_port, args.code)
    _print_json({"ok": res.ok, "stdout": res.stdout.strip(), "stderr": res.stderr.strip()})
    return 0 if res.ok else 1


def cmd_connect(args: argparse.Namespace) -> int:
    client = AdbClient()
    res = client.connect(args.host_port)
    _print_json({"ok": res.ok, "stdout": res.stdout.strip(), "stderr": res.stderr.strip()})
    return 0 if res.ok else 1


def cmd_scan(args: argparse.Namespace) -> int:
    client = AdbClient()
    serial = args.serial
    if not serial:
        online = [d for d in client.list_devices() if d.state == "device"]
        if not online:
            _print_json({"ok": False, "error": "未检测到在线设备，请确认已开启 USB 调试或完成无线连接。"})
            return 1
        if len(online) > 1:
            _print_json({
                "ok": False,
                "error": "检测到多台设备，请通过 --serial 指定目标设备。",
                "devices": [d.to_dict() for d in online],
            })
            return 1
        serial = online[0].serial

    scanner = AndroidScanner(client, serial=serial)
    report = scanner.scan_all(large_min_mb=args.large_mb, dup_min_mb=args.dup_mb)
    out_path = Path(args.out) if args.out else save_report(report)
    if args.out:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    _print_json({
        "ok": True,
        "report_path": str(out_path.resolve()),
        "device": report["device"],
        "df": report["overview"]["df"],
        "multi_user_warning": report["overview"]["multi_user_warning"],
        "item_counts": {
            "total": len(report["items"]),
            "L1": sum(1 for i in report["items"] if i["risk_level"] == "L1"),
            "L2": sum(1 for i in report["items"] if i["risk_level"] == "L2"),
            "L3": sum(1 for i in report["items"] if i["risk_level"] == "L3"),
        },
    })
    return 0


def cmd_peek(args: argparse.Namespace) -> int:
    client = AdbClient()
    result = peek_file(client, serial=args.serial, path=args.path, max_bytes=args.bytes)
    _print_json(result)
    return 0 if result.get("ok") else 1


def cmd_annotate(args: argparse.Namespace) -> int:
    report_path = Path(args.report)
    patch_path = Path(args.patch)
    report: Dict[str, Any] = json.loads(report_path.read_text(encoding="utf-8"))
    patch: Dict[str, Any] = json.loads(patch_path.read_text(encoding="utf-8"))

    report, updated = apply_ai_patch(report, patch, provider_name=args.provider or "Agent")
    out_path = Path(args.out) if args.out else report_path
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    _print_json({
        "ok": True,
        "updated_items": updated,
        "autopilot_actions": report.get("autopilot_plan", {}).get("total_actions", 0),
        "report_path": str(out_path.resolve()),
    })
    return 0


def cmd_execute_autopilot(args: argparse.Namespace) -> int:
    """Execute a user-confirmed AI Autopilot cleanup plan safely via CleanupExecutor."""
    report_path = Path(args.report)
    if not report_path.is_file():
        _print_json({"ok": False, "error": f"报告不存在：{report_path}"})
        return 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    plan = build_autopilot_plan(report)
    actions = plan.get("actions", [])
    if not actions:
        _print_json({"ok": False, "error": "当前托管方案中没有待清理项。"})
        return 1

    dev = report.get("device", {})
    serial = args.serial or dev.get("serial", "")
    label = dev.get("display_name") or serial or "device"
    client = AdbClient()
    if ":" in serial:
        client.connect(serial)
    executor = CleanupExecutor(client, serial=serial, device_label=label)
    audit = executor.execute_plan(actions)
    _print_json({
        "ok": True,
        "freed_human": audit["freed_human"],
        "summary": audit["summary"],
        "backup_dir": audit["backup_dir"],
        "audit_file": audit["audit_file"],
    })
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    report_path = Path(args.report) if args.report else None
    if report_path and not report_path.is_file():
        print(f"报告文件不存在：{report_path}", file=sys.stderr)
        return 1
    run_server(
        report_path=report_path,
        port=args.port,
        dry_run=args.dry_run,
        open_browser=not args.no_browser,
    )
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    client = AdbClient()
    if ":" in args.serial:
        client.connect(args.serial)
    res = restore_package(client, serial=args.serial, package_name=args.package)
    _print_json(res)
    return 0 if res.get("ok") else 1


def cmd_ai_diagnose(args: argparse.Namespace) -> int:
    if args.list_providers:
        _print_json({"ok": True, "providers": detect_ai_providers()})
        return 0
    if not args.report:
        _print_json({"ok": False, "error": "请指定 --report 报告路径"})
        return 1
    report_path = Path(args.report)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    res = run_auto_ai_diagnosis(report, provider_id=args.provider)
    if not res.get("ok"):
        _print_json(res)
        return 1
    out_path = Path(args.out) if args.out else report_path
    out_path.write_text(json.dumps(res["report"], ensure_ascii=False, indent=2), encoding="utf-8")
    _print_json({
        "ok": True,
        "provider": res.get("provider"),
        "updated_items": res.get("updated_items"),
        "report_path": str(out_path.resolve()),
    })
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="adb-cleaner", description="Agent-Native Android ADB Storage Cleaner")
    sub = parser.add_subparsers(dest="command", required=True)

    p_setup = sub.add_parser("setup-adb", help="检测或自动下载 Google 官方 platform-tools")
    p_setup.add_argument("--force", action="store_true", help="强制重新下载")
    p_setup.set_defaults(func=cmd_setup_adb)

    p_dev = sub.add_parser("devices", help="列出已连接的手机/平板设备")
    p_dev.set_defaults(func=cmd_devices)

    p_pair = sub.add_parser("pair", help="Android 11+ 无线调试配对")
    p_pair.add_argument("host_port", help="例如 192.168.1.20:37123")
    p_pair.add_argument("code", help="6 位配对码")
    p_pair.set_defaults(func=cmd_pair)

    p_conn = sub.add_parser("connect", help="连接无线调试设备")
    p_conn.add_argument("host_port", help="例如 192.168.1.20:41234")
    p_conn.set_defaults(func=cmd_connect)

    p_scan = sub.add_parser("scan", help="执行 8 大维度只读体检扫描")
    p_scan.add_argument("--serial", help="目标设备序列号（单设备时可省略）")
    p_scan.add_argument("--large-mb", type=int, default=50, help="大文件扫描阈值 (MB)")
    p_scan.add_argument("--dup-mb", type=int, default=5, help="重复文件扫描阈值 (MB)")
    p_scan.add_argument("--out", help="指定输出 JSON 路径")
    p_scan.set_defaults(func=cmd_scan)

    p_peek = sub.add_parser("peek", help="安全读取未知非媒体文件前 2KB 辅助辨认")
    p_peek.add_argument("--serial", required=True)
    p_peek.add_argument("--path", required=True)
    p_peek.add_argument("--bytes", type=int, default=2048)
    p_peek.set_defaults(func=cmd_peek)

    p_ann = sub.add_parser("annotate", help="合并 AI 辨认结果与人类语言解释到报告 JSON")
    p_ann.add_argument("--report", required=True)
    p_ann.add_argument("--patch", required=True)
    p_ann.add_argument("--provider", default="Agent")
    p_ann.add_argument("--out", help="输出路径，默认覆盖原报告")
    p_ann.set_defaults(func=cmd_annotate)

    p_exec = sub.add_parser("execute-autopilot", help="在用户明确确认后，安全执行报告中的 AI 托管清理方案")
    p_exec.add_argument("--report", required=True)
    p_exec.add_argument("--serial", help="可选覆盖设备序列号")
    p_exec.set_defaults(func=cmd_execute_autopilot)

    p_srv = sub.add_parser("serve", help="启动本地可视化审批 Web 控制台")
    p_srv.add_argument("--report", help="可选：初始加载的扫描报告 JSON 路径（不传则进入设备连接主界面）")
    p_srv.add_argument("--port", type=int, default=8765)
    p_srv.add_argument("--dry-run", action="store_true", help="演练模式（不执行真实删除）")
    p_srv.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    p_srv.set_defaults(func=cmd_serve)

    p_rst = sub.add_parser("restore", help="一键恢复已移除的系统预装应用 (install-existing)")
    p_rst.add_argument("--serial", required=True)
    p_rst.add_argument("--package", required=True)
    p_rst.set_defaults(func=cmd_restore)

    p_ai = sub.add_parser("ai-diagnose", help="自动调用本机 AI CLI (agy/dsh/claude/codex/API) 深度辨认报告")
    p_ai.add_argument("--report", help="扫描报告 JSON 路径")
    p_ai.add_argument("--provider", default="auto", help="auto / agy / dsh / claude / codex / gemini / openai_api")
    p_ai.add_argument("--out", help="输出路径，默认覆盖原报告")
    p_ai.add_argument("--list-providers", action="store_true", help="列出本机已检测到的 AI 引擎")
    p_ai.set_defaults(func=cmd_ai_diagnose)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
