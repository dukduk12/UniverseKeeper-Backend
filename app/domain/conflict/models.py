from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional

class VisualNode(BaseModel):
    id: str
    label: str
    properties: Dict[str, Any] = Field(default_factory=dict)

class VisualEdge(BaseModel):
    source: str
    target: str
    label: str = "RELATED"
    properties: Dict[str, Any] = Field(default_factory=dict)

class GraphData(BaseModel):
    nodes: List[VisualNode] = Field(default_factory=list)
    edges: List[VisualEdge] = Field(default_factory=list)

class ConflictReport(BaseModel):
    is_conflict: bool
    conflicting_sentence: Optional[str] = None
    evidence_text: Optional[str] = None
    evidence_location: Optional[str] = None
    reason: Optional[str] = None
    recommended_sentence: Optional[str] = None
    confidence_score: float = 0.0
    hallucination_rate: float = 0.0
    graph_visualization: Optional[GraphData] = None
