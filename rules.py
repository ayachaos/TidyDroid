"""Safety guardrails (L3 hardcoded blacklist, path validation) and Android app knowledge base."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

# Shell metacharacters / dangerous patterns rejected at path validation layer
DANGEROUS_CHARS_RE = re.compile(r"[\x00-\x1f\x7f;*?|&$`><\\]")

# Paths that can NEVER be deleted (exact match after canonicalization to /sdcard/...)
FORBIDDEN_EXACT = {
    "/",
    "/sdcard",
    "/storage",
    "/storage/emulated",
    "/storage/emulated/0",
    "/data",
    "/data/data",
    "/data/user",
    "/data/local",
    "/system",
    "/vendor",
    "/product",
    "/sdcard/Android",
    "/sdcard/Android/data",
    "/sdcard/Android/obb",
    "/sdcard/Android/media",
    "/sdcard/DCIM",
    "/sdcard/DCIM/Camera",
    "/sdcard/Pictures",
    "/sdcard/Documents",
    "/sdcard/Movies",
    "/sdcard/Music",
    "/sdcard/Download",
    "/sdcard/Downloads",
    "/sdcard/Alarms",
    "/sdcard/Ringtones",
    "/sdcard/Notifications",
    "/sdcard/Podcasts",
    "/sdcard/Audiobooks",
    "/sdcard/Recordings",
    # Core messaging / social root directories (never wipe whole root; only specific cache/xlog subdirs)
    "/sdcard/Tencent",
    "/sdcard/Tencent/MicroMsg",
    "/sdcard/Tencent/MobileQQ",
    "/sdcard/Android/data/com.tencent.mm",
    "/sdcard/Android/data/com.tencent.mm/MicroMsg",
    "/sdcard/Android/data/com.tencent.mobileqq",
    "/sdcard/Android/data/com.tencent.mobileqq/Tencent",
    "/sdcard/Android/data/com.tencent.wework",
    "/sdcard/Android/data/com.alibaba.android.rimet",
}

# Prefixes that can NEVER be deleted
FORBIDDEN_PREFIXES = (
    "/system/",
    "/vendor/",
    "/product/",
    "/apex/",
    "/proc/",
    "/sys/",
    "/dev/",
    "/data/",
    "/sdcard/DCIM/Camera/",
    "/sdcard/Documents/",
    "/sdcard/Recordings/",
)

# Explicit safe thumbnail directories allowed even inside DCIM/Pictures
ALLOWED_THUMBNAIL_PATHS = {
    "/sdcard/DCIM/.thumbnails",
    "/sdcard/Pictures/.thumbnails",
    "/sdcard/Movies/.thumbnails",
}

# Known OEM recycle bin directories across Honor/Huawei/Xiaomi/OPPO/vivo/Samsung
OEM_RECYCLE_BINS: Dict[str, str] = {
    "/sdcard/.RecycleBinHW": "荣耀/华为相册回收站（最近删除的照片与视频）",
    "/sdcard/.File_Recycle": "荣耀/华为文件管理回收站",
    "/sdcard/.Trash": "系统通用回收站 (.Trash)",
    "/sdcard/MIUI/Gallery/cloud/.trashBin": "小米相册回收站",
    "/sdcard/.ColorOS_Recycle": "OPPO / 一加 ColorOS 回收站",
    "/sdcard/.recycle": "系统文件回收站 (.recycle)",
    "/sdcard/.vivo_recycle": "vivo / iQOO 系统回收站",
    "/sdcard/.RecycleBin": "系统回收站 (.RecycleBin)",
}

# Packages that MUST NEVER be uninstalled (brick/core-OS protection)
UNINSTALL_FORBIDDEN_EXACT = {
    "android",
    "com.android.systemui",
    "com.android.settings",
    "com.android.phone",
    "com.android.shell",
    "com.android.launcher",
    "com.android.launcher3",
    "com.android.packageinstaller",
    "com.google.android.packageinstaller",
    "com.android.permissioncontroller",
    "com.google.android.permissioncontroller",
    "com.android.providers.media",
    "com.android.providers.media.module",
    "com.android.providers.contacts",
    "com.android.providers.telephony",
    "com.android.providers.settings",
    "com.google.android.gms",
    "com.google.android.gsf",
    "com.tencent.mm",
    "com.tencent.mobileqq",
}

UNINSTALL_FORBIDDEN_PREFIXES = (
    "com.android.providers.",
    "com.android.internal.",
    "com.android.server.",
)

# Known media extensions that peek() must never read content from
SENSITIVE_MEDIA_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".dng", ".raw",
    ".mp4", ".mov", ".mkv", ".avi", ".flv", ".wmv", ".3gp", ".webm", ".ts",
    ".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".opus",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".db", ".sqlite", ".sqlite3", ".enc", ".key", ".pem",
}

# Packages that MUST NEVER be cleared via `pm clear` (local chat DBs, system core, etc.)
PM_CLEAR_FORBIDDEN_EXACT = {
    "android",
    "com.tencent.mm",
    "com.tencent.mobileqq",
    "com.tencent.wework",
    "com.alibaba.android.rimet",
    "com.ss.android.lark",
    "com.android.providers.media",
    "com.android.providers.media.module",
    "com.android.providers.contacts",
    "com.android.providers.telephony",
    "com.android.settings",
    "com.android.systemui",
}

PM_CLEAR_FORBIDDEN_PREFIXES = (
    "com.android.",
    "com.google.android.gms",
    "com.google.android.gsf",
    "com.hihonor.",
    "com.huawei.",
    "com.miui.",
    "com.xiaomi.",
    "com.coloros.",
    "com.oplus.",
    "com.vivo.",
    "com.samsung.android.",
)

# Cloud-backed consumer apps whose local data can generally be reset with `pm clear` (re-login required)
CLOUD_RESETTABLE_PACKAGES = {
    "com.eg.android.AlipayGphone",
    "com.taobao.taobao",
    "com.jingdong.app.mall",
    "com.xunmeng.pinduoduo",
    "com.taobao.idlefish",
    "com.sankuai.meituan",
    "com.ss.android.ugc.aweme",
    "com.smile.gifmaker",
    "com.xingin.xhs",
    "com.baidu.tieba",
    "com.twitter.android",
    "com.sina.weibo",
    "com.zhihu.android",
    "com.netease.cloudmusic",
    "com.tencent.qqmusic",
    "com.baidu.netdisk",
    "com.quark.browser",
    "com.cainiao.wireless",
    "com.tencent.wemeet.app",
    "com.baidu.searchbox",
    "com.hpbr.bosszhipin",
}

PACKAGE_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z0-9_]+)+$")

# Common Chinese & global Android app package knowledge base
APP_KNOWLEDGE: Dict[str, Dict[str, str]] = {
    "com.tencent.mm": {
        "name": "微信 (WeChat)",
        "category": "社交通信",
        "manual_tip": "若私有数据过大，请在微信内前往：我 → 设置 → 通用 → 存储空间，清理缓存或按聊天管理原图/视频。",
    },
    "com.tencent.mobileqq": {
        "name": "QQ",
        "category": "社交通信",
        "manual_tip": "请在 QQ 内前往：设置 → 通用 → 存储空间，清理缓存与过期群文件。",
    },
    "com.tencent.wework": {
        "name": "企业微信",
        "category": "办公通信",
        "manual_tip": "请在企业微信：设置 → 通用 → 存储空间 中清理缓存。",
    },
    "com.alibaba.android.rimet": {
        "name": "钉钉",
        "category": "办公通信",
        "manual_tip": "请在钉钉：设置 → 通用 → 存储空间管理 中清理。",
    },
    "com.ss.android.lark": {
        "name": "飞书",
        "category": "办公通信",
        "manual_tip": "请在飞书：设置 → 通用 → 存储空间 中清理缓存。",
    },
    "com.ss.android.ugc.aweme": {
        "name": "抖音",
        "category": "短视频",
        "manual_tip": "抖音会在 Android/data 下囤积大量视频预加载缓存，清理缓存不影响账号与草稿外的内容。",
    },
    "com.smile.gifmaker": {
        "name": "快手",
        "category": "短视频",
        "manual_tip": "快手视频缓存可安全清理。",
    },
    "tv.danmaku.bili": {
        "name": "哔哩哔哩 (B站)",
        "category": "视频",
        "manual_tip": "注意区分 cache（安全可删）与 download（你手动缓存的离线视频，删除前请确认）。",
    },
    "com.xingin.xhs": {
        "name": "小红书",
        "category": "社交图文",
        "manual_tip": "小红书图片/视频缓存通常较大，cache 目录可安全清理。",
    },
    "com.sina.weibo": {
        "name": "微博",
        "category": "社交",
        "manual_tip": "微博缓存图片/视频可安全清理。",
    },
    "com.netease.cloudmusic": {
        "name": "网易云音乐",
        "category": "音乐",
        "manual_tip": "cache 为试听缓存可安全删；Music/Download 下为已下载歌曲需确认。",
    },
    "com.tencent.qqmusic": {
        "name": "QQ音乐",
        "category": "音乐",
        "manual_tip": "cache 为试听缓存可安全删；song 目录为已下载曲目需确认。",
    },
    "com.baidu.netdisk": {
        "name": "百度网盘",
        "category": "网盘",
        "manual_tip": "cache 可安全删；BaiduNetdisk 下载目录需确认是否还需要本地副本。",
    },
    "com.quark.browser": {
        "name": "夸克",
        "category": "浏览器/网盘",
        "manual_tip": "cache 与网页缓存可安全删；Quark/Download 需确认。",
    },
    "com.taobao.taobao": {
        "name": "淘宝",
        "category": "购物",
        "manual_tip": "电商 App 图片/直播缓存极易膨胀，cache 目录可安全清理。",
    },
    "com.jingdong.app.mall": {
        "name": "京东",
        "category": "购物",
        "manual_tip": "cache 目录可安全清理。",
    },
    "com.xunmeng.pinduoduo": {
        "name": "拼多多",
        "category": "购物",
        "manual_tip": "cache 目录可安全清理。",
    },
    "com.eg.android.AlipayGphone": {
        "name": "支付宝",
        "category": "金融生活",
        "manual_tip": "cache 与日志可安全清理，不影响账单与资产。",
    },
    "com.zhihu.android": {
        "name": "知乎",
        "category": "社区",
        "manual_tip": "cache 可安全清理。",
    },
    "com.autonavi.minimap": {
        "name": "高德地图",
        "category": "导航",
        "manual_tip": "离线地图包体积较大，若需离线导航请保留，仅清理 cache。",
    },
    "com.baidu.BaiduMap": {
        "name": "百度地图",
        "category": "导航",
        "manual_tip": "离线地图包需确认，cache 可安全清理。",
    },
    "org.telegram.messenger": {
        "name": "Telegram",
        "category": "社交通信",
        "manual_tip": "Telegram 本地媒体缓存都在云端有备份，清理缓存可瞬间释放大量空间且不丢云端消息。",
    },
    "com.google.android.youtube": {
        "name": "YouTube",
        "category": "视频",
        "manual_tip": "cache 可安全清理；离线下载视频需确认。",
    },
    "com.miHoYo.Yuanshen": {
        "name": "原神",
        "category": "大型游戏",
        "manual_tip": "游戏资源包极大，如仍在游玩切勿删除 files/AssetBundles，仅可清理明确缓存。",
    },
    "com.tencent.tmgp.sgame": {
        "name": "王者荣耀",
        "category": "大型游戏",
        "manual_tip": "如仍在游玩切勿删除核心资源目录，仅清理 cache 或回放录像。",
    },
    "org.kuyo.game": {
        "name": "Kuyo 外服游戏盒子",
        "category": "外服游戏/沙盒",
        "manual_tip": "内置外服手游与谷歌运行环境；若不再游玩其中游戏，可直接卸载或在应用内清理游戏数据包。",
    },
    "com.twitter.android": {
        "name": "X (Twitter)",
        "category": "社交",
        "manual_tip": "数据全在云端，可在应用内清媒体/网页存储或直接 pm clear 重置。",
    },
    "org.mozilla.firefox": {
        "name": "Firefox 火狐浏览器",
        "category": "浏览器",
        "manual_tip": "请在浏览器内清理缓存，避免误删未同步书签与密码。",
    },
    "com.taobao.idlefish": {
        "name": "闲鱼",
        "category": "购物",
        "manual_tip": "云端同步应用，商品图缓存易膨胀。",
    },
    "com.baidu.tieba": {
        "name": "百度贴吧",
        "category": "社区",
        "manual_tip": "云端同步应用，贴吧图片视频缓存可安全重置。",
    },
    "com.sankuai.meituan": {
        "name": "美团",
        "category": "生活服务",
        "manual_tip": "云端同步应用，小程序和图片缓存可安全重置。",
    },
    "com.cainiao.wireless": {
        "name": "菜鸟",
        "category": "快递物流",
        "manual_tip": "云端同步应用，数据可安全重置。",
    },
    "com.tencent.wemeet.app": {
        "name": "腾讯会议",
        "category": "办公会议",
        "manual_tip": "若无本地未导出录屏，数据可安全重置。",
    },
    "com.netease.edu.ucmooc": {
        "name": "中国大学 MOOC",
        "category": "教育学习",
        "manual_tip": "cache 可安全删；离线下载课程视频需确认。",
    },
    "com.copymanga.app": {
        "name": "拷贝漫画",
        "category": "阅读漫画",
        "manual_tip": "cache 为浏览缓存可安全删。",
    },
    "com.hypergryph.cloud.endfield": {
        "name": "明日方舟：终末地（云游戏）",
        "category": "云游戏",
        "manual_tip": "云游戏本地仅存临时缓存。",
    },
    "com.hpbr.bosszhipin": {
        "name": "BOSS 直聘",
        "category": "求职招聘",
        "manual_tip": "云端同步应用，缓存可安全清理。",
    },
    "com.hihonor.magicvoice": {
        "name": "荣耀 YOYO 语音",
        "category": "系统 AI 引擎",
        "manual_tip": "MagicOS 端侧 AI 模型组件，建议保留。",
    },
    "com.hihonor.aipluginengine": {
        "name": "荣耀 AI 插件引擎",
        "category": "系统 AI 引擎",
        "manual_tip": "MagicOS 端侧 AI 模型组件，建议保留。",
    },
    "com.hihonor.voiceengine": {
        "name": "荣耀语音引擎",
        "category": "系统 AI 引擎",
        "manual_tip": "MagicOS 端侧语音模型组件，建议保留。",
    },
    "com.hihonor.visionengine": {
        "name": "荣耀视觉引擎",
        "category": "系统 AI 引擎",
        "manual_tip": "MagicOS 端侧视觉模型组件，建议保留。",
    },
    "com.hihonor.baidu.browser": {
        "name": "荣耀浏览器",
        "category": "浏览器",
        "manual_tip": "请在浏览器设置内清理缓存，避免误删书签。",
    },
}


def canonicalize_android_path(path: str) -> str:
    """Normalize Android path so /storage/emulated/0/... maps to /sdcard/... for consistent checks."""
    raw = path.strip()
    if not raw:
        return ""
    # Collapse duplicate slashes without resolving symlinks
    norm = posixpath.normpath(raw)
    if norm == "/storage/emulated/0":
        return "/sdcard"
    if norm.startswith("/storage/emulated/0/"):
        return "/sdcard/" + norm[len("/storage/emulated/0/"):]
    return norm


def validate_delete_path(path: str) -> Tuple[bool, str]:
    """Hardcoded L3 guardrail: verify whether a path is eligible for deletion."""
    if not path or not isinstance(path, str):
        return False, "路径为空"

    raw = path.strip()
    if not raw.startswith("/"):
        return False, "必须为绝对路径"

    if DANGEROUS_CHARS_RE.search(raw):
        return False, "路径包含非法控制字符或 Shell 元字符"

    # Reject any parent traversal segment explicitly before normpath hides it
    if "/.." in raw or raw.endswith("/..") or raw == "..":
        return False, "检测到路径穿越 (..)，已拒绝"

    canon = canonicalize_android_path(raw)

    # Must be inside shared storage (/sdcard/...)
    if not canon.startswith("/sdcard/"):
        return False, f"L3 禁区：仅允许操作共享存储 (/sdcard/...)，已拒绝 {canon}"

    # Explicit safe thumbnail whitelist
    if canon in ALLOWED_THUMBNAIL_PATHS:
        return True, "L1 安全缩略图缓存目录"

    # Exact forbidden check (case-insensitive for Android FUSE/FAT32 shared storage)
    canon_lower = canon.lower()
    for forbidden in FORBIDDEN_EXACT:
        if canon_lower == forbidden.lower():
            return False, f"L3 绝对禁区目录，禁止删除：{canon}"

    # Prefix forbidden check
    for prefix in FORBIDDEN_PREFIXES:
        if canon_lower.startswith(prefix.lower()):
            return False, f"L3 受保护目录前缀，禁止删除：{canon}"

    return True, "通过安全路径校验"


def validate_peek_path(path: str) -> Tuple[bool, str]:
    """Validate whether a file can be safely peeked (first 2KB text/magic only)."""
    if not path or not path.startswith("/"):
        return False, "必须为绝对路径"
    if DANGEROUS_CHARS_RE.search(path) or "/.." in path:
        return False, "路径包含非法字符或穿越"

    canon = canonicalize_android_path(path)
    if not canon.startswith("/sdcard/"):
        return False, "仅允许探测共享存储内的文件"

    lower = canon.lower()
    if lower.startswith("/sdcard/dcim/camera/") or lower.startswith("/sdcard/pictures/"):
        return False, "隐私保护：禁止读取个人相册内容"

    ext = posixpath.splitext(lower)[1]
    if ext in SENSITIVE_MEDIA_EXTS:
        return False, f"隐私保护：禁止读取媒体/办公/数据库文件 ({ext})"

    return True, "允许安全读取前 2KB"


def validate_pm_clear_package(package_name: str) -> Tuple[bool, str]:
    """Hardcoded L3 guardrail for `pm clear`: blocks messaging DBs and system packages."""
    if not package_name or not isinstance(package_name, str):
        return False, "包名为空"
    pkg = package_name.strip()
    if not PACKAGE_NAME_RE.match(pkg):
        return False, f"非法包名格式：{pkg}"
    if pkg in PM_CLEAR_FORBIDDEN_EXACT:
        return False, f"L3 保护禁区：禁止对通信/系统核心应用执行清除数据 ({pkg})"
    for prefix in PM_CLEAR_FORBIDDEN_PREFIXES:
        if pkg.startswith(prefix):
            return False, f"L3 系统保护：禁止对系统组件执行清除数据 ({pkg})"
    return True, "允许执行 pm clear 重置应用数据（需重新登录）"


def validate_uninstall_package(package_name: str) -> Tuple[bool, str]:
    """Hardcoded L3 guardrail for `pm uninstall`: prevents bricking OS or wiping chat apps."""
    if not package_name or not isinstance(package_name, str):
        return False, "包名为空"
    pkg = package_name.strip()
    if not PACKAGE_NAME_RE.match(pkg):
        return False, f"非法包名格式：{pkg}"
    if pkg in UNINSTALL_FORBIDDEN_EXACT:
        return False, f"L3 核心保护：禁止自动卸载系统关键组件或主力通信软件 ({pkg})"
    for prefix in UNINSTALL_FORBIDDEN_PREFIXES:
        if pkg.startswith(prefix):
            return False, f"L3 核心保护：禁止卸载系统 Provider/核心框架 ({pkg})"
    return True, "允许执行卸载（系统预装支持 install-existing 一键恢复）"


def identify_package(package_name: str) -> Dict[str, str]:
    """Return friendly Chinese metadata for a known Android package name."""
    if package_name in APP_KNOWLEDGE:
        return APP_KNOWLEDGE[package_name]
    return {
        "name": package_name,
        "category": "未知应用",
        "manual_tip": "可由 AI 结合包名进一步辨认用途。",
    }


def classify_cache_subpath(path: str) -> Tuple[str, str, str]:
    """Return (risk_level, summary, consequence) for a path using built-in heuristics."""
    allowed, reason = validate_delete_path(path)
    if not allowed:
        return "L3", reason, "系统/个人核心目录，后端硬编码禁止删除。"

    canon = canonicalize_android_path(path)
    lower = canon.lower()

    if canon in ALLOWED_THUMBNAIL_PATHS or lower.endswith("/.thumbnails"):
        return (
            "L1",
            "系统相册缩略图缓存目录 (.thumbnails)",
            "安全可删：删除后不会丢失任何原图，系统打开相册时会自动按需重建小体积缩略图。",
        )

    if re.search(r"/android/data/[^/]+/(cache|code_cache)$", lower):
        pkg = canon.split("/")[4] if len(canon.split("/")) > 4 else ""
        app = identify_package(pkg)
        return (
            "L1",
            f"{app['name']} 应用外部缓存目录",
            "安全可删：仅清理临时缓存文件，不删除登录状态与核心数据；下次使用会重新加载。",
        )

    if "xlog" in lower or lower.endswith(".log") or lower.endswith(".xlog"):
        return (
            "L1",
            "应用调试/运行日志",
            "安全可删：纯程序运行日志，删除无任何副作用。",
        )

    if lower.endswith((".apk", ".apks", ".xapk")):
        return (
            "L2",
            "安卓应用安装包",
            "通常可删：如果该软件已经安装完成，删除安装包不影响已装应用；若需留作备份可先备份到电脑。",
        )

    return (
        "L2",
        "需人工/AI 确认的存储项",
        "请结合 AI 辨认说明确认是否仍需保留，不确定时建议选择“先备份再删”。",
    )
