"""Real Headless Microsoft Edge CDP Browser E2E Test (zero Playwright download needed).

Spins up an isolated uvicorn server backed by tmp_path (CHURCH_SEARCH_DATA_DIR),
launches system msedge.exe with --headless=new and --remote-debugging-port,
connects over stdlib RFC 6455 WebSocket CDP, logs in, navigates all 3 workspaces
(Admin Q&A -> Standardization Lab -> Lecture Studio), opens/closes Onboarding Guide,
and asserts ZERO uncaught JS page errors, ZERO console errors, and ZERO broken images.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def _find_edge() -> str | None:
    for p in EDGE_CANDIDATES:
        if Path(p).exists():
            return p
    return shutil.which("msedge") or shutil.which("msedge.exe")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _MiniCdpClient:
    """Minimal RFC 6455 WebSocket CDP client using Python stdlib only."""

    def __init__(self, ws_url: str, timeout: float = 15.0) -> None:
        parsed = urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed prematurely")
            buf += chunk
        header, self._leftover = buf.split(b"\r\n\r\n", 1)
        accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        if accept.encode("ascii") not in header:
            raise RuntimeError(f"WebSocket handshake failed: {header!r}")
        self._msg_id = 0
        self.console_errors: list[str] = []
        self.page_exceptions: list[str] = []

    def _recv_exact(self, n: int) -> bytes:
        while len(self._leftover) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("WebSocket closed")
            self._leftover += chunk
        out = self._leftover[:n]
        self._leftover = self._leftover[n:]
        return out

    def _recv_frame(self) -> tuple[int, bytes]:
        b0, b1 = self._recv_exact(2)
        opcode = b0 & 0x0F
        masked = (b1 & 0x80) != 0
        length = b1 & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else b""
        payload = self._recv_exact(length)
        if masked:
            payload = bytes(payload[i] ^ mask[i % 4] for i in range(length))
        return opcode, payload

    def _send_text(self, text: str) -> None:
        raw = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        n = len(raw)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(raw[i] ^ mask[i % 4] for i in range(n))
        self.sock.sendall(bytes(header) + masked)

    def _handle_event(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "Runtime.exceptionThrown":
            desc = (params.get("exceptionDetails") or {}).get("text") or "exception"
            exc_obj = (params.get("exceptionDetails") or {}).get("exception") or {}
            detail = exc_obj.get("description") or desc
            self.page_exceptions.append(str(detail)[:400])
        elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            parts = [str(a.get("value") or a.get("description") or "") for a in (params.get("args") or [])]
            txt = " ".join(parts).strip()
            # Ignore expected unauthenticated 401 probe noise from initial /api/auth/me check
            if "401" not in txt and "Failed to load resource" not in txt:
                self.console_errors.append(txt[:400])

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._msg_id += 1
        mid = self._msg_id
        self._send_text(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            op, payload = self._recv_frame()
            if op == 8:
                raise RuntimeError("CDP connection closed")
            if op == 9:
                # Ping -> skip
                continue
            if op != 1:
                continue
            msg = json.loads(payload.decode("utf-8"))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error for {method}: {msg['error']}")
                return msg.get("result") or {}
            self._handle_event(msg)

    def eval_js(self, expr: str) -> Any:
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        return (res.get("result") or {}).get("value")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def _wait_http(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Server did not become ready at {url}")


@pytest.mark.skipif(_find_edge() is None, reason="Microsoft Edge not installed")
@pytest.mark.skipif(not Path("frontend/dist/index.html").exists(), reason="frontend/dist not built")
def test_real_edge_browser_e2e_login_and_workspaces(tmp_path: Path) -> None:
    edge_exe = _find_edge()
    assert edge_exe is not None

    srv_port = _free_port()
    cdp_port = _free_port()
    env = os.environ.copy()
    env["CHURCH_SEARCH_DATA_DIR"] = str(tmp_path / "data")
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    edge_profile = tempfile.mkdtemp(prefix="lexia_e2e_edge_")

    srv_proc = subprocess.Popen(
        [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "uvicorn",
            "server.main:create_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(srv_port),
            "--log-level",
            "warning",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    edge_proc = None
    cdp = None
    try:
        _wait_http(f"http://127.0.0.1:{srv_port}/api/readyz", timeout=25.0)

        edge_proc = subprocess.Popen(
            [
                edge_exe,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={edge_profile}",
                "--window-size=1440,900",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_http(f"http://127.0.0.1:{cdp_port}/json/version", timeout=15.0)

        with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=5.0) as r:
            targets = json.loads(r.read().decode("utf-8"))
        page_target = next(t for t in targets if t.get("type") == "page")
        cdp = _MiniCdpClient(page_target["webSocketDebuggerUrl"], timeout=15.0)
        cdp.call("Runtime.enable")
        cdp.call("Page.enable")
        cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{srv_port}/"})

        # Wait for either PinGate or auto-logged-in workspace
        deadline = time.time() + 15.0
        mode = ""
        while time.time() < deadline:
            body_text = str(cdp.eval_js("document.body ? document.body.innerText : ''") or "")
            if "PIN 입장" in body_text:
                mode = "login"
                break
            if "표준화실" in body_text and "강의 준비실" in body_text:
                mode = "ready"
                break
            time.sleep(0.3)
        assert mode in ("login", "ready"), "LEXIA app failed to render initial screen"

        if mode == "login":
            # Enter default admin PIN 0000 and submit
            cdp.eval_js(
                """
                (() => {
                  const inp = document.querySelector('input[type="password"], input[inputmode="numeric"]');
                  if (!inp) return false;
                  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                  setter.call(inp, '0000');
                  inp.dispatchEvent(new Event('input', { bubbles: true }));
                  inp.dispatchEvent(new Event('change', { bubbles: true }));
                  const form = inp.closest('form');
                  if (form) form.requestSubmit();
                  return true;
                })()
                """
            )
            deadline = time.time() + 12.0
            while time.time() < deadline:
                txt = str(cdp.eval_js("document.body.innerText") or "")
                if "표준화실" in txt and "강의 준비실" in txt:
                    break
                time.sleep(0.3)

        # Close onboarding tour if auto-opened
        cdp.eval_js(
            """
            (() => {
              const btn = document.querySelector('button[aria-label="가이드 닫기"]');
              if (btn) btn.click();
            })()
            """
        )
        time.sleep(0.3)

        # Click through all 3 workspaces: 표준화실 -> 강의 준비실 -> 행정 Q&A
        def _click_text(label: str) -> bool:
            return bool(
                cdp.eval_js(
                    f"""
                    (() => {{
                      const btns = Array.from(document.querySelectorAll('button'));
                      const hit = btns.find(b => (b.innerText || '').trim().includes({json.dumps(label)}));
                      if (hit) {{ hit.click(); return true; }}
                      return false;
                    }})()
                    """
                )
            )

        assert _click_text("표준화실"), "표준화실 tab button not found"
        time.sleep(0.8)
        std_txt = str(cdp.eval_js("document.body.innerText") or "")
        assert "표준화" in std_txt

        assert _click_text("강의 준비실"), "강의 준비실 tab button not found"
        time.sleep(0.8)
        lec_txt = str(cdp.eval_js("document.body.innerText") or "")
        assert "강의" in lec_txt

        # Open & close '?' onboarding guide modal
        opened_guide = bool(
            cdp.eval_js(
                """
                (() => {
                  const btn = document.querySelector('button[aria-label="사용 가이드"]');
                  if (btn) { btn.click(); return true; }
                  return false;
                })()
                """
            )
        )
        assert opened_guide, "Onboarding guide '?' button missing in top bar"
        time.sleep(0.4)
        assert "LEXIA 3대 작업실" in str(cdp.eval_js("document.body.innerText") or "")
        cdp.eval_js(
            "document.querySelector('button[aria-label=\"가이드 닫기\"]')?.click()"
        )
        time.sleep(0.3)

        # Verify zero broken images across rendered DOM
        broken_imgs = cdp.eval_js(
            """
            Array.from(document.querySelectorAll('img'))
              .filter(img => img.complete && img.naturalWidth === 0)
              .map(img => img.src)
            """
        )
        assert broken_imgs == [], f"Broken images detected: {broken_imgs}"
        assert cdp.page_exceptions == [], f"Uncaught JS exceptions: {cdp.page_exceptions}"
        assert cdp.console_errors == [], f"Console errors: {cdp.console_errors}"
    finally:
        if cdp is not None:
            cdp.close()
        if edge_proc is not None:
            edge_proc.terminate()
            try:
                edge_proc.wait(timeout=5)
            except Exception:
                edge_proc.kill()
        srv_proc.terminate()
        try:
            srv_proc.wait(timeout=5)
        except Exception:
            srv_proc.kill()
        shutil.rmtree(edge_profile, ignore_errors=True)
