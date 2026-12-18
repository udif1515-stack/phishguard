"""PhishGuard Linux server settings. The Windows entry point remains run.py."""

import os


def _positive_int(name, default):
    value = os.getenv(name, str(default))
    if not value.isascii() or not value.isdecimal() or int(value) < 1:
        raise ValueError(f"{name} must be a positive integer.")
    return int(value)


_port = _positive_int("PORT", 8000)
if _port > 65535:
    raise ValueError("PORT must not exceed 65535.")

bind = f"0.0.0.0:{_port}"
workers = _positive_int("GUNICORN_WORKERS", 2)
preload_app = False
# The container user has no writable home and needs no management socket.
control_socket_disable = True
accesslog = "-"
errorlog = "-"
# Do not include the request line, path, query string, headers or authenticated user.
access_log_format = "%(t)s pid=%(p)s status=%(s)s bytes=%(B)s duration_us=%(D)s"


def _safe_error(record):
    # Gunicorn can include the URI or a rejected header in request errors.
    if record.exc_info or str(record.msg).startswith(("Invalid request", "Error handling request")):
        record.msg = "Gunicorn exception" if record.exc_info else "Invalid HTTP request"
        record.args = ()
        record.exc_info = record.exc_text = record.stack_info = None
    return True


def on_starting(server):
    server.log.error_log.addFilter(_safe_error)
