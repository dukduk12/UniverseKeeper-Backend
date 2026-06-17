from fastapi import APIRouter, Depends, HTTPException
from typing import Optional, List
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.domain.conflict.repository_interfaces import IConflictRepository
from app.infra.conflict.neo4j_repository import Neo4jRepository
from app.domain.conflict.models import GraphData
from app.infra.db.session import get_db
from app.domain.dto.user_dto import UserResponse
from app.interface.api.v1.auth_router import get_current_user

router = APIRouter()
conflict_repo = Neo4jRepository()

def get_conflict_repo() -> IConflictRepository:
    return conflict_repo

# --- DTOs ---

class EntityDetailDTO(BaseModel):
    name: str
    type: str
    description: str
    work_id: Optional[int] = None
    episode_id: Optional[int] = None
    episode_ids: List[int] = Field(default_factory=list)

class RelationshipDTO(BaseModel):
    source: str
    target: str
    description: str
    work_id: Optional[int] = None
    episode_id: Optional[int] = None
    episode_ids: List[int] = Field(default_factory=list)

class EntityContextResponse(BaseModel):
    entity: Optional[EntityDetailDTO] = None
    relationships: List[RelationshipDTO] = Field(default_factory=list)
# --- API Endpoints ---
@router.get("/entities", response_model=List[str], tags=["Graph"])
def get_entities(
    work_id: Optional[int] = None,
    current_user: UserResponse = Depends(get_current_user),
    conflict_repo: IConflictRepository = Depends(get_conflict_repo),
    db: Session = Depends(get_db)
):
    try:
        if work_id is not None:
            from app.infra.db.models.work_model import WorkModel
            work = db.query(WorkModel).filter(WorkModel.id == work_id, WorkModel.user_id == current_user.user_id).first()
            if not work:
                raise HTTPException(status_code=403, detail="Access denied to this work.")
        return conflict_repo.get_existing_entities(work_id=work_id)
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entities/{entity_name}", response_model=EntityContextResponse, tags=["Graph"])
def get_entity_details(
    entity_name: str,
    work_id: Optional[int] = None,
    current_user: UserResponse = Depends(get_current_user),
    conflict_repo: IConflictRepository = Depends(get_conflict_repo),
    db: Session = Depends(get_db)
):
    try:
        if work_id is not None:
            from app.infra.db.models.work_model import WorkModel
            work = db.query(WorkModel).filter(WorkModel.id == work_id, WorkModel.user_id == current_user.user_id).first()
            if not work:
                raise HTTPException(status_code=403, detail="Access denied to this work.")
        context = conflict_repo.query_graph_context([entity_name], work_id=work_id)
        entities = context.get("entities", [])
        relationships = context.get("relationships", [])
        
        entity_dto = None
        if entities:
            e = entities[0]
            entity_dto = EntityDetailDTO(
                name=e["name"],
                type=e["type"],
                description=e["description"],
                work_id=e.get("work_id"),
                episode_id=e.get("episode_id"),
                episode_ids=e.get("episode_ids", []),
            )
            
        rel_dtos = [
            RelationshipDTO(
                source=r["source"],
                target=r["target"],
                description=r["description"],
                work_id=r.get("work_id"),
                episode_id=r.get("episode_id"),
                episode_ids=r.get("episode_ids", []),
            )
            for r in relationships
        ]
        
        return EntityContextResponse(entity=entity_dto, relationships=rel_dtos)
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entities/{entity_name}/subgraph", response_model=GraphData, tags=["Graph"])
def get_entity_subgraph(
    entity_name: str,
    work_id: Optional[int] = None,
    current_user: UserResponse = Depends(get_current_user),
    conflict_repo: IConflictRepository = Depends(get_conflict_repo),
    db: Session = Depends(get_db)
):
    try:
        if work_id is not None:
            from app.infra.db.models.work_model import WorkModel
            work = db.query(WorkModel).filter(WorkModel.id == work_id, WorkModel.user_id == current_user.user_id).first()
            if not work:
                raise HTTPException(status_code=403, detail="Access denied to this work.")
        subgraph = conflict_repo.query_subgraph([entity_name], work_id=work_id)
        return subgraph
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class SystemResetRequest(BaseModel):
    vector_db: bool
    graph_db: bool

@router.post("/system/reset", tags=["System"])
async def system_reset(
    req: SystemResetRequest,
    current_user: UserResponse = Depends(get_current_user)
):
    try:
        if req.graph_db:
            from app.infra.conflict.neo4j_repository import Neo4jRepository
            repo = Neo4jRepository()
            repo.delete_all()
            repo.close()
            print("[SystemReset] Graph DB cleared.")
            
        if req.vector_db:
            from app.infra.conflict.chromadb_repository import ChromaDBRepository
            repo = ChromaDBRepository()
            repo.delete_all()
            print("[SystemReset] Vector DB cleared.")
            
        return {"status": "success", "message": "Databases cleared successfully."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class WorkDTO(BaseModel):
    id: int
    title: str
    genre: str
    description: Optional[str] = None

@router.get("/works", response_model=List[WorkDTO], tags=["Workspace"])
def get_works(
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from app.infra.db.models.work_model import WorkModel
    works = db.query(WorkModel).filter(WorkModel.user_id == current_user.user_id).order_by(WorkModel.id.desc()).all()
    return [
        WorkDTO(
            id=w.id,
            title=w.title,
            genre=w.genre,
            description=w.description
        )
        for w in works
    ]
