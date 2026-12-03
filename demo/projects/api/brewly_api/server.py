import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import orders
from .menu import MENU


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, payload: object) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/menu":
            self._send(200, [asdict(drink) for drink in MENU])
        elif self.path.startswith("/orders/"):
            order = orders.ORDERS.get(int(self.path.rsplit("/", 1)[1]))
            self._send(200, asdict(order)) if order else self._send(
                404, {"error": "not found"}
            )
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/orders":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            order = orders.place(json.loads(self.rfile.read(length))["items"])
        except (ValueError, KeyError) as error:
            self._send(400, {"error": str(error)})
            return
        self._send(201, asdict(order))


def serve(port: int = 8000) -> None:
    print("Starting api server", flush=True)
    print(f"Brewly API on http://localhost:{port}", flush=True)
    ThreadingHTTPServer(("", port), Handler).serve_forever()
