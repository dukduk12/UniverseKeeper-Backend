import streamlit as st
import os
import json
import yaml
import docx
import requests
import re
from io import BytesIO
from typing import Dict, Any, List
from dotenv import load_dotenv

load_dotenv()

# Backend API Configuration
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8001")

def get_headers():
    token = st.session_state.get("access_token")
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}

# Set Page Configuration
st.set_page_config(
    page_title="UniverseKeeper 설정 충돌 검출기",
    page_icon="🔮",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Premium Styling
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;800&family=Noto+Sans+KR:wght@300;400;700&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Outfit', 'Noto Sans KR', sans-serif;
    }
    
    .main-title {
        font-size: 3rem;
        font-weight: 800;
        background: linear-gradient(135deg, #ec4899 0%, #a855f7 50%, #3b82f6 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.5rem;
    }
    .subtitle {
        font-size: 1.2rem;
        color: #94a3b8;
        margin-bottom: 2rem;
    }
    .metric-card {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 12px;
        padding: 1.5rem;
        text-align: center;
        box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
        transition: transform 0.2s;
    }
    .metric-card:hover {
        transform: translateY(-2px);
    }
    .status-safe {
        border-left: 5px solid #10b981;
        background: rgba(16, 185, 129, 0.08);
        border-radius: 8px;
        padding: 1rem 1.5rem;
        margin-bottom: 1.5rem;
    }
    .status-conflict {
        border-left: 5px solid #ef4444;
        background: rgba(239, 68, 68, 0.08);
        border-radius: 8px;
        padding: 1rem 1.5rem;
        margin-bottom: 1.5rem;
    }
    .conflict-card {
        background: rgba(15, 23, 42, 0.6);
        border: 1px solid rgba(239, 68, 68, 0.2);
        border-radius: 12px;
        padding: 1.5rem;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 20px rgba(239, 68, 68, 0.05);
    }
    .conflict-title {
        color: #f87171;
        font-size: 1.3rem;
        font-weight: 700;
        margin-bottom: 1rem;
    }
    .label {
        font-weight: 700;
        color: #94a3b8;
        font-size: 0.9rem;
        text-transform: uppercase;
        margin-top: 0.8rem;
    }
    .sentence-box {
        background: rgba(239, 68, 68, 0.1);
        color: #f87171;
        padding: 0.8rem;
        border-radius: 6px;
        font-style: italic;
        margin-bottom: 0.8rem;
        border: 1px solid rgba(239, 68, 68, 0.2);
    }
    .evidence-box {
        background: rgba(59, 130, 246, 0.1);
        color: #60a5fa;
        padding: 0.8rem;
        border-radius: 6px;
        margin-bottom: 0.8rem;
        border: 1px solid rgba(59, 130, 246, 0.2);
    }
    .rec-box {
        background: rgba(16, 185, 129, 0.1);
        color: #34d399;
        padding: 0.8rem;
        border-radius: 6px;
        font-weight: 600;
        margin-bottom: 0.8rem;
        border: 1px solid rgba(16, 185, 129, 0.2);
    }
    .metric-badge {
        display: inline-block;
        padding: 0.25rem 0.6rem;
        border-radius: 20px;
        font-size: 0.85rem;
        font-weight: 600;
        margin-right: 0.5rem;
    }
    .badge-confidence {
        background-color: rgba(59, 130, 246, 0.2);
        color: #60a5fa;
        border: 1px solid rgba(59, 130, 246, 0.4);
    }
    .badge-hallucination {
        background-color: rgba(245, 158, 11, 0.2);
        color: #fbbf24;
        border: 1px solid rgba(245, 158, 11, 0.4);
    }
</style>
""", unsafe_allow_html=True)

# Helper to read docx or txt files from UploadedFile
def load_uploaded_file_content(file_name: str, file_bytes: bytes) -> str:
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
        return "\n\n".join(full_text)
    else:
        return file_bytes.decode("utf-8", errors="ignore")

# Helper to draw Graphviz DOT graph representation
def draw_graph(graph_data) -> str:
    if not graph_data or not graph_data.get("nodes"):
        return None
    
    # DOT graph representation
    dot = ["digraph {", "  node [style=filled, shape=box, fontname=\"Outfit, Noto Sans KR\"];"]
    
    # Define colors based on node label (type)
    colors = {
        "character": "#3b82f6",  # blue
        "location": "#10b981",   # green
        "item": "#f59e0b",       # amber/yellow
        "event": "#ef4444",      # red
        "faction": "#8b5cf6",    # purple
        "foreshadowing": "#ec4899", # pink
        "historical_context": "#6b7280" # gray
    }
    
    # Add nodes
    for node in graph_data["nodes"]:
        label = node["label"].lower()
        color = colors.get(label, "#6b7280")
        name = node["id"].replace('"', '\\"')
        disp_label = f"{name}\\n({node['label'].upper()})"
        dot.append(f'  "{name}" [fillcolor="{color}", fontcolor="white", label="{disp_label}"];')
        
    # Add edges
    for edge in graph_data["edges"]:
        src = edge["source"].replace('"', '\\"')
        tgt = edge["target"].replace('"', '\\"')
        label = edge["properties"].get("description", "").replace('"', '\\"')
        if len(label) > 20:
            label = label[:20] + "..."
        dot.append(f'  "{src}" -> "{tgt}" [label="{label}", fontname="Outfit", fontsize=10];')
        
    dot.append("}")
    return "\n".join(dot)

# Sidebar Navigation
st.sidebar.image("https://img.icons8.com/nolan/96/crystal-ball.png", width=80)
st.sidebar.markdown("<h2 style='text-align: center;'>UniverseKeeper</h2>", unsafe_allow_html=True)
st.sidebar.write("---")

# Authentication UI in Sidebar
if "access_token" not in st.session_state:
    st.sidebar.subheader("🔑 로그인")
    login_email = st.sidebar.text_input("이메일", value="test@example.com")
    login_password = st.sidebar.text_input("비밀번호", value="testpassword", type="password")
    
    if st.sidebar.button("로그인", key="sidebar_login_btn", type="primary", use_container_width=True):
        try:
            resp = requests.post(
                f"{BACKEND_URL}/api/v1/auth/login",
                json={"email": login_email, "password": login_password}
            )
            if resp.status_code == 200:
                res_data = resp.json()
                st.session_state["access_token"] = res_data["access_token"]
                
                # Fetch user details
                me_resp = requests.get(
                    f"{BACKEND_URL}/api/v1/auth/me",
                    headers={"Authorization": f"Bearer {res_data['access_token']}"}
                )
                if me_resp.status_code == 200:
                    st.session_state["user_name"] = me_resp.json()["user_name"]
                st.sidebar.success("로그인 성공!")
                st.rerun()
            else:
                st.sidebar.error("로그인 실패: 이메일 또는 비밀번호를 확인해주세요.")
        except Exception as e:
            st.sidebar.error(f"연결 에러: {e}")
            
    st.sidebar.write("---")
    st.warning("⚠️ 서비스를 이용하려면 로그인을 진행해 주세요.")
    st.stop()
else:
    st.sidebar.markdown(f"🟢 **{st.session_state.get('user_name', '사용자')}**님 로그인 중")
    if st.sidebar.button("로그아웃", key="sidebar_logout_btn", use_container_width=True):
        st.session_state.pop("access_token", None)
        st.session_state.pop("user_name", None)
        st.rerun()

st.sidebar.write("---")

page = st.sidebar.radio(
    "메뉴 선택",
    [
        "🌿 초기 세계관 설정 적재",
        "🔮 회차별 설정 충돌 검증",
        "🔍 지식 그래프 탐색",
        "📂 벡터 DB 원문 탐색",
        "🛠️ 시스템 설정"
    ]
)

# Quick reset buttons in sidebar
st.sidebar.write("---")
st.sidebar.markdown("### 🧹 데이터베이스 관리")

if st.sidebar.button("🗑️ Graph DB (Neo4j) 초기화", key="sidebar_reset_graph"):
    try:
        resp = requests.post(
            f"{BACKEND_URL}/api/v1/system/reset",
            json={"vector_db": False, "graph_db": True},
            headers=get_headers()
        )
        if resp.status_code == 200:
            st.sidebar.success("Graph DB가 초기화되었습니다.")
            st.rerun()
        else:
            st.sidebar.error(f"초기화 실패: {resp.text}")
    except Exception as e:
        st.sidebar.error(f"연결 에러: {e}")

if st.sidebar.button("🗑️ Vector DB (ChromaDB) 초기화", key="sidebar_reset_vector"):
    try:
        resp = requests.post(
            f"{BACKEND_URL}/api/v1/system/reset",
            json={"vector_db": True, "graph_db": False},
            headers=get_headers()
        )
        if resp.status_code == 200:
            st.sidebar.success("Vector DB가 초기화되었습니다.")
            st.rerun()
        else:
            st.sidebar.error(f"초기화 실패: {resp.text}")
    except Exception as e:
        st.sidebar.error(f"연결 에러: {e}")


# ----------------- PAGE 1: 초기 세계관 설정 적재 (새 작품 만들기) -----------------
if page == "🌿 초기 세계관 설정 적재":
    st.markdown("<div class='main-title'>새 작품 만들기</div>", unsafe_allow_html=True)
    st.markdown("<div class='subtitle'>기본이 되는 작품명, 장르 및 소개를 입력하고 초기 세계관 설정을 등록합니다.</div>", unsafe_allow_html=True)

    col_title, col_genre = st.columns(2)
    with col_title:
        title = st.text_input("작품명 *", placeholder="예: 붉은 달의 기억")
    with col_genre:
        genre = st.text_input("장르 *", placeholder="판타지, 로맨스 등")

    description = st.text_area("작품 소개", placeholder="세계관과 핵심 배경을 간단히 입력해주세요.")

    st.write("초기 설정 입력 방식")
    input_method = st.radio(
        "입력 방식 선택",
        ["직접 입력", "원고 업로드"],
        index=1,
        horizontal=True,
        label_visibility="collapsed"
    )

    direct_text = None
    uploaded_file = None

    if input_method == "직접 입력":
        direct_text = st.text_area("세계관 설정 직접 입력", height=200, placeholder="세계관 설정을 입력하거나 붙여넣으세요.")
    else:
        uploaded_file = st.file_uploader("원고를 업로드하거나 붙여넣으세요 (TXT, DOCX 파일, 최대 10MB)", type=["txt", "docx"], key="initial_ingest")

    if st.button("작품 생성", type="primary"):
        if not title or not genre:
            st.error("⚠️ 작품명과 장르는 필수 입력 항목입니다.")
        else:
            if input_method == "직접 입력":
                if not direct_text or not direct_text.strip():
                    st.error("⚠️ 직접 입력할 세계관 설정 텍스트를 작성해주세요.")
                else:
                    with st.spinner("🚀 세계관 정보 분석 및 지식 그래프 적재 중..."):
                        try:
                            file_bytes = direct_text.encode("utf-8")
                            files = {
                                'file': (f"{title}_setting.txt", file_bytes, "text/plain")
                            }
                            data = {
                                "title": title,
                                "genre": genre,
                                "description": description
                            }
                            resp = requests.post(f"{BACKEND_URL}/api/v1/workspace/ingest", files=files, data=data, headers=get_headers())
                            if resp.status_code != 200:
                                st.error(f"서버 에러가 발생했습니다: {resp.text}")
                            else:
                                res_data = resp.json()
                                if res_data["loaded_success"]:
                                    st.success("🎉 세계관 지식 그래프 적재가 완벽히 완료되었습니다!")
                                    col1, col2, col3 = st.columns(3)
                                    with col1:
                                        st.markdown(f"<div class='metric-card'><h3>{res_data['chunks_count']}</h3><p>문서 청크 수</p></div>", unsafe_allow_html=True)
                                    with col2:
                                        st.markdown(f"<div class='metric-card'><h3>{res_data['entities_count']}</h3><p>추출된 개체 수</p></div>", unsafe_allow_html=True)
                                    with col3:
                                        st.markdown(f"<div class='metric-card'><h3>{res_data['relationships_count']}</h3><p>추출된 관계 수</p></div>", unsafe_allow_html=True)
                                else:
                                    st.error("적재 중 문제가 발생했습니다.")
                        except Exception as e:
                            st.error(f"백엔드 연결에 실패했습니다: {e}")
            else:
                if uploaded_file is None:
                    st.error("⚠️ 업로드할 원고 파일을 선택해주세요.")
                else:
                    file_bytes = uploaded_file.getvalue()
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    files = {
                        'file': (uploaded_file.name, file_bytes, uploaded_file.type)
                    }
                    data = {
                        "title": title,
                        "genre": genre,
                        "description": description
                    }
                    
                    try:
                        # Use requests to iterate over the streaming SSE response.
                        r = requests.post(f"{BACKEND_URL}/api/v1/workspace/ingest/stream", files=files, data=data, headers=get_headers(), stream=True)
                        
                        if r.status_code != 200:
                            st.error(f"서버 에러가 발생했습니다: {r.text}")
                        else:
                            for line in r.iter_lines():
                                if line:
                                    decoded = line.decode('utf-8')
                                    if decoded.startswith("data: "):
                                        event_data = json.loads(decoded[6:])
                                        progress = event_data["progress"]
                                        status = event_data["status"]
                                        
                                        # Update UI
                                        progress_bar.progress(progress / 100.0)
                                        status_text.markdown(f"**상태:** {status}")
                                        
                                        if progress == 100 and "data" in event_data:
                                            res_data = event_data["data"]
                                            if res_data["loaded_success"]:
                                                st.success("🎉 세계관 지식 그래프 적재가 완벽히 완료되었습니다!")
                                                
                                                col1, col2, col3 = st.columns(3)
                                                with col1:
                                                    st.markdown(f"<div class='metric-card'><h3>{res_data['chunks_count']}</h3><p>문서 청크 수</p></div>", unsafe_allow_html=True)
                                                with col2:
                                                    st.markdown(f"<div class='metric-card'><h3>{res_data['entities_count']}</h3><p>추출된 개체 수</p></div>", unsafe_allow_html=True)
                                                with col3:
                                                    st.markdown(f"<div class='metric-card'><h3>{res_data['relationships_count']}</h3><p>추출된 관계 수</p></div>", unsafe_allow_html=True)
                                            else:
                                                st.error(f"적재 중 문제가 발생했습니다: {status}")
                    except Exception as e:
                        st.error(f"백엔드 연결에 실패했습니다: {e}")


# ----------------- PAGE 2: 회차별 설정 충돌 검증 -----------------
elif page == "🔮 회차별 설정 충돌 검증":
    st.markdown("<div class='main-title'>회차별 설정 충돌 검출기</div>", unsafe_allow_html=True)
    st.markdown("<div class='subtitle'>새로운 시나리오 회차를 기본 세계관 설정 및 이전 스토리와 대조하여 설정 모순(충돌)을 탐지합니다.</div>", unsafe_allow_html=True)

    # Fetch works for selection
    works_list = []
    try:
        r_works = requests.get(f"{BACKEND_URL}/api/v1/works", headers=get_headers())
        if r_works.status_code == 200:
            works_list = r_works.json()
    except Exception as e:
        pass
        
    selected_work_id = None
    selected_work_title = ""
    selected_work_genre = "Fantasy"
    
    if works_list:
        work_names = [w["title"] for w in works_list]
        selected_work_title = st.selectbox("대상 작품(워크스페이스) 선택 *", work_names)
        
        # Find the selected work dict
        selected_work = next((w for w in works_list if w["title"] == selected_work_title), None)
        if selected_work:
            selected_work_id = selected_work["id"]
            selected_work_genre = selected_work["genre"]
    else:
        st.warning("⚠️ 등록된 작품이 없습니다. 먼저 '초기 세계관 설정 적재' 메뉴에서 작품을 생성해주세요.")

    episode_title = st.text_input("분석할 회차 제목 입력 (예: 2화_운명의 만남, 3화_어둠의 기습)", "2화_새로운_바람")
    uploaded_file = st.file_uploader("회차 시나리오 파일 업로드 (.txt, .docx)", type=["txt", "docx"], key="conflict_check")
    
    if uploaded_file is not None:
        file_bytes = uploaded_file.getvalue()
        
        # Read for preview
        preview_text = load_uploaded_file_content(uploaded_file.name, file_bytes)
        st.info(f"✨ 업로드된 파일 **{uploaded_file.name}**에서 본문을 추출했습니다. (글자 수: {len(preview_text)}자)")
        with st.expander("시나리오 본문 미리보기"):
            st.text(preview_text)
            
        if st.button("⚡ 설정 충돌 분석 시작", type="primary"):
            if selected_work_id is None:
                st.error("⚠️ 대상 작품을 먼저 선택하셔야 합니다.")
            else:
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                files = {
                    'file': (uploaded_file.name, file_bytes, uploaded_file.type)
                }
                data = {
                    "work_id": str(selected_work_id),
                    "title": episode_title
                }
                
                try:
                    # Call streaming conflict check
                    r = requests.post(f"{BACKEND_URL}/api/v1/conflict/check/stream", files=files, data=data, headers=get_headers(), stream=True)
                    
                    if r.status_code != 200:
                        st.error(f"서버 에러가 발생했습니다: {r.text}")
                    else:
                        for line in r.iter_lines():
                            if line:
                                decoded = line.decode('utf-8')
                                if decoded.startswith("data: "):
                                    event_data = json.loads(decoded[6:])
                                    progress = event_data["progress"]
                                    status = event_data["status"]
                                    
                                    progress_bar.progress(progress / 100.0)
                                    status_text.markdown(f"**상태:** {status}")
                                    
                                    if progress == 100 and "data" in event_data:
                                        res_data = event_data["data"]
                                        st.session_state["active_conflict_report"] = {
                                            "title": episode_title,
                                            "filename": uploaded_file.name,
                                            "text": preview_text,
                                            "data": res_data
                                        }
                                        st.rerun()
                except Exception as e:
                    st.error(f"백엔드 연결 실패: {e}")

    # Display conflict results if in session state
    if "active_conflict_report" in st.session_state:
        report_state = st.session_state["active_conflict_report"]
        res_data = report_state["data"]
        
        st.write("---")
        st.subheader(f"📊 '{report_state['title']}' 검증 보고서")
        
        if not res_data["is_conflict"]:
            st.markdown("""
            <div class='status-safe'>
                <h4 style='color: #10b981; margin:0;'>✅ 설정 충돌이 감지되지 않았습니다.</h4>
                <p style='color: #a7f3d0; margin: 5px 0 0 0;'>기존 지식 그래프 및 축적된 이야기 정보와 부합합니다.</p>
            </div>
            """, unsafe_allow_html=True)
            
            if st.button("🌱 이 회차를 세계관 DB에 안전하게 적재"):
                with st.spinner("DB 적재 중..."):
                    try:
                        data = {
                            "work_id": str(selected_work_id),
                            "title": report_state["title"],
                            "content": report_state["text"]
                        }
                        resp = requests.post(
                            f"{BACKEND_URL}/api/v1/episode/ingest",
                            data=data,
                            headers=get_headers()
                        )
                        if resp.status_code == 200:
                            st.success("🎉 성공적으로 Neo4j 및 ChromaDB에 스토리가 로드되었습니다!")
                            st.session_state.pop("active_conflict_report")
                            st.rerun()
                        else:
                            st.error(f"DB 적재 실패: {resp.text}")
                    except Exception as e:
                        st.error(f"API 호출 실패: {e}")
        else:
            st.markdown(f"""
            <div class='status-conflict'>
                <h4 style='color: #ef4444; margin:0;'>⚠️ 설정 충돌이 감지되었습니다. (총 {len(res_data['conflicts'])}건)</h4>
                <p style='color: #fca5a5; margin: 5px 0 0 0;'>아래 모순점을 검토하고 추천 수정안을 반영하세요.</p>
            </div>
            """, unsafe_allow_html=True)
            
            # Loop through conflicts
            for idx, conflict in enumerate(res_data["conflicts"]):
                st.markdown(f"""
                <div class='conflict-card'>
                    <div class='conflict-title'>충돌 #{idx+1} (청크 {conflict['chunk_index'] + 1})</div>
                    
                    <div class='label'>🚨 충돌 유발 신규 문장</div>
                    <div class='sentence-box'>"{conflict.get('conflicting_sentence')}"</div>
                    
                    <div class='label'>🔗 모순점 설명 (Reason)</div>
                    <div style='color: #e2e8f0; margin-bottom: 0.8rem;'>{conflict.get('reason')}</div>
                    
                    <div class='label'>📍 기존 설정 근거 및 위치 (Evidence & Location)</div>
                    <div class='evidence-box'>
                        <b>위치:</b> {conflict.get('evidence_location')}<br>
                        <b>근거 설정:</b> "{conflict.get('evidence_text')}"
                    </div>
                    
                    <div class='label'>💡 추천 해결 문장 (Recommendation)</div>
                    <div class='rec-box'>"{conflict.get('recommended_sentence')}"</div>
                    
                    <div class='label'>📊 분석 신뢰도 메트릭스</div>
                    <div style='margin-top:0.4rem;'>
                        <span class='metric-badge badge-confidence'>신뢰도: {int(conflict.get('confidence_score', 0) * 100)}%</span>
                        <span class='metric-badge badge-hallucination'>환각률/오탐률: {int(conflict.get('hallucination_rate', 0) * 100)}%</span>
                    </div>
                </div>
                """, unsafe_allow_html=True)
                
                # Render graphviz if exists
                viz_data = conflict.get("graph_visualization")
                if viz_data and viz_data.get("nodes"):
                    with st.expander(f"🌿 충돌 #{idx+1} 관련 인물/설정 관계 그래프 보기"):
                        dot_string = draw_graph(viz_data)
                        if dot_string:
                            st.graphviz_chart(dot_string)
            
            st.markdown("### 🛠️ 충돌 자동 조율 및 DB 적재")
            st.write("백엔드 LLM이 제시한 '추천 해결 문장'들을 원본 시나리오에 자동으로 교체 적용하여 DB에 적재할 수 있습니다.")
            
            if st.button("🔧 추천안대로 자동 교체하여 DB 적재하기"):
                resolved_text = report_state["text"]
                for conflict in res_data["conflicts"]:
                    conflict_sent = conflict.get("conflicting_sentence")
                    rec_sent = conflict.get("recommended_sentence")
                    if conflict_sent and rec_sent:
                        resolved_text = resolved_text.replace(conflict_sent, rec_sent)
                
                with st.spinner("충돌 해결안 동기화 중..."):
                    try:
                        data = {
                            "work_id": str(selected_work_id),
                            "title": report_state["title"],
                            "content": resolved_text
                        }
                        resp = requests.post(
                            f"{BACKEND_URL}/api/v1/episode/ingest",
                            data=data,
                            headers=get_headers()
                        )
                        if resp.status_code == 200:
                            st.success("🎉 충돌 해결 및 DB 적재 완료!")
                            st.session_state.pop("active_conflict_report")
                            st.rerun()
                        else:
                            st.error(f"적재 실패: {resp.text}")
                    except Exception as e:
                        st.error(f"API 호출 실패: {e}")

# ----------------- PAGE 3: 지식 그래프 탐색 -----------------
elif page == "🔍 지식 그래프 탐색":
    st.markdown("<div class='main-title'>지식 그래프 탐색</div>", unsafe_allow_html=True)
    st.markdown("<div class='subtitle'>Neo4j에 로드된 세계관의 핵심 개체들과 그 유기적인 관계를 시각적으로 탐색합니다.</div>", unsafe_allow_html=True)

    # Fetch works for selection
    works_list = []
    try:
        r_works = requests.get(f"{BACKEND_URL}/api/v1/works", headers=get_headers())
        if r_works.status_code == 200:
            works_list = r_works.json()
    except Exception as e:
        pass
        
    selected_work_id = None
    selected_work_title = ""
    
    if works_list:
        work_names = [w["title"] for w in works_list]
        selected_work_title = st.selectbox("대상 작품(워크스페이스) 선택 *", work_names, key="graph_work_select")
        
        selected_work = next((w for w in works_list if w["title"] == selected_work_title), None)
        if selected_work:
            selected_work_id = selected_work["id"]
    else:
        st.warning("⚠️ 등록된 작품이 없습니다. 먼저 '초기 세계관 설정 적재' 메뉴에서 작품을 생성해주세요.")
        st.stop()

    try:
        r = requests.get(f"{BACKEND_URL}/api/v1/entities", params={"work_id": selected_work_id}, headers=get_headers())
        if r.status_code == 200:
            entities = r.json()
        else:
            st.error("개체 목록 조회 실패")
            entities = []
    except Exception as e:
        st.error(f"백엔드 연결 실패: {e}")
        entities = []
        
    if not entities:
        st.warning("데이터베이스에 등록된 스토리 개체가 없습니다. 먼저 세계관이나 회차를 적재해 주세요.")
    else:
        st.write(f"현재 총 **{len(entities)}개**의 스토리 개체가 등록되어 있습니다.")
        selected_entity = st.selectbox("조회할 개체 선택", sorted(entities))
        
        if selected_entity:
            try:
                detail_resp = requests.get(f"{BACKEND_URL}/api/v1/entities/{selected_entity}", params={"work_id": selected_work_id}, headers=get_headers())
                subgraph_resp = requests.get(f"{BACKEND_URL}/api/v1/entities/{selected_entity}/subgraph", params={"work_id": selected_work_id}, headers=get_headers())
                
                if detail_resp.status_code == 200:
                    detail_data = detail_resp.json()
                    ent = detail_data.get("entity")
                    rels = detail_data.get("relationships", [])
                    
                    if ent:
                        st.markdown(f"### 🏷️ {selected_entity} ({ent['type'].upper()})")
                        descriptions = ent["description"].split(" | ")
                        st.write("**상세 설정:**")
                        for desc in descriptions:
                            st.write(f"- {desc}")
                            
                        # Subgraph rendering
                        if subgraph_resp.status_code == 200:
                            sub_data = subgraph_resp.json()
                            if sub_data and sub_data.get("nodes"):
                                st.markdown("### 🕸️ 관계망 시각화 (Graph Subgraph)")
                                dot_string = draw_graph(sub_data)
                                if dot_string:
                                    st.graphviz_chart(dot_string)
                                    
                        # Relationships text list
                        st.markdown("### 🔗 연결된 인물/설정 관계망 목록")
                        if not rels:
                            st.info("이 개체와 연결된 다른 관계 정보가 없습니다.")
                        else:
                            for rel in rels:
                                if rel["source"] == selected_entity:
                                    st.write(f"👉 **{selected_entity}** --( {rel['description']} )--> **{rel['target']}**")
                                else:
                                    st.write(f"👈 **{rel['source']}** --( {rel['description']} )--> **{selected_entity}**")
            except Exception as e:
                st.error(f"상세 정보 조회 실패: {e}")

# ----------------- PAGE 4: 벡터 DB 원문 탐색 -----------------
elif page == "📂 벡터 DB 원문 탐색":
    st.markdown("<div class='main-title'>벡터 DB 원문 탐색</div>", unsafe_allow_html=True)
    st.markdown("<div class='subtitle'>ChromaDB에 조각나서 보관된 실제 소스 텍스트 단락들을 시맨틱 검색합니다.</div>", unsafe_allow_html=True)

    # Fetch works for selection
    works_list = []
    try:
        r_works = requests.get(f"{BACKEND_URL}/api/v1/works", headers=get_headers())
        if r_works.status_code == 200:
            works_list = r_works.json()
    except Exception as e:
        pass
        
    selected_work_id = None
    selected_work_title = ""
    
    if works_list:
        work_names = [w["title"] for w in works_list]
        selected_work_title = st.selectbox("대상 작품(워크스페이스) 선택 *", work_names, key="vector_work_select")
        
        selected_work = next((w for w in works_list if w["title"] == selected_work_title), None)
        if selected_work:
            selected_work_id = selected_work["id"]
    else:
        st.warning("⚠️ 등록된 작품이 없습니다. 먼저 '초기 세계관 설정 적재' 메뉴에서 작품을 생성해주세요.")
        st.stop()

    query = st.text_input("검색할 스토리 내용이나 키워드 입력", placeholder="예: 성검 아스칼론을 다룰 수 있는 조건, 에단 소꿉친구...")
    n_res = st.slider("조회할 결과 개수", 1, 10, 3)
    
    if query:
        with st.spinner("시맨틱 검색 중..."):
            try:
                search_response = requests.get(
                    f"{BACKEND_URL}/api/v1/vector/search",
                    params={"query": query, "n_results": n_res, "work_id": selected_work_id},
                    headers=get_headers()
                )
                
                if search_response.status_code != 200:
                    st.error(f"검색 실패: {search_response.text}")
                else:
                    results = search_response.json()
                    
                    if not results:
                        st.info("검색된 단락이 없습니다.")
                    else:
                        for i, res in enumerate(results):
                            st.markdown(f"""
                            <div style='background: rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.1); border-radius:8px; padding:1rem; margin-bottom:1rem;'>
                                <div style='font-size:0.85rem; color:#94a3b8;'>
                                    <b>단락 #{i+1}</b> | 출처: {res.get('metadata', {}).get('source', 'Unknown')} | 유사도 거리: {res.get('distance', 0.0):.4f}
                                </div>
                                <div style='margin-top:0.5rem; color:#f1f5f9; line-height:1.6;'>
                                    {res.get('text')}
                                </div>
                            </div>
                            """, unsafe_allow_html=True)
            except Exception as e:
                st.error(f"API 호출 에러: {e}")

# ----------------- PAGE 5: 시스템 설정 -----------------
elif page == "🛠️ 시스템 설정":
    st.markdown("<div class='main-title'>시스템 설정 및 관리</div>", unsafe_allow_html=True)
    st.markdown("<div class='subtitle'>데이터베이스를 초기화하고 현재 서버 설정을 확인합니다.</div>", unsafe_allow_html=True)

    st.subheader("🧹 데이터베이스 전체 초기화")
    st.warning("경고: 초기화 시 로드된 모든 세계관 정보 및 시나리오 텍스트가 영구히 소실됩니다.")
    
    col1, col2 = st.columns(2)
    with col1:
        if st.button("🗑️ Vector DB(ChromaDB) 초기화", type="primary"):
            try:
                resp = requests.post(
                    f"{BACKEND_URL}/api/v1/system/reset",
                    json={"vector_db": True, "graph_db": False},
                    headers=get_headers()
                )
                if resp.status_code == 200:
                    st.success("Vector DB(ChromaDB)가 성공적으로 초기화되었습니다.")
                else:
                    st.error(f"Vector DB 초기화 실패: {resp.text}")
            except Exception as e:
                st.error(f"연결 에러: {e}")
                
    with col2:
        if st.button("🗑️ Graph DB(Neo4j) 초기화", type="primary"):
            try:
                resp = requests.post(
                    f"{BACKEND_URL}/api/v1/system/reset",
                    json={"vector_db": False, "graph_db": True},
                    headers=get_headers()
                )
                if resp.status_code == 200:
                    st.success("Graph DB(Neo4j)가 성공적으로 초기화되었습니다.")
                else:
                    st.error(f"Graph DB 초기화 실패: {resp.text}")
            except Exception as e:
                st.error(f"연결 에러: {e}")

    st.write("---")
    st.subheader("⚙️ 서버 파이프라인 설정 확인")
    try:
        # Load local settings for configuration check
        with open("app/core/settings.yaml", "r", encoding="utf-8") as f:
            yaml_content = f.read()
        st.code(yaml_content, language="yaml")
    except Exception as e:
        st.error(f"설정 파일을 불러올 수 없습니다: {e}")
