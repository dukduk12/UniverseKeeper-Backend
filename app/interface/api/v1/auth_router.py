from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import InvalidTokenException, UnauthorizedException
from app.core.security import decode_token
from app.domain.dto.auth_dto import (
    EmailSendRequest,
    LoginRequest,
    MessageResponse,
    PasswordResetRequest,
    RefreshRequest,
    RefreshTokenResponse,
    TokenResponse,
)
from app.domain.dto.user_dto import UserResponse
from app.domain.user.service import UserService
from app.infra.db.session import get_db

router = APIRouter()
bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> UserResponse:
    """
    Authorization: Bearer <access_token> 헤더에서 토큰을 추출하고,
    Access Token인지 확인한 뒤 현재 사용자를 반환하는 dependency.
    """
    token = credentials.credentials
    payload = decode_token(token)  # 유효하지 않으면 InvalidTokenException 발생

    if payload.get("type") != "access":
        raise InvalidTokenException()

    user_id = payload.get("user_id")
    if not user_id:
        raise UnauthorizedException()

    service = UserService(db)
    return service.get_current_user(user_id)


@router.post("/email/send", response_model=MessageResponse)
def send_verification_email(request: EmailSendRequest, db: Session = Depends(get_db)):
    return UserService(db).send_verification_email(request)


@router.post("/login", response_model=TokenResponse)
def login(request: LoginRequest, db: Session = Depends(get_db)):
    return UserService(db).login(request)


@router.post("/logout", response_model=MessageResponse)
def logout(current_user: UserResponse = Depends(get_current_user), db: Session = Depends(get_db)):
    # 실무에서는 Redis blacklist 또는 refresh token 저장소를 사용해 토큰 무효화를 처리할 수 있다.
    return UserService(db).logout(current_user.user_id)


@router.post("/refresh", response_model=RefreshTokenResponse)
def refresh(request: RefreshRequest, db: Session = Depends(get_db)):
    return UserService(db).refresh_access_token(request)


@router.post("/password/reset", response_model=MessageResponse)
def password_reset(request: PasswordResetRequest, db: Session = Depends(get_db)):
    # 실무에서는 이메일 인증 토큰, 임시 코드, 만료 시간 검증이 필요하다.
    return UserService(db).reset_password(request)


@router.get("/me", response_model=UserResponse)
def me(current_user: UserResponse = Depends(get_current_user)):
    return current_user
