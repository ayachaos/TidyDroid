# ADB Storage Cleaner (`adb-cleaner`)

**免 Root · 零第三方依赖 · 可视化 Treemap 空间透视 · 可选 AI 辨认与托管清理的安卓手机/平板存储清理工具**

> 几百 GB 的手机和平板“明明没装什么，怎么只剩几十 GB 了？”  
> 普通手机清理 App 被 Android 11+ 分区存储（Scoped Storage）卡死权限，而 `adb-cleaner` 通过电脑端 **USB / Wi-Fi ADB**（免 Root）直接穿透表层，用 **SpaceSniffer 风格可视化地图** 帮你一眼看清每一 GB 去哪了，还支持 **AI 现场辨认冷门包名 + 先备份到电脑再删 + L3 硬编码防误删护栏**。

---

## 核心特色：和常见清理工具的区别在哪？

| 维度 | 传统手机清理 App | 常见开源 ADB 工具（如 UAD / SocketSweep） | **`adb-cleaner`（本项目）** |
| :--- | :--- | :--- | :--- |
| **清理权限深度** | 受 Android 11+ 限制，进不去 `Android/data` | 偏单一方向（纯卸预装或纯看文件树） | **全栈免 Root ADB**：缓存 + 外部大目录 + 回收站 + 孤儿残留 + 云端重置 + 卸载恢复 |
| **看不懂包名怎么办** | 只能靠静态库，冷门 App 一律不认识 | 静态列表，新国产 App / 外服游戏难覆盖 | **内置国产库 + 可选 AI 现场辨认**（结合上次使用时间提醒哪些正在玩切勿误删） |
| **防误删兜底** | 删完直接消失 | 多数无电脑备份 | **三级风险分级 + L3 硬编码禁区 + 支持“先 `adb pull` 到电脑校验成功再删”** |
| **可视化体验** | 纯文字列表 | 部分支持 Treemap | **按应用全景 Treemap + `/sdcard` 逐层下钻右键直删 + 全盘构成堆叠条** |
| **Agent 生态融合** | 无 | 无 | **双模式**：既可作为 Skill/命令无缝嵌入 **Antigravity / Claude Code / Codex**，也可脱离 AI 纯本地零依赖独立运行 |

---

## 正经清理能力一览（实测可释放几十 GB）

1. **8 维度只读体检扫描**：
   - 全盘空间对账（`df` + `dumpsys diskstats` + `pm list users` 多用户/应用分身排查）
   - 全机系统级安全清缓存（`pm trim-caches`）+ `/sdcard/Android/data/*/cache`
   - `.thumbnails` 相册缩略图黑洞（常异常膨胀至数十 GB，删除不丢原图）
   - **全品牌国产系统回收站**（荣耀/华为 `.RecycleBinHW` & `.File_Recycle`、小米、OPPO/一加、vivo、三星）
   - **`/sdcard/Android/data` & `obb` 碎文件堆积大目录**（≥ 200 MB，专抓大型游戏包与隐藏媒体目录）
   - **已卸载 App 孤儿残留目录**（对比已装包名揪出卸载后留下的几十 GB 文件夹）
   - 全盘 `.apk / .apks / .xapk` 安装包 & 大文件 Top N & MD5 精确重复文件
   - **纯云端大户一键重置（`pm clear`）** 与 **大体积闲置第三方 App 卸载 / 预装应用一键恢复（`cmd package install-existing`）**
2. **铁律级安全护栏（L1 / L2 / L3）**：
   - **L1（绿灯）**：系统与 App 安全缓存、缩略图、运行日志，支持一键全选。
   - **L2（黄灯）**：默认不勾选，逐项展示中文解释与删除后果，支持三态选择：**保留 / 先备份到电脑再删 / 直接删**。
   - **L3（红灯 · 后端硬编码拦截）**：根目录、系统分区、`DCIM/Camera`、`Documents`、`/data/data`、QQ/微信主目录等**在服务端接口层强制拒绝删除与 `pm clear`**，哪怕前端或 AI 输出异常也无法突破，且同步阻断 `..` 路径穿越与 Shell 注入。
