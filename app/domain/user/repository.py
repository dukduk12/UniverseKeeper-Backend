from sqlalchemy.orm import Session

from app.infra.db.models.user_model import UserModel


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def find_by_email(self, email: str) -> UserModel | None:
        return self.db.query(UserModel).filter(UserModel.email == email).first()

    def find_by_id(self, user_id: int) -> UserModel | None:
        return self.db.query(UserModel).filter(UserModel.user_id == user_id).first()

    def save(self, user: UserModel) -> UserModel:
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def delete(self, user: UserModel) -> None:
        self.db.delete(user)
        self.db.commit()

    def commit(self) -> None:
        self.db.commit()

    def refresh(self, user: UserModel) -> None:
        self.db.refresh(user)
