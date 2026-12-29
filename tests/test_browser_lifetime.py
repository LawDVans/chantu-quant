"""Exercise the local page connection with real HTTP and TCP, no external data."""
import http.client
import socket
import threading
import time
import unittest
from unittest.mock import patch

import app
import ashare
from browser_lifetime import with_tracker


class BrowserLifetime(unittest.TestCase):
    def setUp(self):
        server = self.server = app.LocalServer(("127.0.0.1", 0), app.Handler)
        server.grace = 0.25
        self.host = f"127.0.0.1:{server.server_port}"
        self.thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        self.thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def open_page(self, origin=None):
        sock = socket.create_connection(self.server.server_address, timeout=2)
        self.addCleanup(sock.close)
        sock.sendall((
            f"GET /_page HTTP/1.1\r\nHost: {self.host}\r\n"
            f"Origin: {origin or 'http://' + self.host}\r\n"
            "Upgrade: websocket\r\nConnection: keep-alive, Upgrade\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n"
        ).encode("ascii"))
        with http.client.HTTPResponse(sock) as response:
            response.begin()
            self.assertEqual(response.status, 403 if origin else 101)
            if not origin:
                self.assertEqual(response.getheader("Sec-WebSocket-Accept"),
                                 "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
        return sock

    def test_page_script_and_cross_origin_rejection(self):
        self.open_page("http://example.invalid").close()
        for path in ("/", "/lab.html", "/period.html", "/_page.js", "/api/instance"):
            conn = http.client.HTTPConnection(self.host, timeout=2)
            try:
                conn.request("GET", path)
                res = conn.getresponse()
                self.assertEqual(res.status, 200)
                self.assertEqual(res.read().count(b'<script src="/_page.js"></script>'),
                                 int(path == "/" or path.endswith(".html")))
            finally:
                conn.close()
        self.assertIn(b'/_page.js', with_tracker(b'<!doctype html><html lang="zh"><meta charset="utf-8">'))
        self.thread.join(0.4)
        self.assertTrue(self.thread.is_alive())

    def test_close_only_after_last_page(self):
        a, b = self.open_page(), self.open_page()
        a.close()
        self.thread.join(0.4)
        self.assertTrue(self.thread.is_alive())
        b.sendall(b"\x88\x80abcd")
        self.assertEqual(b.recv(2), b"\x88\x00")
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())

    def test_reload_cancels_shutdown(self):
        self.open_page().close()
        time.sleep(0.05)
        current = self.open_page()
        self.thread.join(0.4)
        self.assertTrue(self.thread.is_alive())
        current.close()
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())

    def test_history_sync_finishes_before_shutdown(self):
        with patch.dict(ashare._job, running=True):
            self.open_page().close()
            self.thread.join(0.4)
            self.assertTrue(self.thread.is_alive())
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())
