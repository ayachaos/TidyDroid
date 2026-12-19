"""Offline unit tests for adb-cleaner (no real Android device required)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from adb_core import AdbResult, diagnose_wireless_target
from ai_bridge import apply_ai_patch, build_autopilot_plan, extract_json_object
from executor import CleanupExecutor
from rules import (
    canonicalize_android_path,
    classify_cache_subpath,
    validate_delete_path,
    validate_peek_path,
    validate_pm_clear_package,
    validate_uninstall_package,
)
from scanner import (
    parse_df_output,
    parse_diskstats,
    parse_du_sk_output,
    parse_usage_last_used,
    parse_users,
)
from server import create_server


class TestSafetyRules(unittest.TestCase):
    def test_l3_forbidden_paths_are_blocked(self):
        forbidden = [
            "/",
            "/sdcard",
            "/storage/emulated/0",
            "/storage/emulated/0/",
            "/sdcard/Android",
            "/sdcard/Android/data",
            "/sdcard/DCIM",
            "/sdcard/DCIM/Camera",
            "/sdcard/DCIM/Camera/IMG_20260101.jpg",
            "/storage/emulated/0/DCIM/Camera/VID_001.mp4",
            "/sdcard/Documents/passport.pdf",
            "/data/data/com.tencent.mm",
            "/system/app/Test.apk",
            "/sdcard/Android/data/com.tencent.mm",
            "/sdcard/Android/data/com.tencent.mm/MicroMsg",
            "/sdcard/Tencent/MicroMsg",
        ]
        for p in forbidden:
            ok, reason = validate_delete_path(p)
            self.assertFalse(ok, f"Expected L3 block for {p}, got allowed ({reason})")

    def test_traversal_and_shell_injection_blocked(self):
        bad_paths = [
            "/sdcard/Download/../../system/bin",
            "/sdcard/Download/foo;rm -rf /",
            "/sdcard/Download/a|b",
            "/sdcard/Download/$(id)",
            "/sdcard/Download/test*.apk",
            "/sdcard/Download/line1\nline2",
            "relative/path/file.log",
        ]
        for p in bad_paths:
            ok, _ = validate_delete_path(p)
            self.assertFalse(ok, f"Expected injection/traversal block for {p!r}")

    def test_safe_paths_allowed(self):
        allowed = [
            "/sdcard/DCIM/.thumbnails",
            "/storage/emulated/0/DCIM/.thumbnails",
            "/sdcard/Android/data/com.ss.android.ugc.aweme/cache",
            "/sdcard/Android/data/tv.danmaku.bili/code_cache",
            "/sdcard/Download/old_installer.apk",
            "/sdcard/Android/data/com.tencent.mm/MicroMsg/xlog",
        ]
        for p in allowed:
            ok, reason = validate_delete_path(p)
            self.assertTrue(ok, f"Expected allowed for {p}, got blocked: {reason}")

    def test_classification(self):
        risk, _, _ = classify_cache_subpath("/sdcard/DCIM/.thumbnails")
        self.assertEqual(risk, "L1")
        risk2, _, _ = classify_cache_subpath("/sdcard/Android/data/tv.danmaku.bili/cache")
        self.assertEqual(risk2, "L1")
        risk3, _, _ = classify_cache_subpath("/sdcard/Download/demo.apk")
        self.assertEqual(risk3, "L2")
        risk4, _, _ = classify_cache_subpath("/sdcard/DCIM/Camera/a.jpg")
        self.assertEqual(risk4, "L3")

    def test_peek_privacy_guard(self):
        self.assertFalse(validate_peek_path("/sdcard/DCIM/Camera/photo.jpg")[0])
        self.assertFalse(validate_peek_path("/sdcard/Download/movie.mp4")[0])
        self.assertFalse(validate_peek_path("/sdcard/Download/secret.pdf")[0])
        self.assertFalse(validate_peek_path("/sdcard/Download/chat.db")[0])
        self.assertTrue(validate_peek_path("/sdcard/Download/crash_dump.log")[0])
        self.assertTrue(validate_peek_path("/sdcard/Android/data/com.example/files/unknown_dump")[0])

    def test_pm_clear_guard(self):
        for forbidden in (
            "com.tencent.mm",
            "com.tencent.mobileqq",
            "com.hihonor.magicvoice",
            "com.android.settings",
            "bad;pkg",
        ):
            self.assertFalse(validate_pm_clear_package(forbidden)[0], f"Expected block for {forbidden}")
        for allowed in ("com.taobao.taobao", "com.twitter.android", "com.xingin.xhs"):
            self.assertTrue(validate_pm_clear_package(allowed)[0], f"Expected allow for {allowed}")

    def test_uninstall_guard_and_wireless_diag(self):
        for forbidden in (
            "android",
            "com.android.systemui",
            "com.android.providers.media",
            "com.tencent.mm",
            "com.tencent.mobileqq",
        ):
            self.assertFalse(validate_uninstall_package(forbidden)[0], f"Expected uninstall block for {forbidden}")
        self.assertTrue(validate_uninstall_package("org.kuyo.game")[0])
        diag = diagnose_wireless_target("invalid_format", timeout=0.5)
        self.assertFalse(diag["ok"])
        self.assertIn("格式", str(diag["hint"]))


class TestParsers(unittest.TestCase):
    def test_parse_df(self):
        sample = (
            "Filesystem     1K-blocks      Used Available Use% Mounted on\n"
            "/dev/block/dm-5 240000000 200000000  40000000  84% /data\n"
        )
        info = parse_df_output(sample)
        self.assertIsNotNone(info)
        self.assertEqual(info["use_percent"], 84)
        self.assertEqual(info["avail_bytes"], 40000000 * 1024)

    def test_parse_diskstats(self):
        sample = (
            "App Size: 10000000000\n"
            "App Data Size: 80000000000\n"
            "App Cache Size: 5000000000\n"
            'Package Names: ["com.tencent.mm","tv.danmaku.bili"]\n'
            "App Sizes: [500000000, 300000000]\n"
            "App Data Sizes: [60000000000, 2000000000]\n"
            "Cache Sizes: [1000000000, 4000000000]\n"
        )
        ds = parse_diskstats(sample)
        self.assertEqual(ds["summary"]["app_cache_size_bytes"], 5000000000)
        self.assertEqual(len(ds["top_apps"]), 2)
        self.assertEqual(ds["top_apps"][0]["package"], "com.tencent.mm")

    def test_parse_users(self):
        sample = "Users:\n\tUserInfo{0:机主:c13} running\n\tUserInfo{999:双开:40001010} running\n"
        users = parse_users(sample)
        self.assertEqual(len(users), 2)
        self.assertEqual(users[1]["id"], "999")

    def test_parse_du_sk(self):
        sample = "10240\t/storage/emulated/0/DCIM/.thumbnails\n2048\t/sdcard/Download\n"
        rows = parse_du_sk_output(sample)
        self.assertEqual(rows[0], (10240 * 1024, "/sdcard/DCIM/.thumbnails"))
        self.assertEqual(canonicalize_android_path("/storage/emulated/0/Download/"), "/sdcard/Download")

    def test_parse_usage_last_used(self):
        sample = 'package=org.kuyo.game totalTimeUsed="10:00" lastTimeUsed="2026-09-01 12:30:00"\n'
        usage = parse_usage_last_used(sample)
        self.assertEqual(usage.get("org.kuyo.game"), "2026-09-01 12:30:00")

    def test_ai_bridge_json_extract_and_l3_lock(self):
        raw = '好的，以下是分析结果：\n```json\n{"ai_summary":"测试摘要","items":{"i1":{"ai_title":"新标题","risk_level":"L1"}}}\n```\n祝好！'
        parsed = extract_json_object(raw)
        self.assertEqual(parsed["ai_summary"], "测试摘要")

        report = {
            "items": [{"id": "i1", "risk_level": "L3", "ai_title": "原标题"}],
            "ai_annotated": False,
        }
        updated, cnt = apply_ai_patch(report, parsed, provider_name="TestAI")
        self.assertEqual(cnt, 1)
        self.assertTrue(updated["ai_annotated"])
        self.assertEqual(updated["ai_provider"], "TestAI")
        # L3 must never be downgraded by AI output
        self.assertEqual(updated["items"][0]["risk_level"], "L3")
        self.assertEqual(updated["items"][0]["ai_title"], "新标题")

        # Autopilot plan must strictly exclude L3 even if AI recommends delete
        plan = build_autopilot_plan({
            "items": [
                {"id": "a1", "kind": "trim_caches", "path": "pm trim-caches", "risk_level": "L1", "recommended_action": "delete", "size_bytes": 1000, "size_human": "1 KB"},
                {"id": "a2", "kind": "path", "path": "/sdcard/DCIM/Camera/x.jpg", "risk_level": "L3", "recommended_action": "delete", "size_bytes": 5000, "size_human": "5 KB"},
            ]
        })
        self.assertEqual(plan["total_actions"], 1)
        self.assertEqual(plan["actions"][0]["id"], "a1")
        self.assertEqual(plan["protected_count"], 1)


class TestExecutorAndServer(unittest.TestCase):
    def test_executor_blocks_l3_and_aborts_on_failed_backup(self):
        mock_client = MagicMock()
        mock_client.shell.side_effect = [
            # df before
            AdbResult(0, "/dev/dm 100000 80000 20000 80% /data\n", ""),
            # rm for allowed delete
            AdbResult(0, "", ""),
            # df after
            AdbResult(0, "/dev/dm 100000 70000 30000 70% /data\n", ""),
        ]
        mock_client.stat_size_bytes.return_value = 1024
        mock_client.pull.return_value = AdbResult(1, "", "pull failed")

        executor = CleanupExecutor(mock_client, serial="TEST_DEV", device_label="TestPhone")
        audit = executor.execute_plan([
            {"id": "1", "kind": "path", "path": "/sdcard/DCIM/Camera/secret.jpg", "action": "delete"},
            {"id": "2", "kind": "path", "path": "/sdcard/Download/big.apk", "action": "backup_and_delete"},
            {"id": "3", "kind": "path", "path": "/sdcard/DCIM/.thumbnails", "action": "delete"},
        ])
        statuses = {r["id"]: r["status"] for r in audit["results"]}
        self.assertEqual(statuses["1"], "blocked")
        self.assertEqual(statuses["2"], "failed")
        self.assertEqual(statuses["3"], "success")
        self.assertEqual(audit["freed_bytes"], 10000 * 1024)

    def test_web_server_dry_run_api(self):
        sample_report = {
            "schema_version": 1,
            "generated_at": "2026-12-18 08:00:00",
            "ai_annotated": True,
            "device": {"serial": "DEMO123", "display_name": "Demo Pad (Android 14)", "connection_type": "usb"},
            "overview": {
                "df": {"total_bytes": 256e9, "used_bytes": 220e9, "avail_bytes": 36e9, "use_percent": 86,
                       "total_human": "256 GB", "used_human": "220 GB", "avail_human": "36 GB"},
                "multi_user_warning": False,
                "users": [{"id": "0", "name": "机主", "flags": "c13"}],
                "top_sdcard_dirs": [],
            },
            "ai_summary": "测试诊断摘要",
            "items": [
                {"id": "sys_trim_caches", "kind": "trim_caches", "path": "pm trim-caches", "size_bytes": 104857600,
                 "size_human": "100 MB", "risk_level": "L1", "ai_title": "全机缓存清理", "ai_explanation": "", "ai_consequence": ""},
                {"id": "l3_cam", "kind": "path", "path": "/sdcard/DCIM/Camera/a.jpg", "size_bytes": 5242880,
                 "size_human": "5 MB", "risk_level": "L3", "ai_title": "相册", "ai_explanation": "", "ai_consequence": ""},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            rpt = Path(tmp) / "report.json"
            rpt.write_text(json.dumps(sample_report, ensure_ascii=False), encoding="utf-8")
            httpd = create_server(rpt, port=0, dry_run=True)
            port = httpd.server_address[1]
            import threading
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                with urllib.request.urlopen(f"{base}/api/report", timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(data["device"]["serial"], "DEMO123")
                    self.assertTrue(data["dry_run"])

                with urllib.request.urlopen(f"{base}/api/devices", timeout=5) as resp:
                    dev_data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(dev_data["ok"])

                with urllib.request.urlopen(f"{base}/api/tree?path=/sdcard", timeout=5) as resp:
                    tree_data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(tree_data["ok"])

                req = urllib.request.Request(
                    f"{base}/api/execute",
                    data=json.dumps({
                        "actions": [
                            {"id": "sys_trim_caches", "kind": "trim_caches", "path": "pm trim-caches", "size_bytes": 104857600, "action": "delete"},
                            {"id": "l3_cam", "kind": "path", "path": "/sdcard/DCIM/Camera/a.jpg", "size_bytes": 5242880, "action": "delete"},
                            {"id": "u_ok", "kind": "pm_uninstall", "path": "org.kuyo.game", "package": "org.kuyo.game", "size_bytes": 1000, "action": "delete"},
                            {"id": "u_blk", "kind": "pm_uninstall", "path": "com.tencent.mm", "package": "com.tencent.mm", "size_bytes": 1000, "action": "delete"},
                        ]
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(res["ok"])

                # Poll until done
                for _ in range(30):
                    with urllib.request.urlopen(f"{base}/api/status", timeout=5) as resp:
                        job = json.loads(resp.read().decode("utf-8"))
                        if job["phase"] == "done":
                            break
                    time.sleep(0.1)

                self.assertEqual(job["phase"], "done")
                statuses = {r["id"]: r["status"] for r in job["results"]}
                self.assertEqual(statuses["sys_trim_caches"], "success")
                self.assertEqual(statuses["l3_cam"], "blocked")
                self.assertEqual(statuses["u_ok"], "success")
                self.assertEqual(statuses["u_blk"], "blocked")
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
