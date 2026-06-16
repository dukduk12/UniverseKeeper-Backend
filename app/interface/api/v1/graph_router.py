from fastapi import APIRouter, Depends, HTTPException
from typing import List

from app.domain.conflict.repository_interfaces import IConflictRepository
from app.infra.conflict.neo4j_repository import Neo4jRepository
from app.domain.conflict.models import GraphData
from pydantic import BaseModel, Field
from typing import Optional

router = APIRouter()
conflict_repo = Neo4jRepository()

def get_conflict_repo() -> IConflictRepository:
    return conflict_repo

# --- DTOs ---

class EntityDetailDTO(BaseModel):
    name: str
    type: str
    description: str

class RelationshipDTO(BaseModel):
    source: str
    target: str
    description: str

class EntityContextResponse(BaseModel):
    entity: Optional[EntityDetailDTO] = None
    relationships: List[RelationshipDTO] = Field(default_factory=list)

# --- API Endpoints ---

@router.get("/entities", response_model=List[str], tags=["Graph"])
def get_entities(
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
        return conflict_repo.get_existing_entities()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entities/{entity_name}", response_model=EntityContextResponse, tags=["Graph"])
def get_entity_details(
    entity_name: str,
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
        context = conflict_repo.query_graph_context([entity_name])
        entities = context.get("entities", [])
        relationships = context.get("relationships", [])
        
        entity_dto = None
        if entities:
            e = entities[0]
            entity_dto = EntityDetailDTO(
                name=e["name"],
                type=e["type"],
                description=e["description"]
            )
            
        rel_dtos = [
            RelationshipDTO(
                source=r["source"],
                target=r["target"],
                description=r["description"]
            )
            for r in relationships
        ]
        
        return EntityContextResponse(entity=entity_dto, relationships=rel_dtos)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entities/{entity_name}/subgraph", response_model=GraphData, tags=["Graph"])
def get_entity_subgraph(
    entity_name: str,
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
        subgraph = conflict_repo.query_subgraph([entity_name])
        return subgraph
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
