import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.exceptions import (
    DuplicateEmailException,
    EmailSendFailedException,  # noqa: F401 — re-raised inside smtp_client
    ForbiddenException,
    InvalidCredentialsException,
    InvalidTokenException,
    InvalidVerificationCodeException,
    UserNotFoundException,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.domain.dto.auth_dto import (
    EmailSendRequest,
    LoginRequest,
    MessageResponse,
    PasswordResetRequest,
    RefreshRequest,
    RefreshTokenResponse,
    TokenResponse,
)
from app.domain.dto.user_dto import SignupRequest, UserResponse, UserUpdateRequest
from app.domain.email_verification.repository import EmailVerificationRepository
from app.domain.user.repository import UserRepository
from app.infra.db.models.email_verification_model import EmailVerificationModel
from app.infra.db.models.user_model import UserModel
from app.infra.email.smtp_client import send_email

_VERIFICATION_EXPIRE_MINUTES = 10


class UserService:
    def __init__(self, db: Session):
        self.repo = UserRepository(db)
        self.email_repo = EmailVerificationRepository(db)

    # ── 이메일 인증 ──────────────────────────────────────────────────────────

    def send_verification_email(self, request: EmailSendRequest) -> MessageResponse:
        if request.purpose == "SIGNUP" and self.repo.find_by_email(request.email):
            raise DuplicateEmailException()

        if request.purpose == "PASSWORD_RESET" and not self.repo.find_by_email(request.email):
            raise UserNotFoundException()

        code = str(random.randint(100000, 999999))
        record = EmailVerificationModel(
            email=request.email,
            code_hash=hash_password(code),
            purpose=request.purpose,
            verified=False,
            expired_at=datetime.now(timezone.utc) + timedelta(minutes=_VERIFICATION_EXPIRE_MINUTES),
        )
        self.email_repo.save(record)

        send_email(
            to=request.email,
            subject="[UniverseKeeper] 이메일 인증 코드",
            body=f"<p>인증 코드: <b>{code}</b></p><p>10분 이내에 입력해 주세요.</p>",
        )

        return MessageResponse(message="인증 코드가 이메일로 전송되었습니다.")

    def _verify_code(self, email: str, code: str, purpose: str) -> EmailVerificationModel:
        record = self.email_repo.find_latest_unverified(email, purpose)
        if not record or record.expired_at < datetime.now(timezone.utc):
            raise InvalidVerificationCodeException()
        if not verify_password(code, record.code_hash):
            raise InvalidVerificationCodeException()
        record.verified = True
        record.verified_at = datetime.now(timezone.utc)
        self.email_repo.commit()
        return record

    # ── 회원 ────────────────────────────────────────────────────────────────

    def signup(self, request: SignupRequest) -> UserResponse:
        if self.repo.find_by_email(request.email):
            raise DuplicateEmailException()

        self._verify_code(request.email, request.code, "SIGNUP")

        user = UserModel(
            email=request.email,
            password_hash=hash_password(request.password),
            user_name=request.user_name,
            role="USER",
        )
        saved = self.repo.save(user)
        return UserResponse.model_validate(saved)

    def login(self, request: LoginRequest) -> TokenResponse:
        user = self.repo.find_by_email(request.email)
        if not user or not verify_password(request.password, user.password_hash):
            raise InvalidCredentialsException()

        token_data = {"sub": user.email, "user_id": user.user_id, "role": user.role}
        return TokenResponse(
            access_token=create_access_token(token_data),
            refresh_token=create_refresh_token({"sub": user.email, "user_id": user.user_id}),
        )

    def refresh_access_token(self, request: RefreshRequest) -> RefreshTokenResponse:
        payload = decode_token(request.refresh_token)
        if payload.get("type") != "refresh":
            raise InvalidTokenException()

        user = self.repo.find_by_id(payload.get("user_id"))
        if not user:
            raise UserNotFoundException()

        token_data = {"sub": user.email, "user_id": user.user_id, "role": user.role}
        return RefreshTokenResponse(access_token=create_access_token(token_data))

    def logout(self, user_id: int) -> MessageResponse:
        return MessageResponse(message="로그아웃되었습니다.")

    def get_current_user(self, user_id: int) -> UserResponse:
        user = self.repo.find_by_id(user_id)
        if not user:
            raise UserNotFoundException()
        return UserResponse.model_validate(user)

    def update_user(self, user_id: int, request: UserUpdateRequest, current_user: UserResponse) -> UserResponse:
        user = self.repo.find_by_id(user_id)
        if not user:
            raise UserNotFoundException()
        if current_user.user_id != user_id and current_user.role != "ADMIN":
            raise ForbiddenException()

        user.user_name = request.user_name
        user.updated_at = datetime.now(timezone.utc)
        self.repo.commit()
        self.repo.refresh(user)
        return UserResponse.model_validate(user)

    def delete_user(self, user_id: int, current_user: UserResponse) -> MessageResponse:
        user = self.repo.find_by_id(user_id)
        if not user:
            raise UserNotFoundException()
        if current_user.user_id != user_id and current_user.role != "ADMIN":
            raise ForbiddenException()

        self.repo.delete(user)
        return MessageResponse(message="회원 탈퇴가 완료되었습니다.")

    def reset_password(self, request: PasswordResetRequest) -> MessageResponse:
        user = self.repo.find_by_email(request.email)
        if not user:
            raise UserNotFoundException()

        self._verify_code(request.email, request.code, "PASSWORD_RESET")

        user.password_hash = hash_password(request.new_password)
        user.updated_at = datetime.now(timezone.utc)
        self.repo.commit()
        return MessageResponse(message="비밀번호가 재설정되었습니다.")
