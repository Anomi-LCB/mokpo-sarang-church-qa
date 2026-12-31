from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

_BUDGET_CFG_KEY = "ai_budget_config"


def _month_key() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m")


def _usage_key(month: str | None = None) -> str:
    return f"ai_budget_usage_{month or _month_key()}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def estimate_tokens(text: str) -> int:
    """Korean-aware conservative token estimator (~2.2 chars/token)."""
    s = str(text or "")
    if not s:
        return 0
    return max(1, int(round(len(s) / 2.2)))


def load_ai_budget_config(db: Any) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "monthly_token_limit": 0,  # 0 = unlimited
        "warn_threshold_pct": 80,
        "enforce_hard_cap": False,
    }
    raw = db.get_setting(_BUDGET_CFG_KEY, "")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                defaults.update(parsed)
        except Exception:
            pass
    defaults["monthly_token_limit"] = max(0, int(defaults.get("monthly_token_limit") or 0))
    defaults["warn_threshold_pct"] = max(10, min(100, int(defaults.get("warn_threshold_pct") or 80)))
    defaults["enforce_hard_cap"] = bool(defaults.get("enforce_hard_cap"))
    return defaults


def save_ai_budget_config(
    db: Any,
    *,
    monthly_token_limit: int,
    warn_threshold_pct: int = 80,
    enforce_hard_cap: bool = False,
) -> dict[str, Any]:
    cfg = {
        "monthly_token_limit": max(0, int(monthly_token_limit)),
        "warn_threshold_pct": max(10, min(100, int(warn_threshold_pct))),
        "enforce_hard_cap": bool(enforce_hard_cap),
    }
    db.set_setting(_BUDGET_CFG_KEY, json.dumps(cfg, ensure_ascii=False))
    return get_ai_budget_status(db)


def _load_usage(db: Any, month: str | None = None) -> dict[str, Any]:
    m = month or _month_key()
    defaults: dict[str, Any] = {
        "month": m,
        "total_tokens": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "call_count": 0,
        "by_provider": {},
        "updated_at": "",
    }
    raw = db.get_setting(_usage_key(m), "")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                defaults.update(parsed)
        except Exception:
            pass
    if not isinstance(defaults.get("by_provider"), dict):
        defaults["by_provider"] = {}
    return defaults


def get_ai_budget_status(db: Any, month: str | None = None) -> dict[str, Any]:
    m = month or _month_key()
    cfg = load_ai_budget_config(db)
    usage = _load_usage(db, m)
    limit = int(cfg["monthly_token_limit"])
    used = int(usage["total_tokens"])
    pct = round((used / limit) * 100.0, 1) if limit > 0 else 0.0
    is_exceeded = bool(limit > 0 and used >= limit)
    is_warning = bool(limit > 0 and pct >= float(cfg["warn_threshold_pct"]))
    return {
        "month": m,
        **cfg,
        "usage": usage,
        "usage_pct": pct,
        "is_warning": is_warning,
        "is_exceeded": is_exceeded,
    }


def check_ai_budget_allowed(db: Any, estimated_prompt_tokens: int = 0) -> tuple[bool, str]:
    try:
        st = get_ai_budget_status(db)
    except Exception:
        return True, "ok"
    limit = int(st["monthly_token_limit"])
    if limit <= 0 or not st["enforce_hard_cap"]:
        return True, "ok"
    used = int(st["usage"]["total_tokens"])
    if used >= limit or (estimated_prompt_tokens > 0 and used + estimated_prompt_tokens > limit * 1.05):
        return False, "budget_exceeded"
    return True, "ok"


def record_ai_usage(db: Any, provider: str, prompt_text: str, response_text: str) -> dict[str, Any]:
    p_tok = estimate_tokens(prompt_text)
    c_tok = estimate_tokens(response_text)
    total = p_tok + c_tok
    m = _month_key()
    usage = _load_usage(db, m)
    usage["prompt_tokens"] = int(usage.get("prompt_tokens") or 0) + p_tok
    usage["completion_tokens"] = int(usage.get("completion_tokens") or 0) + c_tok
    usage["total_tokens"] = int(usage.get("total_tokens") or 0) + total
    usage["call_count"] = int(usage.get("call_count") or 0) + 1
    prov = (provider or "unknown").strip()[:48] or "unknown"
    by_p = dict(usage.get("by_provider") or {})
    by_p[prov] = int(by_p.get(prov) or 0) + total
    usage["by_provider"] = by_p
    usage["updated_at"] = _now_iso()
    db.set_setting(_usage_key(m), json.dumps(usage, ensure_ascii=False))
    return usage
