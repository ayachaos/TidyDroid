"""Cross-platform Skill & Slash-Command installer for Antigravity, Claude Code, and OpenAI Codex."""

from __future__ import annotations

import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

SKILL_TEMPLATE = """---
name: adb-cleaner
description: >-
  通过电脑端 ADB（USB 有线 / Wi-Fi 无线调试）对安卓手机与平板进行 8 维度只读存储体检，
  由当前对话 Agent 亲自辨认未知包名与大目录用途，并启动本地可视化 Treemap Web 控制台供用户分级审批清理。
  当用户输入 /adb-cleaner 或要求清理手机/平板空间时触发。
---

# Android ADB 存储诊断与安全清理工作流 (adb-cleaner)

工具目录：`{project_root}`

## 安全铁律
1. 严禁 AI 静默调用 `adb shell rm` 删除设备文件；一切清理必须在本地 Web 控制台或经用户明确授权后由 `executor.py` 执行。
2. L3 禁区（相册原图 `DCIM/Camera`、文档、系统分区、QQ/微信核心数据）由后端硬编码拦截，禁止绕过或降级。
3. 隐私保护：仅读取元数据；仅对未知非媒体日志允许调用 `cli.py peek` 读前 2KB。

## 在 Agent 对话中的标准执行流程
1. **检查环境与设备**：运行 `python "{cli_path}" devices`。若未装 ADB，先自动运行 `python "{cli_path}" setup-adb`。
2. **启动本地可视化设备中心并引导连接**：
   - 若尚未连上目标手机/平板，启动 `python "{cli_path}" serve --port 8765`（后台运行），引导用户在网页主界面按 USB 或 Wi-Fi 无线调试向导连接设备（也可以直接由用户在对话里发无线配对码，由 Agent 调用 `cli.py pair` / `cli.py connect`）。
3. **只读体检 + 由当前 Agent 亲自深度辨认**：
   - 运行 `python "{cli_path}" scan --serial <serial>` 生成报告 JSON。
   - **由你（当前对话 Agent）直接读取该报告 JSON**，结合知识（必要时对未知非媒体日志调用 `cli.py peek`）辨认所有未知包名、大型游戏资源包、空壳/闲置应用与卸载残留，写出大白话 `ai_summary` 与逐项说明，调用 `python "{cli_path}" annotate --report "<report_path>" --patch "<patch_path>"` 写回报告。
4. **AI 全盘托管清理（先汇报、用户确认后再执行）**：
   - 在对话中向用户清晰列出《AI 托管清理方案》（将删哪些项、哪些先备份再删、预计释放多少 GB、以及自动保护了哪些主力应用/L3 禁区）。
   - 用户可以打开网页审批台（`python "{cli_path}" serve --report "<report_path>" --port 8765`）一键点击【批准 AI 托管方案并执行】或自行微调；若用户在对话中明确回复“同意执行”，Agent 可直接调用 `python "{cli_path}" execute-autopilot --report "<report_path>"` 安全执行。
5. **审计汇总**：清理完成后，读取 `{project_root}\\reports\\audit_*.json` 向用户汇报真实释放空间、备份路径以及 L3 私有大户的 App 内手动清理指引。
"""


def install_targets(home: Path) -> dict[str, list[Path]]:
    return {
        "antigravity": [
            home / ".gemini" / "config" / "skills" / "adb-cleaner" / "SKILL.md",
        ],
        "claude": [
            home / ".claude" / "skills" / "adb-cleaner" / "SKILL.md",
            home / ".claude" / "commands" / "adb-cleaner.md",
        ],
        "codex": [
            home / ".codex" / "skills" / "adb-cleaner" / "SKILL.md",
            home / ".codex" / "prompts" / "adb-cleaner.md",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Install adb-cleaner Skill & Slash Command for Antigravity / Claude Code / Codex"
    )
    parser.add_argument(
        "--targets",
        nargs="+",
        choices=["antigravity", "claude", "codex", "all"],
        default=["all"],
        help="Target agent ecosystems (default: all detected)",
    )
    parser.add_argument("--force-all", action="store_true", help="Create directories even if agent is not installed")
    args = parser.parse_args()

    home = Path.home()
    targets = install_targets(home)
    content = SKILL_TEMPLATE.format(
        project_root=str(PROJECT_ROOT),
        cli_path=str(PROJECT_ROOT / "cli.py"),
    )

    selected = list(targets.keys()) if "all" in args.targets else args.targets
    installed = []
    for name in selected:
        paths = targets[name]
        root_dir = paths[0].parents[2]  # ~/.gemini/config, ~/.claude, or ~/.codex
        if not args.force_all and "all" in args.targets and not root_dir.exists():
            continue
        for dest in paths:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            installed.append((name, str(dest)))

    if not installed:
        print("未检测到 ~/.gemini/config、~/.claude 或 ~/.codex 目录；可加 --force-all 强制写入。")
        return 1
    for name, path in installed:
        print(f"[OK] Installed for {name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
