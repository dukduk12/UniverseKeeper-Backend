import os
import re
import json
import hashlib
import yaml
from io import BytesIO
from typing import TypedDict, List, Dict, Any, Optional
from dotenv import load_dotenv

# LangChain / LangGraph / DB imports
from langgraph.graph import StateGraph, START, END
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, HumanMessage
from neo4j import GraphDatabase
import chromadb
import docx

from app.core.config import settings as app_settings

load_dotenv()

# --- Pipeline State Definition ---

class PipelineState(TypedDict):
    file_name: str
    file_bytes: Optional[bytes]
    work_id: Optional[int]
    episode_id: Optional[int]
    raw_text: str
    chunks: List[str]
    entities: List[Dict[str, Any]]
    relationships: List[Dict[str, Any]]
    loaded_success: bool


# --- ChromaDB Vector Store Helper ---

class StoryVectorStore:
    def __init__(self, host: str = None, port: int = None, collection_name: str = "story_chunks"):
        self.host = host or app_settings.CHROMA_HOST
        self.port = port or app_settings.CHROMA_PORT
        try:
            self.client = chromadb.HttpClient(host=self.host, port=self.port)
            self.collection = self.client.get_or_create_collection(name=collection_name)
            print(f"[StoryVectorStore] Connected to ChromaDB at {self.host}:{self.port}, collection '{collection_name}'.")
        except Exception as e:
            print(f"[StoryVectorStore] Error connecting to ChromaDB: {e}. Falling back to in-memory client.")
            self.client = chromadb.Client()
            self.collection = self.client.get_or_create_collection(name=collection_name)

    def add_chunk(self, chunk_id: str, text: str, metadata: Dict[str, Any]):
        clean_metadata = {k: v for k, v in metadata.items() if v is not None}
        self.collection.add(
            documents=[text],
            metadatas=[clean_metadata],
            ids=[chunk_id]
        )

    def query_similar(self, query_text: str, n_results: int = 3, work_id: Optional[int] = None) -> List[Dict[str, Any]]:
        where_filter = None
        if work_id is not None:
            where_filter = {"work_id": work_id}
            
        results = self.collection.query(
            query_texts=[query_text],
            n_results=n_results,
            where=where_filter
        )
        formatted = []
        if results and "documents" in results and results["documents"]:
            docs = results["documents"][0]
            metadatas = results["metadatas"][0] if results["metadatas"] else [{}] * len(docs)
            distances = results["distances"][0] if "distances" in results and results["distances"] else [0.0] * len(docs)
            ids = results["ids"][0]
            
            for i in range(len(docs)):
                formatted.append({
                    "id": ids[i],
                    "text": docs[i],
                    "metadata": metadatas[i],
                    "distance": distances[i]
                })
        return formatted

    def delete_all(self):
        all_data = self.collection.get()
        if all_data and all_data["ids"]:
            self.collection.delete(ids=all_data["ids"])
            print("[StoryVectorStore] Collection cleared.")


# --- Settings & Utilities ---

