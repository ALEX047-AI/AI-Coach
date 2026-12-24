"""Открывает собранную веб-версию на этом компьютере. Нужен только Python 3, другие устройства доступа не получают.

python serve.py [ПАПКА]
"""

from __future__ import annotations

import sys
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8765


class Handler(SimpleHTTPRequestHandler):
    # В Windows типы берутся из реестра и бывают неверными, а модули и WASM требуют точных.
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".css": "text/css",
        ".wasm": "application/wasm",
        ".svg": "image/svg+xml",
        ".webmanifest": "application/manifest+json",
    }

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    address = f"http://localhost:{PORT}/"
    with ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(folder))) as server:
        print(f"AI-Coach: {address}\nЧтобы закончить, закройте это окно.")
        webbrowser.open(address)
        server.serve_forever()


if __name__ == "__main__":
    main()
