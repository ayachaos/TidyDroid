"""ADB core wrapper: auto-discovery, platform-tools setup, USB & Wi-Fi device management."""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
import tempfile
import urllib.request
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent
BIN_DIR = PROJECT_ROOT / "bin"
REPORTS_DIR = PROJECT_ROOT / "reports"
BACKUPS_DIR = PROJECT_ROOT / "backups"

PLATFORM_TOOLS_URLS = {
    "Windows": "https://dl.google.com/android/repository/platform-tools-latest-windows.zip",
    "Darwin": "https://dl.google.com/android/repository/platform-tools-latest-darwin.zip",
    "Linux": "https://dl.google.com/android/repository/platform-tools-latest-linux.zip",
}


def shell_quote(value: str) -> str:
    """POSIX single-quote escaping for Android adb shell arguments."""
    return "'" + value.replace("'", "'\"'\"'") + "'"


def get_local_lan_ips() -> List[str]:
    """Return non-loopback local IPv4 addresses on this machine for wireless ADB subnet diagnostics."""
    ips: List[str] = []
    try:
        # Probe default route IP via UDP socket (no actual packet sent)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith(("127.", "169.254.")):
                ips.append(ip)
    except OSError:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith(("127.", "169.254.")) and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


def diagnose_wireless_target(host_port: str, timeout: float = 2.0) -> Dict[str, object]:
    """Pre-flight check for wireless ADB IP:port to give instant actionable error hints."""
    if ":" not in host_port:
        return {"ok": False, "hint": "格式应为 IP:端口，例如 192.168.1.100:41067"}
    host, port_str = host_port.rsplit(":", 1)
    if not port_str.isdigit():
        return {"ok": False, "hint": f"无效端口号：{port_str}"}
    port = int(port_str)

    local_ips = get_local_lan_ips()
    host_prefix = ".".join(host.split(".")[:3]) if host.count(".") == 3 else ""
    same_subnet = any(".".join(lip.split(".")[:3]) == host_prefix for lip in local_ips)

    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"ok": True, "host": host, "port": port, "local_ips": local_ips, "hint": "端口可达"}
    except ConnectionRefusedError:
        return {
            "ok": False,
            "host": host,
            "port": port,
            "local_ips": local_ips,
            "hint": (
                f"网络可达，但 {host_port} 端口未监听（连接被拒绝）。"
                "常见于国产手机无线调试端口假死或熄屏刷新：请将手机“无线调试”开关关闭后重新打开，使用新端口号连接。"
            ),
        }
    except OSError:
        if host_prefix and local_ips and not same_subnet:
            return {
                "ok": False,
                "host": host,
                "port": port,
                "local_ips": local_ips,
                "hint": (
                    f"网段不匹配：手机 IP ({host}) 与电脑局域网 IP ({', '.join(local_ips)}) 不在同一网段。"
                    "请检查手机是否开启了 VPN/代理（产生 10.x/172.x 虚拟网卡）或未连接同一 Wi-Fi。"
                ),
            }
        return {
            "ok": False,
            "host": host,
            "port": port,
            "local_ips": local_ips,
            "hint": f"连接 {host_port} 超时：请确认手机与电脑在同一 Wi-Fi、关闭手机 VPN，并保持亮屏。",
        }


@dataclass
class AdbResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


@dataclass
class DeviceInfo:
    serial: str
    state: str
    connection_type: str  # "usb" | "wifi"
    manufacturer: str = ""
    model: str = ""
    android_version: str = ""
    sdk_int: str = ""
    device_form: str = "phone"  # "phone" | "tablet"

    def display_name(self) -> str:
        parts = [p for p in (self.manufacturer, self.model) if p]
        base = " ".join(parts) if parts else self.serial
        if self.android_version:
            return f"{base} (Android {self.android_version})"
        return base

    def to_dict(self) -> dict:
        data = asdict(self)
        data["display_name"] = self.display_name()
        return data


def find_adb() -> Optional[str]:
    """Locate adb executable from env, PATH, local bin/, or common SDK paths."""
    env_adb = os.environ.get("ADB_PATH")
    if env_adb and Path(env_adb).is_file():
        return str(Path(env_adb).resolve())

    which_adb = shutil.which("adb")
    if which_adb:
        return str(Path(which_adb).resolve())

    exe_name = "adb.exe" if os.name == "nt" else "adb"
    candidates = [
        BIN_DIR / "platform-tools" / exe_name,
    ]
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        user_prof = os.environ.get("USERPROFILE", "")
        if local_app:
            candidates.append(Path(local_app) / "Android" / "Sdk" / "platform-tools" / exe_name)
        if user_prof:
            candidates.append(Path(user_prof) / "AppData" / "Local" / "Android" / "Sdk" / "platform-tools" / exe_name)
        candidates.extend([
            Path("C:/platform-tools") / exe_name,
            Path("C:/Android/platform-tools") / exe_name,
        ])
    else:
        home = Path.home()
        candidates.extend([
            home / "Android" / "Sdk" / "platform-tools" / exe_name,
            home / "Library" / "Android" / "sdk" / "platform-tools" / exe_name,
        ])

    for cand in candidates:
        if cand.is_file():
            return str(cand.resolve())
    return None


