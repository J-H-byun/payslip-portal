"""
급여명세서 조회 포털 (435명용, 공개 배포)
====================================
- app_push.py(관리자 전용/로컬 실행)와 완전히 분리된 별도 앱입니다.
- 이 앱은 원본 급여 취합 구글시트에는 전혀 접근하지 않습니다.
  app_push.py가 "🚀 435명 공개 포털용 스냅샷 게시" 버튼으로 게시한
  배포 전용 시트(GSHEET_URL_PAYSLIP_SNAPSHOT)만 읽습니다.
- 읽기 전용: 이 앱에서는 어떤 데이터도 수정/삭제하지 않습니다.

인증: 이름 + 주민등록번호 뒷자리 7자리
세션: 브라우저 세션 동안만 유지 (별도 쿠키/로컬스토리지 저장 없음 -> 브라우저를 완전히 닫으면 재로그인 필요)
잠금: 이름+주민번호뒷자리 조합 기준 5회 실패 시 10분 잠금
"""

import json
import time
import datetime

import streamlit as st
import gspread
from google.oauth2.service_account import Credentials

from payslip_render import build_payslip_full_html, render_image_download_button

# =================================================================
# ⚙️ 설정
# =================================================================
# 기관 구분: 주소 끝 ?org=기관코드 (없으면 default_org)
#   여러 기관: secrets [orgs.기관코드] name (+ 전용 시트를 쓰는 기관만 sheet_snap)
#     sheet_snap 있음 → 그 시트의 스냅샷/메타/이력 탭
#     sheet_snap 없음 → 공용 게시 시트(portal_sheet, 없으면 default_org 기관 시트)의 스냅샷_기관코드/메타_기관코드/이력_기관코드 탭
#     기관코드는 app_push.py Secrets의 [orgs.기관코드]와 같아야 함
#   한 기관(이전 방식): secrets [org] sheet_snap
_ORGS = {k: dict(v) for k, v in st.secrets.get("orgs", {}).items()}
TAB_SFX = ""
if _ORGS:
    _DEFAULT = str(st.secrets.get("default_org", "") or next(iter(_ORGS))).strip()
    ORG_CODE = str(st.query_params.get("org", "") or _DEFAULT).strip()
    _ORG_CFG = _ORGS.get(ORG_CODE, {})
    _SNAP_ID = str(_ORG_CFG.get("sheet_snap", "")).strip()
    if not _SNAP_ID and ORG_CODE in _ORGS:
        _SNAP_ID = str(st.secrets.get("portal_sheet", "") or _ORGS.get(_DEFAULT, {}).get("sheet_snap", "")).strip()
        TAB_SFX = "_" + ORG_CODE
else:
    ORG_CODE, _ORG_CFG = "", dict(st.secrets.get("org", {}))
    _SNAP_ID = str(_ORG_CFG.get("sheet_snap", "")).strip()
SNAPSHOT_SHEET_URL = ("https://docs.google.com/spreadsheets/d/" + _SNAP_ID + "/edit") if _SNAP_ID else ""

MAX_FAIL = 5          # 이 횟수만큼 실패하면 잠금
LOCK_MINUTES = 10      # 잠금 유지 시간(분)
SNAPSHOT_CACHE_TTL = 300  # 스냅샷 데이터를 구글시트에서 다시 읽어오는 주기(초)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]

st.set_page_config(page_title="급여명세서 조회", page_icon="📄", layout="centered")
# 상단 Fork·GitHub·메뉴 아이콘 숨김 (근로자 화면 단순화)
st.markdown("<style>[data-testid='stToolbar'], [data-testid='stHeaderActionElements'], [data-testid='stMainMenu'] "
            "{display:none !important;}</style>", unsafe_allow_html=True)


# =================================================================
# 📡 구글시트 연결 및 스냅샷 로딩
# =================================================================
@st.cache_resource(show_spinner=False)
def _get_gspread_client():
    """Streamlit Cloud 배포 시 st.secrets['gcp_service_account']에
    서비스 계정 JSON 키를 넣어두어야 합니다. (README.md 참고)
    이 서비스 계정은 배포 전용 시트에만 '뷰어' 권한을 부여하는 것을 강력히 권장합니다."""
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    return gspread.authorize(creds)


