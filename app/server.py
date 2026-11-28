"""Local-only HTTP server and REST API for the DSA Atelier Workbench."""

from __future__ import annotations

import argparse
import json
import mimetypes
import signal
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import unquote, urlsplit

# Ensure `from app...` works both when invoked directly and via package import
_APP_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _APP_DIR.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from app.math_renderer import render_markdown_with_math
from app.storage import DSAStore


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB
STATIC_DIR = _APP_DIR / "static"
PDF_FILENAME = "DSA_Master_Log.pdf"

mimetypes.add_type("text/css; charset=utf-8", ".css")
mimetypes.add_type("application/javascript; charset=utf-8", ".js")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/json; charset=utf-8", ".json")


class _DSAServerContext:
    """Shared server state holding store, PDF path, and PDF build lock."""

    def __init__(self, base_dir: Path, static_dir: Path = STATIC_DIR) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.static_dir = Path(static_dir).resolve()
        self.data_path = self.base_dir / "data" / "dsa_logs.json"
        self.backups_dir = self.base_dir / "data" / "backups"
        self.pdf_path = self.base_dir / PDF_FILENAME
        self.store = DSAStore(data_path=self.data_path, backups_dir=self.backups_dir)
        self.pdf_lock = threading.Lock()

    def get_state(self) -> Dict[str, Any]:
        return self.store.get_state(pdf_path=self.pdf_path)

    def rebuild_pdf(self) -> Tuple[Dict[str, Any], int]:
        """Rebuild the master PDF atomically under lock and return (state, build_ms)."""
        from app import pdf_generator  # Lazy import so backend can start independently

        with self.pdf_lock:
            state_before = self.store.get_state(pdf_path=self.pdf_path)
            started = time.perf_counter()
            result = pdf_generator.build_pdf(state_before, self.pdf_path)
            elapsed_ms = int(round((time.perf_counter() - started) * 1000))
            if isinstance(result, dict) and isinstance(result.get("duration_ms"), int):
                build_ms = result["duration_ms"]
            else:
                build_ms = elapsed_ms
            fresh_state = self.store.get_state(pdf_path=self.pdf_path)
            return fresh_state, build_ms

    def ensure_pdf_exists(self) -> None:
        if not self.pdf_path.exists():
            self.rebuild_pdf()


class DSAThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        ctx: _DSAServerContext,
    ) -> None:
        self.ctx = ctx
        super().__init__(server_address, DSARequestHandler)


