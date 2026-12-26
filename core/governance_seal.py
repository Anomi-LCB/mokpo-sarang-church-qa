"""SHA-256 Sealed Governance Package (Domain 2 — 02) with chained seals, anonymous tally sealing, and offline QR stamps."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
from datetime import datetime, timezone
from typing import Any

from core.database import Database, append_sync_log
from core.std_store import StandardizationStore


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_seal_hash(
    *,
    prev_seal_sha256: str,
    pub_id: str,
    manuscript: dict[str, Any],
    vote_snapshot: list[dict[str, Any]],
    meeting_id: str,
    sealed_at: str,
) -> str:
    payload = "|".join(
        [
            prev_seal_sha256 or "",
            pub_id,
            _canonical_json(manuscript or {}),
            _canonical_json(vote_snapshot or []),
            meeting_id or "",
            sealed_at or "",
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_anonymous_vote_snapshot(std_store: StandardizationStore, board_id: str) -> list[dict[str, Any]]:
    """Capture aggregate vote tallies without leaking voter_id, voter_label, or device_id."""
    proposals = std_store.list_proposals(board_id, viewer_voter_id="", anonymous_votes=True)
    snapshot: list[dict[str, Any]] = []
    for p in proposals:
        snapshot.append(
            {
                "proposal_id": str(p.get("id") or ""),
                "cluster_title": str(p.get("cluster_title") or ""),
                "status": str(p.get("status") or "open"),
                "winning_option_id": str(p.get("winning_option_id") or ""),
                "total_votes": int(p.get("total_votes") or 0),
                "stale_vote_count": int(p.get("stale_vote_count") or 0),
                "options": [
                    {
                        "id": str(o.get("id") or ""),
                        "label": str(o.get("label") or ""),
                        "title": str(o.get("title") or ""),
                        "text_version": int(o.get("text_version") or 1),
                        "vote_count": int(o.get("vote_count") or 0),
                    }
                    for o in (p.get("options") or [])
                ],
            }
        )
    return snapshot


def generate_seal_qr_data_uri(manifest: dict[str, Any]) -> str:
    """Render an offline verification QR stamp as a PNG data URI."""
    compact_payload = _canonical_json(
        {
            "app": "LEXIA",
            "pub_id": manifest.get("pub_id", ""),
            "ver": manifest.get("version_label", ""),
            "seal": str(manifest.get("seal_sha256", ""))[:24],
            "prev": str(manifest.get("prev_seal_sha256", ""))[:16],
            "mtg": manifest.get("meeting_id", ""),
            "status": manifest.get("currency_status", "current"),
            "ts": manifest.get("sealed_at", ""),
        }
    )
    try:
        import qrcode

        qr = qrcode.QRCode(version=None, box_size=4, border=2)
        qr.add_data(compact_payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        # Fallback pure-SVG verification badge
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="44" viewBox="0 0 120 44">'
            f'<rect width="120" height="44" fill="#ffffff" stroke="#0f4c81" stroke-width="1.5"/>'
            f'<text x="8" y="18" font-size="9" font-family="monospace" fill="#0f4c81">LEXIA SEAL</text>'
            f'<text x="8" y="34" font-size="8" font-family="monospace" fill="#18181b">{str(manifest.get("seal_sha256", ""))[:16]}</text>'
            f'</svg>'
        )
        return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _get_board_pubs_chronological(std_store: StandardizationStore, board_id: str) -> list[dict[str, Any]]:
    with std_store.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM std_publications WHERE board_id = ? ORDER BY created_at ASC, rowid ASC",
            (board_id,),
        ).fetchall()
        return [std_store._row_to_pub(r) for r in rows]


def seal_publication(
    std_store: StandardizationStore,
    pub_id: str,
    meeting_id: str = "",
    db: Database | None = None,
) -> dict[str, Any]:
    """Seal a publication with a chained SHA-256 over canonical manuscript + anonymous vote tallies + meeting link."""
    pub = std_store.get_publication(pub_id)
    if not pub:
        raise ValueError(f"편찬 문서를 찾을 수 없습니다: {pub_id}")

    board_pubs = _get_board_pubs_chronological(std_store, pub["board_id"])
    prev_seal = ""
    prev_pub_id = ""
    for bp in board_pubs:
        if bp["id"] == pub_id:
            break
        if bp.get("seal_sha256"):
            prev_seal = str(bp["seal_sha256"])
            prev_pub_id = str(bp["id"])

    eff_meeting_id = (meeting_id or pub.get("meeting_id") or "").strip()
    sealed_at = _now_iso()
    vote_snapshot = build_anonymous_vote_snapshot(std_store, pub["board_id"])
    manuscript = pub.get("manuscript") or {}

    seal_sha256 = compute_seal_hash(
        prev_seal_sha256=prev_seal,
        pub_id=pub_id,
        manuscript=manuscript,
        vote_snapshot=vote_snapshot,
        meeting_id=eff_meeting_id,
        sealed_at=sealed_at,
    )

    currency_status = (
        "current"
        if (int(pub.get("is_active", 1) or 0) == 1 and not str(pub.get("superseded_by_pub_id") or "").strip())
        else "superseded"
    )
    manifest = {
        "schema": "lexia.governance_seal.v1",
        "pub_id": pub_id,
        "board_id": pub["board_id"],
        "version_label": pub.get("version_label", "v1.0"),
        "title": pub.get("title", ""),
        "prev_seal_sha256": prev_seal,
        "prev_pub_id": prev_pub_id,
        "seal_sha256": seal_sha256,
        "meeting_id": eff_meeting_id,
        "sealed_at": sealed_at,
        "currency_status": currency_status,
        "vote_snapshot": vote_snapshot,
    }

    committee_report = dict(pub.get("committee_report") or {})
    committee_report["seal_manifest"] = manifest
    committee_report["seal_sha256"] = seal_sha256
    committee_report["prev_seal_sha256"] = prev_seal

    std_store.update_publication_seal(
        pub_id=pub_id,
        seal_sha256=seal_sha256,
        prev_seal_sha256=prev_seal,
        meeting_id=eff_meeting_id,
        committee_report=committee_report,
    )

    # Link seal onto meeting_records if present in the DB
    if eff_meeting_id:
        with std_store.write_tx() as conn:
            has_mtg = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meeting_records'"
            ).fetchone()
            if has_mtg:
                conn.execute(
                    "UPDATE meeting_records SET seal_sha256 = ?, linked_pub_id = ? WHERE id = ?",
                    (seal_sha256, pub_id, eff_meeting_id),
                )

    if db is not None:
        with db.write_tx() as conn:
            append_sync_log(
                conn,
                "global",
                "std_publication",
                pub_id,
                "sealed",
                {"seal_sha256": seal_sha256, "prev_seal_sha256": prev_seal, "meeting_id": eff_meeting_id},
            )

    qr_data_uri = generate_seal_qr_data_uri(manifest)
    chain_depth = 1
    if prev_seal:
        chain_depth = sum(1 for bp in board_pubs if bp.get("seal_sha256") and bp["id"] != pub_id) + 1

    return {
        "valid": True,
        "pub_id": pub_id,
        "seal_sha256": seal_sha256,
        "prev_seal_sha256": prev_seal,
        "chain_depth": chain_depth,
        "currency_status": currency_status,
        "meeting_id": eff_meeting_id,
        "sealed_at": sealed_at,
        "vote_snapshot": vote_snapshot,
        "verification_manifest": manifest,
        "qr_data_uri": qr_data_uri,
    }


def verify_publication_seal(std_store: StandardizationStore, pub_id: str) -> dict[str, Any]:
    """Verify SHA-256 seal integrity and chain linkage for a publication."""
    pub = std_store.get_publication(pub_id)
    if not pub:
        raise ValueError(f"편찬 문서를 찾을 수 없습니다: {pub_id}")

    tampered_reasons: list[str] = []
    stored_seal = str(pub.get("seal_sha256") or "").strip()
    if not stored_seal:
        tampered_reasons.append("봉인 해시(seal_sha256)가 기록되어 있지 않습니다.")

    board_pubs = _get_board_pubs_chronological(std_store, pub["board_id"])
    by_seal = {str(bp.get("seal_sha256") or ""): bp for bp in board_pubs if bp.get("seal_sha256")}

    def _verify_single(node: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        crep = node.get("committee_report") or {}
        manifest = crep.get("seal_manifest") if isinstance(crep.get("seal_manifest"), dict) else {}
        node_seal = str(node.get("seal_sha256") or "").strip()
        node_prev = str(node.get("prev_seal_sha256") or "").strip()
        sealed_at = str(manifest.get("sealed_at") or "")
        vote_snap = manifest.get("vote_snapshot") if isinstance(manifest.get("vote_snapshot"), list) else []
        mtg_id = str(node.get("meeting_id") or manifest.get("meeting_id") or "")

        if not node_seal or not sealed_at:
            return False, manifest

        expected = compute_seal_hash(
            prev_seal_sha256=node_prev,
            pub_id=str(node["id"]),
            manuscript=node.get("manuscript") or {},
            vote_snapshot=vote_snap,
            meeting_id=mtg_id,
            sealed_at=sealed_at,
        )
        ok = hmac.compare_digest(expected, node_seal)
        return ok, manifest

    self_ok, self_manifest = _verify_single(pub)
    if stored_seal and not self_ok:
        tampered_reasons.append("본문 원고, 투표 집계 또는 봉인 메타데이터가 봉인 이후 변조되었습니다.")

    # Walk backwards along prev_seal_sha256 chain
    chain_depth = 1 if stored_seal else 0
    visited: set[str] = {pub_id}
    curr_prev = str(pub.get("prev_seal_sha256") or "").strip()
    while curr_prev:
        pred = by_seal.get(curr_prev)
        if not pred:
            tampered_reasons.append(f"이전 봉인 체인 노드({curr_prev[:12]}...)를 찾을 수 없습니다.")
            break
        if pred["id"] in visited:
            tampered_reasons.append("봉인 체인에 순환 참조가 감지되었습니다.")
            break
        visited.add(pred["id"])
        chain_depth += 1
        pred_ok, _ = _verify_single(pred)
        if not pred_ok:
            tampered_reasons.append(f"선행 판본({pred.get('version_label', pred['id'])})의 봉인이 손상되었습니다.")
            break
        curr_prev = str(pred.get("prev_seal_sha256") or "").strip()

    is_active = int(pub.get("is_active", 1) or 0) == 1
    superseded_by = str(pub.get("superseded_by_pub_id") or "").strip()
    currency_status = "current" if (is_active and not superseded_by) else "superseded"

    manifest_out = dict(self_manifest or {})
    manifest_out.setdefault("pub_id", pub_id)
    manifest_out.setdefault("board_id", pub["board_id"])
    manifest_out.setdefault("version_label", pub.get("version_label", ""))
    manifest_out.setdefault("title", pub.get("title", ""))
    manifest_out["seal_sha256"] = stored_seal
    manifest_out["prev_seal_sha256"] = str(pub.get("prev_seal_sha256") or "")
    manifest_out["currency_status"] = currency_status
    manifest_out["superseded_by_pub_id"] = superseded_by

    return {
        "valid": len(tampered_reasons) == 0 and bool(stored_seal),
        "pub_id": pub_id,
        "seal_sha256": stored_seal,
        "prev_seal_sha256": str(pub.get("prev_seal_sha256") or ""),
        "chain_depth": chain_depth,
        "currency_status": currency_status,
        "superseded_by_pub_id": superseded_by,
        "meeting_id": str(pub.get("meeting_id") or ""),
        "sealed_at": str(manifest_out.get("sealed_at") or ""),
        "tampered_reasons": tampered_reasons,
        "verification_manifest": manifest_out,
        "qr_data_uri": generate_seal_qr_data_uri(manifest_out),
    }
