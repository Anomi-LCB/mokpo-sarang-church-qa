from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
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
from core.database import Database, append_sync_log, bump_corpus_seq
from core.db_pool import shared_pool
from core.ingest import ingest_file, replace_document_file
from core.retriever import clear_retrieval_cache, retrieve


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
    notice_date TEXT NOT NULL DEFAULT '',
    resolution_visibility TEXT NOT NULL DEFAULT 'public',
    seal_sha256 TEXT NOT NULL DEFAULT '',
    linked_pub_id TEXT NOT NULL DEFAULT '',
    owner_id TEXT NOT NULL DEFAULT '',
    owner_label TEXT NOT NULL DEFAULT '행정실',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resolution_ledger (
    id TEXT PRIMARY KEY,
    meeting_id TEXT NOT NULL,
    meeting_date TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    article_refs_json TEXT NOT NULL DEFAULT '[]',
    visibility TEXT NOT NULL DEFAULT 'public',
    status TEXT NOT NULL DEFAULT 'active',
    effective_from TEXT NOT NULL DEFAULT '',
    sunset_date TEXT NOT NULL DEFAULT '',
    supersedes_id TEXT NOT NULL DEFAULT '',
    superseded_by_id TEXT NOT NULL DEFAULT '',
    seal_sha256 TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (meeting_id) REFERENCES meeting_records(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_meeting_records_date ON meeting_records(meeting_date DESC, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_resolution_ledger_status ON resolution_ledger(status, visibility);
CREATE INDEX IF NOT EXISTS idx_resolution_ledger_mtg ON resolution_ledger(meeting_id);
"""


def check_meeting_quorum_and_rules(
    db: Database,
    meeting_type: str,
    total_members: int,
    present_members: int,
    proxy_members: int = 0,
    resolution_kind: str = "general",  # general | officer_election | bylaw_amendment
    notebook_id: str = DEFAULT_NOTEBOOK_ID,
    non_quorum_roll: bool = False,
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

    if total <= 0:
        if non_quorum_roll and effective_present > 0:
            status = "정족수 충족"
            checks.append({
                "item": "출석 확인 (정족수 비적용 모드)",
                "status": "충족",
                "detail": f"정족수 비적용 출석부 모드 — {effective_present}명 출석 기록됨",
            })
        elif effective_present <= 0:
            status = "인원 미입력"
            checks.append({"item": "출석 인원", "status": "주의", "detail": "재적 인원과 출석 인원을 입력하면 정족수를 자동 계산합니다."})
        else:
            status = "정족수 미달"
            checks.append({
                "item": "재적 인원 미입력",
                "status": "미달",
                "detail": f"재적 인원(0명)이 입력되지 않아 정족수 충족 여부를 확정할 수 없습니다 (출석 {effective_present}명).",
            })
    else:
        majority_needed = (total // 2) + 1
        if meeting_type == "당회":
            if effective_present >= majority_needed:
                status = "정족수 충족"
                checks.append({"item": "당회 개회 성수", "status": "충족", "detail": f"재적 {total}명 중 {effective_present}명 출석 (과반수 {majority_needed}명 이상 충족)"})
            else:
                status = "정족수 미달"
                checks.append({"item": "당회 개회 성수", "status": "미달", "detail": f"과반수({majority_needed}명) 필요 — 현재 {effective_present}명 (부족 {majority_needed - effective_present}명)"})
        elif meeting_type == "공동의회":
            if resolution_kind == "bylaw_amendment":
                if effective_present >= majority_needed:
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
            if meeting_type == "부서회의":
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
        self._init_schema()

    def close_pooled_connections(self) -> None:
        shared_pool.close_all(self.db_path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.connect(self.db_path) as conn:
            yield conn

    @contextmanager
    def write_tx(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.write_tx(self.db_path) as conn:
            yield conn

    def _init_schema(self) -> None:
        with self.write_tx() as conn:
            conn.executescript(MEETING_SCHEMA_SQL)
            mcols = {r["name"] for r in conn.execute("PRAGMA table_info(meeting_records)").fetchall()}
            for col_name, col_ddl in (
                ("notice_date", "TEXT NOT NULL DEFAULT ''"),
                ("resolution_visibility", "TEXT NOT NULL DEFAULT 'public'"),
                ("seal_sha256", "TEXT NOT NULL DEFAULT ''"),
                ("linked_pub_id", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in mcols:
                    conn.execute(f"ALTER TABLE meeting_records ADD COLUMN {col_name} {col_ddl}")

    def _row_to_meeting(self, r: sqlite3.Row) -> dict[str, Any]:
        keys = set(r.keys())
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
            "notice_date": r["notice_date"] if "notice_date" in keys else "",
            "resolution_visibility": r["resolution_visibility"] if "resolution_visibility" in keys else "public",
            "seal_sha256": r["seal_sha256"] if "seal_sha256" in keys else "",
            "linked_pub_id": r["linked_pub_id"] if "linked_pub_id" in keys else "",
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
        vis = str(data.get("resolution_visibility") or "public").strip()
        if vis not in ("public", "admin_only"):
            vis = "public"
        audit = check_meeting_quorum_and_rules(db, m_type, total, present, proxy, res_kind)
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO meeting_records (
                    id, meeting_type, title, meeting_date, location, chairperson, secretary,
                    total_members, present_members, proxy_members, resolution_kind,
                    agenda_json, quorum_audit_json, notes, published_doc_id,
                    notice_date, resolution_visibility, seal_sha256, linked_pub_id,
                    owner_id, owner_label, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?)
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
                    str(data.get("notice_date") or ""),
                    vis,
                    str(data.get("seal_sha256") or ""),
                    str(data.get("linked_pub_id") or ""),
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
        vis = str(merged.get("resolution_visibility") or "public").strip()
        if vis not in ("public", "admin_only"):
            vis = "public"
        audit = check_meeting_quorum_and_rules(
            db,
            str(merged["meeting_type"]),
            int(merged["total_members"]),
            int(merged["present_members"]),
            int(merged["proxy_members"]),
            str(merged["resolution_kind"]),
        )
        now = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE meeting_records SET
                    meeting_type = ?, title = ?, meeting_date = ?, location = ?,
                    chairperson = ?, secretary = ?, total_members = ?, present_members = ?,
                    proxy_members = ?, resolution_kind = ?, agenda_json = ?,
                    quorum_audit_json = ?, notes = ?, published_doc_id = ?,
                    notice_date = ?, resolution_visibility = ?, seal_sha256 = ?, linked_pub_id = ?,
                    updated_at = ?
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
                    str(merged.get("notice_date") or ""),
                    vis,
                    str(merged.get("seal_sha256") or ""),
                    str(merged.get("linked_pub_id") or ""),
                    now,
                    mid,
                ),
            )
        return self.get_meeting(mid)

    def delete_meeting(self, mid: str) -> bool:
        with self.write_tx() as conn:
            cur = conn.execute("DELETE FROM meeting_records WHERE id = ?", (mid,))
            return cur.rowcount > 0

    # ---- Living Resolution Ledger (Flagship #2) ----
    @staticmethod
    def _row_to_resolution(r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["article_refs"] = json.loads(d.pop("article_refs_json", "[]") or "[]")
        sunset = str(d.get("sunset_date") or "").strip()
        if d.get("status") == "active" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", sunset):
            if sunset < date.today().isoformat():
                d["status"] = "expired"
        return d

    def sync_meeting_resolutions_to_ledger(
        self,
        meeting_id: str,
        sunset_date: str = "",
        effective_from: str = "",
    ) -> list[dict[str, Any]]:
        meeting = self.get_meeting(meeting_id)
        if not meeting:
            return []
        now = _now_iso()
        mtg_vis = str(meeting.get("resolution_visibility") or "public").strip()
        if mtg_vis not in ("public", "admin_only"):
            mtg_vis = "public"
        eff_date = (effective_from or meeting.get("meeting_date") or "").strip()
        synced: list[dict[str, Any]] = []
        with self.write_tx() as conn:
            for idx, ag in enumerate(meeting.get("agenda") or [], start=1):
                if not isinstance(ag, dict):
                    continue
                ag_title = str(ag.get("title") or "").strip()
                ag_res = str(ag.get("resolution") or ag.get("summary") or "").strip()
                if not ag_title and not ag_res:
                    continue
                res_id = str(ag.get("resolution_id") or f"res_{meeting_id}_{idx}")
                ag_vis = str(ag.get("visibility") or mtg_vis).strip()
                if mtg_vis == "admin_only" or ag_vis not in ("public", "admin_only"):
                    ag_vis = "admin_only" if mtg_vis == "admin_only" else "public"
                ag_sunset = str(ag.get("sunset_date") or sunset_date or "").strip()
                ag_eff = str(ag.get("effective_from") or eff_date).strip()
                refs = [
                    re.sub(r"\s+", "", m.group(0))
                    for m in re.finditer(r"제\s*\d+\s*조(?:\s*의\s*\d+)?|별표\s*\d*", f"{ag_title} {ag_res}")
                ]
                refs_dedup = list(dict.fromkeys(refs))
                existing = conn.execute(
                    "SELECT status, supersedes_id, superseded_by_id FROM resolution_ledger WHERE id = ?",
                    (res_id,),
                ).fetchone()
                status_val = str(existing["status"]) if existing else "active"
                if status_val == "active" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ag_sunset) and ag_sunset < date.today().isoformat():
                    status_val = "expired"
                sup_id = str(existing["supersedes_id"]) if existing else ""
                sup_by = str(existing["superseded_by_id"]) if existing else ""
                conn.execute(
                    """
                    INSERT INTO resolution_ledger(
                        id, meeting_id, meeting_date, title, summary, article_refs_json,
                        visibility, status, effective_from, sunset_date, supersedes_id,
                        superseded_by_id, seal_sha256, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        meeting_date = excluded.meeting_date,
                        title = excluded.title,
                        summary = excluded.summary,
                        article_refs_json = excluded.article_refs_json,
                        visibility = excluded.visibility,
                        status = CASE
                            WHEN resolution_ledger.superseded_by_id != '' THEN 'superseded'
                            ELSE excluded.status
                        END,
                        effective_from = excluded.effective_from,
                        sunset_date = excluded.sunset_date,
                        seal_sha256 = excluded.seal_sha256,
                        updated_at = excluded.updated_at
                    """,
                    (
                        res_id,
                        meeting_id,
                        str(meeting.get("meeting_date") or ""),
                        ag_title or f"{meeting['title']} 안건 {idx}",
                        ag_res,
                        json.dumps(refs_dedup, ensure_ascii=False),
                        ag_vis,
                        status_val,
                        ag_eff,
                        ag_sunset,
                        sup_id,
                        sup_by,
                        str(meeting.get("seal_sha256") or ""),
                        now,
                        now,
                    ),
                )
                row = conn.execute("SELECT * FROM resolution_ledger WHERE id = ?", (res_id,)).fetchone()
                if row:
                    synced.append(self._row_to_resolution(row))
        return synced

    def get_resolution(self, res_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM resolution_ledger WHERE id = ?", (res_id,)).fetchone()
            return self._row_to_resolution(row) if row else None

    def list_resolution_ledger(
        self,
        *,
        include_admin_only: bool = False,
        status: str = "",
        query: str = "",
    ) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM resolution_ledger ORDER BY meeting_date DESC, updated_at DESC"
            ).fetchall()
        out: list[dict[str, Any]] = []
        q_low = (query or "").strip().lower()
        for r in rows:
            item = self._row_to_resolution(r)
            if not include_admin_only and item["visibility"] == "admin_only":
                continue
            if status and item["status"] != status:
                continue
            if q_low:
                blob = f"{item['title']} {item['summary']} {' '.join(item['article_refs'])}".lower()
                if q_low not in blob:
                    continue
            out.append(item)
        return out

    def supersede_resolution(
        self,
        old_res_id: str,
        new_res_id: str,
    ) -> dict[str, Any]:
        if old_res_id == new_res_id:
            raise ValueError("동일한 결의 항목을 대체 대상으로 지정할 수 없습니다.")
        now = _now_iso()
        with self.write_tx() as conn:
            old_row = conn.execute("SELECT id FROM resolution_ledger WHERE id = ?", (old_res_id,)).fetchone()
            new_row = conn.execute("SELECT id FROM resolution_ledger WHERE id = ?", (new_res_id,)).fetchone()
            if not old_row or not new_row:
                raise ValueError("대체 연결할 결의 항목을 찾을 수 없습니다.")
            conn.execute(
                "UPDATE resolution_ledger SET status = 'superseded', superseded_by_id = ?, updated_at = ? WHERE id = ?",
                (new_res_id, now, old_res_id),
            )
            conn.execute(
                "UPDATE resolution_ledger SET supersedes_id = ?, updated_at = ? WHERE id = ?",
                (old_res_id, now, new_res_id),
            )
        return {
            "superseded": self.get_resolution(old_res_id),
            "superseding": self.get_resolution(new_res_id),
        }

    def find_supersede_candidates(self, meeting_id: str, limit: int = 8) -> list[dict[str, Any]]:
        meeting = self.get_meeting(meeting_id)
        if not meeting:
            return []
        active_items = self.list_resolution_ledger(include_admin_only=True, status="active")
        other_active = [it for it in active_items if it["meeting_id"] != meeting_id]
        if not other_active:
            return []

        candidates: list[dict[str, Any]] = []
        seen_cids: set[str] = set()
        for ag in meeting.get("agenda") or []:
            if not isinstance(ag, dict):
                continue
            ag_title = str(ag.get("title") or "").strip()
            ag_res = str(ag.get("resolution") or ag.get("summary") or "").strip()
            ag_blob = f"{ag_title} {ag_res}"
            ag_tokens = {t for t in re.findall(r"[가-힣A-Za-z0-9]{2,}", ag_blob)}
            ag_refs = {
                re.sub(r"\s+", "", m.group(0))
                for m in re.finditer(r"제\s*\d+\s*조(?:\s*의\s*\d+)?|별표\s*\d*", ag_blob)
            }
            if not ag_tokens:
                continue
            for prev in other_active:
                if prev["id"] in seen_cids:
                    continue
                prev_blob = f"{prev['title']} {prev['summary']}"
                prev_tokens = {t for t in re.findall(r"[가-힣A-Za-z0-9]{2,}", prev_blob)}
                prev_refs = set(prev.get("article_refs") or [])
                matched_refs = sorted(ag_refs & prev_refs)
                overlap_tokens = ag_tokens & prev_tokens
                sim = difflib.SequenceMatcher(None, ag_title, prev["title"], autojunk=False).ratio() if (ag_title and prev["title"]) else 0.0
                score = len(matched_refs) * 3 + len(overlap_tokens) + (2 if sim >= 0.45 else 0)
                if matched_refs or len(overlap_tokens) >= 2 or sim >= 0.45:
                    seen_cids.add(prev["id"])
                    candidates.append(
                        {
                            "candidate_resolution_id": prev["id"],
                            "candidate_meeting_id": prev["meeting_id"],
                            "candidate_title": prev["title"],
                            "candidate_meeting_date": prev["meeting_date"],
                            "matched_refs": matched_refs,
                            "overlap_tokens": sorted(overlap_tokens)[:6],
                            "score": score,
                            "target_agenda_title": ag_title,
                        }
                    )
        candidates.sort(key=lambda c: c["score"], reverse=True)
        return candidates[:limit]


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
    sunset_date: str = "",
    effective_from: str = "",
) -> dict[str, Any]:
    """Index an approved public meeting's resolutions into Q&A + sync Living Resolution Ledger & supersede candidates."""
    meeting = store.get_meeting(meeting_id)
    if not meeting:
        raise ValueError("회의록을 찾을 수 없습니다.")
    profile = load_church_profile(db)

    ledger_entries = store.sync_meeting_resolutions_to_ledger(
        meeting_id,
        sunset_date=sunset_date,
        effective_from=effective_from,
    )
    supersede_candidates = store.find_supersede_candidates(meeting_id)

    visibility = str(meeting.get("resolution_visibility") or "public").strip()
    if visibility == "admin_only":
        # Strictly exclude admin_only (discipline/personnel) resolutions from member Q&A corpus!
        existing_doc_id = str(meeting.get("published_doc_id") or "").strip()
        if existing_doc_id:
            db.delete_document(existing_doc_id)
            meeting = store.update_meeting(db, meeting_id, {"published_doc_id": ""}) or meeting
        with db.write_tx() as conn:
            bump_corpus_seq(conn, notebook_id)
            append_sync_log(
                conn,
                notebook_id,
                "resolution_ledger",
                meeting_id,
                "sync_admin_only",
                {"entries": len(ledger_entries)},
            )
        clear_retrieval_cache()
        return {
            "meeting": meeting,
            "doc_id": "",
            "visibility": "admin_only",
            "ledger_entries": ledger_entries,
            "supersede_candidates": supersede_candidates,
        }

    lines = [
        f"[{profile['church_name']} {meeting['meeting_type']} 결의록] {meeting['title']}",
        f"회의 일시: {meeting['meeting_date']} | 장소: {meeting['location']}",
        f"의장: {meeting['chairperson']} | 서기: {meeting['secretary']}",
        f"출석: 재적 {meeting['total_members']}명 중 출석 {meeting['present_members']}명 (위임 {meeting['proxy_members']}명) / 정족수 판정: {(meeting.get('quorum_audit') or {}).get('status', '')}",
        "",
    ]
    for i, ag in enumerate(meeting.get("agenda") or [], start=1):
        if str(ag.get("visibility") or "public") == "admin_only":
            continue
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
    with db.write_tx() as conn:
        bump_corpus_seq(conn, notebook_id)
        append_sync_log(
            conn,
            notebook_id,
            "meeting_resolution",
            meeting_id,
            "publish_qa",
            {"doc_id": doc_id, "ledger_count": len(ledger_entries)},
        )
    clear_retrieval_cache()
    return {
        "meeting": updated,
        "doc_id": doc_id,
        "visibility": "public",
        "ledger_entries": ledger_entries,
        "supersede_candidates": supersede_candidates,
    }


# ── Regulation Article-Level Revision Diff Comparator ────────────────────────

_ARTICLE_SPLIT_RE = re.compile(r"(?m)^(제\s*\d{1,3}\s*조(?:\s*의\s*\d+)?[^\n]{0,60})")


def _lcs_inline_diff(before_text: str, after_text: str) -> list[dict[str, str]]:
    b_tokens = re.findall(r"\S+|\s+", before_text or "")
    a_tokens = re.findall(r"\S+|\s+", after_text or "")
    sm = difflib.SequenceMatcher(None, b_tokens, a_tokens, autojunk=False)
    out: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            txt = "".join(b_tokens[i1:i2])
            if txt:
                out.append({"op": "equal", "text": txt})
        elif tag == "delete":
            txt = "".join(b_tokens[i1:i2])
            if txt:
                out.append({"op": "delete", "text": txt})
        elif tag == "insert":
            txt = "".join(a_tokens[j1:j2])
            if txt:
                out.append({"op": "insert", "text": txt})
        elif tag == "replace":
            d_txt = "".join(b_tokens[i1:i2])
            i_txt = "".join(a_tokens[j1:j2])
            if d_txt:
                out.append({"op": "delete", "text": d_txt})
            if i_txt:
                out.append({"op": "insert", "text": i_txt})
    return out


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
            key = re.sub(r"\s+", "", num_m.group(1)) if num_m else hdr[:24]
            title_part = hdr[len(num_m.group(1)):].strip() if num_m else hdr
            articles.append(
                {
                    "key": key,
                    "article_uid": key,
                    "norm_title": re.sub(r"\s+", "", title_part).lower(),
                    "label": hdr[:90],
                    "text": body,
                }
            )
    return articles


def compare_documents_diff(db: Database, old_doc_id: str, new_doc_id: str) -> dict[str, Any]:
    """Generate an untruncated Korean 신·구조문 대조표 with article_uid/similarity matching & LCS inline diff."""
    old_doc = db.get_document(old_doc_id)
    new_doc = db.get_document(new_doc_id)
    if not old_doc or not new_doc:
        raise ValueError("비교할 두 문서를 모두 찾을 수 없습니다.")

    old_arts = _extract_articles_from_doc(db, old_doc_id)
    new_arts = _extract_articles_from_doc(db, new_doc_id)
    old_by_key = {a["key"]: i for i, a in enumerate(old_arts) if a["key"]}

    matched_old: set[int] = set()
    pair_map: dict[int, int] = {}

    # Pass 1: exact article_uid / key match
    for ni, na in enumerate(new_arts):
        oi = old_by_key.get(na["key"])
        if oi is not None and oi not in matched_old:
            matched_old.add(oi)
            pair_map[ni] = oi

    # Pass 2: similarity match for renumbered / renamed articles
    for ni, na in enumerate(new_arts):
        if ni in pair_map:
            continue
        best_oi: int | None = None
        best_sim = 0.0
        for oi, oa in enumerate(old_arts):
            if oi in matched_old:
                continue
            sim = difflib.SequenceMatcher(None, oa["text"], na["text"], autojunk=False).ratio()
            if na["norm_title"] and na["norm_title"] == oa["norm_title"]:
                sim = max(sim, 0.7)
            if sim >= 0.58 and sim > best_sim:
                best_sim = sim
                best_oi = oi
        if best_oi is not None:
            matched_old.add(best_oi)
            pair_map[ni] = best_oi

    rows: list[dict[str, Any]] = []
    added = modified = removed = unchanged = 0

    for ni, a in enumerate(new_arts):
        oi = pair_map.get(ni)
        if oi is None:
            added += 1
            rows.append(
                {
                    "article": a["label"],
                    "article_uid": a["article_uid"],
                    "status": "신설",
                    "before": "(신설)",
                    "after": a["text"],
                    "inline_diff": [{"op": "insert", "text": a["text"]}],
                }
            )
        else:
            prev = old_arts[oi]
            if prev["text"] == a["text"] and prev["label"] == a["label"]:
                unchanged += 1
            elif prev["text"] == a["text"]:
                unchanged += 1
            else:
                modified += 1
                lbl = a["label"] if prev["label"] == a["label"] else f"{prev['label']} → {a['label']}"
                rows.append(
                    {
                        "article": lbl,
                        "article_uid": a["article_uid"],
                        "status": "개정",
                        "before": prev["text"],
                        "after": a["text"],
                        "inline_diff": _lcs_inline_diff(prev["text"], a["text"]),
                    }
                )

    for oi, a in enumerate(old_arts):
        if oi not in matched_old:
            removed += 1
            rows.append(
                {
                    "article": a["label"],
                    "article_uid": a["article_uid"],
                    "status": "삭제",
                    "before": a["text"],
                    "after": "(삭제)",
                    "inline_diff": [{"op": "delete", "text": a["text"]}],
                }
            )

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
        "rows": rows,
    }
