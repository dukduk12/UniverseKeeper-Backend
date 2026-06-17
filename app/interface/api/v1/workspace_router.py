import json
import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.workspace.ingest_document_use_case import IngestDocumentUseCase
from app.domain.dto.user_dto import UserResponse
from app.interface.api.v1.auth_router import get_current_user
from app.infra.db.models.episode_model import EpisodeModel
from app.infra.db.session import SessionLocal, get_db
from app.infra.pipeline.pipeline_service import (
    extract_text_node,
    chunk_text_node,
    extract_graph_node,
    load_to_neo4j_node,
    PipelineState,
    load_settings,
    chunk_text
)

router = APIRouter()

class FileIngestResult(BaseModel):
    episode_id: Optional[int] = None
    work_id: int
    file_name: str
    chunks_count: int
    entities_count: int
    relationships_count: int
    loaded_success: bool

def get_ingest_use_case(db: Session = Depends(get_db)) -> IngestDocumentUseCase:
    return IngestDocumentUseCase(db)

@router.post("/workspace/ingest", response_model=FileIngestResult, tags=["Workspace"])
async def ingest_workspace_file(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    genre: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    current_user: UserResponse = Depends(get_current_user),
    use_case: IngestDocumentUseCase = Depends(get_ingest_use_case)
):
    try:
        # Check file extension
        if not file.filename.endswith((".txt", ".docx")):
            raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
            
        file_bytes = await file.read()
        res = use_case.execute(
            file.filename,
            file_bytes,
            title=title,
            genre=genre,
            description=description,
            user_id=current_user.user_id,
        )
        
        return FileIngestResult(
            episode_id=None,
            work_id=res["work_id"],
            file_name=file.filename,
            chunks_count=res["chunks_count"],
            entities_count=res["entities_count"],
            relationships_count=res["relationships_count"],
            loaded_success=res["loaded_success"]
        )
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/workspace/ingest/stream", tags=["Workspace"])
async def ingest_workspace_file_stream(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    genre: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    current_user: UserResponse = Depends(get_current_user),
):
    if not file.filename.endswith((".txt", ".docx")):
        raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
        
    file_bytes = await file.read()
    
    async def event_generator():
        db = SessionLocal()
        try:
            print(f"[SSE Ingestion] Starting ingestion for: {file.filename}")
            yield f"data: {json.dumps({'progress': 10, 'status': 'Parsing document and extracting text...'})}\n\n"
            await asyncio.sleep(0.05)
            
            state: PipelineState = {
                "file_name": file.filename,
                "file_bytes": file_bytes,
                "work_id": None,
                "episode_id": None,
                "raw_text": "",
                "chunks": [],
                "entities": [],
                "relationships": [],
                "loaded_success": False
            }
            
            # Step 1: Extract Text
            extracted = extract_text_node(state)
            state.update(extracted)
            raw_text = state.get("raw_text", "")

            # Create WorkModel linked to authenticated user
            from app.infra.db.models.work_model import WorkModel
            work = WorkModel(
                user_id=current_user.user_id,
                title=title or file.filename,
                genre=genre or "Fantasy",
                description=description or f"Workspace Ingested Work from {file.filename}",
                init_content=raw_text
            )
            db.add(work)
            db.commit()
            db.refresh(work)
            
            state["work_id"] = work.id
            
            # Step 2: Chunk Text
            yield f"data: {json.dumps({'progress': 25, 'status': 'Splitting text into overlapping chunks...'})}\n\n"
            await asyncio.sleep(0.05)
            chunked = chunk_text_node(state)
            state.update(chunked)
            
            chunks = state.get("chunks", [])
            if not chunks:
                yield f"data: {json.dumps({'progress': 100, 'status': 'No text found in document.', 'data': {'work_id': work.id, 'chunks_count': 0, 'entities_count': 0, 'relationships_count': 0, 'loaded_success': False}})}\n\n"
                return
                
            all_entities = []
            all_relationships = []
            
            # Step 3: Extract Graph chunk-by-chunk
            for i, chunk in enumerate(chunks):
                progress_val = int(25 + (i / len(chunks)) * 55)
                yield f"data: {json.dumps({'progress': progress_val, 'status': f'Extracting knowledge graph from chunk {i+1}/{len(chunks)}...'})}\n\n"
                await asyncio.sleep(0.05)
                
                chunk_state: PipelineState = {
                    "file_name": file.filename,
                    "file_bytes": None,
                    "work_id": work.id,
                    "episode_id": None,
                    "raw_text": "",
                    "chunks": [chunk],
                    "entities": [],
                    "relationships": [],
                    "loaded_success": False
                }
                res = extract_graph_node(chunk_state)
                all_entities.extend(res.get("entities", []))
                all_relationships.extend(res.get("relationships", []))
                
            state["entities"] = all_entities
            state["relationships"] = all_relationships
            
            # Step 4: Load to Neo4j
            yield f"data: {json.dumps({'progress': 85, 'status': 'Loading extracted entities and relationships into Neo4j...'})}\n\n"
            await asyncio.sleep(0.05)
            load_to_neo4j_node(state)


            # Step 5: Complete
            yield f"data: {json.dumps({\
                'progress': 100,\
                'status': 'Ingestion complete!',\
                'data': {\
                    'episode_id': None,\
                    'work_id': work.id,\
                    'chunks_count': len(chunks),\
                    'entities_count': len(all_entities),\
                    'relationships_count': len(all_relationships),\
                    'loaded_success': True\
                }\
            })}\n\n"
            print(f"[SSE Ingestion] Completed successfully for: {file.filename}")
            
        except Exception as e:
            print(f"[SSE Ingestion] Error during ingestion: {e}")
            yield f"data: {json.dumps({'progress': 100, 'status': f'Error: {str(e)}', 'data': {'episode_id': None, 'work_id': None, 'chunks_count': 0, 'entities_count': 0, 'relationships_count': 0, 'loaded_success': False}})}\n\n"
        finally:
            db.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/episode/ingest", tags=["Workspace"])
