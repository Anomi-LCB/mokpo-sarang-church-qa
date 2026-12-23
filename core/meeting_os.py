from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from core.church_profile import load_church_profile
from core.config import DEFAULT_NOTEBOOK_ID, get_data_dir, get_db_path
from core.database import Database
from core.ingest import ingest_file, replace_document_file
from core.retriever import retrieve


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


MEETING_TYPES: list[dict[str, Any]] = [
    {
        "id": "당회",
        "label": "당회 (정기 · 임시)",
        "quorum_rule": "당회원 과반수 출석 개회, 출석 과반수 의결 (목사·장로 구성)",
        "notice_rule": "당회장이 필요 시 또는 당회원 과반수 요청으로 소집",
        "search_query": "당회 개회 성수 의결정족수 직무 권한",
    },
    {
        "id": "제직회",
        "label": "제직회 (정기 · 임시)",
        "quorum_rule": "출석 회원으로 개회 가능(통상 사무), 출석 과반수 의결",
        "notice_rule": "1주간 전 주보에 목적·일시·장소 공고 (긴급 제외)",
        "search_query": "제직회 소집 개회 성수 의결정족수 재정",
    },
    {
        "id": "공동의회",
        "label": "공동의회 (정기 · 임시)",
        "quorum_rule": "일반결의: 출석 회원 개회·과반수 / 임직·청빙: 3분의 2 / 정관개정: 재적 과반수 출석·과반수 찬성",
        "notice_rule": "1주간 전(중요 안건은 정관 기준) 주보 공고 필수",
        "search_query": "공동의회 소집 의사 의결정족수 3분의 2 정관개정",
    },
    {
        "id": "부서회의",
        "label": "위원회 · 부서 실무회의",
        "quorum_rule": "재적 위원 과반수 출석 및 출석 과반수 결의",
        "notice_rule": "부장 또는 지도교역자 소집",
        "search_query": "부서 임원 예산 결재 위임전결",
    },
]

MEETING_TYPE_MAP = {m["id"]: m for m in MEETING_TYPES}

