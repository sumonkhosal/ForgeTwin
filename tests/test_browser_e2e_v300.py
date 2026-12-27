"""Headless browser E2E acceptance suite (Chromium/Edge CDP or Playwright) for ForgeTwin 3.0.0."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from urllib.request import urlopen

from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

CHROME_CANDIDATES = [
    os.environ.get("FORGETWIN_BROWSER_BIN", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
]


def _find_browser() -> str | None:
    for cand in CHROME_CANDIDATES:
        if cand and Path(cand).exists():
            return cand
    for name in ("google-chrome", "chromium", "chromium-browser", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    return None


class _CDPSession:
    """Minimal pure-stdlib Chrome DevTools Protocol WebSocket client."""

    def __init__(self, ws_url: str, timeout: float = 15.0):
        rest = ws_url.split("ws://", 1)[1]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        _, leftover = buf.split(b"\r\n\r\n", 1)
        self.rx = bytearray(leftover)
        self.seq = 0
        self.exceptions: list[str] = []
        self.call("Runtime.enable")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass

    def _send_text(self, txt: str) -> None:
        payload = txt.encode("utf-8")
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        n = len(payload)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", n))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", n))
        hdr.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(hdr) + masked)

    def _recv_frame(self) -> dict:
        while True:
            while len(self.rx) < 2:
                self.rx.extend(self.sock.recv(65536))
            opcode = self.rx[0] & 0x0F
            ln = self.rx[1] & 0x7F
            idx = 2
            if ln == 126:
                while len(self.rx) < 4:
                    self.rx.extend(self.sock.recv(65536))
                ln = struct.unpack("!H", self.rx[2:4])[0]
                idx = 4
            elif ln == 127:
                while len(self.rx) < 10:
                    self.rx.extend(self.sock.recv(65536))
                ln = struct.unpack("!Q", self.rx[2:10])[0]
                idx = 10
            while len(self.rx) < idx + ln:
                self.rx.extend(self.sock.recv(65536))
            payload = bytes(self.rx[idx : idx + ln])
            del self.rx[: idx + ln]
            if opcode == 0x8:
                raise RuntimeError("CDP WebSocket closed")
            if opcode == 0x9:  # ping
                continue
            return json.loads(payload.decode("utf-8"))

    def call(self, method: str, params: dict | None = None) -> dict:
        self.seq += 1
        cid = self.seq
        self._send_text(json.dumps({"id": cid, "method": method, "params": params or {}}))
        while True:
            msg = self._recv_frame()
            if msg.get("method") == "Runtime.exceptionThrown":
                details = msg.get("params", {}).get("exceptionDetails", {})
                self.exceptions.append(details.get("text", "Uncaught JS exception"))
            if msg.get("id") == cid:
                return msg

    def eval(self, expression: str):
        res = self.call(
            "Runtime.evaluate",
            {"expression": expression, "awaitPromise": True, "returnByValue": True},
        )
        if "exceptionDetails" in res.get("result", {}):
            raise AssertionError(f"JS exception during eval: {res}")
        return res.get("result", {}).get("result", {}).get("value")

    def wait_until(self, js_predicate: str, timeout: float = 12.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.eval(f"Boolean({js_predicate})"):
                return
            time.sleep(0.15)
        raise TimeoutError(f"Condition timed out after {timeout}s: {js_predicate}")


class HeadlessBrowserE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser_bin = _find_browser()
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.rt = Runtime(str(Path(cls.tmp.name) / "e2e.sqlite3"), auto_start=False)
        cls.server = TwinHTTPServer(("127.0.0.1", 0), cls.rt, None)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=4)
        cls.rt.close()
        cls.tmp.cleanup()

    def _open_cdp(self, url: str):
        assert self.browser_bin is not None
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        cdp_port = s.getsockname()[1]
        s.close()
        prof = Path(self.tmp.name) / f"prof_{cdp_port}"
        prof.mkdir(exist_ok=True)
        cmd = [
            self.browser_bin,
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={prof}",
            "--headless=new",
            "--no-first-run",
            "--disable-gpu-sandbox",
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--no-sandbox",
            url,
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws_url = None
        for _ in range(50):
            try:
                pages = json.loads(urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=2).read())
                page = next((t for t in pages if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.15)
        if not ws_url:
            proc.kill()
            raise RuntimeError("Headless browser failed to expose CDP debugger URL")
        cdp = _CDPSession(ws_url)
        return proc, cdp

    def test_cam_interlock_gate_e2e_in_browser(self):
        if not self.browser_bin:
            self.skipTest("No Chromium/Edge binary available for headless CDP test")
        proc, cdp = self._open_cdp(self.base + "/manufacturing")
        try:
            cdp.wait_until("document.getElementById('saveNC') && (document.getElementById('gcode')?.textContent || '').includes('M30')")
            # Clicking Export Gated .ngc with safety checkboxes unchecked must be rejected (HTTP 422)
            cdp.eval("document.getElementById('saveNC').click()")
            cdp.wait_until("(document.getElementById('camInterlockStatus')?.textContent || '').startsWith('BLOCKED:')")
            blocked_msg = cdp.eval("document.getElementById('camInterlockStatus').textContent")
            self.assertIn("BLOCKED:", blocked_msg)

            # Confirm collision & feed/speed checks and unlock post-processor -> UNLOCKED + SHA digest
            cdp.eval(
                "document.getElementById('nxInterlockCollision').checked = true;"
                "document.getElementById('nxInterlockFeed').checked = true;"
                "document.getElementById('nxUnlockPost').checked = true;"
                "document.getElementById('saveNC').click();"
            )
            cdp.wait_until("(document.getElementById('camInterlockStatus')?.textContent || '').startsWith('UNLOCKED')")
            unlocked_msg = cdp.eval("document.getElementById('camInterlockStatus').textContent")
            self.assertIn("Digest", unlocked_msg)
            self.assertEqual(cdp.exceptions, [])
        finally:
            cdp.close()
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

    def test_robot_workcell_webgl_and_controller_gate_e2e(self):
        if not self.browser_bin:
            self.skipTest("No Chromium/Edge binary available for headless CDP test")
        proc, cdp = self._open_cdp(self.base + "/robot-workcell")
        try:
            cdp.wait_until("document.getElementById('exportControllerBtn') && document.getElementById('graphicsStatus')?.textContent === 'ACTIVE' && Number(document.getElementById('nodeCount')?.textContent || '0') > 0")
            # Attempting controller export before Validate must be blocked via HTTP 422 gate
            cdp.eval("document.getElementById('exportControllerBtn').click()")
            cdp.wait_until("(document.getElementById('statusText')?.textContent || '').includes('Controller export blocked')")

            # Validate station and export controller -> unlocked
            cdp.eval("document.getElementById('validateBtn').click()")
            cdp.wait_until("(document.getElementById('ribbonState')?.textContent || '').includes('REQUIRES_REVIEW')")
            cdp.eval("document.getElementById('exportControllerBtn').click()")
            cdp.wait_until("(document.getElementById('statusText')?.textContent || '').includes('Controller export unlocked')")
            self.assertEqual(cdp.exceptions, [])
        finally:
            cdp.close()
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

    def test_universal_builder_loads_cleanly_with_zero_js_errors(self):
        if not self.browser_bin:
            self.skipTest("No Chromium/Edge binary available for headless CDP test")
        proc, cdp = self._open_cdp(self.base + "/project-builder")
        try:
            cdp.wait_until("document.getElementById('status')?.textContent.includes('Ready.')")
            cdp.eval("document.getElementById('perspectiveMode').click()")
            has_canvas = cdp.eval("(() => { const c = document.getElementById('perspectiveScene') || document.getElementById('scene'); return Boolean(c && c.width > 0); })()")
            self.assertTrue(has_canvas)
            self.assertEqual(cdp.exceptions, [])
        finally:
            cdp.close()
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    unittest.main()