def load_settings(settings_path="app/core/settings.yaml"):
    """Loads configuration and replaces environment variable placeholders."""
    if not os.path.exists(settings_path):
        raise FileNotFoundError(f"Configuration settings.yaml not found at {settings_path}")
        
    with open(settings_path, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Replace ${VAR} placeholder with environment variables
    def replace_env(match):
        env_var = match.group(1)
        return os.environ.get(env_var, "")
    
    content = re.sub(r"\$\{([^}]+)\}", replace_env, content)
    return yaml.safe_load(content)

def chunk_text(text: str, size: int, overlap: int) -> List[str]:
    """Splits text into overlapping chunks. Size/overlap are approximated for tokens."""
    char_size = int(size * 1.5)
    char_overlap = int(overlap * 1.5)
    
    chunks = []
    start = 0
    while start < len(text):
        end = start + char_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start += (char_size - char_overlap)
    return chunks

def get_cache_path(chunk_text, system_prompt, cache_dir="cache"):
    """Generates unique file path for caching based on MD5 of prompt and chunk."""
    os.makedirs(cache_dir, exist_ok=True)
    hash_input = (chunk_text + system_prompt).encode("utf-8")
    hash_val = hashlib.md5(hash_input).hexdigest()
    return os.path.join(cache_dir, f"{hash_val}.json")


# ==================== LangGraph Nodes ====================

def extract_text_node(state: PipelineState) -> Dict[str, Any]:
    """Node: Reads input document from memory or fallback path and extracts text."""
    file_name = state.get("file_name", "document.txt")
    file_bytes = state.get("file_bytes")
    
    print(f"[Node: extract_text] Reading document: {file_name}")
    
    if file_bytes is None:
        # Fallback if raw_text is already populated
        return {"raw_text": state.get("raw_text", "")}
        
    if file_name.endswith(".docx"):
        doc = docx.Document(BytesIO(file_bytes))
        full_text = []
        for para in doc.paragraphs:
            if para.text.strip():
                full_text.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_text:
                    full_text.append(" | ".join(row_text))
        raw_text = "\n\n".join(full_text)
    else:
        # Assume plain text (.txt)
        raw_text = file_bytes.decode("utf-8", errors="ignore")
        
    return {"raw_text": raw_text}

def chunk_text_node(state: PipelineState) -> Dict[str, Any]:
    """Node: Splits raw text into chunks."""
    settings = load_settings()
    chunk_size = settings["chunking"]["size"]
    chunk_overlap = settings["chunking"]["overlap"]
    
    raw_text = state.get("raw_text", "")
    print(f"[Node: chunk_text] Splitting text into chunks (size={chunk_size}, overlap={chunk_overlap})...")
    chunks = chunk_text(raw_text, chunk_size, chunk_overlap)
    print(f"[Node: chunk_text] Created {len(chunks)} chunks.")
    return {"chunks": chunks}

def extract_graph_node(state: PipelineState, progress_callback=None) -> Dict[str, Any]:
    """Node: Loops through chunks and calls LLM to extract graph. Uses local caching."""
    settings = load_settings()
    api_key = os.environ.get("GRAPHRAG_API_KEY") or app_settings.GRAPHRAG_API_KEY
    model_name = settings["completion_models"]["default_completion_model"]["model"]
    cache_dir = settings["cache"]["storage"]["base_dir"]
    
    prompt_path = settings["extract_graph"]["prompt"]
    with open(prompt_path, "r", encoding="utf-8") as f:
        system_prompt = f.read()
        
    if not api_key:
        raise ValueError("GRAPHRAG_API_KEY is not configured.")
        
    primary_llm = ChatAnthropic(
        model=model_name,
        anthropic_api_key=api_key,
        max_tokens=4000,
        temperature=0.0
    )
    fallback_llm = ChatAnthropic(
        model="claude-3-5-haiku-20241022",
        anthropic_api_key=api_key,
        max_tokens=4000,
        temperature=0.0
    )
    llm = primary_llm.with_fallbacks([fallback_llm])
    
    chunks = state.get("chunks", [])
    all_entities = []
    all_relationships = []
    
    print(f"[Node: extract_graph] Processing {len(chunks)} chunks...")
    for i, chunk in enumerate(chunks):
        if progress_callback:
            progress_callback(i, len(chunks))
        # Check cache

        cache_file = get_cache_path(chunk, system_prompt, cache_dir)
        if os.path.exists(cache_file):
            with open(cache_file, "r", encoding="utf-8") as f:
                graph_data = json.load(f)
        else:
            user_prompt = f"""Below is a text chunk from the story settings.
Extract entities and relationships from this text following the system instructions.
You MUST respond ONLY with a JSON object in the following format. Do not add any markdown blocks (like ```json), explanations, or notes.

Required JSON format:
{{
  "entities": [
    {{
      "name": "Entity Name",
      "type": "character | faction | foreshadowing | historical_context | location | event | item",
      "description": "Detailed description of the entity in Korean or English"
    }}
  ],
  "relationships": [
    {{
      "source": "Source Entity Name",
      "target": "Target Entity Name",
      "description": "Detailed description of their relationship and context in Korean or English"
    }}
  ]
}}

Text Chunk:
{chunk}
"""
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt)
            ]
            response = llm.invoke(messages)
            response_text = response.content.strip()
            
            clean_text = response_text
            if clean_text.startswith("```"):
                lines = clean_text.splitlines()
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines[-1].startswith("```"):
                    lines = lines[:-1]
                clean_text = "\n".join(lines).strip()
                
            try:
                graph_data = json.loads(clean_text)
            except json.JSONDecodeError as je:
                raise ValueError(f"Failed to parse LLM response as JSON: {je}")
                
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(graph_data, f, ensure_ascii=False, indent=2)
                
        all_entities.extend(graph_data.get("entities", []))
        all_relationships.extend(graph_data.get("relationships", []))
        
    return {"entities": all_entities, "relationships": all_relationships}

