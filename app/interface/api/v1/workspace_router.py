import json
import asyncio
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from app.application.workspace.ingest_document_use_case import IngestDocumentUseCase
from app.infra.pipeline.pipeline_service import (
    extract_text_node,
    chunk_text_node,
    extract_graph_node,
    load_to_neo4j_node,
    load_to_chromadb_node,
    PipelineState
)

router = APIRouter()

class FileIngestResult(BaseModel):
    file_name: str
    chunks_count: int
    entities_count: int
    relationships_count: int
    loaded_success: bool

class IngestTextRequest(BaseModel):
    file_name: str
    text: str
    mode: str = "all"  # "graph" (Neo4j only), "vector" (ChromaDB only), or "all"

def get_ingest_use_case() -> IngestDocumentUseCase:
    return IngestDocumentUseCase()

@router.post("/workspace/ingest", response_model=FileIngestResult, tags=["Workspace"])
async def ingest_workspace_file(
    file: UploadFile = File(...),
    mode: str = "all",
    use_case: IngestDocumentUseCase = Depends(get_ingest_use_case)
):
    try:
        # Check file extension
        if not file.filename.endswith((".txt", ".docx")):
            raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
            
        file_bytes = await file.read()
        res = use_case.execute(file.filename, file_bytes, mode=mode)
        
        return FileIngestResult(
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

@router.post("/workspace/ingest/text", response_model=FileIngestResult, tags=["Workspace"])
async def ingest_workspace_text(
    payload: IngestTextRequest,
    use_case: IngestDocumentUseCase = Depends(get_ingest_use_case)
):
    try:
        file_bytes = payload.text.encode("utf-8")
        res = use_case.execute(payload.file_name, file_bytes, mode=payload.mode)
        
        return FileIngestResult(
            file_name=payload.file_name,
            chunks_count=res["chunks_count"],
            entities_count=res["entities_count"],
            relationships_count=res["relationships_count"],
            loaded_success=res["loaded_success"]
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/workspace/ingest/stream", tags=["Workspace"])
async def ingest_workspace_file_stream(
    file: UploadFile = File(...),
    mode: str = "all"
):
    if not file.filename.endswith((".txt", ".docx")):
        raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
        
    file_bytes = await file.read()
    
    async def event_generator():
        try:
            print(f"[SSE Ingestion] Starting ingestion for: {file.filename} (mode: {mode})")
            yield f"data: {json.dumps({'progress': 10, 'status': 'Parsing document and extracting text...'})}\n\n"
            await asyncio.sleep(0.05)
            
            state: PipelineState = {
                "file_name": file.filename,
                "file_bytes": file_bytes,
                "raw_text": "",
                "chunks": [],
                "entities": [],
                "relationships": [],
                "loaded_success": False
            }
            
            # Step 1: Extract Text
            extracted = extract_text_node(state)
            state.update(extracted)
            
            # Step 2: Chunk Text
            yield f"data: {json.dumps({'progress': 25, 'status': 'Splitting text into overlapping chunks...'})}\n\n"
            await asyncio.sleep(0.05)
            chunked = chunk_text_node(state)
            state.update(chunked)
            
            chunks = state.get("chunks", [])
            if not chunks:
                yield f"data: {json.dumps({'progress': 100, 'status': 'No text found in document.', 'data': {'chunks_count': 0, 'entities_count': 0, 'relationships_count': 0, 'loaded_success': False}})}\n\n"
                return
                
            all_entities = []
            all_relationships = []
            
            # Step 3: Extract Graph chunk-by-chunk (only for graph/all modes)
            if mode in ("graph", "all"):
                for i, chunk in enumerate(chunks):
                    progress_val = int(25 + (i / len(chunks)) * 55)
                    yield f"data: {json.dumps({'progress': progress_val, 'status': f'Extracting knowledge graph from chunk {i+1}/{len(chunks)}...'})}\n\n"
                    await asyncio.sleep(0.05)
                    
                    chunk_state = {
                        "file_name": file.filename,
                        "file_bytes": None,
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
            else:
                # If mode is vector-only, chunking progress goes to 50%
                yield f"data: {json.dumps({'progress': 50, 'status': 'Skipping knowledge graph extraction (Vector-only mode)'})}\n\n"
                await asyncio.sleep(0.05)
                
            # Step 5: Load to ChromaDB (only for vector/all modes)
            if mode in ("vector", "all"):
                yield f"data: {json.dumps({'progress': 90 if mode == 'all' else 80, 'status': 'Loading text chunks into ChromaDB...'})}\n\n"
                await asyncio.sleep(0.05)
                load_to_chromadb_node(state)
            else:
                yield f"data: {json.dumps({'progress': 95, 'status': 'Skipping Vector DB loading (Graph-only mode)'})}\n\n"
                await asyncio.sleep(0.05)
                
            # Step 6: Complete
            yield f"data: {json.dumps({\
                'progress': 100,\
                'status': 'Ingestion complete!',\
                'data': {\
                    'chunks_count': len(chunks),\
                    'entities_count': len(all_entities),\
                    'relationships_count': len(all_relationships),\
                    'loaded_success': True\
                }\
            })}\n\n"
            print(f"[SSE Ingestion] Completed successfully for: {file.filename}")
            
        except Exception as e:
            print(f"[SSE Ingestion] Error during ingestion: {e}")
            yield f"data: {json.dumps({'progress': 100, 'status': f'Error: {str(e)}', 'data': {'chunks_count': 0, 'entities_count': 0, 'relationships_count': 0, 'loaded_success': False}})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
