"""Chạy trên Render free: web nhỏ giữ service sống + bot Discord.

UptimeRobot ping HEAD/GET / mỗi 5 phút để Render không ngủ.
"""
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Client health-check (UptimeRobot/Pika) ngắt kết nối giữa chừng là bình
# thường; socketserver mặc định in cả traceback làm console tưởng bot lỗi.
_DISCONNECT_ERRORS = (ConnectionResetError, BrokenPipeError,
                      ConnectionAbortedError)


class HealthHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], _DISCONNECT_ERRORS):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    def _reply(self, head_only=False):
        body = b"Inky dang chay"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def do_GET(self):
        self._reply()

    def do_HEAD(self):
        self._reply(head_only=True)

    def log_message(self, *_args):
        pass


def serve_web():
    port = int(os.environ.get("PORT", "10000"))
    HealthHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    threading.Thread(target=serve_web, daemon=True).start()
    from inky.bot import main
    main()
