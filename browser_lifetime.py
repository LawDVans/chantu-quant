"""Stop this loopback server after its last browser document disconnects."""
import base64
import binascii
import hashlib
import re
import threading
import time
from http.server import ThreadingHTTPServer

# A dedicated connection is not throttled by background-tab timer policies.
# Each navigation creates a new socket, including a return from the back/forward cache.
SCRIPT = b"""(() => {
  let socket, retry, failures = 0, active = true;
  function connect() {
    if (!active || socket) return;
    const current = socket = new WebSocket('ws://' + location.host + '/_page');
    current.onopen = () => { failures = 0; };
    current.onclose = () => {
      if (socket !== current) return;
      socket = null;
      if (active && ++failures <= 4) retry = setTimeout(connect, 350);
    };
  }
  addEventListener('pagehide', () => {
    active = false;
    clearTimeout(retry);
    const previous = socket;
    socket = null;
    if (previous) previous.close();
  });
  addEventListener('pageshow', () => { active = true; failures = 0; connect(); });
  connect();
})();"""


def with_tracker(html):
    """Include the client only in served HTML; keep on-disk reports unchanged."""
    head = re.search(rb"<head\b[^>]*>", html, re.I) or re.search(rb"<html\b[^>]*>", html, re.I)
    offset = head.end() if head else 0
    return html[:offset] + b'<script src="/_page.js"></script>' + html[offset:]


class BrowserServer(ThreadingHTTPServer):
    grace = 2.0

    def __init__(self, *args, **kwargs):
        self._lock = threading.Lock()
        self._pages = 0
        self._deadline = None
        super().__init__(*args, **kwargs)

    def busy(self):
        return False

    def service_actions(self):
        # No deadline until a real page has connected. CLI and startup probes
        # alone must not cause an exit. shutdown() needs a different thread.
        with self._lock:
            if self._deadline is not None and time.monotonic() >= self._deadline and not self.busy():
                self._deadline = None
                threading.Thread(target=self.shutdown, daemon=True).start()

    def track(self, handler):
        """RFC 6455 opening handshake for an idle, same-origin socket (no app data)."""
        headers = handler.headers
        host = headers.get("Host")
        key = headers.get("Sec-WebSocket-Key", "")
        try:
            valid_key = len(base64.b64decode(key, validate=True)) == 16
        except (ValueError, binascii.Error):
            valid_key = False
        if not (host in {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}
                and headers.get("Origin") == "http://" + host
                and headers.get("Upgrade", "").lower() == "websocket"
                and "upgrade" in (v.strip().lower() for v in headers.get("Connection", "").split(","))
                and headers.get("Sec-WebSocket-Version") == "13" and valid_key):
            handler.send_error(403)
            return
        accept = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        handler.protocol_version = "HTTP/1.1"
        handler.close_connection = True
        handler.send_response(101)
        handler.send_header("Upgrade", "websocket")
        handler.send_header("Connection", "Upgrade")
        handler.send_header("Sec-WebSocket-Accept", base64.b64encode(accept).decode("ascii"))
        handler.end_headers()
        with self._lock:
            self._pages += 1
            self._deadline = None
        try:
            while True:
                header = handler.rfile.read(2)
                if len(header) != 2:
                    break
                opcode, size = header
                # A page never sends application data. Only accept small
                # masked control frames, echoing close and answering ping.
                if opcode not in (0x88, 0x89, 0x8a) or not 128 <= size <= 253:
                    break
                mask = handler.rfile.read(4)
                payload = handler.rfile.read(size - 128)
                if len(mask) != 4 or len(payload) != size - 128:
                    break
                if opcode != 0x8a:
                    data = bytes(v ^ mask[i % 4] for i, v in enumerate(payload))
                    handler.wfile.write(bytes((0x88 if opcode == 0x88 else 0x8a, len(data))) + data)
                if opcode == 0x88:
                    break
        except OSError:
            pass
        finally:
            with self._lock:
                self._pages -= 1
                if self._pages == 0:
                    self._deadline = time.monotonic() + self.grace
