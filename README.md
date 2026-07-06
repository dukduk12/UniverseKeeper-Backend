# 🌌 UniverseKeeper Backend
> **Automated Canon Management & Conflict Detection System for Long-Form Fiction**

> **Project Presentation (PPT)** : [View Presentation Slides](https://drive.google.com/file/d/1qywWod93HvjjMrp6TZfJgMlvis_hLyp8/view?usp=sharing)
>
> **Demo Video** : [Watch Demo Video](https://drive.google.com/file/d/1UkjKeY4lo7VIQc1NGfwo5Q8vwc7BPGEL/view?usp=drive_link)

![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-teal)
![Neo4j](https://img.shields.io/badge/GraphDB-Neo4j-008CC1)
![ChromaDB](https://img.shields.io/badge/VectorDB-Chroma-green)
![PostgreSQL](https://img.shields.io/badge/RDB-PostgreSQL-336791)
![Streamlit](https://img.shields.io/badge/Streamlit-Frontend-red)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED)

## Overview

UniverseKeeper is a backend system that helps writers and studios manage the internal consistency ("canon") of long-running fiction. It ingests episode manuscripts and world-setting documents, extracts entities and relationships into a **Neo4j knowledge graph**, stores raw text chunks in a **Chroma vector database**, and uses an LLM to detect contradictions between newly written chapters and previously established canon.

Rather than a simple keyword-based checker, the system combines **Graph Retrieval** (current canon structure) with **Vector Retrieval** (original source evidence) so that an LLM can make a grounded, evidence-backed judgment on every new chapter — flagging genuine conflicts while distinguishing them from new plot developments.

---

## Key Features

* 📄 Document ingestion pipeline for `.txt` / `.docx` episode manuscripts and setting documents
* 🧠 Automatic entity & relationship extraction into a Neo4j knowledge graph
* 🔍 Hybrid Graph + Vector retrieval for canon-conflict validation
* ⚖️ Canon Review classification beyond binary conflict detection (`NEW_CANON`, `CANON_UPDATE`, `POTENTIAL_PLOT`, etc.)
* 📡 Server-Sent Events (SSE) streaming for ingestion & conflict-check progress
* 🔐 JWT-based authentication (access/refresh tokens, email verification)
* 🕸️ Entity & subgraph query APIs for exploring the world's canon graph

---

## Tech Stack

### Language & Framework
* Python
* FastAPI

### Data Pipeline & Storage
* PostgreSQL — operational/service data (users, works, jobs, canon review status)
* Neo4j — canon knowledge graph (entities, relationships, world rules)
* Chroma DB — vector store for raw-text chunk embeddings and semantic search

### AI & Retrieval
* LLM-based entity/relationship extraction and canon-event judgment
* Hybrid Graph + Vector retrieval (role-separated, not score-weighted by default)

### Infra
* Docker / Docker Compose
* Streamlit (frontend)

---

## Prerequisites

Before running this project, make sure the following are installed:

* Docker
* Docker Compose

Create a `.env` file in the project root:

```ini
GRAPHRAG_API_KEY=your_llm_api_key
LANGCHAIN_TRACING_V2=false
LANGCHAIN_API_KEY=your_langchain_api_key
LANGCHAIN_PROJECT=your_project_name
LANGCHAIN_ENDPOINT=https://api.smith.langchain.com
```

---

## How to Run

### 1. Build the images

```bash
docker compose build
```

Build targets: `be-api-server:latest`, `be-frontend:latest`

### 2. Start the stack

```bash
docker compose up -d
```

| Service | Container | Host Port | Description |
|---|---|---|---|
| api-server | story_api_server | 8001 | FastAPI backend |
| db | story_postgres | 5432 | PostgreSQL |
| neo4j | story_neo4j | 7474, 7687 | Neo4j HTTP/Bolt |
| chroma | story_chroma | 8000 | ChromaDB |
| frontend | story_frontend | 8501 | Streamlit |

### 3. Open the API docs

```text
http://localhost:8001/docs
http://localhost:8001/redoc
```

> **Note:** The frontend container runs `streamlit run app.py`. If `app.py` is missing from the project root, the frontend service may exit on startup.

---

## Project Structure

```text
.
├── app/
│   ├── services/
│   │   ├── rag_service.py
│   │   ├── retrieval_service.py
│   │   ├── graph_retriever.py
│   │   ├── vector_retriever.py
│   │   └── hybrid_retriever.py
│   ├── application/
│   │   └── services.py
│   └── infra/
│       ├── neo4j.py
│       ├── vector_store.py
│       └── embeddings.py
├── docker-compose.yml
└── README.md
```

---

## Expected Impact

* Reduces manual continuity-checking time for writers and editors
* Converts a growing body of manuscripts into a queryable, structured canon graph
* Enables evidence-grounded conflict detection instead of blind LLM judgment
* Distinguishes genuine canon conflicts from intentional plot twists, reducing false positives
* Supports faster, more confident revision and editorial decisions

---

## Vision

UniverseKeeper aims to give long-form fiction the same consistency guarantees that structured knowledge bases give technical documentation — turning scattered episode drafts and setting documents into a living, queryable canon graph, backed by traceable source evidence, so that writers can focus on storytelling instead of continuity bookkeeping.

---

## API Reference

Authenticated endpoints require an access token in the request header:

```
Authorization: Bearer <access_token>
```

### Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/` | No | Check API server status |

Response:

```json
{
  "status": "healthy",
  "service": "UniverseKeeper Backend Server"
}
```

### Auth

Base path: `/api/v1/auth`

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/email/send` | No | Send a verification code for signup or password reset |
| POST | `/login` | No | Log in and issue an access/refresh token |
| POST | `/logout` | Yes | Log out the current user |
| POST | `/refresh` | No | Reissue an access token using a refresh token |
| POST | `/password/reset` | No | Reset a password using an email verification code |
| GET | `/me` | Yes | Get the currently logged-in user |

**Request examples**

`POST /api/v1/auth/email/send`

```json
{
  "email": "user@example.com",
  "purpose": "SIGNUP"
}
```

`POST /api/v1/auth/login`

```json
{
  "email": "user@example.com",
  "password": "password"
}
```

`POST /api/v1/auth/refresh`

```json
{
  "refresh_token": "<refresh_token>"
}
```

`POST /api/v1/auth/password/reset`

```json
{
  "email": "user@example.com",
  "code": "123456",
  "new_password": "new-password"
}
```

### Users

Base path: `/api/v1/users`

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/signup` | No | Sign up a new user |
| PUT | `/{userId}` | Yes | Update a user's display name |
| DELETE | `/{userId}` | Yes | Delete a user |

**Request examples**

`POST /api/v1/users/signup`

```json
{
  "email": "user@example.com",
  "password": "password",
  "user_name": "User",
  "code": "123456"
}
```

`PUT /api/v1/users/{userId}`

```json
{
  "user_name": "New Name"
}
```

**User response**

```json
{
  "user_id": 1,
  "email": "user@example.com",
  "user_name": "User",
  "role": "USER"
}
```

### Workspace

Base path: `/api/v1`

| Method | Path | Auth | Content-Type | Description |
|---|---|---|---|---|
| POST | `/workspace/ingest` | No | `multipart/form-data` | Save a `.txt`/`.docx` document as an Episode and load it into the graph DB |
| POST | `/workspace/ingest/stream` | No | `multipart/form-data` | Stream document ingestion progress via SSE |

**Form fields**

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | file | Yes | The `.txt` or `.docx` file to upload |
| `work_id` | integer | Yes | ID of the work to attach the graph to |
| `episode_no` | integer | No | Episode number (default: 1) |
| `version` | integer | No | Episode version (default: 1) |
| `title` | string | No | Episode title (default: file name) |

**Response**

```json
{
  "episode_id": 1,
  "work_id": 1,
  "file_name": "setting.txt",
  "chunks_count": 10,
  "entities_count": 5,
  "relationships_count": 4,
  "loaded_success": true
}
```

### Conflict

Base path: `/api/v1`

| Method | Path | Auth | Content-Type | Description |
|---|---|---|---|---|
| POST | `/conflict/check` | No | `multipart/form-data` | Check an uploaded document for conflicts against existing canon/source evidence |
| POST | `/conflict/check/stream` | No | `multipart/form-data` | Stream conflict-validation progress via SSE |

**Form fields**

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | file | Yes | The `.txt` or `.docx` file to validate |

**Response**

```json
{
  "file_name": "chapter-01.txt",
  "checked_chunks": 8,
  "is_conflict": true,
  "conflicts": [
    {
      "chunk_index": 0,
      "chunk_text": "Body text chunk",
      "is_conflict": true,
      "conflicting_sentence": "Conflicting sentence",
      "evidence_text": "Evidence sentence",
      "evidence_location": "setting.txt - Chunk 1",
      "reason": "Reason for the conflict",
      "recommended_sentence": "Recommended revision",
      "confidence_score": 0.87,
      "hallucination_rate": 0.12,
      "graph_visualization": {
        "nodes": [],
        "edges": []
      }
    }
  ]
}
```

### Graph

Base path: `/api/v1`

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/entities` | No | List entity names stored in Neo4j |
| GET | `/entities/{entity_name}` | No | Get details and relationships for a specific entity |
| GET | `/entities/{entity_name}/subgraph` | No | Get the subgraph surrounding a specific entity |

**Entity detail response**

```json
{
  "entity": {
    "name": "Ian Rubel",
    "type": "Character",
    "description": "A character bearing the Chronicler's Stigma"
  },
  "relationships": [
    {
      "source": "Ian Rubel",
      "target": "Chronicler's Stigma",
      "description": "HAS_STIGMA"
    }
  ]
}
```

**Subgraph response**

```json
{
  "nodes": [
    {
      "id": "Ian Rubel",
      "label": "Ian Rubel",
      "properties": {}
    }
  ],
  "edges": [
    {
      "source": "Ian Rubel",
      "target": "Chronicler's Stigma",
      "label": "HAS_STIGMA",
      "properties": {}
    }
  ]
}
```

## Hybrid Graph-Vector Retrieval Architecture

This section documents the GraphDB (Neo4j) + VectorDB hybrid retrieval architecture currently used in the project, ready to be dropped directly into a README.

> **Note:** "Hybrid" here does not refer to the classic BM25 + Vector hybrid search. It refers to a structure that combines **Graph Retrieval** and **Vector Retrieval**.

### 1. Purpose

The system performs the following pipeline over creative manuscripts and initial world-setting documents:

1. Upload an initial setting document or episode manuscript
2. Extract raw text and generate chunks
3. Store raw text chunks in the VectorDB
4. Extract candidate settings/relationships via LLM
5. Store canon entities and relationships in the GraphDB
6. On new episode uploads, query both the existing GraphDB and VectorDB
7. Let the LLM judge canon events
8. Present results to the user as a Canon Review

### 2. Role of Each Store

**RDB**

The RDB stores the normalized operational data needed to run the service, such as:

- User information
- Work information
- Document information
- Processing job information
- Canon review status
- Dashboard KPI cache

Recommended tables:

- `users`
- `works`
- `documents`
- `processing_jobs`
- `canon_reviews`
- `work_stats`

The RDB's core IDs (`work_id`, `document_id`, `job_id`, `user_id`) are shared across the other stores.

**VectorDB**

The VectorDB stores raw text chunks and their embeddings. Its role:

- Retrieving source evidence
- Tracing the origin of episode sentences
- Providing evidence for LLM judgments

Example metadata:

```json
{
  "chunk_id": "chunk_001",
  "work_id": 1,
  "document_id": 10,
  "job_id": "job_001",
  "chunk_index": 0,
  "text": "Ian carries the Chronicler's Stigma."
}
```

The VectorDB is best understood as a repository of source evidence rather than "the current truth of canon."

**GraphDB**

The GraphDB stores the canon structure of the work. Its role:

- Storing entities such as characters, locations, organizations, and abilities
- Storing relationships between characters
- Storing world-building rules
- Managing the currently active canon

Example:

```cypher
(:Entity {
  id: "entity_ian",
  work_id: 1,
  name: "Ian Rubel",
  type: "Character",
  status: "ACTIVE"
})

(:Entity {name: "Ian Rubel"})
-[:RELATION {
  id: "rel_001",
  work_id: 1,
  type: "HAS_STIGMA",
  status: "ACTIVE",
  source_document_id: 10,
  source_chunk_id: "chunk_001"
}]->
(:Entity {name: "Chronicler's Stigma"})
```

The GraphDB represents the current state of canon.

### 3. Retrieval Flow

```
New episode uploaded
        ↓
Text extraction
        ↓
Chunk generation
        ↓
Store in VectorDB
        ↓
LLM extracts candidate settings
        ↓
Query related canon from GraphDB
        ↓
Query related source chunks from VectorDB
        ↓
LLM judgment
        ↓
Canon Review generated
```

### 4. Graph Retrieval vs. Vector Retrieval

**Graph Retrieval**

The GraphDB is queried for structured canon relationships.

Example query: *"What is Ian Rubel's stigma?"*

GraphDB result:

```
Ian Rubel - HAS_STIGMA -> Chronicler's Stigma
Chronicler's Stigma - HAS_ABILITY -> Perfect recall of scenes within 24 hours
```

Graph Retrieval excels at finding:

- Character relationships
- Affiliations
- Ability relationships
- World-building rules
- The currently active canon

**Vector Retrieval**

The VectorDB is searched for raw text chunks.

Example query: *"Ian Rubel's stigma ability"*

VectorDB result:

```
"The Chronicler's Stigma. The ability to perfectly reproduce a scene from within the last 24 hours."
```

Vector Retrieval excels at finding:

- Source evidence
- Sentence-level provenance
- The actual context in which a setting appeared
- Evidence sentences required for LLM judgment

### 5. Result Weighting

In the current architecture, GraphDB and VectorDB results are queried independently and passed to the LLM together — there is no explicit numeric weighting:

```python
graph_results = graph_retriever.retrieve(query)
vector_results = vector_retriever.retrieve(query)

context = {
    "graph_context": graph_results,
    "vector_context": vector_results,
}
```

In this setup, the split can be interpreted as:

- **GraphDB**: retrieves canon candidates and structure
- **VectorDB**: retrieves source evidence
- **LLM**: reviews both results and makes the final judgment

This is therefore best described as a **role-separated hybrid retrieval** rather than a score-weighted combination.

### 6. If Weighting Is Introduced

If retrieval results are later combined into a single ranking, a score can be defined as:

```python
final_score = graph_score * 0.7 + vector_score * 0.3
```

Recommended starting values:

- Graph weight: 0.7
- Vector weight: 0.3

Rationale:

- The GraphDB holds the current canon
- The VectorDB provides the source evidence for that canon
- Current canon structure matters more when judging setting conflicts or relationship changes

However, if the retrieval goal is "finding source evidence," the ratio can be inverted:

- Graph weight: 0.3
- Vector weight: 0.7

### 7. Canon Review Judgment Types

Treating every discrepancy as a "conflict" produces too many false positives in creative writing. It is therefore recommended to manage the final judgment as a `canon_event` rather than a single `conflict` flag.

Recommended types:

- `CONFLICT`
- `NEW_CANON`
- `NEW_RELATION`
- `CANON_UPDATE`
- `SUPPORT`
- `POTENTIAL_PLOT`
- `INSUFFICIENT`

Example:

```json
{
  "event_type": "POTENTIAL_PLOT",
  "summary": "Hints at a possibility contrary to the rule that only one stigma can exist.",
  "source_sentence": "There is no evidence that only one stigma can exist.",
  "status": "PENDING"
}
```

### 8. Where to Look in the Codebase

Check the following file locations first when working on retrieval:

```
app/
├── services/
│   ├── rag_service.py
│   ├── retrieval_service.py
│   ├── graph_retriever.py
│   ├── vector_retriever.py
│   └── hybrid_retriever.py
```

or

```
app/
├── application/
│   └── services.py
├── infra/
│   ├── neo4j.py
│   ├── vector_store.py
│   └── embeddings.py
```

Keywords to search for:

- `graph_results`
- `vector_results`
- `graph_context`
- `vector_context`
- `combined_score`
- `rerank`
- `weight`
- `retrieve`
- `similarity_search`
- `neo4j`
- `cypher`

### 9. One-Line Summary for the README

> This project queries the current canon structure of a work via GraphDB, retrieves raw-text chunk evidence via VectorDB, and uses an LLM to generate Canon Reviews from both contexts combined — a Graph-Vector hybrid retrieval architecture.

### 10. Current Recommendation

At this stage, forcing a fixed score-based ratio is unnecessary; the simplest and most stable architecture is:

- **GraphDB** = query the current canon
- **VectorDB** = query source evidence
- **LLM** = judge the canon event

Rather than writing "Graph 70% / Vector 30%" as a fixed number in the README, it is more accurate to describe it as:

> The GraphDB provides the canon structure being evaluated, and the VectorDB provides the source-text chunks used as evidence for that evaluation.