def load_to_neo4j_node(state: PipelineState) -> Dict[str, Any]:
    """Node: Connects to Neo4j and loads the extracted graph data."""
    entities = state.get("entities", [])
    relationships = state.get("relationships", [])
    work_id = state.get("work_id")
    episode_id = state.get("episode_id")
    
    neo4j_uri = os.environ.get("NEO4J_URI") or app_settings.NEO4J_URI
    neo4j_user = os.environ.get("NEO4J_USERNAME") or app_settings.NEO4J_USERNAME
    neo4j_pass = os.environ.get("NEO4J_PASSWORD") or app_settings.NEO4J_PASSWORD
    
    driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_pass))
    
    valid_labels = {
        "character": "Character",
        "faction": "Faction",
        "foreshadowing": "Foreshadowing",
        "historical_context": "HistoricalContext",
        "location": "Location",
        "event": "Event",
        "item": "Item"
    }
    
    with driver.session() as session:
        # Load Entities
        for ent in entities:
            name = ent.get("name")
            type_str = ent.get("type", "other").lower()
            description = ent.get("description", "")
            if not name:
                continue
                
            label = valid_labels.get(type_str, "Other")
            query = f"""
            MERGE (e:{label}:Entity {{work_id: $work_id, name: $name}})
            SET e.type = $type
            SET e.episode_id = $episode_id
            SET e.episode_ids = CASE
                WHEN $episode_id IS NULL THEN coalesce(e.episode_ids, [])
                WHEN $episode_id IN coalesce(e.episode_ids, []) THEN e.episode_ids
                ELSE coalesce(e.episode_ids, []) + $episode_id
            END
            WITH e
            SET e.description = CASE 
                WHEN e.description IS NULL THEN $description 
                WHEN e.description = $description THEN e.description
                ELSE e.description + " | " + $description 
            END
            """
            session.run(
                query,
                name=name,
                type=type_str,
                description=description,
                work_id=work_id,
                episode_id=episode_id,
            )
            
        # Load Relationships
        for rel in relationships:
            source = rel.get("source")
            target = rel.get("target")
            description = rel.get("description", "")
            if not source or not target:
                continue
                
            query = """
            MERGE (s:Entity {work_id: $work_id, name: $source})
            MERGE (t:Entity {work_id: $work_id, name: $target})
            MERGE (s)-[r:RELATED]->(t)
            SET r.work_id = $work_id
            SET r.episode_id = $episode_id
            SET r.episode_ids = CASE
                WHEN $episode_id IS NULL THEN coalesce(r.episode_ids, [])
                WHEN $episode_id IN coalesce(r.episode_ids, []) THEN r.episode_ids
                ELSE coalesce(r.episode_ids, []) + $episode_id
            END
            SET r.description = CASE 
                WHEN r.description IS NULL THEN $description
                WHEN r.description = $description THEN r.description
                ELSE r.description + " | " + $description
            END
            """
            session.run(
                query,
                source=source,
                target=target,
                description=description,
                work_id=work_id,
                episode_id=episode_id,
            )
            
    driver.close()
    return {"loaded_success": True}

def load_to_chromadb_node(state: PipelineState) -> Dict[str, Any]:
    """Node: Connects to ChromaDB and loads the text chunks."""
    chunks = state.get("chunks", [])
    file_name = state.get("file_name", "unknown")
    work_id = state.get("work_id")
    episode_id = state.get("episode_id")
    
    vector_store = StoryVectorStore()
    for i, chunk in enumerate(chunks):
        chunk_id = f"{file_name}_chunk_{i}"
        metadata = {
            "source": file_name,
            "chunk_index": i,
            "work_id": work_id,
            "episode_id": episode_id
        }
        vector_store.add_chunk(chunk_id, chunk, metadata)
        
    return {}

# ==================== Build & Compile Workflow ====================

def build_workflow():
    builder = StateGraph(PipelineState)
    
    builder.add_node("extract_text", extract_text_node)
    builder.add_node("chunk_text", chunk_text_node)
    builder.add_node("extract_graph", extract_graph_node)
    builder.add_node("load_to_neo4j", load_to_neo4j_node)
    builder.add_node("load_to_chromadb", load_to_chromadb_node)
    
    builder.add_edge(START, "extract_text")
    builder.add_edge("extract_text", "chunk_text")
    builder.add_edge("chunk_text", "extract_graph")
    builder.add_edge("extract_graph", "load_to_neo4j")
    builder.add_edge("load_to_neo4j", "load_to_chromadb")
    builder.add_edge("load_to_chromadb", END)
    
    return builder.compile()
