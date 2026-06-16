from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.domain.dto.auth_dto import MessageResponse
from app.domain.dto.user_dto import SignupRequest, UserResponse, UserUpdateRequest
from app.domain.user.service import UserService
from app.infra.db.session import get_db
from app.interface.api.v1.auth_router import get_current_user

router = APIRouter()


@router.post("/signup", response_model=UserResponse, status_code=201)
def signup(request: SignupRequest, db: Session = Depends(get_db)):
    return UserService(db).signup(request)


@router.put("/{userId}", response_model=UserResponse)
def update_user(
    userId: int,
    request: UserUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return UserService(db).update_user(userId, request, current_user)


@router.delete("/{userId}", response_model=MessageResponse)
def delete_user(
    userId: int,
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return UserService(db).delete_user(userId, current_user)