MEETING_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meeting_records (
    id TEXT PRIMARY KEY,
    meeting_type TEXT NOT NULL DEFAULT '당회',
    title TEXT NOT NULL,
    meeting_date TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    chairperson TEXT NOT NULL DEFAULT '',
    secretary TEXT NOT NULL DEFAULT '',
    total_members INTEGER NOT NULL DEFAULT 0,
    present_members INTEGER NOT NULL DEFAULT 0,
    proxy_members INTEGER NOT NULL DEFAULT 0,
    resolution_kind TEXT NOT NULL DEFAULT 'general',
    agenda_json TEXT NOT NULL DEFAULT '[]',
    quorum_audit_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT NOT NULL DEFAULT '',
    published_doc_id TEXT NOT NULL DEFAULT '',
    owner_id TEXT NOT NULL DEFAULT '',
    owner_label TEXT NOT NULL DEFAULT '행정실',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_meeting_records_date ON meeting_records(meeting_date DESC, updated_at DESC);
"""


def check_meeting_quorum_and_rules(
    db: Database,
    meeting_type: str,
    total_members: int,
    present_members: int,
    proxy_members: int = 0,
    resolution_kind: str = "general",  # general | officer_election | bylaw_amendment
    notebook_id: str = DEFAULT_NOTEBOOK_ID,
) -> dict[str, Any]:
    """Audit meeting attendance and quorum strictly against church bylaws/constitution in DB."""
    meta = MEETING_TYPE_MAP.get(meeting_type, MEETING_TYPES[0])
    proxy_cnt = max(0, int(proxy_members))
    proxy_excluded = (meeting_type == "당회") or (resolution_kind == "officer_election")
    effective_present = max(0, int(present_members)) + (0 if proxy_excluded else proxy_cnt)
    total = max(0, int(total_members))

    status = "확인 필요"
    checks: list[dict[str, str]] = []
    if proxy_excluded and proxy_cnt > 0:
        checks.append({
            "item": "위임장 산입 제외",
            "status": "주의",
            "detail": f"{meeting_type}/직원선거는 위임 {proxy_cnt}명을 출석 성수에서 제외하여 계산합니다.",
        })

    if total <= 0 and effective_present <= 0:
        status = "인원 미입력"
        checks.append({"item": "출석 인원", "status": "주의", "detail": "재적 인원과 출석 인원을 입력하면 정족수를 자동 계산합니다."})
    else:
        majority_needed = (total // 2) + 1 if total > 0 else 1
        if meeting_type == "당회":
            if total > 0 and effective_present >= majority_needed:
                status = "정족수 충족"
                checks.append({"item": "당회 개회 성수", "status": "충족", "detail": f"재적 {total}명 중 {effective_present}명 출석 (과반수 {majority_needed}명 이상 충족)"})
            elif total > 0:
                status = "정족수 미달"
                checks.append({"item": "당회 개회 성수", "status": "미달", "detail": f"과반수({majority_needed}명) 필요 — 현재 {effective_present}명 (부족 {majority_needed - effective_present}명)"})
            else:
                status = "정족수 충족"
                checks.append({"item": "당회 출석", "status": "충족", "detail": f"{effective_present}명 출석 기록됨"})
        elif meeting_type == "공동의회":
            if resolution_kind == "bylaw_amendment":
                if total > 0 and effective_present >= majority_needed:
                    status = "정족수 충족"
                    checks.append({"item": "정관 개정 개회 성수", "status": "충족", "detail": f"재적 {total}명 중 {effective_present}명(위임 {proxy_members}명 포함) — 과반수({majority_needed}명) 충족"})
                else:
                    status = "정족수 미달"
                    checks.append({"item": "정관 개정 개회 성수", "status": "미달", "detail": f"정관 개정은 입교인·세례교인 과반수({majority_needed}명) 출석 필요"})
                checks.append({"item": "의결 기준", "status": "안내", "detail": f"투표자 과반수({(effective_present // 2) + 1}표 이상) 찬성 시 가결"})
            elif resolution_kind == "officer_election":
                status = "정족수 충족" if effective_present > 0 else "정족수 미달"
                two_thirds = (effective_present * 2 + 2) // 3
                checks.append({"item": "직원 선거 · 청빙 의결", "status": "충족" if effective_present > 0 else "미달", "detail": f"출석 회원 개회 가능 · 투표자 3분의 2 이상({two_thirds}표 이상) 찬성 시 선출"})
            else:
                status = "정족수 충족" if effective_present > 0 else "정족수 미달"
                checks.append({"item": "공동의회 일반결의", "status": "충족" if effective_present > 0 else "미달", "detail": f"출석 {effective_present}명으로 개회 · 과반수({(effective_present // 2) + 1}표 이상) 찬성 가결"})
        else:
            if meeting_type == "부서회의" and total > 0:
                if effective_present >= majority_needed:
                    status = "정족수 충족"
                    checks.append({"item": "부서회의 개회 성수", "status": "충족", "detail": f"재적 {total}명 중 {effective_present}명 출석 (과반수 {majority_needed}명 충족)"})
                else:
                    status = "정족수 미달"
                    checks.append({"item": "부서회의 개회 성수", "status": "미달", "detail": f"과반수({majority_needed}명) 필요 — 현재 {effective_present}명 (부족 {majority_needed - effective_present}명)"})
            else:
                status = "정족수 충족" if effective_present > 0 else "정족수 미달"
                checks.append({"item": f"{meeting_type} 개회 · 의결", "status": "충족" if effective_present > 0 else "미달", "detail": f"출석 {effective_present}명 · 출석 과반수({(effective_present // 2) + 1}표 이상) 찬성 가결"})

    # Grounded bylaw citations from DB
    citations: list[dict[str, Any]] = []
    try:
        ret = retrieve(db, notebook_id, meta["search_query"], None, top_k=3)
        for ch in ret.chunks[:3]:
            citations.append(
                {
                    "doc_id": ch["doc_id"],
                    "doc_title": ch["doc_title"],
                    "heading": ch.get("heading") or ch.get("section_path") or "",
                    "page": int(ch.get("page_start") or 1),
                    "excerpt": (ch.get("content") or "")[:160].replace("\n", " ").strip(),
                }
            )
    except Exception:
        pass

    return {
        "meeting_type": meeting_type,
        "status": status,
        "quorum_rule": meta["quorum_rule"],
        "notice_rule": meta["notice_rule"],
        "effective_present": effective_present,
        "checks": checks,
        "citations": citations,
    }


class MeetingStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._all_conns: set[sqlite3.Connection] = set()
        self._init_schema()

    def _open_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA cache_size = -16000")
        conn.execute("PRAGMA busy_timeout = 15000")
        return conn

    def close_pooled_connections(self) -> None:
        with self._lock:
            conns = list(self._all_conns)
            self._all_conns.clear()
        for c in conns:
            try:
                c.close()
            except Exception:
                pass
        if hasattr(self._local, "conn"):
            self._local.conn = None

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.execute("SELECT 1")
            except sqlite3.Error:
                conn = None
                self._local.conn = None
        if conn is None:
            conn = self._open_conn()
            self._local.conn = conn
            with self._lock:
                self._all_conns.add(conn)
        try:
            yield conn
            if conn.in_transaction:
                conn.commit()
        except Exception:
            try:
                if conn.in_transaction:
                    conn.rollback()
            except Exception:
                pass
            raise

    def _init_schema(self) -> None:
        with self._lock, self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(MEETING_SCHEMA_SQL)

    def _row_to_meeting(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "meeting_type": r["meeting_type"],
            "title": r["title"],
            "meeting_date": r["meeting_date"],
            "location": r["location"],
            "chairperson": r["chairperson"],
            "secretary": r["secretary"],
            "total_members": int(r["total_members"] or 0),
            "present_members": int(r["present_members"] or 0),
            "proxy_members": int(r["proxy_members"] or 0),
            "resolution_kind": r["resolution_kind"],
            "agenda": json.loads(r["agenda_json"] or "[]"),
            "quorum_audit": json.loads(r["quorum_audit_json"] or "{}"),
            "notes": r["notes"],
            "published_doc_id": r["published_doc_id"],
            "owner_id": r["owner_id"],
            "owner_label": r["owner_label"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }

    def list_meetings(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM meeting_records ORDER BY meeting_date DESC, updated_at DESC").fetchall()
            return [self._row_to_meeting(r) for r in rows]

    def get_meeting(self, mid: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM meeting_records WHERE id = ?", (mid,)).fetchone()
            return self._row_to_meeting(row) if row else None

    def create_meeting(self, db: Database, data: dict[str, Any]) -> dict[str, Any]:
        now = _now_iso()
        mid = f"mtg_{uuid.uuid4().hex[:10]}"
        m_type = str(data.get("meeting_type") or "당회")
        total = int(data.get("total_members") or 0)
        present = int(data.get("present_members") or 0)
        proxy = int(data.get("proxy_members") or 0)
        res_kind = str(data.get("resolution_kind") or "general")
        audit = check_meeting_quorum_and_rules(db, m_type, total, present, proxy, res_kind)
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO meeting_records (
                    id, meeting_type, title, meeting_date, location, chairperson, secretary,
                    total_members, present_members, proxy_members, resolution_kind,
                    agenda_json, quorum_audit_json, notes, published_doc_id,
                    owner_id, owner_label, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?)
                """,
                (
                    mid,
                    m_type,
                    str(data.get("title") or f"{m_type} 회의록").strip(),
                    str(data.get("meeting_date") or datetime.now().strftime("%Y-%m-%d")),
                    str(data.get("location") or "본당 / 당회실"),
                    str(data.get("chairperson") or "당회장"),
                    str(data.get("secretary") or "서기"),
                    total,
                    present,
                    proxy,
                    res_kind,
                    json.dumps(data.get("agenda") or [], ensure_ascii=False),
                    json.dumps(audit, ensure_ascii=False),
                    str(data.get("notes") or ""),
                    str(data.get("owner_id") or ""),
                    str(data.get("owner_label") or "행정실"),
                    now,
                    now,
                ),
            )
        m = self.get_meeting(mid)
        assert m is not None
        return m

    def update_meeting(self, db: Database, mid: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        cur = self.get_meeting(mid)
        if not cur:
            return None
        merged = {**cur, **updates}
        audit = check_meeting_quorum_and_rules(
            db,
            str(merged["meeting_type"]),
            int(merged["total_members"]),
            int(merged["present_members"]),
            int(merged["proxy_members"]),
            str(merged["resolution_kind"]),
        )
        now = _now_iso()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                UPDATE meeting_records SET
                    meeting_type = ?, title = ?, meeting_date = ?, location = ?,
                    chairperson = ?, secretary = ?, total_members = ?, present_members = ?,
                    proxy_members = ?, resolution_kind = ?, agenda_json = ?,
                    quorum_audit_json = ?, notes = ?, published_doc_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(merged["meeting_type"]),
                    str(merged["title"]),
                    str(merged["meeting_date"]),
                    str(merged["location"]),
                    str(merged["chairperson"]),
                    str(merged["secretary"]),
                    int(merged["total_members"]),
                    int(merged["present_members"]),
                    int(merged["proxy_members"]),
                    str(merged["resolution_kind"]),
                    json.dumps(merged["agenda"] or [], ensure_ascii=False),
                    json.dumps(audit, ensure_ascii=False),
                    str(merged["notes"] or ""),
                    str(merged.get("published_doc_id") or ""),
                    now,
                    mid,
                ),
            )
        return self.get_meeting(mid)

    def delete_meeting(self, mid: str) -> bool:
        with self._lock, self.connect() as conn:
            cur = conn.execute("DELETE FROM meeting_records WHERE id = ?", (mid,))
            return cur.rowcount > 0


