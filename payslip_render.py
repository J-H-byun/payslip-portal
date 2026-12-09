"""
급여명세서 공통 렌더링 모듈
====================================
- app_push.py (관리자 전용/로컬 실행)와 payslip_portal.py (435명용 공개 포털)가
  "동일한" 명세서 HTML을 만들기 위해 공유하는 모듈입니다.
- 이 파일 하나만 두 프로젝트 폴더에 그대로 복사해서 씁니다.
  (내용이 서로 달라지면 관리자용/포털용 명세서 모양이 어긋나니, 수정 시 양쪽 다 같이 교체하세요.)

원본 로직: app_push.py 내부의 _build_payslip_full_html() 함수를 그대로 옮긴 것이며,
날짜 계산(_ps_pay_period)만 외부에서 pay_year/pay_month로 주입받도록 바꿨습니다.
(포털에서 "보는 시점"이 아니라 "스냅샷을 만든 시점" 기준 급여월을 보여줘야 하기 때문입니다.)
"""

import json
import streamlit as st
import streamlit.components.v1 as components


def _org(key: str, default: str = "") -> str:
    """기관별 값을 읽는다. 포털은 [org], 관리자 앱은 지금 선택한 [orgs.기관코드]. 없으면 default."""
    try:
        if "org" in st.secrets:
            return str(st.secrets["org"].get(key, default))
        code = st.session_state.get("admin_org")
        if code and "orgs" in st.secrets and code in st.secrets["orgs"]:
            return str(st.secrets["orgs"][code].get(key, default))
        return default
    except Exception:
        return default


def _fmt_h(val: float) -> str:
    """시간 값을 표시용 문자열로 만든다. 소수점이 없으면(정수) 그대로, 있으면 있는 자리까지만 보여준다.
    예: 155.0 -> '155', 115.5 -> '115.5', 78.25 -> '78.25'"""
    s = f"{val:.2f}".rstrip("0").rstrip(".")
    return s if s else "0"


def _note6(data: dict) -> str:
    """⑥ 기타 수당 구성 한 줄 (자동 산출 게시분에만 '⑥내역'이 있음 · 없으면 표시 안 함)"""
    items = [(str(n), int(v)) for n, v in (data.get("⑥내역") or []) if v]
    if not items:
        return ""
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = " + ".join(f"{esc(n)} {v:,}원" for n, v in items)
    return (f'<div style="margin-top:6px; font-size:11px; color:#868e96; line-height:1.5;">'
            f'※ ⑥ 기타 수당 {sum(v for _, v in items):,}원 = {body}</div>')


