import os
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
from io import BytesIO
import docx

# Import use cases and interfaces
from app.domain.conflict.repository_interfaces import IConflictRepository, IVectorRepository, ILLMService
from app.application.conflict.analyze_conflict_use_case import AnalyzeConflictUseCase
from app.infra.conflict.neo4j_repository import Neo4jRepository
from app.infra.conflict.chromadb_repository import ChromaDBRepository
from app.infra.conflict.llm_service import LLMService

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

class ConflictCheckResponse(BaseModel):
    file_name: str
    checked_chunks: int
    is_conflict: bool
    conflicts: List[ChunkConflictReport]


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
                    hallucination_rate=report.hallucination_rate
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