@st.cache_data(ttl=SNAPSHOT_CACHE_TTL, show_spinner=False)
def load_snapshot(sheet_url, sfx=""):
    """배포 시트에서 (member_key -> payroll dict) / 급여월 / 갱신시각을 읽어온다.
    대소문자 구분 없이 찾을 수 있도록 정규화 인덱스(norm_index)도 함께 만들고,
    '이름+주민번호뒷자리' 기준 로그인용 인덱스(rrn_index)도 함께 만든다."""
    gc = _get_gspread_client()
    sh = gc.open_by_url(sheet_url)

    ws_snap = sh.worksheet("스냅샷" + sfx)
    rows = ws_snap.get_all_values()[1:]  # 헤더 행 제외
    data = {}
    norm_index = {}  # 정규화(공백 제거 + 대문자)된 키 -> 원본 키
    rrn_index = {}   # 정규화된 '이름+주민번호뒷자리' -> 원본 키
    for row in rows:
        if len(row) < 2 or not row[0].strip():
            continue
        try:
            original_key = row[0].strip()
            parsed = json.loads(row[1])
            data[original_key] = parsed
            norm_index["".join(original_key.split()).upper()] = original_key

            rrn_back = str(parsed.get("주민번호뒷자리", "")).strip()
            if rrn_back:
                name_part = original_key[:-6]  # 키 규칙(이름+생년월일6자리)은 그대로이므로 뒤 6자리를 뗀 나머지가 이름
                rrn_norm_key = "".join((name_part + rrn_back).split()).upper()
                rrn_index[rrn_norm_key] = original_key
        except (json.JSONDecodeError, IndexError):
            continue

    ws_meta = sh.worksheet("메타" + sfx)
    meta_rows = ws_meta.get_all_values()
    if len(meta_rows) < 2:
        raise RuntimeError("메타 정보가 없습니다. 관리자에게 스냅샷 재게시를 요청하세요.")
    meta = meta_rows[1]
    pay_year = int(meta[0])
    pay_month = int(meta[1])
    updated_at = meta[2] if len(meta) > 2 else "-"
    pay_date_str = meta[5] if len(meta) > 5 else None
    return data, norm_index, rrn_index, pay_year, pay_month, updated_at, pay_date_str


@st.cache_data(ttl=300, show_spinner=False)
def load_history(sheet_url, sfx=""):
    """'이력' 시트에서 모든 과거 명세서를 읽어와, 사람별로 (연,월) -> 데이터 형태로 정리한다.
    같은 사람의 같은 달이 여러 번 게시됐으면(정정 등), 나중에 게시된 것을 우선한다.
    이력 시트가 아직 없으면(관리자가 아직 한 번도 게시 안 한 경우) 빈 딕셔너리를 반환한다."""
    gc = _get_gspread_client()
    sh = gc.open_by_url(sheet_url)
    try:
        ws_hist = sh.worksheet("이력" + sfx)
    except gspread.exceptions.WorksheetNotFound:
        return {}

    rows = ws_hist.get_all_values()[1:]  # 헤더 제외
    history = {}
    for row in rows:
        if len(row) < 5:
            continue
        raw_key, y_str, m_str, pay_date, json_data = row[0], row[1], row[2], row[3], row[4]
        try:
            y_i, m_i = int(y_str), int(m_str)
        except ValueError:
            continue
        norm_key = "".join(raw_key.split()).upper()
        history.setdefault(norm_key, {})
        # 사전 순서대로 뒤에 나온 행이 앞선 행을 덮어씀 -> 시트에 먼저 쌓인 순서라면 "가장 최근 게시분"이 최종 반영됨
        history[norm_key][(y_i, m_i)] = {"json_data": json_data, "pay_date": pay_date}
    return history


# =================================================================
# 🔒 로그인 실패 잠금 (앱 프로세스 메모리에 공유 저장, 이름+주민번호뒷자리 조합 기준)
# =================================================================
@st.cache_resource
def _login_attempt_store():
    return {}


def _check_lock(login_key: str):
    store = _login_attempt_store()
    rec = store.get(login_key)
    if rec and rec.get("locked_until") and time.time() < rec["locked_until"]:
        return True, int(rec["locked_until"] - time.time())
    return False, 0


def _register_fail(login_key: str):
    store = _login_attempt_store()
    rec = store.setdefault(login_key, {"fails": 0, "locked_until": None})
    rec["fails"] += 1
    if rec["fails"] >= MAX_FAIL:
        rec["locked_until"] = time.time() + LOCK_MINUTES * 60
        rec["fails"] = 0


def _register_success(login_key: str):
    store = _login_attempt_store()
    store[login_key] = {"fails": 0, "locked_until": None}



# =================================================================
# 🖥️ 화면
# =================================================================
if "authed_member" not in st.session_state:
    st.session_state["authed_member"] = None
# 다른 기관 주소로 들어오면 로그인 초기화 (기관 간 섞임 방지)
if st.session_state.get("authed_org") != ORG_CODE:
    st.session_state["authed_member"] = None
    st.session_state["authed_org"] = ORG_CODE
# payslip_render._org()가 이 기관의 [orgs.기관코드] 값(기관명·수당 안내 문구)을 읽도록 지정
if _ORGS:
    st.session_state["admin_org"] = ORG_CODE

st.title("📄 급여명세서 조회")
if _ORG_CFG.get("name"):
    st.caption(_ORG_CFG["name"])

if _ORGS and ORG_CODE not in _ORGS:
    st.error("등록되지 않은 기관 주소입니다. 안내받은 링크를 다시 확인해주세요.")
    st.stop()
if not SNAPSHOT_SHEET_URL or SNAPSHOT_SHEET_URL.startswith("여기에"):
    st.error("이 포털이 아직 설정되지 않았습니다. 관리자에게 문의해주세요.")
    st.stop()

