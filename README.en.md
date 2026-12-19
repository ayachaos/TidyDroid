<div align="center">

| [简体中文](./README.md) | **English** |

<br/>

<img src="./assets/logo.png" alt="TidyDroid Logo" width="168" style="border-radius: 32px;" />

<h1>TidyDroid</h1>

<p>
  <strong>AI-Powered Android Storage Cleaner &amp; Interactive Treemap Analyzer via Root-Free ADB</strong>
</p>

<p>
  <strong>Native Agent Skill (Antigravity / Claude Code / Codex) · Auto Local AI CLI Bridge (agy / dsh / claude / codex) · Full Offline Local Mode</strong>
</p>

<p>
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/Zero_Dependencies-Stdlib_Only-0d9488?style=flat-square" alt="Zero Dependencies" />
  <img src="https://img.shields.io/badge/Android-Root--Free_ADB-3DDC84?style=flat-square&logo=android&logoColor=white" alt="Android ADB" />
  <img src="https://img.shields.io/badge/Agent_Skill-Antigravity_%7C_Claude_Code_%7C_Codex-0284c7?style=flat-square" alt="Agent Skill" />
  <img src="https://img.shields.io/badge/Auto_CLI-agy_%7C_dsh_%7C_claude_%7C_codex_%7C_API-7c3aed?style=flat-square" alt="Auto CLI" />
  <img src="https://img.shields.io/badge/Platform-Windows_%7C_macOS_%7C_Linux-64748b?style=flat-square" alt="Platform" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" /></a>
  <a href="https://github.com/ayachaos/TidyDroid/stargazers"><img src="https://img.shields.io/github/stars/ayachaos/TidyDroid?style=flat-square&color=0d9488" alt="Stars" /></a>
</p>

<p>
  <em>If TidyDroid helped reclaim tens of gigabytes on your Android phone or tablet, please give it a ⭐ Star!</em>
</p>

</div>

---

## ✨ Why TidyDroid?

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🤖 AI Storage Detective &amp; Autopilot Plan</h3>
      <p>Confused by cryptic package names or huge game folders? AI reads your read-only storage snapshot and recent usage timestamps, explains every mystery folder in plain language, protects actively played games, and drafts a human-approvable <strong>AI Autopilot Cleanup Plan</strong>.</p>
    </td>
    <td width="50%" valign="top">
      <h3>🧩 Dual Mode: Agent Skill + Standalone App</h3>
      <p><strong>Inside Your AI Agent</strong>: One-command install as a native Skill / slash command for <code>Antigravity</code>, <code>Claude Code</code>, and <code>Codex</code>.<br/>
      <strong>Standalone Web Console</strong>: Works completely offline with zero AI, or optionally auto-invokes your local <code>agy</code> / <code>dsh</code> / <code>claude</code> / <code>codex</code> CLI or DeepSeek / OpenAI / Ollama API.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🗺️ SpaceSniffer-Style Interactive Treemap</h3>
      <p>Visualize your entire device storage at a glance: stacked partition bar (ROM / App Binaries / App Data / Media / Free) + squarified <strong>App Overview Treemap</strong> + live <strong><code>/sdcard</code> directory drill-down</strong> with right-click quick-queue cleanup.</p>
    </td>
    <td width="50%" valign="top">
      <h3>🛡️ Hardcoded L1/L2/L3 Guardrails &amp; Pull-Before-Delete</h3>
      <p>Personal photos (<code>DCIM/Camera</code>), documents, system partitions, and core chat apps are <strong>hardcoded as L3 read-only zones</strong> at the backend layer — even AI cannot bypass them. Uncertain L2 files support <strong><code>adb pull</code> backup to your PC with verification before deletion</strong>.</p>
    </td>
  </tr>
</table>

---

## 🔍 How It Compares

| Feature | On-Device Cleaner Apps | Typical ADB Tools (UAD / SocketSweep) | **TidyDroid** |
| :--- | :---: | :---: | :---: |
| Root-free `Android/data` &amp; `obb` deep scan | ❌ Blocked by Scoped Storage | ⚠️ Partial | ✅ **8-dimension deep read-only scan** |
| Identify obscure apps &amp; huge game packs | ❌ Static rules only | ❌ Static lists only | ✅ **Built-in KB + AI live diagnosis + safe `peek`** |
| Interactive Treemap + live folder drill-down | ❌ | ⚠️ Files only | ✅ **Apps + `/sdcard` drill-down + quick-clean** |
| Pull-to-PC backup &amp; verify before deleting | ❌ | ❌ | ✅ **Verified `adb pull` backup + JSON audit logs** |
| Native Agent Skill (Antigravity / Claude / Codex) | ❌ | ❌ | ✅ **One-command Skill installer + Auto CLI bridge** |
| Zero third-party dependencies | ❌ | ❌ | ✅ **Pure Python 3.9+ stdlib + auto ADB setup** |

---

## 🧹 What It Actually Cleans

- **L1 Safe One-Click Cleanup**: System-wide `pm trim-caches`, `/sdcard/Android/data/*/cache`, bloated `.thumbnails` caches, debug logs.
- **L2 Deep Recovery (Approve Individually or Backup First)**:
  - **OEM Recycle Bins**: Honor/Huawei (`.RecycleBinHW`, `.File_Recycle`), Xiaomi, OPPO/OnePlus, vivo, Samsung.
  - **Large External App Dirs (≥ 200 MB)**: Catches huge folders made of thousands of small files inside `Android/data` and `Android/obb`.
  - **Uninstalled App Orphans**: Cross-checks `pm list packages` against leftover directories.
  - **Large Files Top N / `.apk` Installers / MD5 Exact Duplicates**.
  - **Cloud-Backed App Reset (`pm clear`)** &amp; **Unused Large App Uninstall + Reversible Restore (`cmd package install-existing`)**.
- **L3 Private Data Attribution**: Pinpoints massive `/data/data` holders (e.g. WeChat/QQ chat DBs) with exact in-app cleanup steps while strictly preventing accidental wipes.

---

## 🚀 Quick Start (Python 3.9+, Zero Dependencies)

```bash
git clone https://github.com/ayachaos/TidyDroid.git
cd TidyDroid

# Auto-locate ADB or download official Google platform-tools
python cli.py setup-adb
```

### Option A: Install as an AI Agent Skill (Antigravity / Claude Code / Codex)

```bash
python install_skill.py
```

Then open a new chat in **Antigravity**, **Claude Code** (`/adb-cleaner`), or **Codex** (`/prompts:adb-cleaner`) and ask it to clean your Android phone or tablet.

### Option B: Run Standalone Web Console (AI Optional)

Double-click `start.bat` on Windows, or run:

```bash
python cli.py serve --port 8765
```

Open **`http://127.0.0.1:8765`** to connect your phone/tablet via USB or Wi-Fi Wireless Debugging, inspect the Treemap, and optionally configure CLI / API / Ollama AI inside **⚙️ AI Setup Wizard**.

---

## 🔒 Privacy &amp; Testing

- Web console binds strictly to **`127.0.0.1`** (local loopback only).
- Read-only metadata inspection; personal media/documents are never read or uploaded.
- `reports/`, `backups/`, `bin/`, and `config.json` are excluded via `.gitignore`.

```bash
python -m unittest discover -s tests -v
```

> **Transparency Note**: Built with AI-assisted engineering; all safety guardrails (L3 path blacklist, path-traversal/shell-injection checks, backup-failure abort, and AI Autopilot L3 lock) are covered by offline automated unit tests.

## 📄 License

[MIT](./LICENSE)
