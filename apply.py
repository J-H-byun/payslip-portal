"""
활동지원사 지원 페이지 (공개)
- 공고별 지원: 주소 끝 ?n=공고번호
- 상시 등록: 공고번호 없이 접속
- 쓰기 전용: 제출한 지원서를 '지원서' 탭에 한 줄 추가할 뿐, 다른 지원서는 읽거나 보여주지 않음
Secrets: [apply] sheet_id, org_name, phone(선택) / [gcp_service_account]
"""
import datetime
import re

import gspread
import streamlit as st
from google.oauth2.service_account import Credentials

HEAD = ["접수일시", "지원구분", "공고번호", "이름", "출생연도", "성별", "연락처", "거주지역", "신입경력", "경력기간",
        "실습이수", "이중근로", "이중근로시간", "가능요일", "가능시간대", "시간상세", "희망근무량", "자차운행", "기타사항",
        "개인정보동의", "상태", "담당자", "메모", "처리일시"]
지역 = ["의창구", "성산구", "마산합포구", "마산회원구", "진해구", "창원시 외"]
요일 = ["월", "화", "수", "목", "금", "토", "일"]
시각 = [f"{h:02d}:{m:02d}" for h in range(0, 24) for m in (0, 30)] + ["24:00"]

CFG = dict(st.secrets.get("apply", {}))
ORG = str(CFG.get("org_name", "") or "")
PHONE = str(CFG.get("phone", "") or "")
공고번호 = str(st.query_params.get("n", "") or "").strip()[:30]

st.set_page_config(page_title="활동지원사 지원", page_icon="📝", layout="centered")
st.markdown("<style>[data-testid='stToolbar'], [data-testid='stHeaderActionElements'], [data-testid='stMainMenu'] "
            "{display:none !important;}</style>", unsafe_allow_html=True)