# ---------- 로그인 전 ----------
if st.session_state["authed_member"] is None:
    st.markdown("이름과 주민등록번호 뒷자리 7자리를 입력해주세요.")

    with st.form("login_form"):
        name_input = st.text_input("이름")
        rrn_input = st.text_input("주민등록번호 뒷자리 7자리", max_chars=7, placeholder="예: 1234567", type="password")
        submitted = st.form_submit_button("조회하기", use_container_width=True)

    if submitted:
        name_clean = name_input.strip()
        rrn_clean = "".join(ch for ch in rrn_input.strip() if ch.isdigit())

        if not name_clean or len(rrn_clean) != 7:
            st.error("이름과 주민등록번호 뒷자리 7자리를 정확히 입력해주세요.")
        else:
            # 대소문자·공백 차이를 무시하고 비교하기 위해 정규화(공백 제거 + 대문자)한 키로 처리
            login_key_norm = "".join(f"{name_clean}{rrn_clean}".split()).upper()
            lock_key = f"{ORG_CODE}|{login_key_norm}"   # 잠금은 기관별로 따로
            locked, remain_sec = _check_lock(lock_key)

            if locked:
                mm, ss = divmod(remain_sec, 60)
                st.error(f"🔒 5회 연속 조회 실패로 잠겼습니다. {mm}분 {ss}초 후 다시 시도해주세요.")
            else:
                try:
                    data, norm_index, rrn_index, pay_year, pay_month, updated_at, pay_date_str = load_snapshot(SNAPSHOT_SHEET_URL, TAB_SFX)
                except Exception as e:
                    st.error("데이터를 불러오지 못했습니다. 잠시 후 다시 시도해주세요.")
                    st.caption(f"(관리자 확인용: {e})")
                    st.stop()

                original_key = rrn_index.get(login_key_norm)
                if original_key is not None:
                    _register_success(lock_key)
                    st.session_state["authed_member"] = original_key
                    st.rerun()
                else:
                    _register_fail(lock_key)
                    st.error("입력하신 정보와 일치하는 급여명세서를 찾을 수 없습니다. 이름과 주민등록번호 뒷자리를 다시 확인해주세요.")

    st.caption("⚠️ 5회 연속 실패 시 10분간 조회가 제한됩니다. 다른 사람의 정보로 조회를 시도하지 마세요.")

# ---------- 로그인 후 ----------
else:
    member_key = st.session_state["authed_member"]

    try:
        data, norm_index, rrn_index, pay_year, pay_month, updated_at, pay_date_str = load_snapshot(SNAPSHOT_SHEET_URL, TAB_SFX)
    except Exception as e:
        st.error("데이터를 불러오지 못했습니다. 잠시 후 다시 시도해주세요.")
        st.caption(f"(관리자 확인용: {e})")
        st.stop()

    if member_key not in data:
        st.warning("데이터가 갱신되어 더 이상 조회할 수 없습니다. 다시 로그인해주세요.")
        st.session_state["authed_member"] = None
        if st.button("다시 로그인하기"):
            st.rerun()
        st.stop()

    col1, col2 = st.columns([4, 1])
    with col1:
        st.caption(f"데이터 기준 시각: {updated_at}")
    with col2:
        if st.button("🔓 로그아웃", use_container_width=True):
            st.session_state["authed_member"] = None
            st.rerun()

    # ── 조회할 명세서 선택: 기본은 당월, 원하면 과거 달도 선택 가능 ──
    try:
        history = load_history(SNAPSHOT_SHEET_URL, TAB_SFX)
    except Exception:
        history = {}
    norm_key = "".join(member_key.split()).upper()
    member_history = history.get(norm_key, {})
    past_months = sorted(
        [(y, m) for (y, m) in member_history.keys() if (y, m) != (pay_year, pay_month)],
        reverse=True,
    )

    show_data, show_year, show_month, show_pay_date = data[member_key], pay_year, pay_month, pay_date_str

    if past_months:
        month_labels = ["당월 (최신)"] + [f"{y}년 {m}월" for (y, m) in past_months]
        selected_label = st.selectbox("📅 조회할 명세서", month_labels)
        if selected_label != "당월 (최신)":
            sel_y, sel_m = [int(x) for x in selected_label.replace("년", "").replace("월", "").split()]
            rec = member_history[(sel_y, sel_m)]
            try:
                show_data = json.loads(rec["json_data"])
                show_year, show_month, show_pay_date = sel_y, sel_m, rec["pay_date"]
            except json.JSONDecodeError:
                st.warning("해당 월 데이터를 불러오지 못했습니다. 당월 명세서를 표시합니다.")

    card_html, full_html = build_payslip_full_html(member_key, show_data, show_year, show_month, show_pay_date)
    st.markdown(card_html, unsafe_allow_html=True)

    st.caption("📌 화면이 작게 보이면, 아래 '이미지로 저장'을 눌러 받은 사진으로 확인하시는 걸 권장합니다.")

    render_image_download_button(
        card_html,
        f"{member_key[:-6]}_급여명세서_{show_year}{show_month:02d}.png",
    )

    st.caption(f"조회 시각: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
