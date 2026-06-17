from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from app.domain.conflict.models import GraphData, ConflictReport

class IConflictRepository(ABC):
    @abstractmethod
    def get_existing_entities(self, work_id: Optional[int] = None) -> List[str]:
        """Returns names of all existing entities in the database."""
        pass

    @abstractmethod
    def query_graph_context(self, entity_names: List[str], work_id: Optional[int] = None) -> Dict[str, Any]:
        """Fetches structured node details and relationship lists for given entities."""
        pass

    @abstractmethod
    def query_subgraph(self, entity_names: List[str], work_id: Optional[int] = None) -> GraphData:
        """Fetches nodes and edges representing the related local subgraph for visualization."""
        pass

class IVectorRepository(ABC):
    @abstractmethod
    def query_similar(self, query_text: str, n_results: int = 3, work_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Queries the vector store for semantically similar raw text chunks."""
        pass

class ILLMService(ABC):
    @abstractmethod
    def extract_mentions(self, text: str, known_entities: List[str]) -> List[str]:
        """Uses LLM to identify which known entities are referenced in the text."""
        pass

    @abstractmethod
    def check_conflict(
        self,
        text: str,
        source_label: str,
        graph_context_str: str,
        vector_context_str: str
    ) -> ConflictReport:
        """Audits a text chunk against graph and vector context for settings consistency."""
        pass