@st.cache_resource(show_spinner=False)
def _ws():
    creds = Credentials.from_service_account_info(dict(st.secrets["gcp_service_account"]),
                                                  scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(str(CFG["sheet_id"]).strip())
    try:
        ws = sh.worksheet("지원서")
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet("지원서", rows=1000, cols=len(HEAD))
    if ws.row_values(1)[:len(HEAD)] != HEAD:
        ws.update(values=[HEAD], range_name="A1", value_input_option="RAW")
    return ws


def _phone(s):
    d = re.sub(r"[^0-9]", "", s or "")
    if len(d) == 11 and d.startswith("01"):
        return f"{d[:3]}-{d[3:7]}-{d[7:]}"
    if len(d) == 10 and d.startswith("01"):
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    return ""


st.markdown(f"<div style='text-align:center;font-size:22px;font-weight:700;margin-top:4px;'>활동지원사 "
            f"{'지원' if 공고번호 else '상시 등록'}</div>"
            f"<div style='text-align:center;font-size:13px;color:#868e96;margin-bottom:14px;'>{ORG}"
            f"{(' · 공고번호 ' + 공고번호) if 공고번호 else ''}</div>", unsafe_allow_html=True)

if st.session_state.get("apply_done"):
    st.success("접수 완료")
    st.caption("담당자 확인 후 연락 예정" + (f" · 문의 {PHONE}" if PHONE else ""))
    st.stop()

st.markdown("#### 인적사항")
c1, c2 = st.columns(2)
이름 = c1.text_input("이름", max_chars=20)
출생 = c2.selectbox("출생연도", list(range(datetime.date.today().year - 18, 1939, -1)), index=None, placeholder="선택")
c1, c2 = st.columns(2)
성별 = c1.radio("성별", ["여", "남"], horizontal=True, index=None)
연락처 = c2.text_input("연락처", placeholder="010-0000-0000", max_chars=13)
c1, c2 = st.columns(2)
구 = c1.selectbox("거주지역", 지역, index=None, placeholder="선택")
동 = c2.text_input("동 (선택)", max_chars=20)

st.markdown("#### 자격사항")
구분 = st.radio("구분", ["신입", "경력"], horizontal=True, index=None)
경력, 실습 = "", ""
if 구분 == "경력":
    c1, c2 = st.columns(2)
    년 = c1.number_input("경력 (년)", 0, 40, 0)
    월 = c2.number_input("경력 (개월)", 0, 11, 0)
    경력 = f"{년}년 {월}개월"
elif 구분 == "신입":
    실습 = st.radio("실습 이수 여부", ["이수", "미이수"], horizontal=True, index=None) or ""
이중 = st.radio("타 기관 근무 (이중근로)", ["없음", "있음"], horizontal=True, index=None)
이중시간 = st.number_input("타 기관 월 근무시간", 0, 300, 0) if 이중 == "있음" else 0

st.markdown("#### 근무 희망")
가능요일 = st.pills("가능 요일 (복수 선택)", 요일, selection_mode="multi") or []
c1, c2 = st.columns(2)
시작 = c1.selectbox("시작 시간", 시각, index=None, placeholder="선택")
종료 = c2.selectbox("종료 시간", 시각, index=None, placeholder="선택")
if 시작 and 종료 and 종료 <= 시작:
    st.caption("종료 시간이 시작 시간보다 이르면 다음 날 종료로 접수")
c1, c2 = st.columns(2)
시간상세 = c1.text_input("시간 비고 (선택)", placeholder="예: 화·목은 오후만 가능", max_chars=50)
희망량 = c2.text_input("희망 근무량 (선택)", placeholder="예: 주 20시간", max_chars=30)
자차 = st.radio("자차 운행", ["가능", "불가"], horizontal=True, index=None)
기타 = st.text_area("기타 사항 (선택)", max_chars=500, height=90)

st.markdown("#### 개인정보 수집·이용 동의")
st.caption(f"수집 항목: 이름, 출생연도, 성별, 연락처, 거주지역, 자격·근무 희망 사항 · 이용 목적: 활동지원 이용자 매칭 및 연락 · "
           f"보유 기간: 접수일로부터 6개월 (기간 경과 후 파기) · 동의를 거부할 수 있으며, 거부 시 지원 접수 불가 · 수집 기관: {ORG or '-'}")
동의 = st.checkbox("개인정보 수집·이용 동의 (필수)")

if st.button("제출", type="primary", use_container_width=True):
    전화 = _phone(연락처)
    빠짐 = [n for n, v in (("이름", 이름.strip()), ("출생연도", 출생), ("성별", 성별), ("연락처", 전화), ("거주지역", 구),
                           ("구분", 구분), ("이중근로", 이중), ("가능 요일", 가능요일), ("시작 시간", 시작), ("종료 시간", 종료),
                           ("자차 운행", 자차)) if not v]
    if 구분 == "신입" and not 실습:
        빠짐.append("실습 이수 여부")
    if 빠짐:
        st.error("입력 필요: " + ", ".join(빠짐) + (" (연락처 형식 확인)" if "연락처" in 빠짐 and 연락처 else ""))
    elif not 동의:
        st.error("개인정보 수집·이용 동의 필요")
    else:
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
        row = [now, "공고" if 공고번호 else "상시", 공고번호, 이름.strip(), str(출생), 성별, 전화,
               f"{구} {동.strip()}".strip(), 구분, 경력, 실습, 이중, str(이중시간) if 이중 == "있음" else "",
               ",".join(d for d in 요일 if d in 가능요일), f"{시작}~{종료}" + (" (익일)" if 종료 <= 시작 else ""), 시간상세.strip(), 희망량.strip(), 자차, 기타.strip(),
               now, "접수", "", "", ""]
        try:
            with st.spinner("제출 중"):
                _ws().append_row(row, value_input_option="RAW")
            st.session_state["apply_done"] = True
            st.rerun()
        except Exception as e:
            st.error(f"제출 오류 · 잠시 후 다시 시도 ({type(e).__name__})")