def export_meeting_docx(db: Database, meeting: dict[str, Any]) -> Path:
    profile = load_church_profile(db)
    out_dir = get_data_dir() / "exports" / "meetings"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", meeting["title"])[:36]
    uid = hashlib.sha1(f"{meeting['id']}:{meeting['updated_at']}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{meeting['meeting_date']}_{safe}_{uid}.docx"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    doc = docx.Document()
    for sec in doc.sections:
        sec.top_margin = Cm(2.0)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.2)
        sec.right_margin = Cm(2.2)

    def _font(run: Any, sz: float = 10.0, bold: bool = False, rgb: tuple[int, int, int] = (15, 23, 42)) -> None:
        run.font.name = "맑은 고딕"
        run.font.size = Pt(sz)
        run.bold = bold
        run.font.color.rgb = RGBColor(*rgb)
        rpr = run._element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        rf.set(qn("w:ascii"), "맑은 고딕")
        rf.set(qn("w:hAnsi"), "맑은 고딕")
        rf.set(qn("w:eastAsia"), "맑은 고딕")

    def _hairline_cell(cell: Any, fill_hex: str = "", left_accent: str = "", pad_tb: int = 100, pad_lr: int = 140) -> None:
        tcpr = cell._tc.get_or_add_tcPr()
        if fill_hex:
            tcpr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))
        left_sz = "18" if left_accent else "4"
        left_col = left_accent or "CBD5E1"
        tcpr.append(
            parse_xml(
                f'<w:tcBorders {nsdecls("w")}>'
                f'<w:top w:val="single" w:sz="4" w:color="CBD5E1"/>'
                f'<w:bottom w:val="single" w:sz="4" w:color="CBD5E1"/>'
                f'<w:left w:val="single" w:sz="{left_sz}" w:color="{left_col}"/>'
                f'<w:right w:val="single" w:sz="4" w:color="CBD5E1"/>'
                f'</w:tcBorders>'
            )
        )
        tcpr.append(
            parse_xml(
                f'<w:tcMar {nsdecls("w")}>'
                f'<w:top w:w="{pad_tb}" w:type="dxa"/>'
                f'<w:bottom w:w="{pad_tb}" w:type="dxa"/>'
                f'<w:left w:w="{pad_lr}" w:type="dxa"/>'
                f'<w:right w:w="{pad_lr}" w:type="dxa"/>'
                f'</w:tcMar>'
            )
        )

    # Running footer
    ftr = doc.sections[0].footer
    fp = ftr.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(fp.add_run(f"{profile['church_name']} · {meeting['meeting_type']} 공식 회의록 ({meeting['meeting_date']})"), 8.0, False, (100, 116, 139))

    p0 = doc.add_paragraph()
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p0.paragraph_format.keep_with_next = True
    _font(p0.add_run(f"{profile['church_name']} {meeting['meeting_type']} 회의록 · 결의록"), 16, True, (15, 76, 129))

    p1 = doc.add_paragraph()
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p1.paragraph_format.space_after = Pt(10)
    p1.paragraph_format.keep_with_next = True
    _font(p1.add_run(meeting["title"]), 12, True, (30, 41, 59))
    pPr = p1._p.get_or_add_pPr()
    pPr.append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="12" w:space="6" w:color="1E3A5F"/></w:pBdr>'))

    info_rows = [
        ("회의 일시 / 장소", f"{meeting['meeting_date']}  |  {meeting['location']}"),
        ("의장 / 서기", f"의장: {meeting['chairperson']}  |  서기: {meeting['secretary']}"),
        (
            "출석 및 정족수",
            f"재적 {meeting['total_members']}명 / 출석 {meeting['present_members']}명 (위임 {meeting['proxy_members']}명) — {(meeting.get('quorum_audit') or {}).get('status', '')}",
        ),
    ]
    tbl = doc.add_table(rows=len(info_rows), cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, (k, v) in enumerate(info_rows):
        c0, c1 = tbl.rows[idx].cells[0], tbl.rows[idx].cells[1]
        c0.width = Cm(3.8)
        c1.width = Cm(12.7)
        _hairline_cell(c0, fill_hex="F1F5F9")
        _hairline_cell(c1)
        _font(c0.paragraphs[0].add_run(k), 9.5, True, (30, 58, 95))
        _font(c1.paragraphs[0].add_run(v), 9.5)

    doc.add_paragraph()
    p_h = doc.add_paragraph()
    p_h.paragraph_format.keep_with_next = True
    p_h.paragraph_format.space_after = Pt(4)
    _font(p_h.add_run("안건 및 결의 사항"), 12, True, (30, 58, 95))
    for i, ag in enumerate(meeting.get("agenda") or [], start=1):
        pa = doc.add_paragraph()
        pa.paragraph_format.space_before = Pt(6)
        pa.paragraph_format.space_after = Pt(2)
        pa.paragraph_format.keep_with_next = True
        _font(pa.add_run(f"안건 {i}. {ag.get('title', '')}  [{ag.get('result', '가결')}]"), 10.5, True, (15, 23, 42))
        if ag.get("summary"):
            ps = doc.add_paragraph()
            ps.paragraph_format.space_after = Pt(3)
            _font(ps.add_run(f"  - 토의 요지: {ag['summary']}"), 9.5, False, (51, 65, 85))
        if ag.get("resolution"):
            rtbl = doc.add_table(rows=1, cols=1)
            rcell = rtbl.rows[0].cells[0]
            rcell.width = Cm(16.5)
            _hairline_cell(rcell, fill_hex="F4F7FB", left_accent="1E3A5F", pad_tb=80, pad_lr=140)
            _font(rcell.paragraphs[0].add_run(f"결의 주문: {ag['resolution']}"), 9.8, True, (30, 58, 95))

    if meeting.get("notes"):
        pn_h = doc.add_paragraph()
        pn_h.paragraph_format.space_before = Pt(10)
        pn_h.paragraph_format.keep_with_next = True
        _font(pn_h.add_run("기타 보고 및 비고"), 11, True, (30, 58, 95))
        pn = doc.add_paragraph()
        _font(pn.add_run(meeting["notes"]), 9.5, False, (51, 65, 85))

    doc.add_paragraph()
    p_sig_h = doc.add_paragraph()
    p_sig_h.paragraph_format.keep_with_next = True
    _font(p_sig_h.add_run("회의록 확인 및 서명"), 10, True, (30, 58, 95))
    sig_tbl = doc.add_table(rows=2, cols=2)
    sig_tbl.alignment = WD_TABLE_ALIGNMENT.RIGHT
    for ci, (role_lbl, person_nm) in enumerate((("의장", meeting["chairperson"]), ("서기", meeting["secretary"]))):
        c_top = sig_tbl.cell(0, ci)
        c_bot = sig_tbl.cell(1, ci)
        c_top.width = Cm(4.2)
        c_bot.width = Cm(4.2)
        _hairline_cell(c_top, fill_hex="F1F5F9", pad_tb=60, pad_lr=100)
        _hairline_cell(c_bot, pad_tb=140, pad_lr=100)
        c_top.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        c_bot.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(c_top.paragraphs[0].add_run(role_lbl), 9.0, True, (30, 58, 95))
        _font(c_bot.paragraphs[0].add_run(f"{person_nm} (인)"), 9.8, True, (15, 23, 42))

    doc.save(str(out_path))
    return out_path


def publish_meeting_to_qa(
    db: Database,
    store: MeetingStore,
    meeting_id: str,
    notebook_id: str = DEFAULT_NOTEBOOK_ID,
) -> dict[str, Any]:
    """Index an approved meeting's resolutions directly into the Q&A corpus so future queries can cite it!"""
    meeting = store.get_meeting(meeting_id)
    if not meeting:
        raise ValueError("회의록을 찾을 수 없습니다.")
    profile = load_church_profile(db)

    lines = [
        f"[{profile['church_name']} {meeting['meeting_type']} 결의록] {meeting['title']}",
        f"회의 일시: {meeting['meeting_date']} | 장소: {meeting['location']}",
        f"의장: {meeting['chairperson']} | 서기: {meeting['secretary']}",
        f"출석: 재적 {meeting['total_members']}명 중 출석 {meeting['present_members']}명 (위임 {meeting['proxy_members']}명) / 정족수 판정: {(meeting.get('quorum_audit') or {}).get('status', '')}",
        "",
    ]
    for i, ag in enumerate(meeting.get("agenda") or [], start=1):
        lines.append(f"제{i}호 안건 ({ag.get('title', '')}) — 결과: {ag.get('result', '가결')}")
        if ag.get("summary"):
            lines.append(f"토의 요지: {ag['summary']}")
        if ag.get("resolution"):
            lines.append(f"결의 주문: {ag['resolution']}")
        lines.append("")
    if meeting.get("notes"):
        lines.append(f"기타 사항: {meeting['notes']}")

    with tempfile.TemporaryDirectory() as td:
        safe = re.sub(r'[\\/:*?"<>|\s]+', "_", meeting["title"])[:40]
        src = Path(td) / f"{meeting['meeting_date']}_{meeting['meeting_type']}_{safe}.txt"
        src.write_text("\n".join(lines), encoding="utf-8")
        pub_title = f"[{meeting['meeting_date']} {meeting['meeting_type']}] {meeting['title']}"
        existing_doc_id = str(meeting.get("published_doc_id") or "").strip()
        if existing_doc_id and db.get_document(existing_doc_id):
            replaced = replace_document_file(
                db=db,
                doc_id=existing_doc_id,
                source_path=src,
                title=pub_title,
            )
            doc_id = str(replaced.get("doc_id") or replaced.get("id") or existing_doc_id)
        else:
            res = ingest_file(
                db=db,
                notebook_id=notebook_id,
                source_path=src,
                title=pub_title,
                category="회의록·결의록",
                priority=85,
            )
            doc_id = str(res[0].get("doc_id") or res[0].get("id"))
    updated = store.update_meeting(db, meeting_id, {"published_doc_id": doc_id})
    return {"meeting": updated, "doc_id": doc_id}


# ── Regulation Article-Level Revision Diff Comparator ────────────────────────

_ARTICLE_SPLIT_RE = re.compile(r"(?m)^(제\s*\d{1,3}\s*조(?:\s*의\s*\d+)?[^\n]{0,60})")


def _extract_articles_from_doc(db: Database, doc_id: str) -> list[dict[str, str]]:
    with db.connect() as conn:
        rows = conn.execute("SELECT page_no, text FROM pages WHERE doc_id = ? ORDER BY page_no ASC", (doc_id,)).fetchall()
    full = "\n".join(str(r["text"] or "") for r in rows)
    parts = _ARTICLE_SPLIT_RE.split(full)
    articles: list[dict[str, str]] = []
    if len(parts) >= 3:
        for i in range(1, len(parts), 2):
            hdr = re.sub(r"\s+", " ", parts[i]).strip()
            body = re.sub(r"\s+", " ", parts[i + 1]).strip() if i + 1 < len(parts) else ""
            num_m = re.match(r"(제\s*\d{1,3}\s*조(?:\s*의\s*\d+)?)", hdr)
            key = re.sub(r"\s+", "", num_m.group(1)) if num_m else hdr[:18]
            articles.append({"key": key, "label": hdr[:70], "text": body[:1000]})
    return articles


def compare_documents_diff(db: Database, old_doc_id: str, new_doc_id: str) -> dict[str, Any]:
    """Generate a Korean 신·구조문 대조표 comparing two stored documents article-by-article."""
    old_doc = db.get_document(old_doc_id)
    new_doc = db.get_document(new_doc_id)
    if not old_doc or not new_doc:
        raise ValueError("비교할 두 문서를 모두 찾을 수 없습니다.")

    old_arts = _extract_articles_from_doc(db, old_doc_id)
    new_arts = _extract_articles_from_doc(db, new_doc_id)
    old_map = {a["key"]: a for a in old_arts}
    new_map = {a["key"]: a for a in new_arts}

    rows: list[dict[str, str]] = []
    added = modified = removed = unchanged = 0

    for a in new_arts:
        k = a["key"]
        if k not in old_map:
            added += 1
            rows.append({"article": a["label"], "status": "신설", "before": "(신설)", "after": a["text"]})
        else:
            prev = old_map[k]
            if prev["text"] == a["text"]:
                unchanged += 1
            else:
                modified += 1
                rows.append({"article": a["label"], "status": "개정", "before": prev["text"], "after": a["text"]})

    for a in old_arts:
        if a["key"] not in new_map:
            removed += 1
            rows.append({"article": a["label"], "status": "삭제", "before": a["text"], "after": "(삭제)"})

    return {
        "old_doc": {"id": old_doc["id"], "title": old_doc["title"]},
        "new_doc": {"id": new_doc["id"], "title": new_doc["title"]},
        "summary": {
            "added": added,
            "modified": modified,
            "removed": removed,
            "unchanged": unchanged,
            "total_old": len(old_arts),
            "total_new": len(new_arts),
        },
        "rows": rows[:120],
    }
