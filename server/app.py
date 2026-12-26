"""Karu-tube's server. ../venv/bin/uvicorn app:app --host 127.0.0.1 --port 8720 --no-proxy-headers

(--no-proxy-headers: address.py reads X-Forwarded-For itself, to tell the internet from home; uvicorn must not rewrite it.)
"""
import sys
import config, users
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
import tube

if not users._owner_token(): sys.exit(f"No key yet: run ./install.sh, or put a long random word in {users.TOKEN_FILE}")
app = FastAPI(title="Karu-tube", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(tube.router)     # each route checks the key: the server's own, or a device's
app.include_router(tube.public)     # the page
tube.start()

@app.get("/")
def home(): return RedirectResponse("/tube/")
