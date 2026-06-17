from typing import Dict, Any
from sqlalchemy.orm import Session

from app.infra.db.models.user_model import UserModel
from app.infra.db.models.work_model import WorkModel
from app.infra.pipeline.pipeline_service import (
    extract_text_node,
    chunk_text_node,
    extract_graph_node,
    load_to_neo4j_node,
    load_to_chromadb_node,
    PipelineState
)

class IngestDocumentUseCase:
    def __init__(self, db: Session):
        self.db = db

    def execute(
        self,
        file_name: str,
        file_bytes: bytes,
        title: str | None = None,
        genre: str | None = None,
        description: str | None = None,
        user_id: int | None = None,
    ) -> Dict[str, Any]:
        """Stores the uploaded document as a new work in RDB, then loads extracted graph data into Neo4j and ChromaDB."""
        print(f"\n--- [Clean-Arch UseCase] Ingesting document: {file_name} ---")
        
        state: PipelineState = {
            "file_name": file_name,
            "file_bytes": file_bytes,
            "work_id": None,
            "episode_id": None,
            "raw_text": "",
            "chunks": [],
            "entities": [],
            "relationships": [],
            "loaded_success": False
        }
        
        # 1. Extract Text
        state.update(extract_text_node(state))
        raw_text = state.get("raw_text", "")

        # 2. Get user by user_id if provided, otherwise fallback to first user or system user
        user = None
        if user_id is not None:
            user = self.db.query(UserModel).filter(UserModel.user_id == user_id).first()
        if not user:
            user = self.db.query(UserModel).first()
            
        if not user:
            user = UserModel(
                email="system@example.com",
                password_hash="system_hashed",
                user_name="System",
                role="SYSTEM"
            )
            self.db.add(user)
            self.db.commit()
            self.db.refresh(user)

        # 3. Create WorkModel
        work = WorkModel(
            user_id=user.user_id,
            title=title or file_name,
            genre=genre or "Fantasy",
            description=description or f"Workspace Ingested Work from {file_name}",
            init_content=raw_text
        )
        self.db.add(work)

        self.db.commit()
        self.db.refresh(work)
        
        state["work_id"] = work.id
        
        # 4. Chunk Text
        state.update(chunk_text_node(state))
        
        # 5. Ingest Graph context (Neo4j)
        state.update(extract_graph_node(state))
        load_to_neo4j_node(state)
            
        state["loaded_success"] = True
        
        return {
            "work_id": work.id,
            "title": file_name,
            "chunks_count": len(state.get("chunks", [])),
            "entities_count": len(state.get("entities", [])),
            "relationships_count": len(state.get("relationships", [])),
            "loaded_success": state.get("loaded_success", False)
        }
