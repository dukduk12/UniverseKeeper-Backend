# UniverseKeeper Backend

FastAPI 기반 창작 설정 관리/충돌 검증 백엔드입니다. PostgreSQL, Neo4j, ChromaDB를 함께 사용하며 문서 업로드, 지식 그래프 적재, 벡터 저장, 설정 충돌 검증 API를 제공합니다.

## Docker Compose

### 빌드

```bash
docker compose build
```

현재 빌드 대상 이미지는 다음과 같습니다.

```text
be-api-server:latest
be-frontend:latest
```

### 실행

```bash
docker compose up -d
```

서비스 포트:

| Service | Container | Host Port | Container Port | Description |
|---|---:|---:|---:|---|
| api-server | story_api_server | 8001 | 8000 | FastAPI 백엔드 |
| db | story_postgres | 5432 | 5432 | PostgreSQL |
| neo4j | story_neo4j | 7474, 7687 | 7474, 7687 | Neo4j HTTP/Bolt |
| chroma | story_chroma | 8000 | 8000 | ChromaDB |
| frontend | story_frontend | 8501 | 8501 | Streamlit |

API 서버 기본 URL:

```text
http://localhost:8001
```

FastAPI 문서:

```text
http://localhost:8001/docs
http://localhost:8001/redoc
```

> 참고: `frontend` 서비스는 `streamlit run app.py`를 실행하도록 설정되어 있습니다. 현재 루트의 `app.py`가 없으면 컨테이너 실행 시 프론트엔드 서비스가 종료될 수 있습니다.

## Environment

`docker-compose.yml`에서 주요 기본값을 제공합니다. LLM/Tracing 관련 값은 로컬 `.env`에 정의해서 Compose 변수 치환으로 전달합니다.

```env
GRAPHRAG_API_KEY=
LANGCHAIN_TRACING_V2=
LANGCHAIN_API_KEY=
LANGCHAIN_PROJECT=
LANGCHAIN_ENDPOINT=
```

## API Reference

인증이 필요한 API는 요청 헤더에 Access Token을 전달합니다.

```http
Authorization: Bearer <access_token>
```

### Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/` | No | API 서버 상태 확인 |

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
| POST | `/email/send` | No | 회원가입 또는 비밀번호 재설정 이메일 인증 코드 발송 |
| POST | `/login` | No | 로그인 후 Access/Refresh Token 발급 |
| POST | `/logout` | Yes | 현재 사용자 로그아웃 |
| POST | `/refresh` | No | Refresh Token으로 Access Token 재발급 |
| POST | `/password/reset` | No | 이메일 인증 코드로 비밀번호 재설정 |
| GET | `/me` | Yes | 현재 로그인 사용자 조회 |

Request examples:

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
| POST | `/signup` | No | 회원가입 |
| PUT | `/{userId}` | Yes | 사용자 이름 수정 |
| DELETE | `/{userId}` | Yes | 사용자 삭제 |

Request examples:

`POST /api/v1/users/signup`

```json
{
  "email": "user@example.com",
  "password": "password",
  "user_name": "사용자",
  "code": "123456"
}
```

`PUT /api/v1/users/{userId}`

```json
{
  "user_name": "새 이름"
}
```

User response:

```json
{
  "user_id": 1,
  "email": "user@example.com",
  "user_name": "사용자",
  "role": "USER"
}
```

### Workspace

Base path: `/api/v1`

| Method | Path | Auth | Content-Type | Description |
|---|---|---|---|---|
| POST | `/workspace/ingest` | No | `multipart/form-data` | `.txt`, `.docx` 문서를 Episode로 저장한 뒤 GraphDB에 적재 |
| POST | `/workspace/ingest/stream` | No | `multipart/form-data` | 문서 적재 진행률을 SSE로 스트리밍 |

Form fields:

| Field | Type | Required | Description |
|---|---|---:|---|
| file | file | Yes | 업로드할 `.txt` 또는 `.docx` 파일 |
| work_id | integer | Yes | 그래프를 연결할 작품 ID |
| episode_no | integer | No | 회차 번호. 기본값 `1` |
| version | integer | No | 회차 버전. 기본값 `1` |
| title | string | No | 에피소드 제목. 기본값은 파일명 |

Response:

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
| POST | `/conflict/check` | No | `multipart/form-data` | 업로드 문서를 기존 캐논/원문 근거와 비교해 충돌 여부 확인 |
| POST | `/conflict/check/stream` | No | `multipart/form-data` | 충돌 검증 진행률을 SSE로 스트리밍 |

Form fields:

| Field | Type | Required | Description |
|---|---|---:|---|
| file | file | Yes | 검증할 `.txt` 또는 `.docx` 파일 |

Response:

```json
{
  "file_name": "chapter-01.txt",
  "checked_chunks": 8,
  "is_conflict": true,
  "conflicts": [
    {
      "chunk_index": 0,
      "chunk_text": "본문 chunk",
      "is_conflict": true,
      "conflicting_sentence": "충돌 문장",
      "evidence_text": "근거 문장",
      "evidence_location": "setting.txt - Chunk 1",
      "reason": "충돌 사유",
      "recommended_sentence": "권장 수정 문장",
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
| GET | `/entities` | No | Neo4j에 저장된 엔티티 이름 목록 조회 |
| GET | `/entities/{entity_name}` | No | 특정 엔티티 상세 정보와 관계 조회 |
| GET | `/entities/{entity_name}/subgraph` | No | 특정 엔티티 주변 subgraph 조회 |

Entity detail response:

```json
{
  "entity": {
    "name": "이안 루벨",
    "type": "Character",
    "description": "기록자의 성흔을 가진 인물"
  },
  "relationships": [
    {
      "source": "이안 루벨",
      "target": "기록자의 성흔",
      "description": "HAS_STIGMA"
    }
  ]
}
```

Subgraph response:

```json
{
  "nodes": [
    {
      "id": "이안 루벨",
      "label": "이안 루벨",
      "properties": {}
    }
  ],
  "edges": [
    {
      "source": "이안 루벨",
      "target": "기록자의 성흔",
      "label": "HAS_STIGMA",
      "properties": {}
    }
  ]
}
```

## Hybrid Graph-Vector Retrieval 구조 설명

이 문서는 현재 프로젝트에서 사용하는 **GraphDB(Neo4j) + VectorDB 기반 Hybrid Retrieval** 구조를 README에 바로 붙여 넣을 수 있도록 정리한 문서입니다.

> 주의: 여기서 말하는 Hybrid는 `BM25 + Vector` 방식의 전통적인 하이브리드 검색이라기보다, **Graph Retrieval + Vector Retrieval**을 결합한 구조입니다.

---

## 1. 전체 목적

본 시스템은 창작 원고와 초기 설정집을 기반으로 다음 작업을 수행합니다.

1. 초기 설정 또는 회차 원고 업로드
2. 원문 텍스트 추출 및 Chunk 생성
3. VectorDB에 원문 Chunk 저장
4. LLM을 통해 설정/관계 후보 추출
5. GraphDB에 캐논 엔티티 및 관계 저장
6. 새 회차 업로드 시 기존 GraphDB와 VectorDB를 함께 조회
7. LLM이 캐논 이벤트를 판단
8. 사용자에게 Canon Review 형태로 제공

---

## 2. 저장소별 역할

### RDB

RDB는 서비스 운영에 필요한 정규 데이터를 저장합니다.

예시:

- 사용자 정보
- 작품 정보
- 문서 정보
- 처리 Job 정보
- Canon Review 상태
- Dashboard KPI 캐시

추천 테이블:

```text
users
works
documents
processing_jobs
canon_reviews
work_stats
```

RDB의 핵심 ID는 다음 저장소에 공통으로 전달됩니다.

```text
work_id
document_id
job_id
user_id
```

---

### VectorDB

VectorDB는 원문 Chunk와 Embedding을 저장합니다.

역할:

- 원문 근거 검색
- 회차 문장 출처 추적
- LLM 판단 근거 제공

예시 metadata:

```json
{
  "chunk_id": "chunk_001",
  "work_id": 1,
  "document_id": 10,
  "job_id": "job_001",
  "chunk_index": 0,
  "text": "이안은 기록자의 성흔을 가지고 있다."
}
```

VectorDB는 “현재 캐논의 진실”보다는 **원문 근거 저장소**에 가깝습니다.

---

### GraphDB

GraphDB는 작품 내 캐논 구조를 저장합니다.

역할:

- 인물, 장소, 조직, 능력 등 엔티티 저장
- 인물 간 관계 저장
- 세계관 규칙 저장
- 현재 활성 캐논 관리

예시:

```cypher
(:Entity {
  id: "entity_ian",
  work_id: 1,
  name: "이안 루벨",
  type: "Character",
  status: "ACTIVE"
})
```

```cypher
(:Entity {name: "이안 루벨"})
-[:RELATION {
  id: "rel_001",
  work_id: 1,
  type: "HAS_STIGMA",
  status: "ACTIVE",
  source_document_id: 10,
  source_chunk_id: "chunk_001"
}]->
(:Entity {name: "기록자의 성흔"})
```

GraphDB는 **현재 캐논 상태를 표현하는 저장소**입니다.

---

## 3. Retrieval 흐름

현재 구조는 다음과 같습니다.

```text
새 회차 업로드
↓
텍스트 추출
↓
Chunk 생성
↓
VectorDB 저장
↓
LLM 설정 후보 추출
↓
GraphDB에서 관련 캐논 조회
↓
VectorDB에서 관련 원문 Chunk 조회
↓
LLM 판단
↓
Canon Review 생성
```

---

## 4. Graph Retrieval과 Vector Retrieval의 역할 차이

### Graph Retrieval

GraphDB에서는 구조화된 캐논 관계를 조회합니다.

예시 질의:

```text
이안 루벨의 성흔은 무엇인가?
```

GraphDB 조회 결과:

```text
이안 루벨 - HAS_STIGMA -> 기록자의 성흔
기록자의 성흔 - HAS_ABILITY -> 24시간 이내 장면 재현
```

Graph Retrieval은 다음 정보를 찾는 데 강합니다.

- 인물 관계
- 소속 관계
- 능력 관계
- 세계관 규칙
- 현재 활성 캐논

---

### Vector Retrieval

VectorDB에서는 원문 Chunk를 검색합니다.

예시 질의:

```text
이안 루벨의 성흔 능력
```

VectorDB 검색 결과:

```text
"기록자의 성흔. 24시간 이내의 장면을 완벽하게 재현할 수 있는 능력."
```

Vector Retrieval은 다음 정보를 찾는 데 강합니다.

- 원문 근거
- 문장 단위 출처
- 설정이 등장한 실제 문맥
- LLM 판단에 필요한 증거 문장

---

## 5. 검색 결과 비율

현재 구조에서 GraphDB와 VectorDB가 단순히 각각 조회되어 LLM에 함께 전달되는 방식이라면, 명시적인 수치 비율은 없습니다.

즉, 다음과 같은 방식입니다.

```python
graph_results = graph_retriever.retrieve(query)
vector_results = vector_retriever.retrieve(query)

