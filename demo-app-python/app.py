"""Local demo. These routes deliberately fail."""
import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

import triage
from fastapi import FastAPI
from triage.integrations.asgi import TriageMiddleware


@asynccontextmanager
async def lifespan(app):
    triage.init(project_root=Path(__file__).parent, environment="demo",
                release=os.getenv("TRIAGE_RELEASE", "python-demo-1"))
    yield
    await asyncio.to_thread(triage.flush)


app = FastAPI(lifespan=lifespan)
app.add_middleware(TriageMiddleware)


@app.get("/key")
async def missing_key():
    profile = {"name": "Ada"}
    return {"email": profile["email"]}


@app.get("/attribute")
async def missing_attribute():
    user = None
    return user.name


async def background_job():
    raise RuntimeError("background job failed")


@app.get("/task")
async def task():
    asyncio.create_task(background_job())
    return {"scheduled": True}


@app.get("/manual")
async def manual():
    try:
        raise ValueError("handled demo exception")
    except ValueError as exc:
        return {"queued": triage.capture_exception(exc, route="/manual", method="GET")}