def build_payslip_card_html(member_key: str, data: dict, pay_year: int, pay_month: int, pay_date_str: str = None) -> str:
    """명세서 카드(HTML 조각)를 만든다. member_key는 '이름+생년월일6자리' 형식(예: 홍길동641107).
    pay_date_str: 실제 임금지급일(예: '2026-08-25'). 미제공 시 '-'로 표시(근로기준법 시행령 27조의2 3호 기재사항)."""
    edu_allowance = data.get("도비_교육수당", 0)  # 옛 이력 데이터엔 이 필드가 없을 수 있어 안전하게 조회
    total_pay = (
        data["기본급"] + data["주휴수당"]
        + (data["국비_할증"] + data["도비_할증"] + data["시비_할증"])
        + data["gasan_raw"] + data["교통비"] + data["공휴일수당"] + edu_allowance
    )
    total_deduct = (
        data["국민연금"] + data["건강보험"] + data["요양보험"]
        + data["고용보험"] + data["소득세"] + data["지방소득세"]
    )
    # 재원별 실지급액: 원본 시트("도비 급여" 등)의 실지급액 컬럼 값을 그대로 신뢰해서 사용
    # (도비시간=0 + 교육수당만 있는 경우의 실지급액=0 버그는 원본 시트에서 직접 수정 완료됨)
    _guk_net = data["국비_실지급액"]
    _do_net = data["도비_실지급액"]
    _si_net = data["시비_실지급액"]
    # 차인지급액(실수령액) = 국비+도비+시비 실지급액 합계 + 가산수당 + 교통비 + 법정공휴일수당
    # (재원별 실지급액에 이미 공제가 반영되어 있으므로, 여기서 공제액을 또 빼면 안 됨)
    net_pay = _guk_net + _do_net + _si_net + data["gasan_raw"] + data["교통비"] + data["공휴일수당"]

    payslip_card_html = f"""
    <style>
        .ps-card {{ min-width: 0; }}
        .ps-card-container {{ container-type: inline-size; container-name: pscard; }}
        @container pscard (max-width: 480px) {{
            .ps-card {{ padding: 12px !important; }}
            .ps-card table {{ font-size: 13px !important; }}
            .ps-card table.ps-pay th, .ps-card table.ps-pay td, .ps-card table.ps-info th {{ white-space: nowrap !important; }}
            .ps-card td, .ps-card th {{ padding: 7px 6px !important; }}
            .ps-card table[style*="table-layout:fixed"] {{ font-size: 11px !important; }}
            .ps-card table[style*="table-layout:fixed"] td, .ps-card table[style*="table-layout:fixed"] th {{ padding: 5px 3px !important; }}
            .ps-card table.ps-info td, .ps-card table.ps-info th {{ padding: 6px 5px !important; }}
            .ps-card .ps-title {{ font-size: 18px !important; }}
        }}
        @container pscard (max-width: 380px) {{
            .ps-card {{ padding: 8px !important; }}
            .ps-card table {{ font-size: 12px !important; }}
            .ps-card td, .ps-card th {{ padding: 6px 4px !important; }}
            .ps-card table.ps-pay th, .ps-card table.ps-pay td, .ps-card table.ps-info th {{ white-space: nowrap !important; }}
            .ps-card table[style*="table-layout:fixed"] {{ font-size: 10.5px !important; }}
            .ps-card table[style*="table-layout:fixed"] td, .ps-card table[style*="table-layout:fixed"] th {{ padding: 4px 2px !important; }}
            .ps-card table.ps-info td, .ps-card table.ps-info th {{ padding: 5px 4px !important; }}
            .ps-card .ps-title {{ font-size: 16px !important; }}
        }}
    </style>
    <div class="ps-card-container" style="overflow-x:auto; -webkit-overflow-scrolling:touch;">
    <div class="ps-card" style="background-color:#ffffff; padding:25px; border:2px solid #dee2e6; border-radius:6px; color:#212529; font-family:'Malgun Gothic';">
        <div class="ps-title" style="text-align:center; margin-bottom:5px; font-size:1.5em; font-weight:bold;">{pay_year}년 {pay_month}월 급여 명세서</div>
        <p style="text-align:center; font-size:12px; color:#868e96; margin-bottom:20px;">{_org('name')}</p>
        <table class="ps-info" style="width:100%; border-collapse:collapse; margin-bottom:15px; font-size:13px;">
            <tr style="background-color:#f8f9fa;">
                <th style="border:1px solid #dee2e6; padding:8px; width:20%;">성 명</th>
                <td style="border:1px solid #dee2e6; padding:8px; width:30%; text-align:center; font-weight:bold;">{member_key[:-6]}</td>
                <th style="border:1px solid #dee2e6; padding:8px; width:20%;">생년월일</th>
                <td style="border:1px solid #dee2e6; padding:8px; width:30%; text-align:center;">{member_key[-6:]}</td>
            </tr>
            <tr style="background-color:#f8f9fa;">
                <th style="border:1px solid #dee2e6; padding:8px;">입사일자</th>
                <td style="border:1px solid #dee2e6; padding:8px; text-align:center;">{data["입사일"]}</td>
                <th style="border:1px solid #dee2e6; padding:8px;">임금지급일</th>
                <td style="border:1px solid #dee2e6; padding:8px; text-align:center; font-weight:bold;">{pay_date_str if pay_date_str else "-"}</td>
            </tr>
            <tr style="background-color:#f8f9fa;">
                <th style="border:1px solid #dee2e6; padding:8px;">총 근로시간</th>
                <td style="border:1px solid #dee2e6; padding:8px; text-align:center;" colspan="3"><span style="font-weight:bold;">{_fmt_h(data["국비시간"]+data["도비시간"]+data["시비시간"]+data["국비할증시간"]+data["도비할증시간"]+data["시비할증시간"])}시간</span> <span style="color:#868e96;">[기본근로: {_fmt_h(data["국비시간"]+data["도비시간"]+data["시비시간"])}시간 / 할증근로: {_fmt_h(data["국비할증시간"]+data["도비할증시간"]+data["시비할증시간"])}시간]</span></td>
            </tr>
            <tr style="background-color:#f8f9fa;">
                <th style="border:1px solid #dee2e6; padding:8px;">바우처 사용량</th>
                <td style="border:1px solid #dee2e6; padding:8px; text-align:center;" colspan="3"><span style="font-weight:bold;">{_fmt_h((data["국비시간"]+data["도비시간"]+data["시비시간"])+(data["국비할증시간"]+data["도비할증시간"]+data["시비할증시간"])*1.5)}시간</span> <span style="color:#868e96;">[국비: {_fmt_h(data["국비시간"]+data["국비할증시간"]*1.5)}시간 / 도비: {_fmt_h(data["도비시간"]+data["도비할증시간"]*1.5)}시간 / 시비: {_fmt_h(data["시비시간"]+data["시비할증시간"]*1.5)}시간]</span></td>
            </tr>
        </table>
        <div style="display:flex; flex-wrap:wrap; gap:15px;">
            <div style="flex:1 1 260px; min-width:0;">
                <div style="background-color:#e3faf2; padding:5px; text-align:center; font-weight:bold; border:1px solid #c3fae8; color:#0ca678; font-size:13px;">■ 지 급 내 역</div>
                <table class="ps-pay" style="width:100%; border-collapse:collapse; font-size:12px;">
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">① 기본급 (재원통합)</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["기본급"]+edu_allowance:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">② 주휴수당</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["주휴수당"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">③ 할증(가산근로)</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["국비_할증"]+data["도비_할증"]+data["시비_할증"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">④ 가산수당</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["gasan_raw"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">⑤ 교통비 (국비+도비)</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["교통비"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">⑥ 기타 수당</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["공휴일수당"]:,} 원</td></tr>
                    <tr style="background-color:#f1f3f5; font-weight:bold;"><td style="border:1px solid #dee2e6; padding:7px;">지급액 계</td><td style="border:1px solid #dee2e6; padding:7px; text-align:right; white-space:nowrap;">{total_pay:,} 원</td></tr>
                </table>
            </div>
            <div style="flex:1 1 260px; min-width:0;">
                <div style="background-color:#fff5f5; padding:5px; text-align:center; font-weight:bold; border:1px solid #ffe3e3; color:#e03131; font-size:13px;">■ 공 제 내 역</div>
                <table class="ps-pay" style="width:100%; border-collapse:collapse; font-size:12px;">
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">국민연금</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["국민연금"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">건강보험</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["건강보험"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">장기요양보험</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["요양보험"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">고용보험</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["고용보험"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">소득세 (원천세)</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["소득세"]:,} 원</td></tr>
                    <tr><th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">지방소득세</th><td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["지방소득세"]:,} 원</td></tr>
                    <tr style="background-color:#f1f3f5; font-weight:bold;"><td style="border:1px solid #dee2e6; padding:7px;">공제액 계</td><td style="border:1px solid #dee2e6; padding:7px; text-align:right; white-space:nowrap; color:#e03131;">{total_deduct:,} 원</td></tr>
                </table>
            </div>
        </div>{_note6(data)}
        <div style="margin-top:15px; background-color:#e8f5e9; padding:10px; border-radius:4px; display:flex; justify-content:space-between; align-items:center; font-weight:bold; font-size:14px; border:1px solid #c8e6c9;">
            <span>차인 지급액 (실수령액)</span>
            <span style="font-size:16px; color:#2e7d32;">{net_pay:,} 원</span>
        </div>
        <div style="margin-top:20px; background-color:#f1f3f5; padding:5px; text-align:center; font-weight:bold; font-size:13px;">■ 재원별 세부 내역 (국비 / 도비 / 시비)</div>
        <table style="width:100%; border-collapse:collapse; font-size:12px; margin-top:5px; table-layout:fixed;">
            <colgroup>
                <col style="width:22%;"><col style="width:19.5%;"><col style="width:19.5%;"><col style="width:19.5%;"><col style="width:19.5%;">
            </colgroup>
            <tr style="background-color:#f8f9fa;">
                <th style="border:1px solid #dee2e6; padding:6px;">구분</th>
                <th style="border:1px solid #dee2e6; padding:6px;">국비</th>
                <th style="border:1px solid #dee2e6; padding:6px;">도비</th>
                <th style="border:1px solid #dee2e6; padding:6px;">시비</th>
                <th style="border:1px solid #dee2e6; padding:6px;">합계</th>
            </tr>
            <tr>
                <th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">기본급(연차 미포함)</th>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["국비_기본급"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["도비_기본급"]+edu_allowance:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["시비_기본급"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{data["국비_기본급"]+data["도비_기본급"]+edu_allowance+data["시비_기본급"]:,}</td>
            </tr>
            <tr>
                <th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">주휴수당</th>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["국비_주휴수당"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["도비_주휴수당"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["시비_주휴수당"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{data["국비_주휴수당"]+data["도비_주휴수당"]+data["시비_주휴수당"]:,}</td>
            </tr>
            <tr>
                <th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">휴일·심야근로</th>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["국비_할증"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["도비_할증"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["시비_할증"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{data["국비_할증"]+data["도비_할증"]+data["시비_할증"]:,}</td>
            </tr>
            <tr>
                <th style="border:1px solid #dee2e6; padding:6px; text-align:left; background-color:#f8f9fa;">연차수당</th>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["국비_연차수당"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["도비_연차수당"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap;">{data["시비_연차수당"]:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{data["국비_연차수당"]+data["도비_연차수당"]+data["시비_연차수당"]:,}</td>
            </tr>
            <tr style="background-color:#f1f3f5;">
                <th style="border:1px solid #dee2e6; padding:6px; text-align:left;">실지급액</th>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{_guk_net:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{_do_net:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{_si_net:,}</td>
                <td style="border:1px solid #dee2e6; padding:6px; text-align:right; white-space:nowrap; font-weight:bold;">{_guk_net+_do_net+_si_net:,}</td>
            </tr>
        </table>
        <div style="margin-top:15px; background-color:#f1f3f5; padding:5px; display:flex; justify-content:space-between; font-size:12px;">
            <span style="font-weight:bold;">퇴직적립금</span>
            <span>{data["퇴직적립금"]:,} 원</span>
        </div>
        <div style="margin-top:20px; background-color:#f1f3f5; padding:5px; text-align:center; font-weight:bold; font-size:13px;">■ 산 출 근 거</div>
        <table style="width:100%; border-collapse:collapse; font-size:11px; margin-top:5px;">
            <tr><th style="border:1px solid #dee2e6; padding:5px; text-align:left; background-color:#f8f9fa; width:18%;">① 기본급</th><td style="border:1px solid #dee2e6; padding:5px;"><i>(근로시간(기본) × 기본임금) + (근로시간(할증) × 할증임금) + (총 근로시간 × 연차수당 단가)</i></td></tr>
            <tr><th style="border:1px solid #dee2e6; padding:5px; text-align:left; background-color:#f8f9fa;">② 주휴수당</th><td style="border:1px solid #dee2e6; padding:5px;"><i>근로시간(기본) × 주휴수당 단가</i></td></tr>
            <tr><th style="border:1px solid #dee2e6; padding:5px; text-align:left; background-color:#f8f9fa;">③ 할증(가산근로)</th><td style="border:1px solid #dee2e6; padding:5px;"><i>근로시간(할증) × 시간당 할증임금 (야간/연장 등 가산근로 해당분)</i></td></tr>
            <tr><th style="border:1px solid #dee2e6; padding:5px; text-align:left; background-color:#f8f9fa;">④ 가산수당</th><td style="border:1px solid #dee2e6; padding:5px;"><i>{_org('note_gasan', '(근로시간(기본) × 3,300원 + 근로시간(할증) × 4,950원) × 75%')}</i></td></tr>
            <tr><th style="border:1px solid #dee2e6; padding:5px; text-align:left; background-color:#f8f9fa;">⑤ 교통비</th><td style="border:1px solid #dee2e6; padding:5px;"><i>{_org('note_transport', '제공기관 거리 10km 미만: 1회 6,000원 / 10km 이상: 1회 9,000원')}</i></td></tr>
            <tr><th style="border:1px solid #dee2e6; padding:5px; text-align:left; background-color:#f8f9fa;">⑥ 기타 수당</th><td style="border:1px solid #dee2e6; padding:5px;"><i>법정공휴일 수당 [(기본급 시급 × 공휴일 근로시간 × 1.5) + (기본급 × 일일 소정근로시간) − 휴일 산정임금] + 기타 과세수당 (해당 월 지급분)</i></td></tr>
        </table>
    </div>
    </div>
    """
    return payslip_card_html


