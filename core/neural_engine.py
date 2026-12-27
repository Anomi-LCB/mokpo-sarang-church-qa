from __future__ import annotations

import json
import os
import shutil
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

import numpy as np

from core.config import get_data_dir

_MAX_VEC_CACHE_BYTES = 256 * 1024 * 1024  # 256 MB cap for float16 embedding cache

# Verified HuggingFace ONNX quantized multilingual/Korean models (CPU-optimized, zero PyTorch!)
EMBED_MODEL_ID = "Xenova/multilingual-e5-small"
EMBED_ONNX_FILE = "onnx/model_quantized.onnx"
EMBED_DIM = 384

RERANK_MODEL_ID = "arlenecc/jina-reranker-v2-base-multilingual-onnx-int8"
RERANK_ONNX_FILE = "model_quantized.onnx"


def get_models_dir() -> Path:
    d = get_data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _embed_dir() -> Path:
    return get_models_dir() / "multilingual-e5-small"


def _rerank_dir() -> Path:
    return get_models_dir() / "jina-reranker-v2"


def _manifest_ok(model_dir: Path, expected_model_id: str) -> bool:
    mf = model_dir / "manifest.json"
    if not mf.exists():
        return True
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
        return str(data.get("model_id") or "") == expected_model_id
    except Exception:
        return False


def _write_manifest(model_dir: Path, model_id: str) -> None:
    (model_dir / "manifest.json").write_text(
        json.dumps({"model_id": model_id}, ensure_ascii=False),
        encoding="utf-8",
    )


def _file_ok(p: Path, min_bytes: int = 1024) -> bool:
    return p.exists() and p.is_file() and p.stat().st_size >= min_bytes