async def ingest_episode(
    work_id: int = Form(...),
    title: str = Form(...),
    content: str = Form(...),
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        # 1. Verify work ownership
        from app.infra.db.models.work_model import WorkModel
        work = db.query(WorkModel).filter(WorkModel.id == work_id, WorkModel.user_id == current_user.user_id).first()
        if not work:
            raise HTTPException(status_code=403, detail="Access denied to this work.")

        # 2. Check if episode already exists, or create new
        episode = db.query(EpisodeModel).filter(
            EpisodeModel.work_id == work_id,
            EpisodeModel.title == title
        ).first()

        if episode:
            episode.content_text = content
            db.commit()
            db.refresh(episode)
        else:
            from sqlalchemy import func
            next_ep_no = db.query(func.max(EpisodeModel.episode_no)).filter(EpisodeModel.work_id == work_id).scalar()
            next_ep_no = (next_ep_no or 0) + 1

            episode = EpisodeModel(
                work_id=work_id,
                episode_no=next_ep_no,
                version=1,
                title=title,
                content_text=content
            )
            db.add(episode)
            db.commit()
            db.refresh(episode)

        # 3. Chunk and load to ChromaDB
        settings = load_settings("app/core/settings.yaml")
        chunk_size = settings["chunking"]["size"]
        chunk_overlap = settings["chunking"]["overlap"]

        chunks = chunk_text(content, chunk_size, chunk_overlap)
        
        from app.infra.pipeline.pipeline_service import StoryVectorStore
        vector_store = StoryVectorStore()
        
        for i, chunk in enumerate(chunks):
            chunk_id = f"{title}_chunk_{i}"
            metadata = {
                "source": title,
                "chunk_index": i,
                "work_id": work_id,
                "episode_id": episode.id
            }
            vector_store.add_chunk(chunk_id, chunk, metadata)

        return {
            "status": "success",
            "message": "Episode ingested and loaded to ChromaDB.",
            "work_id": work_id,
            "episode_id": episode.id,
            "chunks_count": len(chunks)
        }
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


