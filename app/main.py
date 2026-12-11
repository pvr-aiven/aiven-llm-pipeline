"""Entry point. One image, four programs, chosen with ROLE.

Aiven Runtime expects an HTTP port, so the three background programs
also serve a tiny /health endpoint next to their real work.
"""
import os, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ROLE = os.environ.get("ROLE", "api")
STATE = {"role": ROLE, "status": "starting"}


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        import json
        body = json.dumps(STATE).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


def serve_health():
    HTTPServer(("0.0.0.0", 8080), Health).serve_forever()


if __name__ == "__main__":
    if ROLE == "api":
        import uvicorn
        uvicorn.run("app.api:app", host="0.0.0.0", port=8080)
    else:
        threading.Thread(target=serve_health, daemon=True).start()
        if ROLE == "fetcher":
            from app import fetcher; fetcher.run(STATE)
        elif ROLE == "worker":
            from app import worker; worker.run(STATE)
        elif ROLE == "eval":
            from app import evalrunner; evalrunner.run(STATE)
        else:
            raise SystemExit(f"unknown ROLE {ROLE}")
        threading.Event().wait()   # keep the health endpoint up after a batch
