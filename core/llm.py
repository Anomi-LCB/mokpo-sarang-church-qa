from __future__ import annotations

import json
import logging
import re
from typing import Any

logger = logging.getLogger("lexia.llm")

_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _try_parse_dict(candidate: str) -> dict[str, Any] | None:
    s = (candidate or "").strip()
    if not s:
        return None
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    repaired = _TRAILING_COMMA_RE.sub(r"\1", s)
    if repaired != s:
        try:
            obj = json.loads(repaired)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    return None


def _iter_balanced_objects(text: str):
    """Yield balanced top-level `{...}` substrings respecting JSON string escapes."""
    n = len(text)
    i = 0
    while i < n:
        if text[i] != "{":
            i += 1
            continue
        depth = 0
        in_str = False
        esc = False
        for j in range(i, n):
            ch = text[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        yield text[i : j + 1]
                        i = j
                        break
        i += 1


def extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """Robustly extract a JSON object from LLM output (fences, prose with stray braces, trailing commas)."""
    text = (raw_text or "").strip()
    if not text:
        return None

    # 1. Direct parse (pure JSON response)
    parsed = _try_parse_dict(text)
    if parsed is not None:
        return parsed

    # 2. Fenced ```json ... ``` blocks
    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, re.I):
        block = m.group(1).strip()
        parsed = _try_parse_dict(block)
        if parsed is not None:
            return parsed
        for obj_str in _iter_balanced_objects(block):
            parsed = _try_parse_dict(obj_str)
            if parsed is not None:
                return parsed

    # 3. Balanced brace scan across raw text (longest valid object wins)
    best: dict[str, Any] | None = None
    best_len = 0
    for obj_str in _iter_balanced_objects(text):
        parsed = _try_parse_dict(obj_str)
        if parsed is not None and len(obj_str) > best_len:
            best = parsed
            best_len = len(obj_str)
    return best


async def run_ai_json_task(
    db: Any,
    prompt: str,
    timeout_sec: int = 120,
    repair_on_fail: bool = True,
) -> tuple[dict[str, Any] | None, str]:
    """Single clean LLM JSON boundary for core modules (failover + balanced parsing + 1-shot JSON repair + budget guard)."""
    from core.ai_budget import check_ai_budget_allowed, estimate_tokens, record_ai_usage
    from server.cli_providers import load_ai_config, stream_cli_with_failover

    allowed, reason = check_ai_budget_allowed(db, estimate_tokens(prompt))
    if not allowed:
        logger.info("AI budget guard blocked call (%s); falling back to offline engine", reason)
        return None, reason

    cfg = load_ai_config(db)
    # Strictly avoid leaking CLI model aliases (e.g. Claude aliases) into API mode providers
    if cfg.connection_mode == "api":
        primary_id = f"api:{cfg.api_provider or 'anthropic'}"
        resolved_model = (cfg.api_model or "").strip() or None
    else:
        primary_id = (cfg.cli_provider or "claude").strip()
        resolved_model = (cfg.cli_model or "").strip() or None

    chunks: list[str] = []
    engine_used = "offline"
    try:
        async for engine_label, chunk in stream_cli_with_failover(
            primary_id=primary_id,
            prompt=prompt,
            model=resolved_model,
            failover_enabled=cfg.failover_enabled,
            timeout_sec=timeout_sec,
            ai_config=cfg,
        ):
            engine_used = str(engine_label or engine_used)
            if chunk:
                chunks.append(str(chunk))
    except Exception as exc:
        logger.warning("AI JSON task failed on %s: %s", engine_used, exc)
        return None, "offline"

    raw = "".join(chunks)
    if raw.strip() and engine_used != "offline":
        try:
            record_ai_usage(db, engine_used, prompt, raw)
        except Exception:
            pass
    parsed = extract_json_object(raw)
    if parsed is not None:
        return parsed, engine_used

    if repair_on_fail and raw.strip():
        logger.warning("AI JSON parse failed on %s (%d chars); attempting 1-shot repair", engine_used, len(raw))
        repair_prompt = (
            "아래 텍스트를 추가 설명 없이 문법적으로 완벽한 단일 JSON 객체로만 고쳐서 출력하세요. "
            "내용은 그대로 유지하고 코드블록 마커도 쓰지 마세요.\n\n"
            + raw[:12000]
        )
        repair_chunks: list[str] = []
        try:
            async for eng2, chunk in stream_cli_with_failover(
                primary_id=primary_id,
                prompt=repair_prompt,
                model=resolved_model,
                failover_enabled=cfg.failover_enabled,
                timeout_sec=45,
                ai_config=cfg,
            ):
                engine_used = str(eng2 or engine_used)
                if chunk:
                    repair_chunks.append(str(chunk))
            repaired = extract_json_object("".join(repair_chunks))
            if repaired is not None:
                return repaired, engine_used
        except Exception as exc:
            logger.warning("AI JSON repair pass failed: %s", exc)

    return None, "offline"