context = {
    "graph_context": graph_results,
    "vector_context": vector_results,
}
```

이 경우 결과 비율은 다음처럼 해석합니다.

```text
GraphDB: 캐논 후보 및 구조 조회
VectorDB: 원문 근거 조회
LLM: 두 결과를 함께 보고 최종 판단
```

따라서 이 구조는 점수 기반 가중 합산이라기보다 **역할 분리형 Hybrid Retrieval**입니다.

---

## 6. 가중치를 둘 경우

추후 검색 결과를 하나의 Ranking으로 합치려면 아래처럼 score를 정의할 수 있습니다.

```python
final_score = graph_score * 0.7 + vector_score * 0.3
```

추천 초기값:

```text
Graph Weight: 0.7
Vector Weight: 0.3
```

이유:

- GraphDB는 현재 캐논을 담고 있음
- VectorDB는 그 캐논의 원문 근거를 제공함
- 설정 충돌/관계 변화 판단에서는 현재 캐논 구조가 더 중요함

다만 검색 목적이 “원문 근거 찾기”라면 비율을 반대로 둘 수 있습니다.

```text
Graph Weight: 0.3
Vector Weight: 0.7
```

---

## 7. Canon Review 판단 타입

창작물에서는 무조건 충돌로 판단하면 오탐이 많아집니다.

따라서 최종 판단 결과는 `conflict` 하나로 두지 않고 `canon_event`로 관리하는 것을 권장합니다.

추천 타입:

```text
CONFLICT
NEW_CANON
NEW_RELATION
CANON_UPDATE
SUPPORT
POTENTIAL_PLOT
INSUFFICIENT
```

예시:

```json
{
  "event_type": "POTENTIAL_PLOT",
  "summary": "성흔은 하나만 존재한다는 규칙과 다른 가능성을 암시합니다.",
  "source_sentence": "성흔은 하나만 존재한다는 증거는 없다",
  "status": "PENDING"
}
```

---

## 8. 참조해야 하는 파일 위치

현재 프로젝트에서 실제 구현 파일은 다음 이름을 우선 확인하면 됩니다.

### Retrieval 관련

```text
app/
├── services/
│   ├── rag_service.py
│   ├── retrieval_service.py
│   ├── graph_retriever.py
│   ├── vector_retriever.py
│   └── hybrid_retriever.py
```

또는

```text
app/
├── application/
│   └── services.py
├── infra/
│   ├── neo4j.py
│   ├── vector_store.py
│   └── embeddings.py
```

확인할 키워드:

```text
graph_results
vector_results
graph_context
vector_context
combined_score
rerank
weight
retrieve
similarity_search
neo4j
cypher
```

---

## 9. README에 적을 수 있는 한 줄 요약

```text
본 프로젝트는 GraphDB를 통해 현재 작품의 캐논 구조를 조회하고,
VectorDB를 통해 원문 Chunk 근거를 검색한 뒤,
LLM이 두 컨텍스트를 함께 사용하여 Canon Review를 생성하는
Graph-Vector Hybrid Retrieval 구조를 사용한다.
```

---

## 10. 현재 추천 결론

현재 단계에서는 점수 기반 비율을 억지로 넣기보다 다음 구조가 가장 단순하고 안정적입니다.

```text
GraphDB = 현재 캐논 조회
VectorDB = 원문 근거 조회
LLM = 캐논 이벤트 판단
```

따라서 README에는 “Graph 70%, Vector 30%”처럼 고정 수치를 쓰기보다,

```text
GraphDB는 판단 대상이 되는 캐논 구조를 제공하고,
VectorDB는 판단 근거가 되는 원문 Chunk를 제공한다.
```

라고 설명하는 것이 가장 정확합니다.
