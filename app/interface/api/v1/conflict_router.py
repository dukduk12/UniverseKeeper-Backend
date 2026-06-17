import os
import json
import asyncio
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


# --- API Endpoints ---
@router.post("/conflict/check", response_model=ConflictCheckResponse, tags=["Conflict"])
async def check_uploaded_file_conflict(
    file: UploadFile = File(...),
    work_id: Optional[int] = Form(None),
    title: Optional[str] = Form(None),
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
            
        # 1. Fetch WorkModel
        if work_id is not None:
            work = db.query(WorkModel).filter(WorkModel.id == work_id).first()
            if not work:
                raise HTTPException(status_code=404, detail="Selected work not found.")
        else:
            work = db.query(WorkModel).order_by(WorkModel.id.desc()).first()

        if not work:
            user = db.query(UserModel).first()
            if not user:
                user = UserModel(email="system@example.com", password_hash="system_hashed", user_name="System", role="SYSTEM")
                db.add(user)
                db.commit()
                db.refresh(user)
            work = WorkModel(
                user_id=user.user_id,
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
            report = use_case.execute(chunk, label)
            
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
                
            # 1. Fetch WorkModel
            if work_id is not None:
                work = db.query(WorkModel).filter(WorkModel.id == work_id).first()
                if not work:
                    raise HTTPException(status_code=404, detail="Selected work not found.")
            else:
                work = db.query(WorkModel).order_by(WorkModel.id.desc()).first()

            if not work:
                user = db.query(UserModel).first()
                if not user:
                    user = UserModel(email="system@example.com", password_hash="system_hashed", user_name="System", role="SYSTEM")
                    db.add(user)
                    db.commit()
                    db.refresh(user)
                work = WorkModel(
                    user_id=user.user_id,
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
                report = use_case.execute(chunk, label)
                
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