class NeuralSearchEngine:
    """
    Optional local CPU ONNX Neural Retrieval + Cross-Encoder Reranking Pack.
    - Dense Embedder: multilingual-e5-small (INT8 ONNX, 384d, ~118MB, <3ms cosine search via NumPy)
    - Cross-Encoder Reranker: mmarco-mMiniLMv2-L12-H384-v1 (INT8 ONNX, ~118MB, ~60-120ms for top-16)
    - Gracefully inactive when not downloaded; 100% offline once installed!
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._install_lock = threading.Lock()
        self._embed_tok_lock = threading.Lock()
        self._rerank_tok_lock = threading.Lock()
        self._embed_sess: Any = None
        self._embed_tok: Any = None
        self._rerank_sess: Any = None
        self._rerank_tok: Any = None
        # Bounded LRU vector cache: notebook_id -> (fingerprint, chunk_ids_i64, normalized_fp16_matrix, bytes_used)
        self._vec_cache: OrderedDict[str, tuple[str, np.ndarray, np.ndarray, int]] = OrderedDict()
        self._vec_cache_bytes: int = 0
        self.install_state: dict[str, Any] = {
            "status": "idle",  # idle | downloading | indexing | ready | error
            "progress": 0,
            "message": "",
            "error": "",
        }

    def is_embed_installed(self) -> bool:
        d = _embed_dir()
        return (
            _file_ok(d / "model_quantized.onnx", 1_000_000)
            and _file_ok(d / "tokenizer.json", 10_000)
            and _manifest_ok(d, EMBED_MODEL_ID)
        )

    def is_rerank_installed(self) -> bool:
        d = _rerank_dir()
        return (
            _file_ok(d / "model_quantized.onnx", 1_000_000)
            and _file_ok(d / "tokenizer.json", 10_000)
            and _manifest_ok(d, RERANK_MODEL_ID)
        )

    def is_available(self) -> bool:
        return self.is_embed_installed()

    def status(self, db: Any = None, notebook_id: str = "") -> dict[str, Any]:
        embed_ok = self.is_embed_installed()
        rerank_ok = self.is_rerank_installed()
        disk_mb = 0.0
        for d in (_embed_dir(), _rerank_dir()):
            if d.exists():
                for f in d.rglob("*"):
                    if f.is_file():
                        disk_mb += f.stat().st_size / (1024 * 1024)
        vec_count = 0
        total_chunks = 0
        if db is not None and notebook_id:
            try:
                vec_count, total_chunks = db.get_embedding_coverage(notebook_id, EMBED_MODEL_ID)
            except Exception:
                pass
        return {
            "embed_installed": embed_ok,
            "rerank_installed": rerank_ok,
            "active": embed_ok and (vec_count > 0 if total_chunks > 0 else True),
            "embed_model": EMBED_MODEL_ID,
            "rerank_model": RERANK_MODEL_ID,
            "disk_mb": round(disk_mb, 1),
            "embedded_chunks": vec_count,
            "total_chunks": total_chunks,
            "install_state": dict(self.install_state),
        }

    def invalidate_cache(self, notebook_id: str | None = None) -> None:
        with self._lock:
            if notebook_id:
                old = self._vec_cache.pop(notebook_id, None)
                if old is not None:
                    self._vec_cache_bytes = max(0, self._vec_cache_bytes - old[3])
            else:
                self._vec_cache.clear()
                self._vec_cache_bytes = 0

    def _ensure_embed_loaded(self) -> bool:
        if not self.is_embed_installed():
            return False
        if self._embed_sess is not None and self._embed_tok is not None:
            return True
        with self._lock:
            if self._embed_sess is not None and self._embed_tok is not None:
                return True
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                opts = ort.SessionOptions()
                opts.intra_op_num_threads = max(2, min(6, (os.cpu_count() or 4) // 2))
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                d = _embed_dir()
                self._embed_sess = ort.InferenceSession(
                    str(d / "model_quantized.onnx"),
                    sess_options=opts,
                    providers=["CPUExecutionProvider"],
                )
                tok = Tokenizer.from_file(str(d / "tokenizer.json"))
                tok.enable_truncation(max_length=512)
                tok.enable_padding(pad_id=1, pad_token="<pad>")
                self._embed_tok = tok
                return True
            except Exception:
                return False

    def _ensure_rerank_loaded(self) -> bool:
        if not self.is_rerank_installed():
            return False
        if self._rerank_sess is not None and self._rerank_tok is not None:
            return True
        with self._lock:
            if self._rerank_sess is not None and self._rerank_tok is not None:
                return True
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                opts = ort.SessionOptions()
                opts.intra_op_num_threads = max(2, min(6, (os.cpu_count() or 4) // 2))
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                d = _rerank_dir()
                self._rerank_sess = ort.InferenceSession(
                    str(d / "model_quantized.onnx"),
                    sess_options=opts,
                    providers=["CPUExecutionProvider"],
                )
                tok = Tokenizer.from_file(str(d / "tokenizer.json"))
                tok.enable_truncation(max_length=512)
                tok.enable_padding(pad_id=1, pad_token="<pad>")
                self._rerank_tok = tok
                return True
            except Exception:
                return False

    def encode_texts(self, texts: list[str], is_query: bool = False, batch_size: int = 24) -> np.ndarray:
        """Encode texts into L2-normalized float32 embeddings (N x 384)."""
        if not texts or not self._ensure_embed_loaded():
            return np.zeros((0, EMBED_DIM), dtype=np.float32)

        prefix = "query: " if is_query else "passage: "
        prefixed = [prefix + (t[:1800] if t else "") for t in texts]
        input_names = {inp.name for inp in self._embed_sess.get_inputs()}

        all_vecs: list[np.ndarray] = []
        for i in range(0, len(prefixed), batch_size):
            batch = prefixed[i : i + batch_size]
            with self._embed_tok_lock:
                encs = self._embed_tok.encode_batch(batch)
            ids = np.array([e.ids for e in encs], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
            feeds: dict[str, Any] = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in input_names:
                feeds["token_type_ids"] = np.zeros_like(ids, dtype=np.int64)
            outs = self._embed_sess.run(None, feeds)
            last_hidden = outs[0]  # (B, L, D)
            mask_f = mask[:, :, None].astype(np.float32)
            pooled = (last_hidden * mask_f).sum(axis=1) / np.clip(mask_f.sum(axis=1), 1e-9, None)
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            unit = (pooled / np.clip(norms, 1e-9, None)).astype(np.float32)
            all_vecs.append(unit)

        return np.vstack(all_vecs) if all_vecs else np.zeros((0, EMBED_DIM), dtype=np.float32)

    def rerank(self, query: str, passages: list[str], batch_size: int = 8) -> list[float] | None:
        """Score (query, passage) pairs via local ONNX Cross-Encoder in bounded sub-batches [0..1]."""
        if not passages or not self._ensure_rerank_loaded():
            return None
        try:
            pairs = [(query[:240], (p or "")[:1800]) for p in passages]
            input_names = {inp.name for inp in self._rerank_sess.get_inputs()}
            all_probs: list[float] = []
            step = max(1, int(batch_size or 8))
            for i in range(0, len(pairs), step):
                chunk_pairs = pairs[i : i + step]
                with self._rerank_tok_lock:
                    encs = self._rerank_tok.encode_batch(chunk_pairs)
                ids = np.array([e.ids for e in encs], dtype=np.int64)
                mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
                feeds: dict[str, Any] = {"input_ids": ids, "attention_mask": mask}
                if "token_type_ids" in input_names:
                    feeds["token_type_ids"] = np.array([e.type_ids for e in encs], dtype=np.int64)
                logits = self._rerank_sess.run(None, feeds)[0]
                logits_1d = logits[:, 0] if logits.ndim == 2 else logits.reshape(-1)
                probs = 1.0 / (1.0 + np.exp(-np.clip(logits_1d.astype(np.float32), -20.0, 20.0)))
                all_probs.extend(float(x) for x in probs)
            return all_probs
        except Exception:
            return None

    def search_dense(
        self,
        db: Any,
        notebook_id: str,
        query: str,
        allowed_doc_ids: list[str],
        top_n: int = 40,
    ) -> list[tuple[int, float]]:
        """Ultra-fast (<3ms) vectorized cosine similarity search over bounded float16 chunk embeddings."""
        if not self.is_embed_installed() or not allowed_doc_ids:
            return []
        try:
            fp = db.get_embeddings_fingerprint(notebook_id, EMBED_MODEL_ID)
            if not fp or fp.startswith("0:"):
                return []

            with self._lock:
                cached = self._vec_cache.get(notebook_id)
                if cached and cached[0] == fp:
                    self._vec_cache.move_to_end(notebook_id)

            if cached and cached[0] == fp:
                all_cids_arr, mat_fp16 = cached[1], cached[2]
            else:
                rows = db.load_notebook_embeddings(notebook_id, EMBED_MODEL_ID)
                if not rows:
                    return []
                all_cids_arr = np.array([r[0] for r in rows], dtype=np.int64)
                vecs_fp16 = [np.frombuffer(r[1], dtype=np.float16) for r in rows]
                mat_fp16 = np.vstack(vecs_fp16)
                entry_bytes = int(mat_fp16.nbytes + all_cids_arr.nbytes)
                with self._lock:
                    old = self._vec_cache.pop(notebook_id, None)
                    if old is not None:
                        self._vec_cache_bytes = max(0, self._vec_cache_bytes - old[3])
                    if entry_bytes <= _MAX_VEC_CACHE_BYTES:
                        while self._vec_cache and (self._vec_cache_bytes + entry_bytes) > _MAX_VEC_CACHE_BYTES:
                            _, evicted = self._vec_cache.popitem(last=False)
                            self._vec_cache_bytes = max(0, self._vec_cache_bytes - evicted[3])
                        self._vec_cache[notebook_id] = (fp, all_cids_arr, mat_fp16, entry_bytes)
                        self._vec_cache_bytes += entry_bytes

            q_vec = self.encode_texts([query], is_query=True)
            if q_vec.shape[0] == 0:
                return []

            allowed_cids = db.get_chunk_ids_for_docs(notebook_id, allowed_doc_ids)
            if not allowed_cids:
                return []

            allowed_arr = np.fromiter(allowed_cids, dtype=np.int64, count=len(allowed_cids))
            mask = np.isin(all_cids_arr, allowed_arr)
            if not np.any(mask):
                return []

            sub_cids = all_cids_arr[mask]
            sub_mat = mat_fp16[mask].astype(np.float32)
            scores = sub_mat @ q_vec[0]

            k = min(int(top_n), int(scores.shape[0]))
            if k <= 0:
                return []
            if scores.shape[0] > k:
                idx = np.argpartition(scores, -k)[-k:]
                idx = idx[np.argsort(-scores[idx])]
            else:
                idx = np.argsort(-scores)
            return [(int(sub_cids[i]), float(scores[i])) for i in idx]
        except Exception:
            return []

    def index_notebook_embeddings(
        self,
        db: Any,
        notebook_id: str,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> int:
        """Compute and persist float16 vectors for all un-embedded chunks in `notebook_id`."""
        if not self._ensure_embed_loaded():
            return 0
        missing = db.list_chunks_missing_embeddings(notebook_id, EMBED_MODEL_ID)
        if not missing:
            if progress_cb:
                progress_cb(100, "모든 청크의 벡터 색인이 최신 상태입니다.")
            return 0

        total = len(missing)
        done = 0
        batch_sz = 32
        for start in range(0, total, batch_sz):
            batch = missing[start : start + batch_sz]
            texts = [
                f"{c.get('context_header') or ''} {c.get('heading') or ''}\n{c.get('content') or ''}".strip()
                for c in batch
            ]
            vecs = self.encode_texts(texts, is_query=False, batch_size=batch_sz)
            if vecs.shape[0] == len(batch):
                payload = [
                    (int(batch[i]["id"]), EMBED_MODEL_ID, EMBED_DIM, vecs[i].astype(np.float16).tobytes())
                    for i in range(len(batch))
                ]
                db.upsert_chunk_embeddings(payload)
            done += len(batch)
            if progress_cb:
                pct = min(99, int(55 + (done / max(1, total)) * 44))
                progress_cb(pct, f"로컬 벡터 색인 생성 중 ({done}/{total}개 조항 청크)...")

        self.invalidate_cache(notebook_id)
        if progress_cb:
            progress_cb(100, f"로컬 신경망 벡터 색인 완료 ({done}개 청크)")
        return done

    def download_and_install_pack(
        self,
        db: Any,
        notebook_id: str,
        include_reranker: bool = True,
    ) -> dict[str, Any]:
        """Download quantized ONNX models from HuggingFace Hub into data/models/ and vector-index corpus."""
        from huggingface_hub import hf_hub_download

        if not self._install_lock.acquire(blocking=False):
            raise RuntimeError("신경망 팩 설치가 이미 진행 중입니다.")

        self.install_state = {
            "status": "downloading",
            "progress": 5,
            "message": "다국어·한국어 임베딩 모델(ONNX INT8, ~118MB) 다운로드 중...",
            "error": "",
        }
        try:
            ed = _embed_dir()
            ed.mkdir(parents=True, exist_ok=True)
            if not self.is_embed_installed():
                tok_p = hf_hub_download(repo_id=EMBED_MODEL_ID, filename="tokenizer.json")
                shutil.copy2(tok_p, ed / "tokenizer.json")
                self.install_state.update({"progress": 15, "message": "임베딩 ONNX 가중치 다운로드 중..."})
                onnx_p = hf_hub_download(repo_id=EMBED_MODEL_ID, filename=EMBED_ONNX_FILE)
                shutil.copy2(onnx_p, ed / "model_quantized.onnx")
                _write_manifest(ed, EMBED_MODEL_ID)

            self.install_state.update({"progress": 35, "message": "임베딩 모델 준비 완료"})

            if include_reranker and not self.is_rerank_installed():
                rd = _rerank_dir()
                rd.mkdir(parents=True, exist_ok=True)
                self.install_state.update(
                    {"progress": 40, "message": "Cross-Encoder 리랭커 모델(ONNX INT8, ~118MB) 다운로드 중..."}
                )
                rtok = hf_hub_download(repo_id=RERANK_MODEL_ID, filename="tokenizer.json")
                shutil.copy2(rtok, rd / "tokenizer.json")
                ronnx = hf_hub_download(repo_id=RERANK_MODEL_ID, filename=RERANK_ONNX_FILE)
                shutil.copy2(ronnx, rd / "model_quantized.onnx")
                _write_manifest(rd, RERANK_MODEL_ID)

            self.install_state.update({"status": "indexing", "progress": 55, "message": "문서 벡터 색인 구축 시작..."})

            def _prog(pct: int, msg: str) -> None:
                self.install_state.update({"status": "indexing", "progress": pct, "message": msg})

            count = self.index_notebook_embeddings(db, notebook_id, progress_cb=_prog)
            self.install_state = {
                "status": "ready",
                "progress": 100,
                "message": f"로컬 신경망 고정밀 검색 팩 활성화 완료 (벡터 {count}건 생성)",
                "error": "",
            }
            return self.status(db, notebook_id)
        except Exception as exc:
            self.install_state = {
                "status": "error",
                "progress": 0,
                "message": "",
                "error": f"신경망 팩 설치 오류: {exc}",
            }
            raise
        finally:
            self._install_lock.release()

    def remove_pack(self, db: Any = None) -> None:
        with self._lock:
            self._embed_sess = None
            self._embed_tok = None
            self._rerank_sess = None
            self._rerank_tok = None
            self._vec_cache.clear()
        for d in (_embed_dir(), _rerank_dir()):
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
        if db is not None:
            try:
                db.clear_embeddings()
            except Exception:
                pass
        self.install_state = {"status": "idle", "progress": 0, "message": "신경망 팩이 제거되었습니다.", "error": ""}


# Module-level singleton shared across retriever & API routes
neural_engine = NeuralSearchEngine()
