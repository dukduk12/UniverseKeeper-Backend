from fastapi import FastAPI

from app.interface.api.v1.auth_router import router as auth_router
from app.interface.api.v1.user_router import router as user_router

app = FastAPI(title="Auth API", version="1.0.0")

app.include_router(auth_router, prefix="/api/v1/auth", tags=["Auth"])
app.include_router(user_router, prefix="/api/v1/users", tags=["Users"])
