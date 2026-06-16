import os
import json
import asyncio
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from io import BytesIO
import docx

# Import use cases and interfaces
from app.domain.conflict.repository_interfaces import IConflictRepository, IVectorRepository, ILLMService
from app.application.conflict.analyze_conflict_use_case import AnalyzeConflictUseCase
from app.infra.conflict.neo4j_repository import Neo4jRepository
from app.infra.conflict.chromadb_repository import ChromaDBRepository
from app.infra.conflict.llm_service import LLMService
from app.domain.conflict.models import GraphData

# Import pipeline helpers
from app.infra.pipeline.pipeline_service import chunk_text, load_settings

router = APIRouter()

# Initialize singletons / dependencies
conflict_repo = Neo4jRepository()
vector_repo = ChromaDBRepository()
llm_service = LLMService()

def get_conflict_repo() -> IConflictRepository:
    return conflict_repo

def get_vector_repo() -> IVectorRepository:
    return vector_repo

def get_llm_service() -> ILLMService:
    return llm_service

def get_analyze_use_case(
    conflict_repo: IConflictRepository = Depends(get_conflict_repo),
    vector_repo: IVectorRepository = Depends(get_vector_repo),
    llm_service: ILLMService = Depends(get_llm_service)
) -> AnalyzeConflictUseCase:
    return AnalyzeConflictUseCase(conflict_repo, vector_repo, llm_service)


# --- DTOs ---

class ChunkConflictReport(BaseModel):
    chunk_index: int
    chunk_text: str
    is_conflict: bool
    conflicting_sentence: Optional[str] = None
    evidence_text: Optional[str] = None
    evidence_location: Optional[str] = None
    reason: Optional[str] = None
    recommended_sentence: Optional[str] = None
    confidence_score: float = 0.0
    hallucination_rate: float = 0.0
    graph_visualization: Optional[Dict[str, Any]] = None

class ConflictCheckResponse(BaseModel):
    file_name: str
    checked_chunks: int
    is_conflict: bool
    conflicts: List[ChunkConflictReport]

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

class VectorSearchResultDTO(BaseModel):
    id: str
    text: str
    distance: float
    metadata: Dict[str, Any] = Field(default_factory=dict)

class ResetRequest(BaseModel):
    vector_db: bool
    graph_db: bool

class ResetResponse(BaseModel):
    vector_db_reset: bool
    graph_db_reset: bool
    message: str


# --- API Endpoints ---

