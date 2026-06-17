from fastapi import APIRouter, Depends, HTTPException
from typing import Optional, List
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.domain.conflict.repository_interfaces import IConflictRepository
from app.infra.conflict.neo4j_repository import Neo4jRepository
from app.domain.conflict.models import GraphData
from app.infra.db.session import get_db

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
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
        return conflict_repo.get_existing_entities(work_id=work_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entities/{entity_name}", response_model=EntityContextResponse, tags=["Graph"])
def get_entity_details(
    entity_name: str,
    work_id: Optional[int] = None,
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entities/{entity_name}/subgraph", response_model=GraphData, tags=["Graph"])
def get_entity_subgraph(
    entity_name: str,
    work_id: Optional[int] = None,
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
        subgraph = conflict_repo.query_subgraph([entity_name], work_id=work_id)
        return subgraph
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class SystemResetRequest(BaseModel):
    vector_db: bool
    graph_db: bool

@router.post("/system/reset", tags=["System"])
async def system_reset(req: SystemResetRequest):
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
def get_works(db: Session = Depends(get_db)):
    from app.infra.db.models.work_model import WorkModel
    works = db.query(WorkModel).order_by(WorkModel.id.desc()).all()
    return [
        WorkDTO(
            id=w.id,
            title=w.title,
            genre=w.genre,
            description=w.description
        )
        for w in works
    ]
