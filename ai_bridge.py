"""Multi-agent AI diagnosis bridge: auto-detects and invokes Antigravity (agy),
DeepSeek Harness (dsh), Claude Code, OpenAI Codex, Gemini CLI, or OpenAI-compatible HTTP API.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_FILE = PROJECT_ROOT / "config.json"

CLI_SETUP_GUIDES = {
    "agy": {
        "name": "Antigravity CLI (agy)",
        "install_hint": "已随 Antigravity 安装",
        "login_hint": "打开 Antigravity 应用登录账号即可自动共享登录态。",
    },
    "claude": {
        "name": "Claude Code (claude)",
        "install_hint": "npm install -g @anthropic-ai/claude-code",
        "login_hint": "在终端运行 `claude` 按提示完成登录。",
    },
    "codex": {
        "name": "OpenAI Codex (codex)",
        "install_hint": "npm install -g @openai/codex",
        "login_hint": "在终端运行 `codex login` 完成账号授权。",
    },
    "dsh": {
        "name": "DeepSeek Harness (dsh)",
        "install_hint": "按 dsh 官方指引安装全局 CLI",
        "login_hint": "确保 $DSH_HOME/profiles 下的 headless profile 已配置好模型密钥。",
    },
    "gemini": {
        "name": "Gemini CLI (gemini)",
        "install_hint": "npm install -g @google/gemini-cli",
        "login_hint": "在终端运行 `gemini` 按提示完成 Google 登录。",
    },
}


def load_ai_config() -> Dict[str, Any]:
    """Load local user AI config from config.json (never committed to git)."""
    defaults = {
        "ai_enabled": True,
        "preferred_provider": "auto",
        "api_base_url": "",
        "api_key": "",
        "api_model": "",
    }
    if not CONFIG_FILE.is_file():
        return defaults
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            defaults.update(data)
    except Exception:
        pass
    return defaults


def save_ai_config(patch: Dict[str, Any]) -> Dict[str, Any]:
    cfg = load_ai_config()
    for key in ("ai_enabled", "preferred_provider", "api_base_url", "api_key", "api_model"):
        if key in patch:
            # Keep existing api_key if UI sends masked placeholder
            if key == "api_key" and str(patch[key]).startswith("****"):
                continue
            cfg[key] = patch[key]
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def public_ai_config() -> Dict[str, Any]:
    """Return config safe for frontend display (masks API key)."""
    cfg = load_ai_config()
    key = str(cfg.get("api_key") or "")
    masked = ("****" + key[-4:]) if len(key) >= 6 else ("****" if key else "")
    return {
        "ai_enabled": bool(cfg.get("ai_enabled", True)),
        "preferred_provider": cfg.get("preferred_provider", "auto"),
        "api_base_url": cfg.get("api_base_url", ""),
        "api_key_masked": masked,
        "has_api_key": bool(key),
        "api_model": cfg.get("api_model", ""),
    }


def _find_executable(names: List[str]) -> Optional[str]:
    """Find executable preferring .exe/.cmd on Windows to bypass PowerShell ExecutionPolicy."""
    if os.name == "nt":
        for name in names:
            for suffix in (".exe", ".cmd", ".bat", ""):
                found = shutil.which(name + suffix)
                if found and not found.lower().endswith(".ps1"):
                    return str(Path(found).resolve())
    for name in names:
        found = shutil.which(name)
        if found:
            return str(Path(found).resolve())
    return None


def detect_ai_providers() -> List[Dict[str, Any]]:
    """Detect all available local AI agent CLIs and HTTP API configurations."""
    providers: List[Dict[str, Any]] = []

    agy_bin = _find_executable(["agy"])
    if agy_bin:
        providers.append({
            "id": "agy",
            "name": "Antigravity CLI (agy)",
            "kind": "cli",
            "path": agy_bin,
        })

    claude_bin = _find_executable(["claude"])
    if claude_bin:
        providers.append({
            "id": "claude",
            "name": "Claude Code (claude)",
            "kind": "cli",
            "path": claude_bin,
        })

    codex_bin = _find_executable(["codex"])
    if codex_bin:
        providers.append({
            "id": "codex",
            "name": "OpenAI Codex (codex)",
            "kind": "cli",
            "path": codex_bin,
        })

    dsh_bin = _find_executable(["dsh"])
    if dsh_bin:
        providers.append({
            "id": "dsh",
            "name": "DeepSeek Harness (dsh)",
            "kind": "cli",
            "path": dsh_bin,
        })

    gemini_bin = _find_executable(["gemini"])
    if gemini_bin:
        providers.append({
            "id": "gemini",
            "name": "Gemini CLI (gemini)",
            "kind": "cli",
            "path": gemini_bin,
        })

    cfg = load_ai_config()
    if cfg.get("api_key") or os.environ.get("OPENAI_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or (
        cfg.get("api_base_url") and "localhost" in str(cfg.get("api_base_url")).lower()
    ):
        providers.append({
            "id": "openai_api",
            "name": "OpenAI / DeepSeek / Ollama API",
            "kind": "http",
            "path": cfg.get("api_base_url") or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        })

    if os.environ.get("ADB_CLEANER_AI_CMD"):
        providers.append({
            "id": "custom",
            "name": "自定义 AI 命令 (ADB_CLEANER_AI_CMD)",
            "kind": "custom",
            "path": os.environ.get("ADB_CLEANER_AI_CMD", ""),
        })

    return providers


def get_cli_catalog_status() -> List[Dict[str, Any]]:
    """Return install status and setup/login hints for all supported Agent CLIs."""
    installed = {p["id"]: p for p in detect_ai_providers()}
    rows = []
    for cid, meta in CLI_SETUP_GUIDES.items():
        p = installed.get(cid)
        rows.append({
            "id": cid,
            "name": meta["name"],
            "installed": bool(p),
            "path": p["path"] if p else "",
            "install_hint": meta["install_hint"],
            "login_hint": meta["login_hint"],
        })
    return rows


def test_ai_provider(provider_id: str, timeout: int = 30) -> Dict[str, Any]:
    """Verify whether a CLI is logged in or an HTTP API key is working."""
    providers = {p["id"]: p for p in detect_ai_providers()}
    chosen = providers.get(provider_id)
    if not chosen:
        guide = CLI_SETUP_GUIDES.get(provider_id)
        if guide:
            return {
                "ok": False,
                "message": f"未检测到 {guide['name']}。安装方式：{guide['install_hint']}",
            }
        return {"ok": False, "message": f"引擎 {provider_id} 不可用，请先配置 API Key 或安装对应 CLI。"}

    probe = '请只回复两个字母：OK'
    try:
        if chosen["kind"] == "http":
            out = _run_openai_compatible_api(probe, timeout=timeout)
        else:
            out = _run_cli_prompt(chosen, probe, timeout=timeout)
        preview = out.strip().splitlines()[0][:80] if out.strip() else "已响应"
        return {"ok": True, "message": f"连接正常！引擎响应：{preview}"}
    except Exception as exc:
        err = str(exc)
        guide = CLI_SETUP_GUIDES.get(provider_id)
        login_tip = f"（提示：{guide['login_hint']}）" if guide else ""
        return {"ok": False, "message": f"测试失败：{err}{login_tip}"}


def build_compact_prompt(report: Dict[str, Any]) -> str:
    """Build a concise, high-signal prompt for the AI agent to output a strict annotation JSON."""
    dev = report.get("device", {})
    ov = report.get("overview", {})
    df = ov.get("df", {})

    top_apps = [
        {
            "pkg": a.get("package"),
            "name": a.get("app_name"),
            "total": a.get("total_human"),
            "data": a.get("data_human"),
            "cache": a.get("cache_human"),
        }
        for a in ov.get("top_apps", [])[:15]
    ]

    # Prioritize unknown items and large L2/L3 items to stay well under CLI arg limits
    compact_items = []
    for it in report.get("items", []):
        is_unknown = bool(it.get("package") and it.get("app_name") == it.get("package"))
        is_big = (it.get("size_bytes") or 0) >= 100 * 1024 * 1024
        if is_unknown or is_big or it.get("category") in ("orphan_residual", "recycle_bin", "duplicate_file"):
            compact_items.append({
                "id": it.get("id"),
                "risk": it.get("risk_level"),
                "kind": it.get("kind"),
                "cat": it.get("category"),
                "pkg": it.get("package", ""),
                "path": it.get("path", ""),
                "size": it.get("size_human", ""),
                "cur_title": it.get("ai_title", ""),
                "cur_desc": (it.get("ai_explanation") or "")[:90],
            })
    compact_items = compact_items[:28]

    payload = {
        "device": dev.get("display_name") or dev.get("serial"),
        "form": dev.get("device_form"),
        "storage": {
            "total": df.get("total_human"),
            "used": df.get("used_human"),
            "avail": df.get("avail_human"),
            "pct": df.get("use_percent"),
        },
        "multi_user": ov.get("multi_user_warning", False),
        "top_dirs": [
            {"path": d.get("path"), "size": d.get("size_human")}
            for d in ov.get("top_sdcard_dirs", [])[:8]
        ],
        "top_apps": top_apps,
        "items": compact_items,
    }

    prompt = (
        "你是安卓存储诊断与安全清理专家。请根据下面的设备只读体检 JSON，用通俗中文辨认其中的未知包名、大目录、"
        "游戏资源包和可安全清理项，并制定一份安全的【AI 托管清理方案】，严格只输出一个合法 JSON 对象，格式如下：\n"
        '{"ai_summary":"3-6行中文整体诊断结论与推荐清理顺序（点出真正吃空间的元凶、哪些正在玩切勿误删、哪些可放心删）",'
        '"items":{"<item_id>":{"ai_title":"中文标题","ai_explanation":"这是什么（大白话）",'
        '"ai_consequence":"删除后果与建议","recommended_action":"delete|backup_and_delete|keep"}}}\n'
        "严格安全要求：\n"
        "1. 严禁修改任何 item 的 id；重点覆盖所有未知包名、大游戏/大目录、闲置/空壳应用、回收站和卸载残留。\n"
        "2. 若某游戏或应用最近几天刚使用过，必须在 ai_title 加 ⚠️ 且 recommended_action 必须为 keep！\n"
        "3. L1 安全缓存设为 delete；确定闲置/空壳或纯云端大户可设为 delete；不确定但疑似可删的文件设为 backup_and_delete；L3 项必须为 keep。\n"
        "4. 只输出纯 JSON。\n"
        "体检数据：\n"
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )
    # Guard against Windows CreateProcess command-line length limit (~8191 chars)
    while len(prompt) > 6500 and len(payload["items"]) > 6:
        payload["items"].pop()
        prompt = prompt.rsplit("体检数据：\n", 1)[0] + "体检数据：\n" + json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        )
    return prompt


def extract_json_object(text: str) -> Dict[str, Any]:
    """Robustly extract the outermost JSON object from LLM stdout (handles code fences & prose)."""
    raw = text.strip()
    if not raw:
        raise ValueError("AI 返回内容为空")

    # 1. Try fenced ```json ... ``` block first
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    if fence:
        try:
            return json.loads(fence.group(1))
        except json.JSONDecodeError:
            pass

    # 2. Try direct JSON parse
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    # 3. Scan for balanced outermost { ... }
    start = raw.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(raw)):
            ch = raw[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = raw[start : i + 1]
                        try:
                            obj = json.loads(candidate)
                            if isinstance(obj, dict) and ("ai_summary" in obj or "items" in obj):
                                return obj
                        except json.JSONDecodeError:
                            break
        start = raw.find("{", start + 1)

    raise ValueError(f"无法从 AI 输出中解析有效 JSON（前 200 字：{raw[:200]}）")


def _run_cli_prompt(provider: Dict[str, Any], prompt: str, timeout: int = 180) -> str:
    pid = provider["id"]
    exe = provider["path"]

    if pid == "agy":
        cmd = [exe, "-p", prompt]
    elif pid == "claude":
        cmd = [exe, "-p", prompt, "--output-format", "text"]
    elif pid == "codex":
        cmd = [exe, "exec", prompt]
    elif pid == "dsh":
        cmd = [exe, "--profile", "headless", prompt]
    elif pid == "gemini":
        cmd = [exe, "-p", prompt]
    elif pid == "custom":
        # Custom command template with {prompt} placeholder
        cmdline = exe.replace("{prompt}", prompt)
        proc = subprocess.run(cmdline, shell=True, capture_output=True, timeout=timeout)
        out = proc.stdout.decode("utf-8", errors="replace")
        err = proc.stderr.decode("utf-8", errors="replace")
        if proc.returncode != 0 and not out.strip():
            raise RuntimeError(f"自定义 AI 命令失败：{err.strip()}")
        return out
    else:
        raise ValueError(f"不支持的 CLI provider: {pid}")

    creationflags = 0
    if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        creationflags = subprocess.CREATE_NO_WINDOW

    proc = subprocess.run(
        cmd,
        capture_output=True,
        timeout=timeout,
        creationflags=creationflags,
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0 and not stdout.strip():
        raise RuntimeError(f"{provider['name']} 执行失败 (exit {proc.returncode}): {stderr.strip()[:300]}")
    return stdout


def _run_openai_compatible_api(prompt: str, timeout: int = 120) -> str:
    cfg = load_ai_config()
    api_key = (
        str(cfg.get("api_key") or "").strip()
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or ""
    )
    base_url = str(cfg.get("api_base_url") or "").strip() or os.environ.get("OPENAI_BASE_URL", "")
    if not base_url:
        base_url = (
            "https://api.deepseek.com/v1"
            if (os.environ.get("DEEPSEEK_API_KEY") and not os.environ.get("OPENAI_API_KEY"))
            else "https://api.openai.com/v1"
        )
    base_url = base_url.rstrip("/")

    # Local Ollama doesn't require a real API key
    is_local = "localhost" in base_url.lower() or "127.0.0.1" in base_url
    if not api_key and not is_local:
        raise RuntimeError("未配置 API Key（请在网页【AI 配置】中填写，或设置 OPENAI_API_KEY / DEEPSEEK_API_KEY）")

    default_model = "deepseek-chat" if "deepseek" in base_url else "gpt-4o-mini"
    model = str(cfg.get("api_model") or "").strip() or os.environ.get("OPENAI_MODEL", default_model)

    body = json.dumps({
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": "你是安卓存储诊断专家，严格输出合法 JSON。"},
            {"role": "user", "content": prompt},
        ],
    }).encode("utf-8")

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"]


def build_autopilot_plan(report: Dict[str, Any]) -> Dict[str, Any]:
    """Build a safe, human-approvable AI Autopilot cleanup plan (strictly excludes all L3 items)."""
    actions: List[Dict[str, Any]] = []
    protected: List[Dict[str, Any]] = []
    est_bytes = 0

    for item in report.get("items", []):
        risk = item.get("risk_level", "L2")
        kind = item.get("kind", "path")
        rec = item.get("recommended_action", "keep")

        # Hardcoded L3 lock: AI Autopilot can NEVER include L3 or info_only items
        if risk == "L3" or kind == "info_only":
            protected.append({
                "id": item.get("id"),
                "title": item.get("ai_title") or item.get("path"),
                "size_human": item.get("size_human", ""),
            })
            continue

        if rec in ("delete", "backup_and_delete"):
            # Only path items support backup_and_delete; pm_clear/trim_caches/pm_uninstall use delete
            safe_act = rec if (kind == "path" or rec == "delete") else "delete"
            actions.append({
                "id": item.get("id"),
                "kind": kind,
                "path": item.get("path", ""),
                "package": item.get("package", ""),
                "title": item.get("ai_title") or item.get("path", ""),
                "size_bytes": item.get("size_bytes", 0),
                "size_human": item.get("size_human", ""),
                "risk_level": risk,
                "action": safe_act,
                "reason": item.get("ai_consequence") or item.get("ai_explanation") or "",
            })
            est_bytes += int(item.get("size_bytes", 0))
        elif (item.get("size_bytes") or 0) >= 500 * 1024 * 1024:
            protected.append({
                "id": item.get("id"),
                "title": item.get("ai_title") or item.get("path"),
                "size_human": item.get("size_human", ""),
            })

    return {
        "total_actions": len(actions),
        "delete_count": sum(1 for a in actions if a["action"] == "delete"),
        "backup_count": sum(1 for a in actions if a["action"] == "backup_and_delete"),
        "estimated_bytes": est_bytes,
        "actions": actions,
        "protected_count": len(protected),
        "protected": protected[:10],
    }


def apply_ai_patch(report: Dict[str, Any], patch: Dict[str, Any], provider_name: str = "") -> Tuple[Dict[str, Any], int]:
    """Merge AI-generated patch safely into report (never downgrading L3 protected items)."""
    if patch.get("ai_summary"):
        report["ai_summary"] = str(patch["ai_summary"]).strip()

    item_patches = patch.get("items", {})
    allowed_fields = {"ai_title", "ai_explanation", "ai_consequence", "recommended_action", "risk_level"}
    updated = 0
    if isinstance(item_patches, dict):
        for item in report.get("items", []):
            p = item_patches.get(item.get("id"))
            if not isinstance(p, dict):
                continue
            for k, v in p.items():
                if k not in allowed_fields:
                    continue
                if k == "risk_level" and item.get("risk_level") == "L3":
                    continue
                if k == "recommended_action" and item.get("risk_level") == "L3":
                    continue
                if k == "recommended_action" and v not in ("delete", "backup_and_delete", "keep"):
                    continue
                item[k] = v
            updated += 1

    report["ai_annotated"] = True
    if provider_name:
        report["ai_provider"] = provider_name
    report["autopilot_plan"] = build_autopilot_plan(report)
    return report, updated


def run_auto_ai_diagnosis(
    report: Dict[str, Any],
    provider_id: Optional[str] = None,
    timeout: int = 180,
) -> Dict[str, Any]:
    """Run automated AI diagnosis using the chosen or auto-detected provider."""
    providers = detect_ai_providers()
    if not providers:
        return {
            "ok": False,
            "error": (
                "未检测到本机 AI CLI（agy / claude / codex / dsh / gemini）或 API Key。"
                "你可以安装其中任一 CLI，或配置 OPENAI_API_KEY / DEEPSEEK_API_KEY，或点按钮复制给当前对话 AI。"
            ),
        }

    chosen: Optional[Dict[str, Any]] = None
    if provider_id and provider_id != "auto":
        for p in providers:
            if p["id"] == provider_id:
                chosen = p
                break
        if not chosen:
            return {"ok": False, "error": f"指定的 AI 引擎不可用：{provider_id}"}
    else:
        chosen = providers[0]

    prompt = build_compact_prompt(report)
    if chosen["kind"] == "http":
        raw_out = _run_openai_compatible_api(prompt, timeout=timeout)
    else:
        raw_out = _run_cli_prompt(chosen, prompt, timeout=timeout)

    patch = extract_json_object(raw_out)
    updated_report, updated_count = apply_ai_patch(report, patch, provider_name=chosen["name"])
    return {
        "ok": True,
        "provider": chosen["name"],
        "updated_items": updated_count,
        "report": updated_report,
    }