def setup_adb(force: bool = False) -> str:
    """Ensure adb is available, downloading official Google platform-tools if needed."""
    existing = find_adb()
    if existing and not force:
        return existing

    sys_name = platform.system()
    url = PLATFORM_TOOLS_URLS.get(sys_name)
    if not url:
        raise RuntimeError(f"Unsupported OS for automatic platform-tools download: {sys_name}")

    BIN_DIR.mkdir(parents=True, exist_ok=True)
    target_dir = BIN_DIR / "platform-tools"

    with tempfile.TemporaryDirectory() as tmpdir:
        zip_path = Path(tmpdir) / "platform-tools.zip"
        req = urllib.request.Request(url, headers={"User-Agent": "adb-cleaner/1.0"})
        with urllib.request.urlopen(req, timeout=120) as resp, open(zip_path, "wb") as out:
            shutil.copyfileobj(resp, out)

        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)

        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(BIN_DIR)

    exe_name = "adb.exe" if os.name == "nt" else "adb"
    adb_path = target_dir / exe_name
    if not adb_path.is_file():
        raise RuntimeError(f"Downloaded platform-tools but {adb_path} was not found.")

    if os.name != "nt":
        adb_path.chmod(0o755)
    return str(adb_path.resolve())


class AdbClient:
    """Thin, safe wrapper around the adb binary."""

    def __init__(self, adb_path: Optional[str] = None):
        self.adb_path = adb_path or find_adb()
        if not self.adb_path:
            raise FileNotFoundError(
                "未找到 adb 可执行文件。请先运行 `python cli.py setup-adb` 自动下载官方 platform-tools。"
            )

    def run(
        self,
        args: Sequence[str],
        serial: Optional[str] = None,
        timeout: int = 60,
    ) -> AdbResult:
        cmd: List[str] = [self.adb_path]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(args)

        creationflags = 0
        if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
            creationflags = subprocess.CREATE_NO_WINDOW

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=creationflags,
            )
            stdout = proc.stdout.decode("utf-8", errors="replace")
            stderr = proc.stderr.decode("utf-8", errors="replace")
            return AdbResult(proc.returncode, stdout, stderr)
        except subprocess.TimeoutExpired as exc:
            out = (exc.stdout or b"").decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = f"ADB command timed out after {timeout}s: {' '.join(cmd)}"
            return AdbResult(124, out, err)

    def version(self) -> str:
        res = self.run(["version"], timeout=15)
        if not res.ok:
            raise RuntimeError(res.stderr.strip() or "Failed to run adb version")
        return res.stdout.strip()

    def shell(self, command: str, serial: str, timeout: int = 90) -> AdbResult:
        return self.run(["shell", command], serial=serial, timeout=timeout)

    def get_prop(self, prop: str, serial: str) -> str:
        res = self.shell(f"getprop {shell_quote(prop)}", serial=serial, timeout=10)
        return res.stdout.strip() if res.ok else ""

    def list_devices(self) -> List[DeviceInfo]:
        res = self.run(["devices", "-l"], timeout=20)
        if not res.ok:
            raise RuntimeError(f"adb devices failed: {res.stderr.strip()}")

        devices: List[DeviceInfo] = []
        for raw_line in res.stdout.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("List of devices"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            conn_type = "wifi" if (":" in serial or "_adb-tls-" in serial) else "usb"
            info = DeviceInfo(serial=serial, state=state, connection_type=conn_type)

            if state == "device":
                info.manufacturer = self.get_prop("ro.product.manufacturer", serial)
                info.model = self.get_prop("ro.product.model", serial)
                info.android_version = self.get_prop("ro.build.version.release", serial)
                info.sdk_int = self.get_prop("ro.build.version.sdk", serial)
                chars = self.get_prop("ro.build.characteristics", serial).lower()
                if "tablet" in chars or "pad" in info.model.lower() or "tab" in info.model.lower():
                    info.device_form = "tablet"
            devices.append(info)
        return devices

    def pair(self, host_port: str, pairing_code: str) -> AdbResult:
        diag = diagnose_wireless_target(host_port, timeout=2.5)
        if not diag["ok"]:
            return AdbResult(1, "", str(diag["hint"]))
        return self.run(["pair", host_port, pairing_code], timeout=30)

    def connect(self, host_port: str) -> AdbResult:
        diag = diagnose_wireless_target(host_port, timeout=2.5)
        if not diag["ok"]:
            return AdbResult(1, "", str(diag["hint"]))
        return self.run(["connect", host_port], timeout=30)

    def disconnect(self, host_port: Optional[str] = None) -> AdbResult:
        args = ["disconnect", host_port] if host_port else ["disconnect"]
        return self.run(args, timeout=15)

    def pull(self, remote_path: str, local_path: Path, serial: str, timeout: int = 600) -> AdbResult:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        return self.run(["pull", remote_path, str(local_path)], serial=serial, timeout=timeout)

    def stat_size_bytes(self, remote_path: str, serial: str) -> Optional[int]:
        """Get file or directory size in bytes via du -sk / stat."""
        q = shell_quote(remote_path)
        res = self.shell(
            f"if [ -f {q} ]; then stat -c %s {q} 2>/dev/null || wc -c < {q}; "
            f"elif [ -d {q} ]; then du -sk {q} 2>/dev/null | awk '{{print $1 * 1024}}'; fi",
            serial=serial,
            timeout=30,
        )
        if not res.ok:
            return None
        match = re.search(r"(\d+)", res.stdout.strip())
        return int(match.group(1)) if match else None
