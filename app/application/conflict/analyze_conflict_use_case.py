from typing import List, Optional
from app.domain.conflict.repository_interfaces import IConflictRepository, IVectorRepository, ILLMService
from app.domain.conflict.models import ConflictReport, GraphData

class AnalyzeConflictUseCase:
    def __init__(
        self,
        conflict_repo: IConflictRepository,
        vector_repo: IVectorRepository,
        llm_service: ILLMService
    ):
        self.conflict_repo = conflict_repo
        self.vector_repo = vector_repo
        self.llm_service = llm_service

    def execute(self, text: str, source_label: str, work_id: Optional[int] = None) -> ConflictReport:
        """Runs the hybrid Graph-Vector audit checking pipeline."""
        print(f"\n--- [Clean-Arch UseCase] Analyzing chunk: {source_label} ---")
        
        # 1. Get all known entities from Neo4j
        known_entities = self.conflict_repo.get_existing_entities(work_id=work_id)
        
        # 2. Extract which known entities are mentioned
        mentions = self.llm_service.extract_mentions(text, known_entities)
        print(f"[UseCase] Mentioned entities: {mentions}")
        
        # 3. Query Neo4j for entities and relationships
        graph_context = self.conflict_repo.query_graph_context(mentions, work_id=work_id)
        
        # 4. Query ChromaDB for semantic similarity
        vector_context = self.vector_repo.query_similar(text, n_results=3, work_id=work_id)
        
        # 5. Format graph context for LLM
        graph_context_str = ""
        if graph_context["entities"]:
            graph_context_str += "Entities:\n"
            for ent in graph_context["entities"]:
                graph_context_str += f"- {ent['name']} ({ent['type']}): {ent['description']}\n"
        if graph_context["relationships"]:
            graph_context_str += "\nRelationships:\n"
            for rel in graph_context["relationships"]:
                graph_context_str += f"- {rel['source']} -> {rel['target']}: {rel['description']}\n"
                
        # 6. Format vector context for LLM
        vector_context_str = ""
        for i, res in enumerate(vector_context):
            meta = res["metadata"]
            loc = meta.get("source", "Unknown Location")
            vector_context_str += f"[Evidence {i+1}] Location: {loc}\nText: {res['text']}\n\n"
            
        # 7. Audit with LLM
        report = self.llm_service.check_conflict(
            text=text,
            source_label=source_label,
            graph_context_str=graph_context_str,
            vector_context_str=vector_context_str
        )
        
        # 8. Query and append subgraph visualization
        if mentions:
            subgraph = self.conflict_repo.query_subgraph(mentions, work_id=work_id)
            report.graph_visualization = subgraph
        else:
            report.graph_visualization = GraphData()
            
        print(f"[UseCase] Conflict Detection Complete. Result: {report.is_conflict}")
        return report
