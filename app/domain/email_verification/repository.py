from sqlalchemy.orm import Session

from app.infra.db.models.email_verification_model import EmailVerificationModel


class EmailVerificationRepository:
    def __init__(self, db: Session):
        self.db = db

    def save(self, record: EmailVerificationModel) -> EmailVerificationModel:
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def find_latest_unverified(self, email: str, purpose: str) -> EmailVerificationModel | None:
        return (
            self.db.query(EmailVerificationModel)
            .filter(
                EmailVerificationModel.email == email,
                EmailVerificationModel.purpose == purpose,
                EmailVerificationModel.verified == False,  # noqa: E712
            )
            .order_by(EmailVerificationModel.created_at.desc())
            .first()
        )

    def commit(self) -> None:
        self.db.commit()
