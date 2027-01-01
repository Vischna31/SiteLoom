"""Локальный HTTP-стенд для проверки загрузчика без выхода в интернет."""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockStand:
    def __init__(self, routes: dict):
        self.routes = routes
        self.httpd = None
        self.thread = None
        self.port = 0

    def start(self):
        routes = self.routes

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                spec = routes.get(self.path) or routes.get("*") or {"status": 404, "body": b"missing"}
                status = spec.get("status", 200)
                body = spec.get("body", b"")
                headers = spec.get("headers") or {}
                self.send_response(status)
                if spec.get("chunked"):
                    self.send_header("Transfer-Encoding", "chunked")
                    self.send_header("Content-Type", spec.get("content_type", "text/plain"))
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.end_headers()
                    view = memoryview(body)
                    step = spec.get("chunk_size", 1024)
                    for i in range(0, len(body), step):
                        chunk = view[i : i + step]
                        self.wfile.write(f"{len(chunk):X}\r\n".encode("ascii"))
                        self.wfile.write(chunk)
                        self.wfile.write(b"\r\n")
                    self.wfile.write(b"0\r\n\r\n")
                    return
                self.send_header("Content-Type", spec.get("content_type", "text/plain"))
                if not spec.get("omit_length"):
                    self.send_header("Content-Length", str(len(body)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()

    def connector(self, host, port, pinned):
        sock = socket.create_connection(("127.0.0.1", self.port), 5)
        return sock
