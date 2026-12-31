from __future__ import annotations

import hashlib
import math
import re
import threading
import zlib
from collections import Counter, OrderedDict
from typing import Any

import numpy as np

from core.korean_nlp import SYNONYM_GROUPS, STOPWORDS, get_kiwi

DIM = 256
_MAX_CACHED_NOTEBOOKS = 4
_WS_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[가-힣A-Za-z0-9]{2,}")
_COMPACT_RE = re.compile(r"[^가-힣A-Za-z0-9]")

# Pre-compute canonical concept label per token from SYNONYM_GROUPS + theology/ministry additions
_EXTRA_CONCEPT_GROUPS: list[tuple[str, tuple[str, ...]]] = [
    ("성령_조명", ("성령", "조명", "은혜", "감동", "인도", "말씀")),
    ("언약_구원", ("언약", "구원", "복음", "십자가", "속죄", "믿음", "칭의")),
    ("기도_예배", ("기도", "예배", "찬양", "찬송", "경배", "묵상", "간구")),
    ("재정_예산", ("예산", "결산", "회계", "재정", "지출", "결의서", "헌금", "수입")),
    ("복무_휴가", ("휴가", "연차", "안식년", "휴직", "복직", "복무", "유급직원", "취업규칙")),
    ("정관_세칙", ("정관", "세칙", "시행세칙", "헌법", "규정", "조항", "부칙")),
    ("직분_임직", ("장로", "집사", "권사", "목사", "전도사", "임직", "안수", "피택", "취임")),
    ("회의_치리", ("당회", "제직회", "공동의회", "노회", "총회", "의결", "정족수", "투표", "치리")),
]

_TOKEN_TO_CONCEPTS: dict[str, list[str]] = {}
for _idx, _grp in enumerate(SYNONYM_GROUPS):
    _cid = f"__syn_{_idx}"
    for _tok in _grp:
        _TOKEN_TO_CONCEPTS.setdefault(_tok.lower(), []).append(_cid)
for _label, _terms in _EXTRA_CONCEPT_GROUPS:
    _cid = f"__ext_{_label}"
    for _tok in _terms:
        _TOKEN_TO_CONCEPTS.setdefault(_tok.lower(), []).append(_cid)

_CONTENT_POS_PREFIXES = ("NNG", "NNP", "VV", "VA", "XR", "SL")


def _extract_semantic_features(text: str, use_kiwi: bool = True) -> list[tuple[str, float]]:
    """Extract weighted Korean morphemes, domain concept IDs, and char 3-grams."""
    raw = (text or "").strip()
    if not raw:
        return []
    raw_lower = raw[:2800].lower()
    feats: list[tuple[str, float]] = []

    # 1. Kiwi morphemes (content words) for queries & top-K rescoring (fast regex for bulk index)
    tokens_seen: list[str] = []
    if use_kiwi:
        kiwi = get_kiwi()
        if kiwi is not None:
            try:
                res = kiwi.tokenize(raw_lower[:1600])
                for tok in res:
                    tag = getattr(tok, "tag", "") or ""
                    form = (getattr(tok, "form", "") or "").strip()
                    if len(form) < 2 or form in STOPWORDS:
                        continue
                    if tag.startswith(_CONTENT_POS_PREFIXES):
                        feats.append((f"m:{form}", 2.2))
                        tokens_seen.append(form)
            except Exception:
                pass

    # Fallback/supplement regex word tokens if Kiwi unavailable or empty
    if not tokens_seen:
        for w in _WORD_RE.findall(raw_lower[:1800]):
            if w in STOPWORDS or len(w) < 2:
                continue
            feats.append((f"m:{w}", 1.8))
            tokens_seen.append(w)

    # 2. Canonical domain concept expansions (cross-synonym bridge)
    for t in tokens_seen:
        for cid in _TOKEN_TO_CONCEPTS.get(t, ()):
            feats.append((f"c:{cid}", 1.8))
    # Also scan compound substrings against concept dictionary keys (short safe set)
    compact_no_ws = _COMPACT_RE.sub("", raw_lower[:1400])
    if len(compact_no_ws) <= 600:
        for term, cids in _TOKEN_TO_CONCEPTS.items():
            if len(term) >= 2 and term in compact_no_ws:
                for cid in cids:
                    feats.append((f"c:{cid}", 1.2))

    # 3. Character 3-grams (captures inflections, compound stems, typos)
    if len(compact_no_ws) >= 3:
        stride_limit = min(len(compact_no_ws) - 2, 240)
        for i in range(stride_limit):
            tri = compact_no_ws[i : i + 3]
            feats.append((f"g:{tri}", 0.7))

    return feats


