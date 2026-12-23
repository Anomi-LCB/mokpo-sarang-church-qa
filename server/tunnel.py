from __future__ import annotations

import base64
import io
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import qrcode
from qrcode.constants import ERROR_CORRECT_M

from core.config import APP_VERSION, get_data_dir

_TRYCF_RE = re.compile(r"https://[a-zA-Z0-9\-]+\.trycloudflare\.com")
_TS_APPROVAL_URL_RE = re.compile(r"https://login\.tailscale\.com/[^\s\"'<>]+")
_IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
_VIRTUAL_ADAPTER_RE = re.compile(
    r"(vethernet|wsl|hyper-v|docker|vmware|virtualbox|vbox|bluetooth|tailscale|zerotier|"
    r"loopback|teredo|isatap|hamachi|wireguard|nordlynx|openvpn|tap-windows|npcap|tunnel|pseudo)",
    re.I,
)

CLOUDFLARED_WIN64_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
)
TAILSCALE_WIN_SETUP_URL = "https://pkgs.tailscale.com/stable/tailscale-setup-latest.exe"
TAILSCALE_DOWNLOAD_PAGE = "https://tailscale.com/download/windows"
_STARTUP_BASENAME = "목포사랑의교회 행정Q&A"


def _windows_startup_dir() -> Path | None:
    if sys.platform != "win32":
        return None
    appdata = os.environ.get("APPDATA", "").strip()
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


_STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_STARTUP_REG_NAME = "LEXIA_ChurchQA"


def _windows_startup_status_registry() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _STARTUP_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, _STARTUP_REG_NAME)
            return bool(str(val or "").strip())
    except OSError:
        return False


def get_windows_startup_status() -> dict[str, Any]:
    """Check whether Windows auto-start on login is enabled (Registry Unicode Run key + legacy .lnk/.vbs)."""
    st_dir = _windows_startup_dir()
    if st_dir is None:
        return {"supported": False, "enabled": False, "path": ""}
    if _windows_startup_status_registry():
        return {"supported": True, "enabled": True, "path": f"HKCU\\{_STARTUP_REG_PATH}\\{_STARTUP_REG_NAME}"}
    for ext in (".lnk", ".vbs"):
        cand = st_dir / f"{_STARTUP_BASENAME}{ext}"
        if cand.exists():
            return {"supported": True, "enabled": True, "path": str(cand)}
    return {"supported": True, "enabled": False, "path": ""}


def set_windows_startup_enabled(enabled: bool) -> dict[str, Any]:
    """Enable or disable Windows auto-start using HKCU Run registry key (full Unicode Korean path support)."""
    st_dir = _windows_startup_dir()
    if st_dir is None:
        return {"ok": False, "supported": False, "enabled": False, "message": "Windows 환경에서만 설정할 수 있습니다."}
    lnk_path = st_dir / f"{_STARTUP_BASENAME}.lnk"
    vbs_path = st_dir / f"{_STARTUP_BASENAME}.vbs"
    # Always remove legacy .lnk/.vbs to prevent duplicate launches or UTF-8 Korean path mojibake
    lnk_path.unlink(missing_ok=True)
    vbs_path.unlink(missing_ok=True)

    import winreg

    if not enabled:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, _STARTUP_REG_NAME)
        except OSError:
            pass
        return {
            "ok": True,
            "supported": True,
            "enabled": False,
            "message": "Windows 시작 시 자동 실행을 껐습니다. (필요할 때 직접 아이콘을 눌러 실행하세요.)",
        }

    if getattr(sys, "frozen", False):
        target_exe = Path(sys.executable).resolve()
        cmd_str = f'"{target_exe}" --headless'
    else:
        launcher_py = Path(__file__).resolve().parent.parent / "packaging" / "windows" / "launcher.py"
        cmd_str = f'"{sys.executable}" "{launcher_py}" --headless'

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _STARTUP_REG_PATH) as key:
        winreg.SetValueEx(key, _STARTUP_REG_NAME, 0, winreg.REG_SZ, cmd_str)

    return {
        "ok": True,
        "supported": True,
        "enabled": True,
        "message": "Windows 시작 시 백그라운드 자동 실행이 켜졌습니다. (PC를 켜면 스마트폰 연결 서버가 자동 시작됩니다.)",
    }


