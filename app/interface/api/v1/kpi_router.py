from fastapi import APIRouter, Depends
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.domain.dto.kpi_dto import KpiSummaryResponse
from app.domain.dto.user_dto import UserResponse
from app.infra.db.models.conflict_report_model import ConflictReportModel
from app.infra.db.models.episode_model import EpisodeModel
from app.infra.db.models.work_model import WorkModel
from app.infra.db.session import get_db
from app.interface.api.v1.auth_router import get_current_user

router = APIRouter()


@router.get("/kpi/summary", response_model=KpiSummaryResponse)
def get_kpi_summary(
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user_id = current_user.user_id

    total_works = (
        db.query(func.count(WorkModel.id))
        .filter(WorkModel.user_id == user_id)
        .scalar()
        or 0
    )

    total_requests = (
        db.query(func.count(EpisodeModel.id))
        .join(WorkModel, WorkModel.id == EpisodeModel.work_id)
        .filter(WorkModel.user_id == user_id)
        .scalar()
        or 0
    )

    latest_versions = (
        db.query(
            EpisodeModel.work_id.label("work_id"),
            EpisodeModel.episode_no.label("episode_no"),
            func.max(EpisodeModel.version).label("max_version"),
        )
        .join(WorkModel, WorkModel.id == EpisodeModel.work_id)
        .filter(WorkModel.user_id == user_id)
        .group_by(EpisodeModel.work_id, EpisodeModel.episode_no)
        .subquery()
    )

    conflicted_episodes = (
        db.query(func.count(func.distinct(EpisodeModel.id)))
        .join(
            latest_versions,
            and_(
                EpisodeModel.work_id == latest_versions.c.work_id,
                EpisodeModel.episode_no == latest_versions.c.episode_no,
                EpisodeModel.version == latest_versions.c.max_version,
            ),
        )
        .join(ConflictReportModel, ConflictReportModel.episode_id == EpisodeModel.id)
        .scalar()
        or 0
    )

    return KpiSummaryResponse(
        total_works=total_works,
        total_requests=total_requests,
        conflicted_episodes=conflicted_episodes,
    )
