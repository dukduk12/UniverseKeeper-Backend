from app.domain.conflict.repository_interfaces import IVectorRepository
from app.infra.pipeline.pipeline_service import StoryVectorStore
from typing import List, Dict, Any, Optional

class ChromaDBRepository(IVectorRepository):
    def __init__(self, host: str = None, port: int = None):
        self.vector_store = StoryVectorStore(host=host, port=port)

    def query_similar(self, query_text: str, n_results: int = 3, work_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Queries the vector database for semantically similar raw text chunks."""
        return self.vector_store.query_similar(query_text, n_results, work_id=work_id)

    def delete_all(self):
        """Clears all vectors in ChromaDB."""
        self.vector_store.delete_all()