def build_payslip_full_html(member_key: str, data: dict, pay_year: int, pay_month: int, pay_date_str: str = None):
    """(카드 HTML, 다운로드용 완전한 HTML 문서) 튜플을 반환한다."""
    payslip_card_html = build_payslip_card_html(member_key, data, pay_year, pay_month, pay_date_str)

    payslip_full_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>{member_key[:-6]}_급여명세서</title>
<style>
    @page {{ size: A4; margin: 7mm; }}
    body {{ margin: 0; padding: 16px; background:#f1f3f5; font-family:'Malgun Gothic', sans-serif; }}
    @media print {{
        body {{ background:#ffffff; padding:0; }}
        .print-wrap {{ box-shadow:none !important; max-width:100% !important; }}
        /* A4 한 페이지 안에 들어가도록 화면용 여백/글자크기를 인쇄 시에만 압축 (화면에서 보는 모습엔 영향 없음) */
        .ps-card {{ padding:10px !important; min-width:0 !important; }}
        .ps-card table {{ font-size:11px !important; }}
        .ps-card td, .ps-card th {{ padding:3px 5px !important; line-height:1.25 !important; }}
        .ps-card .ps-title {{ margin-bottom:2px !important; font-size:17px !important; }}
        .ps-card > div[style*="margin-top"] {{ margin-top:6px !important; }}
        .ps-card div[style*="padding:10px"] {{ padding:5px 8px !important; }}
        .ps-card div[style*="padding:5px"] {{ padding:3px !important; }}
    }}
    .print-wrap {{ max-width: 800px; margin: 0 auto; }}
</style>
</head>
<body>
<div class="print-wrap">
{payslip_card_html}
</div>
</body>
</html>"""
    return payslip_card_html, payslip_full_html


def render_image_download_button(card_html: str, filename: str, button_label: str = "🖼️ 이미지로 저장 (PNG, 갤러리에 바로 보관 가능)"):
    """명세서 카드를 PNG 이미지로 변환해서 다운로드하는 버튼을 그린다.
    브라우저 자체 기능(html2canvas)으로 변환하므로 서버 쪽에 별도 프로그램(playwright 등) 설치가 필요 없다.
    -> app_push.py(관리자, 로컬/클라우드 어디서든), payslip_portal.py(포털) 양쪽에서 공통으로 사용."""
    safe_filename = json.dumps(filename)  # JS 문자열 리터럴로 안전하게 넣기 위해 이스케이프
    component_html = f"""
    <div style="text-align:center;">
        <button id="save-img-btn" style="
            width:100%; padding:12px; font-size:15px; font-weight:600;
            background-color:#0ca678; color:white; border:none; border-radius:6px;
            cursor:pointer;">
            {button_label}
        </button>
        <div id="save-img-status" style="margin-top:8px; font-size:12px; color:#868e96;"></div>
    </div>
    <div id="capture-wrapper" style="position:absolute; left:-9999px; top:-9999px; width:800px;">
        {card_html}
    </div>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js"></script>
    <script>
        document.getElementById('save-img-btn').addEventListener('click', function() {{
            var statusEl = document.getElementById('save-img-status');
            statusEl.innerText = '이미지 생성 중...';
            html2canvas(document.getElementById('capture-wrapper'), {{
                scale: 3,
                backgroundColor: '#ffffff'
            }}).then(function(canvas) {{
                var link = document.createElement('a');
                link.download = {safe_filename};
                link.href = canvas.toDataURL('image/png');
                link.click();
                statusEl.innerText = '다운로드 완료! (다운로드 폴더에서 사진뷰어로 열면 인쇄 가능)';
            }}).catch(function(err) {{
                statusEl.innerText = '이미지 생성 실패: ' + err;
            }});
        }});
    </script>
    """
    components.html(component_html, height=110)
