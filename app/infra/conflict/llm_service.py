import os
import json
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, HumanMessage
from app.domain.conflict.repository_interfaces import ILLMService
from app.domain.conflict.models import ConflictReport, GraphData
from app.infra.pipeline.pipeline_service import load_settings

load_dotenv()

class LLMService(ILLMService):
    def __init__(self, settings_path: str = "app/core/settings.yaml"):
        # Load settings via helper
        self.settings = load_settings(settings_path)
        self.api_key = os.environ.get("GRAPHRAG_API_KEY")
        self.model_name = self.settings["completion_models"]["default_completion_model"]["model"]
        
        # Initialize primary LLM
        self.llm = ChatAnthropic(
            model=self.model_name,
            anthropic_api_key=self.api_key,
            max_tokens=4000,
            temperature=0.0
        )
        
        # We define a structured output matching the fields of ConflictReport (excluding graph_visualization which use cases add)
        # Using a dedicated schema for validation
        from pydantic import BaseModel, Field
        
        class ConflictLLMOutput(BaseModel):
            is_conflict: bool = Field(description="True if there is a contradiction, settings violation, or timeline inconsistency with existing story settings, False otherwise.")
            conflicting_sentence: Optional[str] = Field(default=None, description="The exact sentence in the new text chunk causing the conflict.")
            evidence_text: Optional[str] = Field(default=None, description="The existing setting or description from Neo4j/ChromaDB that is violated.")
            evidence_location: Optional[str] = Field(default=None, description="The source/location/file/chunk where the conflicting existing setting is found.")
            reason: Optional[str] = Field(default=None, description="Detailed explanation in Korean of why this is a conflict.")
            recommended_sentence: Optional[str] = Field(default=None, description="Proposed revision in Korean for the new sentence to resolve the conflict.")
            confidence_score: float = Field(description="Confidence score between 0.0 and 1.0.")
            hallucination_rate: float = Field(description="Estimated probability (0.0 to 1.0) of this contradiction judgment being a false positive.")

        self.structured_llm = self.llm.with_structured_output(ConflictLLMOutput)

    def extract_mentions(self, text: str, known_entities: List[str]) -> List[str]:
        """Uses LLM to identify which known entities are referenced in the text."""
        if not known_entities:
            return []
            
        system_prompt = "You are an entity name extractor."
        user_prompt = f"""Given the following text, and a list of known entities, identify which of the known entities are mentioned or referenced (either directly or by clear alias) in the text.
Return ONLY a JSON list of strings representing the matching entity names. Do not write markdown tags.

Known Entities:
{known_entities}

Text:
{text}
"""
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]
        response = self.llm.invoke(messages)
        content = response.content.strip()
        
        # Parse JSON
        if content.startswith("```"):
            lines = content.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines[-1].startswith("```"):
                lines = lines[:-1]
            content = "\n".join(lines).strip()
            
        try:
            return json.loads(content)
        except Exception:
            # Fallback regex search
            matches = []
            for ent in known_entities:
                if ent in text:
                    matches.append(ent)
            return matches

    def check_conflict(
        self,
        text: str,
        source_label: str,
        graph_context_str: str,
        vector_context_str: str
    ) -> ConflictReport:
        """Audits a text chunk against graph and vector context for settings consistency."""
        
        system_prompt = """You are a Story Setting Consistency Auditor. Your job is to read a new story chunk and check if it violates or contradicts any established settings, character facts, relationship timelines, or item locations.

Use BOTH the Graph Context (structured facts) and Vector Context (raw paragraph text) to check for contradictions.

Pay attention to:
- Character status (e.g. alive/dead, present/absent)
- Age, lineage, abilities, and physical traits
- Social relationships (allies, enemies, secret ties)
- Key locations and item ownership/placement
- Timeline order of events

If you detect a conflict:
1. Identify the exact sentence in the new text causing the conflict.
2. Find the contradicting evidence in the Graph or Vector Context.
3. State the exact location/source of that evidence.
4. Give a clear explanation of why it is a conflict in Korean.
5. Recommend a revised version of the new sentence in Korean that resolves the conflict.
6. Rate your confidence (0.0 to 1.0) and estimate the hallucination/false positive rate (0.0 to 1.0).

If there are no conflicts, set `is_conflict` to false. All other text/reason fields should be null, and rating should represent confidence/hallucination rate of safety."""

        user_prompt = f"""New Story Chunk Source: {source_label}
New Story Chunk Text:
{text}

=========================================
ESTABLISHED SETTINGS CONTEXT
=========================================

[Graph Database Context (Neo4j)]
{graph_context_str if graph_context_str else "No direct matching entity nodes found."}

[Vector Database Context (ChromaDB)]
{vector_context_str if vector_context_str else "No similar contexts found in vector store."}

Analyze for consistency and return the structured report.
"""
        
        # Call the structured LLM
        output = self.structured_llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ])
        
        # Map back to domain model ConflictReport
        return ConflictReport(
            is_conflict=output.is_conflict,
            conflicting_sentence=output.conflicting_sentence,
            evidence_text=output.evidence_text,
            evidence_location=output.evidence_location,
            reason=output.reason,
            recommended_sentence=output.recommended_sentence,
            confidence_score=output.confidence_score,
            hallucination_rate=output.hallucination_rate,
            graph_visualization=None  # Use case will populate this if conflict is found
        )
