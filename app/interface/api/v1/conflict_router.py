import os
import json
import asyncio
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from io import BytesIO
import docx

# SQLAlchemy and DB imports
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.infra.db.session import SessionLocal, get_db
from app.infra.db.models.user_model import UserModel
from app.infra.db.models.work_model import WorkModel
from app.infra.db.models.episode_model import EpisodeModel
from app.infra.db.models.conflict_report_model import ConflictReportModel
from app.domain.dto.user_dto import UserResponse
from app.interface.api.v1.auth_router import get_current_user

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


class ConflictReportListItem(BaseModel):
    id: int
    work_id: int
    episode_id: int
    title: str
    current_sentence: str
    suggested_sentence: str
    reason: str
    confidence_score: float
    hallucination_score: float
    created_at: datetime


# --- API Endpoints ---
@router.get("/{episode_id}/conflict_reports", response_model=List[ConflictReportListItem], tags=["Conflict"])
def get_conflict_reports(
    episode_id: int,
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    episode = (
        db.query(EpisodeModel)
        .join(WorkModel, WorkModel.id == EpisodeModel.work_id)
        .filter(
            EpisodeModel.id == episode_id,
            WorkModel.user_id == current_user.user_id,
        )
        .first()
    )
    if not episode:
        raise HTTPException(status_code=403, detail="Access denied to this episode.")

    reports = (
        db.query(ConflictReportModel)
        .filter(
            ConflictReportModel.episode_id == episode_id,
            ConflictReportModel.work_id == episode.work_id,
        )
        .order_by(ConflictReportModel.id.asc())
        .all()
    )

    return [
        ConflictReportListItem(
            id=report.id,
            work_id=report.work_id,
            episode_id=report.episode_id,
            title=report.title,
            current_sentence=report.current_sentence,
            suggested_sentence=report.suggested_sentence,
            reason=report.reason,
            confidence_score=float(report.confidence_score),
            hallucination_score=float(report.hallucination_score),
            created_at=report.created_at,
        )
        for report in reports
    ]


@router.post("/conflict/check", response_model=ConflictCheckResponse, tags=["Conflict"])
async def check_uploaded_file_conflict(
    file: UploadFile = File(...),
    work_id: Optional[int] = Form(None),
    title: Optional[str] = Form(None),
    current_user: UserResponse = Depends(get_current_user),
    use_case: AnalyzeConflictUseCase = Depends(get_analyze_use_case),
    db: Session = Depends(get_db)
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
            
        # 1. Fetch WorkModel scoped to current_user
        if work_id is not None:
            work = db.query(WorkModel).filter(
                WorkModel.id == work_id,
                WorkModel.user_id == current_user.user_id
            ).first()
            if not work:
                raise HTTPException(status_code=404, detail="Selected work not found or access denied.")
        else:
            work = db.query(WorkModel).filter(
                WorkModel.user_id == current_user.user_id
            ).order_by(WorkModel.id.desc()).first()

        if not work:
            work = WorkModel(
                user_id=current_user.user_id,
                title="Default Work",
                genre="Fantasy",
                description="Default work created for conflict check",
                init_content=""
            )
            db.add(work)
            db.commit()
            db.refresh(work)
            
        # 2. Check if EpisodeModel record with matching work_id and title (or filename fallback) already exists
        episode_title = title or file.filename
        episode = db.query(EpisodeModel).filter(
            EpisodeModel.work_id == work.id,
            EpisodeModel.title == episode_title
        ).first()
        
        if episode:
            episode.content_text = raw_text
            db.commit()
            db.refresh(episode)
        else:
            next_ep_no = db.query(func.max(EpisodeModel.episode_no)).filter(EpisodeModel.work_id == work.id).scalar()
            next_ep_no = (next_ep_no or 0) + 1
            
            episode = EpisodeModel(
                work_id=work.id,
                episode_no=next_ep_no,
                version=1,
                title=episode_title,
                content_text=raw_text
            )
            db.add(episode)
            db.commit()
            db.refresh(episode)
            
        settings = load_settings("app/core/settings.yaml")
        chunk_size = settings["chunking"]["size"]
        chunk_overlap = settings["chunking"]["overlap"]
        
        chunks = chunk_text(raw_text, chunk_size, chunk_overlap)
        
        conflicts = []
        is_conflict_found = False
        
        for idx, chunk in enumerate(chunks):
            label = f"{episode_title} - Chunk {idx+1}"
            report = use_case.execute(chunk, label, work_id=work.id)
            
            if report.is_conflict:
                is_conflict_found = True
                
                # 3. Create ConflictReportModel and save to conflict_reports database
                conflict_report = ConflictReportModel(
                    work_id=work.id,
                    episode_id=episode.id,
                    title=episode_title,
                    current_sentence=report.conflicting_sentence or "",
                    suggested_sentence=report.recommended_sentence or "",
                    reason=report.reason or "",
                    confidence_score=report.confidence_score,
                    hallucination_score=report.hallucination_rate
                )
                db.add(conflict_report)
                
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
                
        if is_conflict_found:
            db.commit()
                
        return ConflictCheckResponse(
            file_name=episode_title,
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
    work_id: Optional[int] = Form(None),
    title: Optional[str] = Form(None),
    current_user: UserResponse = Depends(get_current_user),
    use_case: AnalyzeConflictUseCase = Depends(get_analyze_use_case)
):
    if not file.filename.endswith((".txt", ".docx")):
        raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
        
    file_bytes = await file.read()
    
    async def event_generator():
        db = SessionLocal()
        try:
            episode_title = title or file.filename
            print(f"[SSE Conflict] Starting conflict audit for: {episode_title}")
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
                
            # 1. Fetch WorkModel scoped to current_user
            if work_id is not None:
                work = db.query(WorkModel).filter(
                    WorkModel.id == work_id,
                    WorkModel.user_id == current_user.user_id
                ).first()
                if not work:
                    raise HTTPException(status_code=404, detail="Selected work not found or access denied.")
            else:
                work = db.query(WorkModel).filter(
                    WorkModel.user_id == current_user.user_id
                ).order_by(WorkModel.id.desc()).first()

            if not work:
                work = WorkModel(
                    user_id=current_user.user_id,
                    title="Default Work",
                    genre="Fantasy",
                    description="Default work created for conflict check",
                    init_content=""
                )
                db.add(work)
                db.commit()
                db.refresh(work)
                
            # 2. Check if EpisodeModel record with matching work_id and title (or filename fallback) already exists
            episode = db.query(EpisodeModel).filter(
                EpisodeModel.work_id == work.id,
                EpisodeModel.title == episode_title
            ).first()
            
            if episode:
                episode.content_text = raw_text
                db.commit()
                db.refresh(episode)
            else:
                next_ep_no = db.query(func.max(EpisodeModel.episode_no)).filter(EpisodeModel.work_id == work.id).scalar()
                next_ep_no = (next_ep_no or 0) + 1
                
                episode = EpisodeModel(
                    work_id=work.id,
                    episode_no=next_ep_no,
                    version=1,
                    title=episode_title,
                    content_text=raw_text
                )
                db.add(episode)
                db.commit()
                db.refresh(episode)
            
            yield f"data: {json.dumps({'progress': 25, 'status': 'Splitting text into overlapping chunks...'})}\n\n"
            await asyncio.sleep(0.05)
            
            settings = load_settings("app/core/settings.yaml")
            chunk_size = settings["chunking"]["size"]
            chunk_overlap = settings["chunking"]["overlap"]
            
            chunks = chunk_text(raw_text, chunk_size, chunk_overlap)
            
            if not chunks:
                yield f"data: {json.dumps({'progress': 100, 'status': 'No text found in chapter.', 'data': {'file_name': episode_title, 'checked_chunks': 0, 'is_conflict': False, 'conflicts': []}})}\n\n"
                return
                
            conflicts = []
            is_conflict_found = False
            
            for idx, chunk in enumerate(chunks):
                progress_val = int(25 + (idx / len(chunks)) * 65)
                yield f"data: {json.dumps({'progress': progress_val, 'status': f'Auditing chunk {idx+1}/{len(chunks)} against DB settings...'})}\n\n"
                await asyncio.sleep(0.05)
                
                label = f"{episode_title} - Chunk {idx+1}"
                report = use_case.execute(chunk, label, work_id=work.id)
                
                if report.is_conflict:
                    is_conflict_found = True
                    
                    # 3. Create ConflictReportModel and save to conflict_reports database
                    conflict_report = ConflictReportModel(
                        work_id=work.id,
                        episode_id=episode.id,
                        title=episode_title,
                        current_sentence=report.conflicting_sentence or "",
                        suggested_sentence=report.recommended_sentence or "",
                        reason=report.reason or "",
                        confidence_score=report.confidence_score,
                        hallucination_score=report.hallucination_rate
                    )
                    db.add(conflict_report)
                    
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
            
            if is_conflict_found:
                db.commit()
                    
            yield f"data: {json.dumps({\
                'progress': 100,\
                'status': f'Conflict check complete. Found {len(conflicts)} conflicts.',\
                'data': {\
                    'file_name': episode_title,\
                    'checked_chunks': len(chunks),\
                    'is_conflict': is_conflict_found,\
                    'conflicts': conflicts\
                }\
            })}\n\n"
            print(f"[SSE Conflict] Audit complete for: {episode_title}. Conflicts: {len(conflicts)}")
            
        except Exception as e:
            print(f"[SSE Conflict] Error during conflict audit: {e}")
            yield f"data: {json.dumps({'progress': 100, 'status': f'Error: {str(e)}', 'data': {'file_name': episode_title, 'checked_chunks': 0, 'is_conflict': False, 'conflicts': []}})}\n\n"
        finally:
            db.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")


class VectorSearchResultDTO(BaseModel):
    id: str
    text: str
    distance: float
    metadata: Dict[str, Any] = Field(default_factory=dict)


@router.get("/vector/search", response_model=List[VectorSearchResultDTO], tags=["Conflict"])
def search_vector_db(
    query: str = Query(..., description="Query text to search for"),
    n_results: int = Query(3, description="Number of results to retrieve"),
    work_id: Optional[int] = Query(None, description="Optional work ID to filter by"),
    current_user: UserResponse = Depends(get_current_user),
    vector_repo: IVectorRepository = Depends(get_vector_repo),
    db: Session = Depends(get_db)
):
    try:
        if work_id is not None:
            work = db.query(WorkModel).filter(WorkModel.id == work_id, WorkModel.user_id == current_user.user_id).first()
            if not work:
                raise HTTPException(status_code=403, detail="Access denied to this work.")
        
        results = vector_repo.query_similar(query, n_results, work_id=work_id)
        return [
            VectorSearchResultDTO(
                id=res["id"],
                text=res["text"],
                distance=res["distance"],
                metadata=res["metadata"]
            )
            for res in results
        ]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))