@router.post("/conflict/check", response_model=ConflictCheckResponse, tags=["Conflict"])
async def check_uploaded_file_conflict(
    file: UploadFile = File(...),
    use_case: AnalyzeConflictUseCase = Depends(get_analyze_use_case)
):
    try:
        # Check file extension
        if not file.filename.endswith((".txt", ".docx")):
            raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
            
        file_bytes = await file.read()
        
        # Parse text from file bytes in-memory
        if file.filename.endswith(".docx"):
            doc = docx.Document(BytesIO(file_bytes))
            full_text = []
            for para in doc.paragraphs:
                if para.text.strip():
                    full_text.append(para.text)
            for table in doc.tables:
                for row in table.rows:
                    row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_text:
                        full_text.append(" | ".join(row_text))
            raw_text = "\n\n".join(full_text)
        else:
            raw_text = file_bytes.decode("utf-8", errors="ignore")
            
        settings = load_settings("app/core/settings.yaml")
        chunk_size = settings["chunking"]["size"]
        chunk_overlap = settings["chunking"]["overlap"]
        
        chunks = chunk_text(raw_text, chunk_size, chunk_overlap)
        
        conflicts = []
        is_conflict_found = False
        
        for idx, chunk in enumerate(chunks):
            label = f"{file.filename} - Chunk {idx+1}"
            report = use_case.execute(chunk, label)
            
            if report.is_conflict:
                is_conflict_found = True
                conflicts.append(ChunkConflictReport(
                    chunk_index=idx,
                    chunk_text=chunk,
                    is_conflict=report.is_conflict,
                    conflicting_sentence=report.conflicting_sentence,
                    evidence_text=report.evidence_text,
                    evidence_location=report.evidence_location,
                    reason=report.reason,
                    recommended_sentence=report.recommended_sentence,
                    confidence_score=report.confidence_score,
                    hallucination_rate=report.hallucination_rate,
                    graph_visualization=report.graph_visualization.model_dump() if report.graph_visualization else None
                ))
                
        return ConflictCheckResponse(
            file_name=file.filename,
            checked_chunks=len(chunks),
            is_conflict=is_conflict_found,
            conflicts=conflicts
        )
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/conflict/check/stream", tags=["Conflict"])
async def check_uploaded_file_conflict_stream(
    file: UploadFile = File(...),
    use_case: AnalyzeConflictUseCase = Depends(get_analyze_use_case)
):
    if not file.filename.endswith((".txt", ".docx")):
        raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
        
    file_bytes = await file.read()
    
    async def event_generator():
        try:
            print(f"[SSE Conflict] Starting conflict audit for: {file.filename}")
            yield f"data: {json.dumps({'progress': 10, 'status': 'Reading and parsing chapter file...'})}\n\n"
            await asyncio.sleep(0.05)
            
            # Parse text from file bytes in-memory
            if file.filename.endswith(".docx"):
                doc = docx.Document(BytesIO(file_bytes))
                full_text = []
                for para in doc.paragraphs:
                    if para.text.strip():
                        full_text.append(para.text)
                for table in doc.tables:
                    for row in table.rows:
                        row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                        if row_text:
                            full_text.append(" | ".join(row_text))
                raw_text = "\n\n".join(full_text)
            else:
                raw_text = file_bytes.decode("utf-8", errors="ignore")
                
            yield f"data: {json.dumps({'progress': 25, 'status': 'Splitting text into overlapping chunks...'})}\n\n"
            await asyncio.sleep(0.05)
            
            settings = load_settings("app/core/settings.yaml")
            chunk_size = settings["chunking"]["size"]
            chunk_overlap = settings["chunking"]["overlap"]
            
            chunks = chunk_text(raw_text, chunk_size, chunk_overlap)
            
            if not chunks:
                yield f"data: {json.dumps({'progress': 100, 'status': 'No text found in chapter.', 'data': {'file_name': file.filename, 'checked_chunks': 0, 'is_conflict': False, 'conflicts': []}})}\n\n"
                return
                
            conflicts = []
            is_conflict_found = False
            
            for idx, chunk in enumerate(chunks):
                progress_val = int(25 + (idx / len(chunks)) * 65)
                yield f"data: {json.dumps({'progress': progress_val, 'status': f'Auditing chunk {idx+1}/{len(chunks)} against DB settings...'})}\n\n"
                await asyncio.sleep(0.05)
                
                label = f"{file.filename} - Chunk {idx+1}"
                report = use_case.execute(chunk, label)
                
                if report.is_conflict:
                    is_conflict_found = True
                    conflicts.append({
                        "chunk_index": idx,
                        "chunk_text": chunk,
                        "is_conflict": report.is_conflict,
                        "conflicting_sentence": report.conflicting_sentence,
                        "evidence_text": report.evidence_text,
                        "evidence_location": report.evidence_location,
                        "reason": report.reason,
                        "recommended_sentence": report.recommended_sentence,
                        "confidence_score": report.confidence_score,
                        "hallucination_rate": report.hallucination_rate,
                        "graph_visualization": report.graph_visualization.model_dump() if report.graph_visualization else None
                    })
                    
            yield f"data: {json.dumps({\
                'progress': 100,\
                'status': f'Conflict check complete. Found {len(conflicts)} conflicts.',\
                'data': {\
                    'file_name': file.filename,\
                    'checked_chunks': len(chunks),\
                    'is_conflict': is_conflict_found,\
                    'conflicts': conflicts\
                }\
            })}\n\n"
            print(f"[SSE Conflict] Audit complete for: {file.filename}. Conflicts: {len(conflicts)}")
            
        except Exception as e:
            print(f"[SSE Conflict] Error during conflict audit: {e}")
            yield f"data: {json.dumps({'progress': 100, 'status': f'Error: {str(e)}', 'data': {'file_name': file.filename, 'checked_chunks': 0, 'is_conflict': False, 'conflicts': []}})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/entities", response_model=List[str], tags=["Conflict"])
def get_entities(
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
        return conflict_repo.get_existing_entities()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/entities/{entity_name}", response_model=EntityContextResponse, tags=["Conflict"])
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


@router.get("/entities/{entity_name}/subgraph", response_model=GraphData, tags=["Conflict"])
def get_entity_subgraph(
    entity_name: str,
    conflict_repo: IConflictRepository = Depends(get_conflict_repo)
):
    try:
        subgraph = conflict_repo.query_subgraph([entity_name])
        return subgraph
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/vector/search", response_model=List[VectorSearchResultDTO], tags=["Conflict"])
def search_vector_db(
    query: str = Query(..., description="Query text to search for"),
    n_results: int = Query(3, description="Number of results to retrieve"),
    vector_repo: IVectorRepository = Depends(get_vector_repo)
):
    try:
        results = vector_repo.query_similar(query, n_results)
        return [
            VectorSearchResultDTO(
                id=res["id"],
                text=res["text"],
                distance=res["distance"],
                metadata=res["metadata"]
            )
            for res in results
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/system/reset", response_model=ResetResponse, tags=["Conflict"])
def reset_system(
    request: ResetRequest,
    conflict_repo: IConflictRepository = Depends(get_conflict_repo),
    vector_repo: IVectorRepository = Depends(get_vector_repo)
):
    try:
        vector_reset = False
        graph_reset = False
        
        if request.vector_db:
            if hasattr(vector_repo, "delete_all"):
                vector_repo.delete_all()
                vector_reset = True
            else:
                raise HTTPException(status_code=500, detail="Vector repository does not support delete_all")
                
        if request.graph_db:
            if hasattr(conflict_repo, "delete_all"):
                conflict_repo.delete_all()
                graph_reset = True
            else:
                raise HTTPException(status_code=500, detail="Graph repository does not support delete_all")
                
        return ResetResponse(
            vector_db_reset=vector_reset,
            graph_db_reset=graph_reset,
            message="Database reset successful."
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
