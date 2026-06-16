from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from pydantic import BaseModel
from app.application.workspace.ingest_document_use_case import IngestDocumentUseCase

router = APIRouter()

class FileIngestResult(BaseModel):
    file_name: str
    chunks_count: int
    entities_count: int
    relationships_count: int
    loaded_success: bool

def get_ingest_use_case() -> IngestDocumentUseCase:
    return IngestDocumentUseCase()

@router.post("/workspace/ingest", response_model=FileIngestResult, tags=["Workspace"])
async def ingest_workspace_file(
    file: UploadFile = File(...),
    use_case: IngestDocumentUseCase = Depends(get_ingest_use_case)
):
    try:
        # Check file extension
        if not file.filename.endswith((".txt", ".docx")):
            raise HTTPException(status_code=400, detail="Only .txt and .docx file formats are supported.")
            
        file_bytes = await file.read()
        res = use_case.execute(file.filename, file_bytes)
        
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
