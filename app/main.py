from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Database and ORM imports
from app.infra.db.base import Base
from app.infra.db.session import engine
from app.infra.db.models.user_model import UserModel
from app.infra.db.models.email_verification_model import EmailVerificationModel
from app.infra.db.models.work_model import WorkModel
from app.infra.db.models.episode_model import EpisodeModel
from app.infra.db.models.conflict_report_model import ConflictReportModel

# Existing routers
from app.interface.api.v1.auth_router import router as auth_router
from app.interface.api.v1.user_router import router as user_router

# New routers and repositories
from app.interface.api.v1.workspace_router import router as workspace_router
from app.interface.api.v1.conflict_router import router as conflict_router, conflict_repo
from app.interface.api.v1.graph_router import router as graph_router

app = FastAPI(title="UniverseKeeper API", version="1.0.0")

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Startup event: create PostgreSQL tables if they don't exist
@app.on_event("startup")
def on_startup():
    print("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    print("Database tables created.")

# Shutdown event: close database connections
@app.on_event("shutdown")
def on_shutdown():
    print("Closing database connections...")
    if hasattr(conflict_repo, "close"):
        conflict_repo.close()

# Register Routers
app.include_router(auth_router, prefix="/api/v1/auth", tags=["Auth"])
app.include_router(user_router, prefix="/api/v1/users", tags=["Users"])
app.include_router(workspace_router, prefix="/api/v1", tags=["Workspace"])
app.include_router(conflict_router, prefix="/api/v1", tags=["Conflict"])
app.include_router(graph_router, prefix="/api/v1", tags=["Graph"])

@app.get("/")
def read_root():
    return {
        "status": "healthy",
        "service": "UniverseKeeper Backend Server"
    }

