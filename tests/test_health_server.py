"""Health-check HTTP: client ngắt kết nối không in traceback rác,
lỗi thật vẫn log."""
import io
import socket
import sys
import threading
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import Handler, HealthHTTPServer


def _handle_error_output(exc):
    server = HealthHTTPServer(("127.0.0.1", 0), Handler)
    try:
        out = io.StringIO()
        try:
            raise exc
        except type(exc):
            with redirect_stderr(out):
                server.handle_error(None, ("127.0.0.1", 12345))
        return out.getvalue()
    finally:
        server.server_close()


def test_disconnect_errors_are_silent():
    for exc in (ConnectionResetError("reset"), BrokenPipeError("pipe"),
                ConnectionAbortedError("aborted")):
        assert _handle_error_output(exc) == ""


def test_real_errors_still_log():
    out = _handle_error_output(ValueError("loi that"))
    assert "ValueError" in out and "loi that" in out


def test_health_server_replies_and_survives_abrupt_disconnect():
    server = HealthHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        # Client kết nối rồi ngắt ngay, kể cả gửi dở request.
        for payload in (b"", b"GET / HTTP/1.1\r\nHost: x"):
            sock = socket.create_connection(("127.0.0.1", port), timeout=5)
            if payload:
                sock.sendall(payload)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                            (1).to_bytes(4, "little") + (0).to_bytes(4, "little"))
            sock.close()
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/", timeout=5) as resp:
            assert resp.status == 200
            assert resp.read() == b"Inky dang chay"
    finally:
        server.shutdown()
        server.server_close()
