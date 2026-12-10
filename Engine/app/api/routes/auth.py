from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.dependencies.auth import get_current_user
from app.config import get_settings
from app.infrastructure.auth_local import (
    create_local_access_token,
    hash_password,
    is_supabase_auth_reachable,
    verify_password,
)
from app.infrastructure.database import get_database_repository

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


class LocalRegisterRequest(BaseModel):
    email: str
    password: str
    full_name: Optional[str] = None


class LocalLoginRequest(BaseModel):
    email: str
    password: str


@router.get("/status")
async def get_auth_status():
    settings = get_settings()
    supabase_configured = bool(settings.supabase_url and settings.supabase_key)
    supabase_available = await is_supabase_auth_reachable() if supabase_configured else False
    return {
        "local_auth_enabled": True,
        "supabase_configured": supabase_configured,
        "supabase_available": supabase_available,
        "recommended_mode": "supabase" if supabase_available else "local",
    }


@router.post("/register")
def register_local_user(payload: LocalRegisterRequest):
    email = (payload.email or "").strip().lower()
    password = payload.password or ""
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    repo = get_database_repository()
    try:
        user = repo.create_local_user(
            email=email,
            full_name=(payload.full_name or "").strip(),
            password_hash=hash_password(password),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    repo.get_or_create_default_workspace(user["user_id"])
    token, exp = create_local_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": exp,
        "user": {
            "id": user["user_id"],
            "email": user["email"],
            "user_metadata": {
                "full_name": user["full_name"],
            },
        },
    }


@router.post("/login")
def login_local_user(payload: LocalLoginRequest):
    email = (payload.email or "").strip().lower()
    password = payload.password or ""
    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required.")

    repo = get_database_repository()
    user = repo.get_local_user_by_email(email)
    if not user or not verify_password(password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    repo.get_or_create_default_workspace(user["user_id"])
    token, exp = create_local_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": exp,
        "user": {
            "id": user["user_id"],
            "email": user["email"],
            "user_metadata": {
                "full_name": user["full_name"],
            },
        },
    }


@router.get("/me")
async def get_me(user: dict = Depends(get_current_user)):
    metadata = user.get("user_metadata") or {}

    return {
        "id": user["id"],
        "email": user.get("email"),
        "name": metadata.get("full_name"),
        "avatar_url": metadata.get("avatar_url")
    }