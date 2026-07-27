"""Serve the local workflow and open its fixed training folder in Explorer."""

from __future__ import annotations

import json
import subprocess
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
TRAINING_FOLDER = (APP_DIR.parent / "work" / "voxcpm_data" / "user_voice_clean_emotion_v1" / "wavs").resolve()


class WorkflowHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP_DIR), **kwargs)

    def do_POST(self) -> None:
        if self.path != "/api/open-training-folder":
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        if not TRAINING_FOLDER.is_dir():
            self._json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Training folder does not exist yet."})
            return

        subprocess.Popen(["explorer.exe", str(TRAINING_FOLDER)])
        self._json(HTTPStatus.OK, {"ok": True, "path": str(TRAINING_FOLDER)})

    def _json(self, status: HTTPStatus, payload: dict[str, object]) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8765), WorkflowHandler)
    print("Voice workflow available at http://127.0.0.1:8765/")
    server.serve_forever()