def download_and_launch_tailscale_installer(downloads_dir: Path | None = None, launch: bool = True) -> dict[str, Any]:
    """Download official Tailscale Windows installer on demand and launch its GUI wizard."""
    if sys.platform != "win32":
        return {
            "ok": False,
            "message": "Windows 전용 자동 설치 기능입니다. 공식 다운로드 페이지를 이용해 주세요.",
            "download_page": TAILSCALE_DOWNLOAD_PAGE,
        }
    dl_dir = downloads_dir or (get_data_dir() / "downloads")
    dl_dir.mkdir(parents=True, exist_ok=True)
    dst = dl_dir / "tailscale-setup-latest.exe"
    tmp = dl_dir / "tailscale-setup-latest.exe.part"

    try:
        timeout = httpx.Timeout(connect=12.0, read=120.0, write=15.0, pool=12.0)
        headers = {"User-Agent": f"MokpoSarangChurchQA/{APP_VERSION}"}
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
            with client.stream("GET", TAILSCALE_WIN_SETUP_URL) as resp:
                if resp.status_code >= 400:
                    raise RuntimeError(f"HTTP {resp.status_code}")
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                        fh.write(chunk)
        with tmp.open("rb") as _hf:
            header = _hf.read(2)
        if header != b"MZ" or tmp.stat().st_size < 1_000_000:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("다운로드된 설치 파일 형식이 올바르지 않습니다.")
        tmp.replace(dst)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        return {
            "ok": False,
            "message": f"Tailscale 설치 파일 다운로드에 실패했습니다({exc}). 아래 공식 페이지에서 직접 내려받아 설치해 주세요.",
            "download_page": TAILSCALE_DOWNLOAD_PAGE,
        }

    if launch:
        try:
            os.startfile(str(dst))  # type: ignore[attr-defined]
        except Exception as exc:
            return {
                "ok": False,
                "path": str(dst),
                "message": f"설치 파일은 저장되었으나 자동 실행하지 못했습니다({exc}). 폴더에서 직접 실행해 주세요: {dst}",
                "download_page": TAILSCALE_DOWNLOAD_PAGE,
            }

    return {
        "ok": True,
        "path": str(dst),
        "download_page": TAILSCALE_DOWNLOAD_PAGE,
        "message": "Tailscale 공식 설치 마법사를 실행했습니다! 설치와 로그인을 마친 뒤 아래 [설치 확인] 버튼을 눌러 주세요.",
    }