3. **无线 ADB 智能排障**：
   - 支持 USB 有线与 Android 11+ Wi-Fi 无线调试；配对/连接前自动做网段比对与端口预检，秒级提示“手机开了 VPN 导致跨网段”或“国产系统无线调试端口假死”。

---

## 快速开始（Python 3.9+，零第三方依赖）

```bash
git clone https://github.com/ayachaos/adb-cleaner.git
cd adb-cleaner

# 1. 自动检测或一键下载 Google 官方 platform-tools (ADB)
python cli.py setup-adb
```

### 用法 A：脱离 AI 独立运行（单机 Web 控制台）

直接双击 `start.bat`（Windows）或运行：

```bash
python cli.py serve --port 8765
```

浏览器会自动打开 **`http://127.0.0.1:8765`** 进入设备中心主界面：
- **没有 AI 也能完整使用**：内置规则库、Treemap 空间地图、文件夹下钻、备份并删除和 L3 护栏 100% 离线生效。
- **可选接入 AI（自动辨认 + AI 托管清理方案）**：点击右上角 **【⚙️ AI 接入与向导】**，支持：
  - 免 Key 直调本机已登录 CLI：**Antigravity (`agy`) / DeepSeek Harness (`dsh`) / Claude Code (`claude`) / OpenAI Codex (`codex`) / Gemini CLI (`gemini`)**；
  - 网页填写 **DeepSeek / OpenAI / 本地 Ollama** 接口（配置仅保存在本地 `config.json`，已加入 `.gitignore`）。
  - AI 生成的 **【AI 托管清理方案】** 永远需用户审批确认后才会执行，且硬编码排除所有 L3 项。

### 用法 B：作为 Skill / 斜杠命令接入你的 AI Agent

运行一键安装脚本，自动识别并安装到你电脑上的 **Antigravity / Claude Code / Codex**：

```bash
python install_skill.py
```

安装完成后，在任意新对话中直接说 **“帮我清理手机/平板”**（或在 Claude Code 输入 `/adb-cleaner`、Codex 输入 `/prompts:adb-cleaner`），当前对话里的 Agent 会自动帮你检查 ADB、引导连接设备、扫描、亲自辨认未知包名并启动本地可视化审批台。

---

## 常用 CLI 命令

```bash
python cli.py devices                                  # 列出已连接的手机/平板
python cli.py pair 192.168.1.100:37123 123456          # Android 11+ 无线调试配对
python cli.py connect 192.168.1.100:41067              # 连接无线调试设备
python cli.py scan --serial <serial>                   # 执行 8 维度只读体检扫描
python cli.py ai-diagnose --report <json>              # 调用本机 AI 引擎深度辨认
python cli.py serve --port 8765                        # 启动本地 Web 控制台 (仅监听 127.0.0.1)
python cli.py restore --serial <serial> --package <id> # 恢复已移除的系统预装应用
```

---

## 隐私与安全声明

- 本地 Web 控制台**仅绑定 `127.0.0.1` 回环地址**，不对外网或局域网暴露。
- 扫描全程只读元数据（路径、大小、包名、修改时间），绝不读取个人照片、视频、文档或数据库内容。
- 所有扫描报告（`reports/`）、备份文件（`backups/`）、本地 AI 配置（`config.json`）均已写入 `.gitignore`，不会随代码提交。

---

## 开发与测试

```bash
python -m unittest discover -s tests -v
```

> **Transparency Note**：本项目采用 AI 辅助工程（AI-assisted engineering）协作设计与开发，核心安全护栏（L3 路径黑名单、路径穿越与 Shell 注入拦截、`pm clear` / `pm uninstall` 禁区、备份失败中止删除、AI 托管 L3 锁死）均配有离线自动化单元测试。

## License

[MIT](./LICENSE)
