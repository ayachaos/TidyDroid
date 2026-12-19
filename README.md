<div align="center">

| **简体中文** | [English](./README.en.md) |

<br/>

<img src="./assets/logo.png" alt="TidyDroid Logo" width="168" style="border-radius: 32px;" />

<h1>TidyDroid</h1>

<p>
  <strong>AI 驱动的安卓手机 / 平板 ADB 存储透视与安全清理神器</strong><br/>
  <em>AI-Powered Android Storage Cleaner &amp; Treemap Analyzer via Root-Free ADB</em>
</p>

<p>
  <strong>原生支持 Agent Skill（Antigravity / Claude Code / Codex）· 自动调用本机 AI CLI（agy / dsh / claude / codex）· 支持纯本地零 AI 离线运行</strong>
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
  如果 <strong>TidyDroid</strong> 帮你腾出了几十 GB 空间，欢迎点一颗 ⭐ <strong>Star</strong> 支持一下！<br/>
  <em>If TidyDroid helped reclaim tens of GB on your phone or tablet, please give it a ⭐ Star!</em>
</p>

</div>

---

## ✨ 为什么选择 TidyDroid？一眼看清核心亮点

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🤖 真·AI 现场辨认 + 安全托管方案</h3>
      <p>看不懂 <code>org.kuyo.game</code>、<code>com.kurogame.mingchao</code> 是什么、敢不敢删？AI 直接读取只读体检报告与最近使用时间，用大白话标出<strong>正在玩的主力游戏（严防误删）</strong>与<strong>闲置空壳/纯垃圾</strong>，生成需你审批的 <strong>AI 托管清理方案（Autopilot）</strong>。</p>
    </td>
    <td width="50%" valign="top">
      <h3>🧩 双形态：既是 Agent Skill，又能独立运行</h3>
      <p><strong>Agent 内原生使用</strong>：一键安装为 <code>Antigravity</code> / <code>Claude Code</code> / <code>Codex</code> 的 Skill 与斜杠命令，开对话直接托管。<br/>
      <strong>脱离 Agent 单机运行</strong>：双击启动本地 Web 控制台，可自动调用本机 <code>agy</code> / <code>dsh</code> / <code>claude</code> / <code>codex</code> CLI 或 DeepSeek / OpenAI / Ollama API，也可<strong>完全不接 AI 纯离线使用</strong>。</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🗺️ SpaceSniffer 风格可视化地图（Treemap）</h3>
      <p>告别枯燥数字列表！顶部全盘构成堆叠条拆解 <strong>ROM 只读区 / 应用本体 / 应用数据 / 媒体 / 剩余空间</strong>；下方支持<strong>按应用全景 Treemap</strong> 与 <strong><code>/sdcard</code> 逐层实时下钻</strong>，右键色块直接加入清理队列。</p>
    </td>
    <td width="50%" valign="top">
      <h3>🛡️ L1 / L2 / L3 硬编码防误删 + 先备份再删</h3>
      <p>相册原图 <code>DCIM/Camera</code>、文档、系统分区、QQ/微信主目录均在后端接口层<strong>硬编码锁死（L3 禁区）</strong>，AI 也无法突破。对拿不准的 L2 文件支持<strong>先 <code>adb pull</code> 到电脑并校验体积，确认无误后再删手机端</strong>。</p>
    </td>
  </tr>
</table>

---

## 🔍 与同类安卓清理工具的差异对比

| 能力维度 | 传统手机清理 App | 常见开源 ADB 工具（UAD / SocketSweep） | **TidyDroid（本项目）** |
| :--- | :---: | :---: | :---: |
| 免 Root 穿透 `Android/data` 大目录 | ❌ 受分区存储限制 | ⚠️ 部分支持 | ✅ **8 维度全盘深度体检** |
| 辨认冷门国产 App / 外服游戏包名 | ❌ 仅静态规则 | ❌ 仅静态列表 | ✅ **内置规则库 + AI 现场辨认 + `peek` 探头** |
| 可视化 Treemap + 文件夹实时下钻 | ❌ | ⚠️ 仅文件视角 | ✅ **应用全景 + 文件夹下钻 + 色块直接加队列** |
| 拿不准的大文件先拉到电脑备份再删 | ❌ | ❌ | ✅ **`adb pull` 校验通过后再删除 + 审计日志** |
| 接入 Antigravity / Claude Code / Codex | ❌ | ❌ | ✅ **一键安装 Skill / 斜杠命令 + 自动调 CLI** |
| 零第三方依赖（纯 Python 标准库） | ❌ | ❌ | ✅ **开箱即用，一键自动拉取官方 ADB** |

---

## 🧹 正经清理工作干得怎么样？

TidyDroid 不玩虚的，所有清理能力均基于 Android 官方 ADB（USB 有线 + Android 11+ Wi-Fi 无线调试，带网段/端口假死自动排障）：

