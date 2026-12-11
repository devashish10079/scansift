"""Run the local ScanSift web app."""

import argparse
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock

import pymupdf

from demo import EXAMPLES, demo_pdf
from engine import Index, MAX_UPLOAD, extract_pdf, preview

PROJECT_DIR = Path(__file__).parent
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


@dataclass(frozen=True)
class Document:
    pdf: bytes
    index: Index


class Workspace:
    def __init__(self):
        self.documents = OrderedDict()
        self.lock = Lock()

    def get(self, key):
        with self.lock:
            document = self.documents.pop(key, None)
            if document is not None:
                self.documents[key] = document
            return document

    def add(self, key, pdf):
        document = self.get(key)
        if document is not None:
            return document
        document = Document(pdf, Index(extract_pdf(pdf)))
        with self.lock:
            self.documents[key] = document
            self.documents.move_to_end(key)
            while len(self.documents) > 6:
                self.documents.popitem(last=False)
        return document


class Handler(BaseHTTPRequestHandler):
    workspace = Workspace()

    def send_data(self, data, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, payload, status=200):
        self.send_data(json.dumps(payload).encode(), "application/json; charset=utf-8", status)

    def do_GET(self):
        # Reject alternate hostnames so browser access stays on the loopback origin.
        if not self.valid_host():
            self.send_json({"error": "Open this app through localhost."}, 403)
            return
        if self.path in ASSETS:
            filename, mime = ASSETS[self.path]
            self.send_data((PROJECT_DIR / filename).read_bytes(), mime + "; charset=utf-8")
            return
        match = re.fullmatch(r"/api/pages/(demo|[0-9a-f]{64})/([1-9][0-9]?)", self.path)
        if match:
            key, number = match.groups()
            document = self.workspace.get(key)
            if document is not None and int(number) <= len(document.index.modes):
                self.send_data(preview(document.pdf, int(number)), "image/png")
                return
        self.send_json({"error": "Page unavailable. Reopen the document if it was replaced."}, 404)

    def valid_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def read_body(self, limit):
        if self.headers.get("Transfer-Encoding"):
            raise ValueError("Send a request with a content length.")
        size = int(self.headers.get("Content-Length", "0"))
        if size < 0 or size > limit:
            raise ValueError("The request is too large.")
        return self.rfile.read(size)

    def do_POST(self):
        self.connection.settimeout(30)
        host = self.headers.get("Host")
        if (not self.valid_host() or self.headers.get("Origin") not in {None, f"http://{host}"}
                or self.headers.get("X-ScanSift") != "1"):
            self.send_json({"error": "Open this app through localhost."}, 403)
            return
        try:
            if self.path == "/api/demo":
                key = "demo"
                document = self.workspace.get(key) or self.workspace.add(key, demo_pdf())
                name = "Northline Studio Handbook.pdf"
                examples = EXAMPLES
            elif self.path == "/api/documents":
                if self.headers.get_content_type() != "application/pdf":
                    raise ValueError("Choose a PDF file.")
                pdf = self.read_body(MAX_UPLOAD)
                if b"%PDF-" not in pdf[:1024]:
                    raise ValueError("Choose a valid PDF file.")
                key = sha256(pdf).hexdigest()
                document = self.workspace.add(key, pdf)
                name = "Uploaded PDF"
                examples = []
            elif self.path == "/api/ask":
                payload = json.loads(self.read_body(8192))
                if not isinstance(payload, dict):
                    raise ValueError("Send an object with a document and question.")
                key = payload.get("document")
                question = payload.get("question")
                mode = payload.get("mode", "hybrid")
                if not isinstance(question, str) or not 1 <= len(question.strip()) <= 500:
                    raise ValueError("Enter a question of 1 to 500 characters.")
                if mode not in ("keyword", "hybrid"):
                    raise ValueError("Choose keyword or hybrid retrieval.")
                document = self.workspace.get(key) if isinstance(key, str) else None
                if document is None:
                    self.send_json({"error": "Reopen the document before asking a question."}, 404)
                else:
                    self.send_json(document.index.answer(question, mode))
                return
            else:
                self.send_json({"error": "Unknown endpoint."}, 404)
                return
            self.send_json({"id": key, "name": name, "pages": document.index.modes,
                            "passages": len(document.index.passages), "examples": examples})
        except pymupdf.FileDataError:
            self.send_json({"error": "The PDF could not be opened."}, 400)
        except (ValueError, TimeoutError) as error:
            self.send_json({"error": str(error)}, 400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"ScanSift is running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