def _hash_bucket_and_sign(feature: str) -> tuple[int, float]:
    h = zlib.crc32(feature.encode("utf-8")) & 0xFFFFFFFF
    bucket = h % DIM
    sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
    return bucket, sign


def encode_text_vector(text: str, use_kiwi: bool = True) -> np.ndarray:
    """Encode arbitrary Korean/English text into a normalized 256-dim float32 unit vector."""
    vec = np.zeros(DIM, dtype=np.float32)
    feats = _extract_semantic_features(text, use_kiwi=use_kiwi)
    if not feats:
        return vec
    counts: Counter[tuple[str, float]] = Counter()
    agg_weights: dict[str, float] = {}
    for feat, w in feats:
        agg_weights[feat] = agg_weights.get(feat, 0.0) + 1.0
        counts[(feat, w)] += 1
    for (feat, base_w), tf in counts.items():
        bucket, sign = _hash_bucket_and_sign(feat)
        vec[bucket] += sign * base_w * (1.0 + math.log(tf))
    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return vec


class LocalSemanticIndex:
    """Zero-dependency, always-on 256-dim float16 hashed semantic index with LRU caching."""

    def __init__(self, max_notebooks: int = _MAX_CACHED_NOTEBOOKS) -> None:
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str, int], tuple[list[int], list[str], np.ndarray]] = OrderedDict()
        self._max_notebooks = max(1, max_notebooks)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def _build_index(self, db: Any, notebook_id: str) -> tuple[list[int], list[str], np.ndarray]:
        with db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, doc_id, COALESCE(context_header, ''), COALESCE(heading, ''),
                       COALESCE(section_path, ''), COALESCE(content, '')
                FROM chunks
                WHERE notebook_id = ?
                ORDER BY id ASC
                """,
                (notebook_id,),
            ).fetchall()

        if not rows:
            return [], [], np.zeros((0, DIM), dtype=np.float16)

        chunk_ids: list[int] = []
        doc_ids: list[str] = []
        mat = np.zeros((len(rows), DIM), dtype=np.float16)
        for idx, r in enumerate(rows):
            chunk_ids.append(int(r[0]))
            doc_ids.append(str(r[1]))
            blob = f"{r[2]} {r[3]} {r[4]} {str(r[5])[:1200]}"
            mat[idx] = encode_text_vector(blob, use_kiwi=False).astype(np.float16)
        return chunk_ids, doc_ids, mat

    def _get_or_build(self, db: Any, notebook_id: str) -> tuple[list[int], list[str], np.ndarray]:
        seq = 0
        try:
            seq = int(db.get_corpus_seq(notebook_id))
        except Exception:
            seq = 0
        key = (str(getattr(db, "db_path", "")), str(notebook_id), seq)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached
        built = self._build_index(db, notebook_id)
        with self._lock:
            # Evict older sequences of the same notebook to keep RAM tight
            stale = [k for k in self._cache if k[0] == key[0] and k[1] == key[1] and k[2] != key[2]]
            for k in stale:
                self._cache.pop(k, None)
            self._cache[key] = built
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_notebooks:
                self._cache.popitem(last=False)
        return built

    def search(
        self,
        db: Any,
        query: str,
        notebook_id: str,
        doc_ids: list[str] | set[str] | None = None,
        top_k: int = 40,
        min_score: float = 0.08,
    ) -> list[tuple[int, float]]:
        """Return top-K (chunk_id, cosine_similarity) pairs sorted descending."""
        q_vec = encode_text_vector(query)
        if not float(np.linalg.norm(q_vec)):
            return []
        chunk_ids, chunk_doc_ids, mat = self._get_or_build(db, notebook_id)
        if len(chunk_ids) == 0:
            return []

        scores = mat.astype(np.float32) @ q_vec
        allowed = set(doc_ids) if doc_ids is not None else None
        if allowed is not None and len(allowed) == 0:
            return []

        if allowed is not None:
            mask = np.fromiter((d in allowed for d in chunk_doc_ids), dtype=bool, count=len(chunk_doc_ids))
            if not mask.any():
                return []
            scores = np.where(mask, scores, -1.0)

        k = min(max(1, top_k), len(chunk_ids))
        if len(scores) > k:
            part_idx = np.argpartition(scores, -k)[-k:]
            ordered_idx = part_idx[np.argsort(scores[part_idx])[::-1]]
        else:
            ordered_idx = np.argsort(scores)[::-1]

        out: list[tuple[int, float]] = []
        for idx in ordered_idx:
            s = float(scores[idx])
            if s <= min_score:
                break
            out.append((chunk_ids[int(idx)], round(s, 4)))
        return out

    def rescore_candidates(self, query: str, chunks: list[dict[str, Any]]) -> list[tuple[int, float]]:
        """Lightweight pairwise semantic + concept-overlap + bigram proximity rescorer in [0..1]."""
        if not chunks:
            return []
        q_vec = encode_text_vector(query)
        q_feats = _extract_semantic_features(query)
        q_concepts = {f for f, _ in q_feats if f.startswith("c:")}
        q_morphs = [f[2:] for f, _ in q_feats if f.startswith("m:")]
        q_morph_set = set(q_morphs)
        q_bigrams = {f"{q_morphs[i]} {q_morphs[i+1]}" for i in range(max(0, len(q_morphs) - 1))}

        raw_scores: list[tuple[int, float]] = []
        for ch in chunks:
            cid = int(ch.get("id") or 0)
            text = f"{ch.get('context_header') or ''} {ch.get('heading') or ''} {str(ch.get('parent_content') or ch.get('content') or '')[:1400]}"
            c_vec = encode_text_vector(text)
            cos = max(0.0, float(np.dot(q_vec, c_vec)))

            text_l = text.lower()
            c_feats = _extract_semantic_features(text)
            c_concepts = {f for f, _ in c_feats if f.startswith("c:")}
            concept_ov = (len(q_concepts & c_concepts) / max(1, len(q_concepts))) if q_concepts else 0.0

            c_morphs = {f[2:] for f, _ in c_feats if f.startswith("m:")}
            morph_ov = (len(q_morph_set & c_morphs) / max(1, len(q_morph_set))) if q_morph_set else 0.0

            prox = 0.0
            if q_bigrams:
                compact_q_ws = _WS_RE.sub(" ", text_l)
                prox_hits = sum(1 for bg in q_bigrams if bg in compact_q_ws)
                prox = prox_hits / len(q_bigrams)

            score = 0.45 * cos + 0.25 * concept_ov + 0.20 * morph_ov + 0.10 * prox
            raw_scores.append((cid, score))

        vals = [s for _, s in raw_scores]
        lo, hi = min(vals), max(vals)
        span = hi - lo
        if span <= 1e-6:
            return [(cid, 0.5) for cid, _ in raw_scores]
        return [(cid, round((s - lo) / span, 4)) for cid, s in raw_scores]


local_semantic_index = LocalSemanticIndex()


def clear_local_semantic_cache() -> None:
    local_semantic_index.clear()
