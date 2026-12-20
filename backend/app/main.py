from fastapi import FastAPI
from app.core.request_guard import RequestGuard
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

from app.api.routers import ai, auth, projects, sdk, ingest, snapshots, scans, vuln_audit, orchestration, rag, repair
from app.db.session import engine
import contextlib

@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await engine.dispose()

app = FastAPI(title="Triage Engine API", lifespan=lifespan)

# Rate limiting
app.state.limiter = ingest.limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(RequestGuard, archive_limit=snapshots.MAX_ARCHIVE)

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(projects.router, prefix="/projects", tags=["projects"])
app.include_router(sdk.router, prefix="/sdk", tags=["sdk"])
app.include_router(ingest.router)
app.include_router(snapshots.router)
app.include_router(scans.router)
app.include_router(vuln_audit.router)
app.include_router(orchestration.router)
app.include_router(ai.router)
app.include_router(rag.router)
app.include_router(repair.router)

@app.get("/health")
async def health_check():
    return {"status": "ok"}
