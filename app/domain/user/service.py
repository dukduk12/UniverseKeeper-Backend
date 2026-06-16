from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.exceptions import (
    DuplicateEmailException,
    ForbiddenException,
    InvalidCredentialsException,
    InvalidTokenException,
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
    LoginRequest,
    MessageResponse,
    PasswordResetRequest,
    RefreshRequest,
    RefreshTokenResponse,
    TokenResponse,
)
from app.domain.dto.user_dto import SignupRequest, UserResponse, UserUpdateRequest
from app.domain.user.repository import UserRepository
from app.infra.db.models.user_model import UserModel


class UserService:
    def __init__(self, db: Session):
        self.repo = UserRepository(db)

    def signup(self, request: SignupRequest) -> UserResponse:
        if self.repo.find_by_email(request.email):
            raise DuplicateEmailException()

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
        if not user:
            raise InvalidCredentialsException()

        if not verify_password(request.password, user.password_hash):
            raise InvalidCredentialsException()

        token_data = {"sub": user.email, "user_id": user.user_id, "role": user.role}
        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token({"sub": user.email, "user_id": user.user_id})

        return TokenResponse(access_token=access_token, refresh_token=refresh_token)

    def refresh_access_token(self, request: RefreshRequest) -> RefreshTokenResponse:
        payload = decode_token(request.refresh_token)

        if payload.get("type") != "refresh":
            raise InvalidTokenException()

        user_id = payload.get("user_id")
        user = self.repo.find_by_id(user_id)
        if not user:
            raise UserNotFoundException()

        token_data = {"sub": user.email, "user_id": user.user_id, "role": user.role}
        access_token = create_access_token(token_data)

        return RefreshTokenResponse(access_token=access_token)

    def logout(self, user_id: int) -> MessageResponse:
        # stateless JWT 방식이므로 서버에서 별도로 토큰을 무효화하지 않는다.
        # 실무에서는 Redis blacklist 또는 refresh token 저장소를 사용해 토큰 무효화를 처리할 수 있다.
        return MessageResponse(message="로그아웃되었습니다.")

    def get_current_user(self, user_id: int) -> UserResponse:
        user = self.repo.find_by_id(user_id)
        if not user:
            raise UserNotFoundException()
        return UserResponse.model_validate(user)

    def update_user(
        self, user_id: int, request: UserUpdateRequest, current_user: UserResponse
    ) -> UserResponse:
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
        # 실무에서는 이메일 인증 토큰, 임시 코드, 만료 시간 검증이 필요하다.
        # 현재는 학습용 단순 구현으로, 이메일만 일치하면 비밀번호를 변경한다.
        user = self.repo.find_by_email(request.email)
        if not user:
            raise UserNotFoundException()

        user.password_hash = hash_password(request.new_password)
        user.updated_at = datetime.now(timezone.utc)

        self.repo.commit()
        return MessageResponse(message="비밀번호가 재설정되었습니다.")
