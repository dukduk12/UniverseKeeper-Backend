from typing import Dict, Any
from app.infra.pipeline.pipeline_service import build_workflow, PipelineState

class IngestDocumentUseCase:
    def execute(self, file_name: str, file_bytes: bytes) -> Dict[str, Any]:
        """Runs the LangGraph ingestion pipeline in-memory."""
        print(f"\n--- [Clean-Arch UseCase] Ingesting document: {file_name} ---")
        
        # Run LangGraph pipeline
        workflow = build_workflow()
        initial_state: PipelineState = {
            "file_name": file_name,
            "file_bytes": file_bytes,
            "raw_text": "",
            "chunks": [],
            "entities": [],
            "relationships": [],
            "loaded_success": False
        }
        
        final_output = workflow.invoke(initial_state)
        
        return {
            "title": file_name,
            "chunks_count": len(final_output.get("chunks", [])),
            "entities_count": len(final_output.get("entities", [])),
            "relationships_count": len(final_output.get("relationships", [])),
            "loaded_success": final_output.get("loaded_success", False)
        }