- **L1 安全一键清（零风险）**：系统级全机安全清缓存（`pm trim-caches`）、`/sdcard/Android/data/*/cache`、`DCIM/.thumbnails` 相册缩略图黑洞、应用运行日志。
- **L2 深度挖潜（逐项确认 / 先备份再删）**：
  - **全品牌国产回收站**：荣耀/华为（`.RecycleBinHW` / `.File_Recycle`）、小米、OPPO/一加、vivo、三星隐藏回收站。
  - **碎文件大目录捕手**：自动抓取 `Android/data` 与 `obb` 下 ≥ 200 MB 的外部大目录，不再漏掉大量小文件堆积而成的几十 GB 游戏/缓存包。
  - **已卸载 App 孤儿目录**：对比已安装列表，精准揪出卸载残留。
  - **大文件 Top N / `.apk` 安装包 / MD5 精确重复文件**。
  - **纯云端 App 一键重置（`pm clear`）**：针对数据全在云端的电商/社交/视频 App 一键瘦身（保留软件本体，清完重登即可），**硬编码禁止对 QQ / 微信 / 系统组件执行**。
  - **闲置大体积应用卸载 & 预装一键恢复**：结合 `dumpsys usagestats` 标出上次使用时间，支持预装应用可逆卸载与 `cmd package install-existing` 一键恢复。
- **L3 私有大户精准归因**：对免 Root 无法直接操作的 `/data/data` 私有大户（如动辄 50 GB 的 QQ/微信聊天库），精准算出占用体积并给出 App 内部清理路径指引。

---

## 🚀 30 秒快速上手

> 环境要求：**Python 3.9+**（零 `pip install` 第三方依赖），支持 Windows / macOS / Linux。

```bash
git clone https://github.com/ayachaos/TidyDroid.git
cd TidyDroid

# 自动检测本机 ADB，若未安装则一键下载 Google 官方 platform-tools
python cli.py setup-adb
```

### 方式 1：作为 Agent Skill / 斜杠命令嵌入 AI 工具（推荐）

```bash
python install_skill.py
```

自动识别并安装到你电脑上已有的 Agent 生态：
- **Antigravity**：安装至 `~/.gemini/config/skills/adb-cleaner/`，新对话直接说“帮我清理手机/平板”即可自动接管。
- **Claude Code**：安装 Skill + `/adb-cleaner` 斜杠命令。
- **OpenAI Codex**：安装 Skill + `/prompts:adb-cleaner` 斜杠命令。

### 方式 2：脱离 Agent 独立运行（单机 Web 控制台）

Windows 直接双击 **`start.bat`**，或任意系统运行：

```bash
python cli.py serve --port 8765
```

浏览器打开 **`http://127.0.0.1:8765`** 进入 **TidyDroid 设备中心**：
1. 按主界面引导连接 **USB 数据线** 或 **Wi-Fi 无线调试**（支持多台手机/平板随时切换）；
2. 点击右上角 **【⚙️ AI 接入与向导】** 自由选择：
   - **纯本地无 AI 模式**（关闭开关即可，100% 离线可用）；
   - **免 Key 直调本机 CLI**（自动检测 `agy` / `dsh` / `claude` / `codex` / `gemini`，内置一键测试登录态）；
   - **填写 API Key / 本地 Ollama**（内置 DeepSeek / OpenAI / Ollama 快捷预设，仅保存于本机 `config.json`）。
3. 点击 **【开始 8 维度体检扫描】** → 查看 Treemap 空间地图 → 审批 **AI 托管清理方案** 或手动逐项勾选执行。

---

## 🛠️ 常用命令行速查

```bash
python cli.py devices                                  # 检测已连接的手机/平板
python cli.py pair 192.168.1.100:37123 123456          # Android 11+ 无线调试配对
python cli.py connect 192.168.1.100:41067              # 连接无线调试设备（含网段/假死排障）
python cli.py scan --serial <serial>                   # 执行 8 维度只读体检扫描
python cli.py ai-diagnose --report <json>              # 自动调用本机 AI CLI / API 深度辨认
python cli.py execute-autopilot --report <json>        # 用户确认后安全执行 AI 托管清理方案
python cli.py restore --serial <serial> --package <id> # 一键恢复已移除的系统预装应用
```

---

## 🔒 隐私与安全承诺

- Web 控制台**仅监听 `127.0.0.1` 本机回环**，绝不向局域网或公网暴露端口。
- 体检全程只读元数据（路径、体积、包名、修改时间），绝不读取个人照片、视频、文档或数据库内容。
- 所有扫描报告（`reports/`）、电脑端备份（`backups/`）、本地 API 配置（`config.json`）均已纳入 `.gitignore`。

```bash
# 运行离线自动化单元测试（覆盖 L3 黑名单、路径穿越、Shell 注入、备份中止、AI 托管 L3 锁死）
python -m unittest discover -s tests -v
```

> **Transparency Note**：本项目采用 AI 辅助工程（AI-assisted engineering）协作设计与开发，所有核心安全护栏与解析逻辑均通过自动化单元测试验证。

## 📄 License

[MIT](./LICENSE)