class DSARequestHandler(BaseHTTPRequestHandler):
    server: DSAThreadingHTTPServer  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Clean concise stderr log without clutter
        sys.stderr.write(
            f"[dsa-server] {self.address_string()} - {format % args}\n"
        )

    # ---------- Helpers ----------

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: Optional[Dict[str, str]] = None,
        head_only: bool = False,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for key, val in extra_headers.items():
                self.send_header(key, val)
        self.end_headers()
        self.close_connection = True
        if not head_only and body:
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            status,
            body,
            "application/json; charset=utf-8",
            extra_headers={"Cache-Control": "no-store"},
        )

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _read_json_body(self) -> Optional[Dict[str, Any]]:
        content_length_raw = self.headers.get("Content-Length")
        if content_length_raw is None:
            self._send_error_json(
                HTTPStatus.LENGTH_REQUIRED, "Content-Length header is required"
            )
            return None
        try:
            content_length = int(content_length_raw)
        except ValueError:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Invalid Content-Length")
            return None
        if content_length < 0:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Invalid Content-Length")
            return None
        if content_length > MAX_BODY_BYTES:
            self._send_error_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"Request body exceeds maximum size of {MAX_BODY_BYTES} bytes",
            )
            return None

        raw = self.rfile.read(content_length) if content_length > 0 else b"{}"
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, f"Invalid JSON: {exc}")
            return None

        if not isinstance(parsed, dict):
            self._send_error_json(
                HTTPStatus.BAD_REQUEST, "Request body must be a JSON object"
            )
            return None
        return parsed

    def _serve_file(
        self,
        file_path: Path,
        content_type: Optional[str] = None,
        cache_control: str = "no-cache",
        extra_headers: Optional[Dict[str, str]] = None,
        head_only: bool = False,
    ) -> None:
        if not file_path.exists() or not file_path.is_file():
            self._send_error_json(HTTPStatus.NOT_FOUND, "Resource not found")
            return

        if content_type is None:
            guessed, _ = mimetypes.guess_type(str(file_path))
            if guessed:
                if guessed.startswith("text/") and "charset" not in guessed:
                    content_type = f"{guessed}; charset=utf-8"
                else:
                    content_type = guessed
            else:
                content_type = "application/octet-stream"

        data = file_path.read_bytes()
        headers = {"Cache-Control": cache_control}
        if extra_headers:
            headers.update(extra_headers)
        self._send_bytes(
            HTTPStatus.OK,
            data,
            content_type,
            extra_headers=headers,
            head_only=head_only,
        )

    def _serve_static(self, rel_path: str, head_only: bool = False) -> None:
        clean_rel = unquote(rel_path).lstrip("/")
        if not clean_rel or "\x00" in clean_rel:
            self._send_error_json(HTTPStatus.NOT_FOUND, "Static asset not found")
            return
        static_root = self.server.ctx.static_dir
        try:
            candidate = (static_root / clean_rel).resolve()
        except OSError:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Invalid path")
            return

        if not candidate.is_relative_to(static_root) or not candidate.is_file():
            self._send_error_json(HTTPStatus.NOT_FOUND, "Static asset not found")
            return

        self._serve_file(candidate, cache_control="no-cache", head_only=head_only)

    def _serve_pdf(self, head_only: bool = False) -> None:
        ctx = self.server.ctx
        try:
            ctx.ensure_pdf_exists()
        except Exception as exc:
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                f"Failed to generate PDF: {exc}",
            )
            return

        self._serve_file(
            ctx.pdf_path,
            content_type="application/pdf",
            cache_control="no-store",
            extra_headers={
                "Content-Disposition": f'inline; filename="{PDF_FILENAME}"',
            },
            head_only=head_only,
        )

    # ---------- HTTP Verbs ----------

    def do_HEAD(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            self._serve_file(
                self.server.ctx.static_dir / "index.html",
                content_type="text/html; charset=utf-8",
                head_only=True,
            )
        elif path.startswith("/static/"):
            self._serve_static(path[len("/static/") :], head_only=True)
        elif path == f"/pdf/{PDF_FILENAME}":
            self._serve_pdf(head_only=True)
        else:
            self._send_error_json(HTTPStatus.NOT_FOUND, "Not found")

    def do_GET(self) -> None:
        path = urlsplit(self.path).path

        if path == "/":
            self._serve_file(
                self.server.ctx.static_dir / "index.html",
                content_type="text/html; charset=utf-8",
            )
            return

        if path.startswith("/static/"):
            self._serve_static(path[len("/static/") :])
            return

        if path == "/api/state":
            try:
                state = self.server.ctx.get_state()
                self._send_json(HTTPStatus.OK, state)
            except Exception as exc:
                self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if path == f"/pdf/{PDF_FILENAME}":
            self._serve_pdf()
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        ctx = self.server.ctx

        if path == "/api/problems":
            payload = self._read_json_body()
            if payload is None:
                return
            try:
                problem = ctx.store.add_problem(payload)
            except ValueError as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
                return
            except Exception as exc:
                self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

            try:
                state, build_ms = ctx.rebuild_pdf()
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    f"Problem saved, but PDF rebuild failed: {exc}",
                )
                return

            self._send_json(
                HTTPStatus.CREATED,
                {"problem": problem, "state": state, "build_ms": build_ms},
            )
            return

        if path == "/api/topics":
            payload = self._read_json_body()
            if payload is None:
                return
            try:
                topic = ctx.store.add_topic(payload.get("name", ""))
            except ValueError as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
                return
            except Exception as exc:
                self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

            try:
                state, build_ms = ctx.rebuild_pdf()
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    f"Topic saved, but PDF rebuild failed: {exc}",
                )
                return

            self._send_json(
                HTTPStatus.CREATED,
                {"topic": topic, "state": state, "build_ms": build_ms},
            )
            return

        if path == "/api/preview-md":
            payload = self._read_json_body()
            if payload is None:
                return
            md_text = payload.get("markdown", "")
            if md_text is None:
                md_text = ""
            if not isinstance(md_text, str):
                self._send_error_json(
                    HTTPStatus.BAD_REQUEST, "markdown field must be a string"
                )
                return
            try:
                rendered = render_markdown_with_math(md_text)
                self._send_json(HTTPStatus.OK, {"html": rendered})
            except Exception as exc:
                self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if path == "/api/pdf/rebuild":
            try:
                state, build_ms = ctx.rebuild_pdf()
                self._send_json(
                    HTTPStatus.OK,
                    {"state": state, "build_ms": build_ms},
                )
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    f"PDF rebuild failed: {exc}",
                )
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")

    def do_PUT(self) -> None:
        path = urlsplit(self.path).path
        ctx = self.server.ctx

        if path.startswith("/api/problems/"):
            problem_id = unquote(path[len("/api/problems/") :]).strip("/")
            if not problem_id or "/" in problem_id:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "Invalid problem ID")
                return

            payload = self._read_json_body()
            if payload is None:
                return
            try:
                problem = ctx.store.update_problem(problem_id, payload)
            except KeyError as exc:
                self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
                return
            except ValueError as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
                return
            except Exception as exc:
                self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

            try:
                state, build_ms = ctx.rebuild_pdf()
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    f"Problem updated, but PDF rebuild failed: {exc}",
                )
                return

            self._send_json(
                HTTPStatus.OK,
                {"problem": problem, "state": state, "build_ms": build_ms},
            )
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")

    def do_DELETE(self) -> None:
        path = urlsplit(self.path).path
        ctx = self.server.ctx

        if path.startswith("/api/problems/"):
            problem_id = unquote(path[len("/api/problems/") :]).strip("/")
            if not problem_id or "/" in problem_id:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "Invalid problem ID")
                return

            try:
                ctx.store.delete_problem(problem_id)
            except KeyError as exc:
                self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
                return
            except Exception as exc:
                self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

            try:
                state, build_ms = ctx.rebuild_pdf()
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    f"Problem deleted, but PDF rebuild failed: {exc}",
                )
                return

            self._send_json(
                HTTPStatus.OK,
                {"deleted_id": problem_id, "state": state, "build_ms": build_ms},
            )
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    base_dir: str | Path | None = None,
) -> DSAThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer bound to loopback."""
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("Server must bind strictly to 127.0.0.1")
    resolved_base = Path(base_dir).resolve() if base_dir is not None else _REPO_ROOT
    ctx = _DSAServerContext(base_dir=resolved_base, static_dir=STATIC_DIR)
    ctx.store.ensure_initialized()
    return DSAThreadingHTTPServer((host, int(port)), ctx)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the local DSA Atelier Workbench HTTP server."
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Loopback port to bind on 127.0.0.1 (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--base-dir",
        type=str,
        default=str(_REPO_ROOT),
        help="Base directory for data/dsa_logs.json and DSA_Master_Log.pdf",
    )
    args = parser.parse_args(argv)

    server = create_server(host=DEFAULT_HOST, port=args.port, base_dir=args.base_dir)
    ctx = server.ctx

    # Ensure clean JSON and initial 17-page PDF exist at startup
    ctx.store.ensure_initialized()
    if not ctx.pdf_path.exists():
        try:
            state, build_ms = ctx.rebuild_pdf()
            pages = state["pdf"]["page_count"]
            sys.stderr.write(
                f"[dsa-server] Initialized {ctx.pdf_path.name} ({pages} pages, {build_ms}ms)\n"
            )
        except Exception as exc:
            sys.stderr.write(
                f"[dsa-server] Warning: initial PDF build deferred ({exc})\n"
            )

    def _handle_sigterm(signum: int, frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    actual_host, actual_port = server.server_address[:2]
    sys.stderr.write(
        f"[dsa-server] Serving DSA Atelier Workbench at http://{actual_host}:{actual_port}\n"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
