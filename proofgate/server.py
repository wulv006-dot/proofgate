"""Interactive ProofGate Web Playground server (pure Python stdlib)."""
from __future__ import annotations

import json
import mimetypes
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from proofgate.core import ProofLedger, TIERS

WEB_DIR = Path(__file__).resolve().parent / "web"


def create_server(host: str = "127.0.0.1", port: int = 8765, db_path: Path | None = None) -> ThreadingHTTPServer:
    ledger = ProofLedger(db_path or (Path(tempfile.gettempdir()) / "proofgate-playground.sqlite"))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, obj: Any) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            ln = int(self.headers.get("Content-Length") or "0")
            return json.loads(self.rfile.read(ln).decode("utf-8")) if ln > 0 else {}

        def do_GET(self) -> None:
            p = urlparse(self.path).path
            if p == "/api/health":
                return self._send_json(200, {"ok": True, "service": "proofgate", "tiers": TIERS})
            if p == "/api/gates":
                return self._send_json(200, {"gates": ledger.list_gates()})
            rel = "index.html" if p in ("/", "/index.html") else p.lstrip("/")
            fp = (WEB_DIR / rel).resolve()
            if not str(fp).startswith(str(WEB_DIR.resolve())) or not fp.is_file():
                return self._send_json(404, {"error": "not_found"})
            ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
            if ctype.startswith("text/") or fp.suffix in (".js", ".css", ".html"):
                ctype += "; charset=utf-8"
            raw = fp.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            p = urlparse(self.path).path
            try:
                body = self._read_json()
            except Exception as e:
                return self._send_json(400, {"error": str(e)})
            try:
                if p == "/api/gate/create":
                    return self._send_json(201, ledger.create_gate(body["release_id"], body.get("target_tier", "T5"), body.get("title", ""), reset=bool(body.get("reset", True))))
                if p == "/api/gate/attest":
                    return self._send_json(200, ledger.attest_gate(body["release_id"], body["tier"], body.get("evidence", ""), body.get("actor", "demo")))
                if p == "/api/gate/verify":
                    return self._send_json(200, ledger.verify_gate(body["release_id"], check_files=True))
                if p == "/api/receipt/check":
                    return self._send_json(200, ledger.check_receipt(body["operation_id"], body.get("target_hash", "h1")))
                if p == "/api/receipt/record":
                    return self._send_json(200, ledger.record_receipt(body["operation_id"], body.get("target_hash", "h1"), body["status"], body.get("detail", "")))
                if p == "/api/review/init":
                    return self._send_json(201, ledger.init_review(body["review_id"], body["reviewers"], body.get("brief", "brief"), body.get("title", "")))
                if p == "/api/review/submit":
                    return self._send_json(200, ledger.submit_review(body["review_id"], body["reviewer"], body["content"]))
                if p == "/api/review/converge":
                    return self._send_json(200, ledger.converge_review(body["review_id"]))
            except PermissionError as e:
                return self._send_json(409, {"error": str(e), "blocked": True})
            except Exception as e:
                return self._send_json(400, {"error": str(e)})
            return self._send_json(404, {"error": "not_found"})

    return ThreadingHTTPServer((host, port), Handler)