def _is_tailscale_cgnat(ip_str: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(ip_str)
        return ip in ipaddress.IPv4Network("100.64.0.0/10")
    except Exception:
        return False


def _is_usable_lan_ipv4(ip_str: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(ip_str)
    except Exception:
        return False
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return False
    if _is_tailscale_cgnat(ip_str):
        return False
    return ip.is_private


def _detect_default_outbound_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except Exception:
        return ""


_LAN_IPS_LOCK = threading.Lock()
_LAN_IPS_CACHE: tuple[float, list[dict[str, Any]]] | None = None
_LAN_IPS_TTL_SEC = 15.0


def list_physical_lan_ips(force: bool = False) -> list[dict[str, Any]]:
    """
    Enumerate real physical Wi-Fi / Ethernet IPv4 addresses on this PC,
    excluding virtual adapters (WSL, Hyper-V, Docker, Bluetooth, Tailscale VPN 100.64.0.0/10).
    """
    global _LAN_IPS_CACHE
    now = time.monotonic()
    with _LAN_IPS_LOCK:
        if not force and _LAN_IPS_CACHE is not None and (now - _LAN_IPS_CACHE[0]) < _LAN_IPS_TTL_SEC:
            return [dict(x) for x in _LAN_IPS_CACHE[1]]
    default_ip = _detect_default_outbound_ip()
    found: list[dict[str, Any]] = []
    seen_ips: set[str] = set()
    virtual_ips: set[str] = set()

    # Fast native Windows ipconfig parse (<25ms, zero PowerShell startup overhead)
    if os.name == "nt":
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            p = subprocess.run(
                ["ipconfig"],
                capture_output=True,
                timeout=3,
                creationflags=creationflags,
            )
            raw = p.stdout
            text = ""
            for enc in ("cp949", "utf-8", "mbcs"):
                try:
                    text = raw.decode(enc)
                    break
                except Exception:
                    continue

            cur_adapter = ""
            cur_ip = ""
            cur_has_gw = False

            def _flush() -> None:
                nonlocal cur_adapter, cur_ip, cur_has_gw
                if cur_ip:
                    if _VIRTUAL_ADAPTER_RE.search(cur_adapter) or _is_tailscale_cgnat(cur_ip):
                        virtual_ips.add(cur_ip)
                    elif cur_ip not in seen_ips and _is_usable_lan_ipv4(cur_ip):
                        seen_ips.add(cur_ip)
                        clean_lbl = re.sub(
                            r"^(이더넷 어댑터|무선 LAN 어댑터|Ethernet adapter|Wireless LAN adapter)\s*",
                            "",
                            cur_adapter,
                            flags=re.I,
                        ).strip(": ")
                        is_wifi = bool(re.search(r"(wi-fi|wifi|무선|wlan)", cur_adapter, re.I))
                        found.append(
                            {
                                "ip": cur_ip,
                                "label": clean_lbl or ("Wi-Fi" if is_wifi else "유선 LAN"),
                                "is_wifi": is_wifi,
                                "has_gateway": cur_has_gw,
                                "recommended": cur_ip == default_ip,
                            }
                        )
                cur_ip = ""
                cur_has_gw = False

            for line in text.splitlines():
                if not line.startswith(" ") and line.strip().endswith(":"):
                    _flush()
                    cur_adapter = line.strip().rstrip(":")
                    continue
                low = line.lower()
                if "ipv4" in low or "ip address" in low:
                    m = _IPV4_RE.search(line)
                    if m:
                        cur_ip = m.group(1)
                elif "기본 게이트웨이" in line or "default gateway" in low:
                    m = _IPV4_RE.search(line)
                    if m and m.group(1) != "0.0.0.0":
                        cur_has_gw = True
            _flush()
        except Exception:
            pass

    # Fallback only when ipconfig didn't populate physical NICs (or default route wasn't listed)
    if default_ip and default_ip not in seen_ips and default_ip not in virtual_ips and _is_usable_lan_ipv4(default_ip):
        seen_ips.add(default_ip)
        found.append(
            {
                "ip": default_ip,
                "label": "기본 네트워크",
                "is_wifi": False,
                "has_gateway": True,
                "recommended": True,
            }
        )

    if not found:
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip_s = str(info[4][0])
                if ip_s not in seen_ips and ip_s not in virtual_ips and _is_usable_lan_ipv4(ip_s):
                    seen_ips.add(ip_s)
                    found.append(
                        {
                            "ip": ip_s,
                            "label": "로컬 LAN",
                            "is_wifi": False,
                            "has_gateway": False,
                            "recommended": ip_s == default_ip,
                        }
                    )
        except Exception:
            pass

    # Rank best candidate first: default outbound route -> has gateway -> Wi-Fi / 192.168.x -> rest
    def _rank(item: dict[str, Any]) -> tuple[int, int, int, int]:
        ip_s = item["ip"]
        return (
            0 if item.get("recommended") else 1,
            0 if item.get("has_gateway") else 1,
            0 if ip_s.startswith("192.168.") else (1 if ip_s.startswith("10.") else 2),
            0 if item.get("is_wifi") else 1,
        )

    found.sort(key=_rank)
    if found and not any(x["recommended"] for x in found):
        found[0]["recommended"] = True
    with _LAN_IPS_LOCK:
        _LAN_IPS_CACHE = (now, [dict(x) for x in found])
    return found


def get_lan_ip(preferred_ip: str = "") -> str:
    candidates = list_physical_lan_ips()
    pref = (preferred_ip or "").strip()
    if pref and any(c["ip"] == pref for c in candidates):
        return pref
    if candidates:
        return candidates[0]["ip"]
    fallback = _detect_default_outbound_ip()
    if fallback and _is_usable_lan_ipv4(fallback):
        return fallback
    return "127.0.0.1"


def make_qr_data_uri(text: str) -> str:
    """Generate ISO/IEC 18004 compliant high-contrast QR (border=4 quiet zone, M error correction) for instant phone scan."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=8,
        border=4,
    )
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#000000", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _run_quick(cmd: list[str], timeout: int = 5) -> tuple[int, str, str]:
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creationflags,
        )
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except Exception as exc:
        return -1, "", str(exc)


def probe_url_health(base_url: str, timeout_sec: float = 3.5) -> dict[str, Any]:
    """Actively test whether a given base URL actually reaches our /api/health endpoint."""
    clean = (base_url or "").strip().rstrip("/")
    if not clean:
        return {"ok": False, "url": "", "latency_ms": 0, "error": "주소가 비어 있습니다."}
    target = f"{clean}/api/health"
    t0 = time.perf_counter()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(target, headers={"User-Agent": "ChurchSearchHealthCheck/1.0"})
        with opener.open(req, timeout=timeout_sec) as resp:
            ms = int((time.perf_counter() - t0) * 1000)
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if resp.status == 200 and isinstance(body, dict) and body.get("status") == "ok":
                return {"ok": True, "url": clean, "latency_ms": ms, "version": body.get("version", ""), "error": ""}
            return {"ok": False, "url": clean, "latency_ms": ms, "error": f"예상치 못한 응답 (HTTP {resp.status})"}
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        return {"ok": False, "url": clean, "latency_ms": ms, "error": str(exc)[:180]}


class NetworkTunnelManager:
    def __init__(self, port: int):
        self.port = port
        self._cf_proc: subprocess.Popen[str] | None = None
        self._cf_url: str = ""
        self._cf_error: str = ""

    def _find_tailscale(self) -> str:
        found = shutil.which("tailscale")
        if found:
            return found
        cand = Path(r"C:\Program Files\Tailscale\tailscale.exe")
        return str(cand) if cand.exists() else ""

    def _find_cloudflared(self) -> str:
        found = shutil.which("cloudflared")
        if found:
            return found
        local_bin = get_data_dir() / "bin" / "cloudflared.exe"
        return str(local_bin) if local_bin.exists() else ""

    def ensure_cloudflared(self) -> tuple[str, str]:
        """Return path to cloudflared.exe, auto-downloading the official binary into data/bin/ if missing."""
        existing = self._find_cloudflared()
        if existing:
            return existing, ""
        if os.name != "nt":
            return "", "cloudflared가 설치되어 있지 않습니다."
        bin_dir = get_data_dir() / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        dst = bin_dir / "cloudflared.exe"
        tmp = bin_dir / "cloudflared.exe.tmp"
        try:
            req = urllib.request.Request(
                CLOUDFLARED_WIN64_URL,
                headers={"User-Agent": "MokpoSarangChurchQA/4.2"},
            )
            with urllib.request.urlopen(req, timeout=45) as resp, tmp.open("wb") as out_f:
                shutil.copyfileobj(resp, out_f)
            if tmp.stat().st_size < 5_000_000:
                tmp.unlink(missing_ok=True)
                return "", "cloudflared 다운로드 파일이 손상되었습니다."
            tmp.replace(dst)
            return str(dst), ""
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            return "", f"Cloudflare 터널 도구 자동 준비 실패: {exc}"

    def get_tailscale_info(self) -> dict[str, Any]:
        ts_bin = self._find_tailscale()
        if not ts_bin:
            return {
                "installed": False,
                "logged_in": False,
                "ip": "",
                "dns_name": "",
                "funnel_url": "",
                "funnel_active": False,
                "suggested_funnel_url": "",
            }

        rc, out, _ = _run_quick([ts_bin, "status", "--json"])
        ts_ip = ""
        dns_name = ""
        backend_state = ""
        if rc == 0 and out:
            try:
                data = json.loads(out)
                backend_state = str(data.get("BackendState", ""))
                self_node = data.get("Self", {})
                ips = self_node.get("TailscaleIPs", [])
                ts_ip = next((ip for ip in ips if "." in ip), "")
                dns_name = str(self_node.get("DNSName", "")).rstrip(".")
            except Exception:
                pass

        funnel_active = False
        funnel_url = ""
        funnel_wrong_port = False
        rc_f, out_f, _ = _run_quick([ts_bin, "funnel", "status"])
        if rc_f == 0 and out_f and "Funnel on" in out_f:
            if f":{self.port}" in out_f:
                funnel_active = True
                if dns_name:
                    funnel_url = f"https://{dns_name}"
            else:
                funnel_wrong_port = True

        return {
            "installed": True,
            "logged_in": backend_state == "Running" and bool(ts_ip),
            "ip": ts_ip,
            "dns_name": dns_name,
            "funnel_active": funnel_active,
            "funnel_wrong_port": funnel_wrong_port,
            "funnel_url": funnel_url,
            "suggested_funnel_url": f"https://{dns_name}" if dns_name else "",
        }

    def start_tailscale_funnel(self) -> dict[str, Any]:
        ts_bin = self._find_tailscale()
        if not ts_bin:
            return {"ok": False, "message": "Tailscale이 설치되어 있지 않습니다.", "approval_url": ""}
        rc, out, err = _run_quick([ts_bin, "funnel", "--bg", str(self.port)], timeout=14)
        combined = "\n".join(x for x in (out, err) if x)
        m_url = _TS_APPROVAL_URL_RE.search(combined)
        approval_url = m_url.group(0).rstrip(".,)") if m_url else ""
        if rc == 0:
            info = self.get_tailscale_info()
            return {
                "ok": True,
                "url": info.get("funnel_url") or info.get("suggested_funnel_url"),
                "approval_url": "",
                "message": "고정 외부 주소(Tailscale Funnel)가 켜졌습니다! 이제 어디서나 QR 하나로 접속할 수 있습니다.",
            }
        if approval_url:
            return {
                "ok": False,
                "url": "",
                "approval_url": approval_url,
                "message": "Tailscale 계정에서 외부 공개(Funnel) 1회 허용이 필요합니다. 아래 '허용 페이지 열기' 버튼을 눌러 허용한 뒤 다시 켜 주세요.",
            }
        return {
            "ok": False,
            "url": "",
            "approval_url": "",
            "message": err or out or "Tailscale 외부 공개를 켜지 못했습니다. 로그인 상태 또는 Cloudflare 즉시 열기를 확인해 주세요.",
        }

    def stop_tailscale_funnel(self) -> dict[str, Any]:
        ts_bin = self._find_tailscale()
        if not ts_bin:
            return {"ok": True, "message": "Tailscale 미설치"}
        rc, out, err = _run_quick([ts_bin, "funnel", "--https=443", "off"], timeout=10)
        if rc != 0:
            _run_quick([ts_bin, "funnel", "reset"], timeout=10)
        return {"ok": True, "message": "Tailscale 외부 공개를 껐습니다."}

    def start_cloudflare_tunnel(self, named_token: str = "", auto_download: bool = True) -> dict[str, Any]:
        self.stop_cloudflare_tunnel()
        cf_bin = self._find_cloudflared()
        if not cf_bin and auto_download:
            cf_bin, dl_err = self.ensure_cloudflared()
            if not cf_bin:
                return {"ok": False, "url": "", "message": dl_err}
        if not cf_bin:
            return {
                "ok": False,
                "url": "",
                "message": "Cloudflare 터널 도구(cloudflared)를 찾을 수 없습니다.",
            }
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if named_token.strip():
            cmd = [cf_bin, "tunnel", "run", "--token", named_token.strip()]
        else:
            cmd = [cf_bin, "tunnel", "--url", f"http://127.0.0.1:{self.port}", "--no-autoupdate"]
        self._cf_error = ""
        self._cf_url = ""
        self._cf_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        # Wait up to 14 seconds for quick tunnel HTTPS URL while continuously draining stdout
        # (prevents OS pipe buffer deadlock once cloudflared writes >4-64KB of logs)
        if self._cf_proc.stdout:
            proc = self._cf_proc
            found_evt = threading.Event()

            def _drain_stdout() -> None:
                try:
                    if not proc.stdout:
                        return
                    for line in proc.stdout:
                        if not self._cf_url:
                            m = _TRYCF_RE.search(line)
                            if m:
                                self._cf_url = m.group(0)
                                found_evt.set()
                except Exception:
                    pass
                finally:
                    found_evt.set()

            threading.Thread(target=_drain_stdout, name="cloudflared-drain", daemon=True).start()
            if not named_token.strip():
                found_evt.wait(timeout=14.0)
                if self._cf_url:
                    return {
                        "ok": True,
                        "url": self._cf_url,
                        "message": "무료 외부 HTTPS 주소(Cloudflare)가 즉시 열렸습니다! 이제 QR 하나로 어디서나 접속할 수 있습니다.",
                    }
                self.stop_cloudflare_tunnel()
                return {
                    "ok": False,
                    "url": "",
                    "message": "Cloudflare 외부 주소 발급 시간이 초과되었습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.",
                }
        return {"ok": True, "url": self._cf_url, "message": "Cloudflare 터널을 시작했습니다."}

    def stop_cloudflare_tunnel(self) -> None:
        if self._cf_proc and self._cf_proc.poll() is None:
            try:
                self._cf_proc.terminate()
                self._cf_proc.wait(timeout=4)
            except Exception:
                self._cf_proc.kill()
        self._cf_proc = None
        self._cf_url = ""

    def get_network_summary(
        self,
        custom_public_url: str = "",
        apk_available: bool = False,
        preferred_lan_ip: str = "",
        include_qr: bool = True,
    ) -> dict[str, Any]:
        lan_candidates = list_physical_lan_ips()
        lan_ip = get_lan_ip(preferred_ip=preferred_lan_ip)
        local_url = f"http://127.0.0.1:{self.port}"
        lan_url = f"http://{lan_ip}:{self.port}"
        ts = self.get_tailscale_info()
        ts_url = f"http://{ts['ip']}:{self.port}" if ts["ip"] else ""
        cf_active = bool(self._cf_proc and self._cf_proc.poll() is None and self._cf_url)

        # IMPORTANT: NEVER place private Tailscale VPN IP (100.64.0.0/10) into primary public QR!
        # General phones without Tailscale app CANNOT reach 100.x.x.x.
        public_https_url = (
            custom_public_url.strip().rstrip("/")
            or (ts.get("funnel_url", "") if ts.get("funnel_active") else "")
            or (self._cf_url if cf_active else "")
        )
        has_public_https = bool(public_https_url)
        primary_external = public_https_url or lan_url
        access_scope = "public_https" if has_public_https else "lan_only"

        apk_url = f"{primary_external}/downloads/mokpo-sarang-qa.apk" if apk_available else ""
        apk_connect_url = (
            f"churchsearch://connect?url={quote(primary_external, safe='')}&lan={quote(lan_url, safe='')}"
        )
        # Camera-universal smart connect web URL (works in BOTH iPhone & Android default camera!)
        smart_connect_url = (
            f"{primary_external}/connect?url={quote(primary_external, safe='')}&lan={quote(lan_url, safe='')}"
        )

        lan_options = [
            {
                **c,
                "url": f"http://{c['ip']}:{self.port}",
                "selected": c["ip"] == lan_ip,
            }
            for c in lan_candidates
        ]

        return {
            "port": self.port,
            "local_url": local_url,
            "lan_ip": lan_ip,
            "lan_url": lan_url,
            "lan_qr": make_qr_data_uri(lan_url) if include_qr else "",
            "lan_options": lan_options,
            "access_scope": access_scope,
            "has_public_https": has_public_https,
            "public_https_url": public_https_url,
            "tailscale": ts,
            "tailscale_url": ts_url,
            "tailscale_qr": make_qr_data_uri(ts_url) if (include_qr and ts_url) else "",
            "cloudflare": {
                "installed": bool(self._find_cloudflared()),
                "active": cf_active,
                "url": self._cf_url if cf_active else "",
            },
            "custom_public_url": custom_public_url,
            "primary_external_url": primary_external,
            "primary_external_qr": make_qr_data_uri(primary_external) if include_qr else "",
            "apk_available": apk_available,
            "apk_url": apk_url,
            "apk_qr": make_qr_data_uri(apk_url) if (include_qr and apk_url) else "",
            "apk_connect_url": apk_connect_url,
            "apk_connect_qr": make_qr_data_uri(apk_connect_url) if include_qr else "",
            "smart_connect_url": smart_connect_url,
            "smart_connect_qr": make_qr_data_uri(smart_connect_url) if include_qr else "",
            "windows_startup": get_windows_startup_status(),
            "tailscale_download_page": TAILSCALE_DOWNLOAD_PAGE,
        }
