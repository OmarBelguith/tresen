"""The public demo on Vercel: answers inside the request, a database role of its own, and models through Vercel's AI Gateway or a key of your own."""

import os

from fastapi import FastAPI, Request

from tresen.app import create_app
from tresen.db import Database, with_own_role

env = os.environ
secret = env["TRESEN_SECRET"]
host = env.get("VERCEL_PROJECT_PRODUCTION_URL" if env.get("VERCEL_ENV") == "production" else "VERCEL_BRANCH_URL", "localhost")
env.setdefault("TRESEN_URL", "https://" + host)
env.setdefault("TRESEN_DEMO_USD_PER_DAY", "0.90")
own_key = bool(env.get("TRESEN_MODEL_KEY"))  # OpenRouter, unless TRESEN_MODEL_URL says otherwise
if not own_key:
    env["TRESEN_MODEL_URL"] = "https://ai-gateway.vercel.sh/v1"
    env.setdefault("TRESEN_MODEL", "mistral/mistral-5-nano")  # passes the evals and is open to Vercel's free plan
    env.setdefault("TRESEN_MODEL_BACKUPS", "openai/gpt-oss-120b")  # that plan allows only a few calls per minute and model
    env.setdefault("TRESEN_CALL_MODEL", "openai/gpt-oss-120b")  # answers in about a second, Nano in one to five

app: FastAPI = create_app(Database(with_own_role(env["DATABASE_URL"], secret)), work=False, inline=True)


@app.middleware("http")
async def vercel(request: Request, call_next):
    """Vercel sets both headers itself, so a visitor cannot forge them."""
    if (token := request.headers.get("x-vercel-oidc-token")) and not own_key:
        env["TRESEN_MODEL_KEY"] = token  # short-lived, read again for every model call
    if address := request.headers.get("x-real-ip"):
        request.scope["client"] = (address, 0)
    return await call_next(request)
