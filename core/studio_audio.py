"""LEXIA Studio v16 — Multi-Speaker Neural Korean Podcast Audio Engine.

Synthesizes 2-host Korean podcast audio via Gemini TTS REST API with:
- Model waterfall: gemini-3.8-flash-tts -> gemini-2.5-flash-preview-tts -> gemini-3.1-flash-tts-preview
- Multi-speaker single-request synthesis with graceful per-turn single-speaker PCM concatenation fallback
- Stdlib PCM16 (24kHz mono) -> RIFF/WAVE wrapping
- 120-bin numpy RMS waveform peaks for interactive scrubbing
- Exact or character-weighted turn timings for karaoke transcript sync
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import re
import wave
from typing import Any

import httpx
import numpy as np

from core.database import Database
from core.ppt_visual_tools import get_studio_media_dir

logger = logging.getLogger("lexia.studio_audio")

TTS_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash-tts",
    "gemini-2.5-flash-preview-tts",
    "gemini-3.1-flash-tts-preview",
)
SAMPLE_RATE_HZ = 24000
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2
GEMINI_TTS_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


def _resolve_gemini_api_key(db: Database | None) -> str:
    if db is not None:
        try:
            from server.cli_providers import load_ai_config

            cfg = load_ai_config(db)
            k = (cfg.get_api_key("gemini_api") or "").strip()
            if k:
                return k
        except Exception as exc:
            logger.debug("Could not load Gemini API key from DB config: %s", exc)
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def _parse_sample_rate(mime_type: str, default: int = SAMPLE_RATE_HZ) -> int:
    m = re.search(r"rate\s*=\s*(\d{4,6})", str(mime_type or ""), re.IGNORECASE)
    if m:
        sr = int(m.group(1))
        if 8000 <= sr <= 96000:
            return sr
    return default


def _unwrap_wav_to_pcm(audio_bytes: bytes, fallback_rate: int = SAMPLE_RATE_HZ) -> tuple[bytes, int]:
    """If audio_bytes is already a RIFF/WAVE container, extract raw PCM and sample rate."""
    if len(audio_bytes) >= 44 and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                return wf.readframes(wf.getnframes()), int(wf.getframerate() or fallback_rate)
        except Exception:
            return audio_bytes[44:], fallback_rate
    return audio_bytes, fallback_rate


def pcm16_to_wav_bytes(
    pcm_bytes: bytes,
    sample_rate: int = SAMPLE_RATE_HZ,
    channels: int = CHANNELS,
) -> bytes:
    """Wrap raw 16-bit signed LE PCM bytes into a valid RIFF/WAVE byte stream."""
    raw = bytes(pcm_bytes or b"")
    if len(raw) % 2 == 1:
        raw = raw[:-1]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(max(1, int(channels)))
        wf.setsampwidth(SAMPLE_WIDTH_BYTES)
        wf.setframerate(max(8000, int(sample_rate)))
        wf.writeframes(raw)
    return buf.getvalue()


def compute_waveform_peaks(pcm_bytes: bytes, bins: int = 120) -> list[int]:
    """Compute normalized integer RMS waveform peaks in [6..100] across `bins` buckets."""
    n_bins = max(12, min(240, int(bins)))
    raw = bytes(pcm_bytes or b"")
    if len(raw) < 4:
        return [18 + ((i * 7) % 24) for i in range(n_bins)]
    if len(raw) % 2 == 1:
        raw = raw[:-1]
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    if samples.size < n_bins:
        rms = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0
        val = max(6, min(100, int(round((rms / 32768.0) * 180.0))))
        return [val] * n_bins

    chunks = np.array_split(samples, n_bins)
    rms_vals = np.array(
        [float(np.sqrt(np.mean(np.square(c)))) if c.size else 0.0 for c in chunks],
        dtype=np.float32,
    )
    peak_ref = float(np.percentile(rms_vals, 98)) if rms_vals.size else 0.0
    if peak_ref <= 1e-6:
        return [8] * n_bins
    norm = np.clip((rms_vals / peak_ref) * 94.0 + 6.0, 6.0, 100.0)
    return [int(round(v)) for v in norm.tolist()]


def estimate_turn_timings(
    dialogue: list[dict[str, Any]],
    total_duration_ms: int,
    pause_ms: int = 280,
) -> list[dict[str, int]]:
    """Allocate [start_ms, end_ms] per dialogue turn covering [0, total_duration_ms]."""
    n = len(dialogue)
    if n == 0:
        return []
    total = max(n * 100, int(total_duration_ms))
    if n == 1:
        return [{"turn": int(dialogue[0].get("turn") or 1), "start_ms": 0, "end_ms": total}]

    total_pauses = min(pause_ms * (n - 1), total // 4)
    per_pause = total_pauses // (n - 1)
    speech_budget = max(n, total - per_pause * (n - 1))

    weights = [max(10, len(str(t.get("text") or "").strip())) for t in dialogue]
    weight_sum = float(sum(weights))

    timings: list[dict[str, int]] = []
    cursor = 0
    for idx, t in enumerate(dialogue):
        if idx == n - 1:
            end_ms = total
        else:
            share = int(round(speech_budget * (weights[idx] / weight_sum)))
            end_ms = min(total - (n - 1 - idx), cursor + max(120, share))
        timings.append(
            {
                "turn": int(t.get("turn") or (idx + 1)),
                "start_ms": cursor,
                "end_ms": max(cursor + 1, end_ms),
            }
        )
        cursor = min(total, end_ms + (per_pause if idx < n - 1 else 0))
    timings[-1]["end_ms"] = total
    return timings


def build_multispeaker_script(
    dialogue: list[dict[str, Any]],
    max_turns: int = 12,
) -> tuple[str, list[dict[str, Any]], str]:
    """Map dialogue turns to stable HostA/HostB labels and compose a natural Korean TTS script."""
    used = [t for t in dialogue if isinstance(t, dict) and str(t.get("text") or "").strip()][:max_turns]
    lines = ["Read aloud naturally as a calm, clear, warm Korean podcast conversation between HostA and HostB."]
    for idx, turn in enumerate(used):
        role = str(turn.get("voice_role") or "")
        speaker_tag = "HostA" if (role == "host_a" or (not role and idx % 2 == 0)) else "HostB"
        txt = re.sub(r"\s+", " ", str(turn.get("text") or "")).strip()
        txt = re.sub(r"\[[^\]]{1,24}\]", "", txt).strip()
        lines.append(f"{speaker_tag}: {txt}")
    return "\n".join(lines), used, "HostA/HostB"


def _extract_inline_audio(resp_json: dict[str, Any]) -> tuple[bytes, str] | None:
    candidates = resp_json.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return None
    parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
    for p in parts:
        inline = (p or {}).get("inlineData") or (p or {}).get("inline_data")
        if isinstance(inline, dict) and inline.get("data"):
            mime = str(inline.get("mimeType") or inline.get("mime_type") or "audio/L16;rate=24000")
            try:
                return base64.b64decode(inline["data"]), mime
            except Exception:
                return None
    return None


def _pcm_duration_ms(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE_HZ) -> int:
    if not pcm_bytes or sample_rate <= 0:
        return 0
    num_samples = len(pcm_bytes) // SAMPLE_WIDTH_BYTES
    return max(1, int(round((num_samples / float(sample_rate)) * 1000.0)))


def _safe_artifact_stem(artifact_id: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", str(artifact_id or "art"))[:40]
    return stem or "art"


async def _post_gemini_tts(
    client: httpx.AsyncClient,
    model: str,
    api_key: str,
    body: dict[str, Any],
) -> tuple[bytes, str, int]:
    """Call Gemini TTS REST endpoint; returns (raw_pcm, mime, status_code)."""
    url = f"{GEMINI_TTS_BASE_URL}/{model}:generateContent"
    resp = await client.post(
        url,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=body,
    )
    if resp.status_code != 200:
        return b"", "", resp.status_code
    extracted = _extract_inline_audio(resp.json())
    if not extracted:
        return b"", "", 502
    raw_bytes, mime = extracted
    pcm, _ = _unwrap_wav_to_pcm(raw_bytes, _parse_sample_rate(mime, SAMPLE_RATE_HZ))
    return pcm, mime, 200


async def synthesize_podcast_audio(
    db: Database | None,
    artifact_id: str,
    dialogue: list[dict[str, Any]],
    voice_a: str = "Kore",
    voice_b: str = "Puck",
    api_key_override: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Synthesize multi-speaker Korean podcast WAV with 120-bin waveform & turn timings.

    Falls back gracefully to per-turn single-speaker concatenation if multi-speaker rejects,
    and returns a structured offline fallback payload if no API key or remote model succeeds.
    """
    api_key = (api_key_override or _resolve_gemini_api_key(db)).strip()
    if not api_key:
        return {
            "audio_ready": False,
            "error": "Gemini API 키가 설정되지 않았습니다. 환경설정에서 API 키를 입력해 주세요.",
            "fallback": "browser_speech",
        }

    script, used_turns, _ = build_multispeaker_script(dialogue, max_turns=12)
    if not used_turns:
        return {
            "audio_ready": False,
            "error": "음성으로 변환할 대본 대사가 없습니다.",
            "fallback": "browser_speech",
        }

    safe_va = re.sub(r"[^A-Za-z0-9]", "", voice_a or "Kore") or "Kore"
    safe_vb = re.sub(r"[^A-Za-z0-9]", "", voice_b or "Puck") or "Puck"

    last_error = ""
    async with httpx.AsyncClient(timeout=httpx.Timeout(110.0, connect=15.0), transport=transport) as client:
        for model in TTS_MODELS:
            # 1) Try single-request multi-speaker TTS
            ms_body = {
                "contents": [{"parts": [{"text": script}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "multiSpeakerVoiceConfig": {
                            "speakerVoiceConfigs": [
                                {"speaker": "HostA", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": safe_va}}},
                                {"speaker": "HostB", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": safe_vb}}},
                            ]
                        }
                    },
                },
            }
            try:
                pcm, mime, status = await _post_gemini_tts(client, model, api_key, ms_body)
            except Exception as exc:
                last_error = f"{model}: {type(exc).__name__}"
                continue

            if status == 200 and pcm:
                sr = _parse_sample_rate(mime, SAMPLE_RATE_HZ)
                wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=sr, channels=CHANNELS)
                duration_ms = _pcm_duration_ms(pcm, sr)
                peaks = compute_waveform_peaks(pcm, bins=120)
                timings = estimate_turn_timings(used_turns, duration_ms)
                return _persist_wav(artifact_id, wav_bytes, model, duration_ms, peaks, timings, safe_va, safe_vb, "multispeaker")

            last_error = f"{model} HTTP {status}"

            # 2) Graceful fallback: per-turn single-speaker synthesis (max 10 turns)
            if status in (400, 422, 500, 502, 503):
                silence_pcm = b"\x00\x00" * int(SAMPLE_RATE_HZ * 0.22)
                joined_parts: list[bytes] = []
                exact_timings: list[dict[str, int]] = []
                cursor_ms = 0
                ok_turns = 0
                turn_sr = SAMPLE_RATE_HZ
                for idx, turn in enumerate(used_turns[:10]):
                    role = str(turn.get("voice_role") or "")
                    vname = safe_va if (role == "host_a" or (not role and idx % 2 == 0)) else safe_vb
                    t_text = re.sub(r"\[[^\]]{1,24}\]", "", str(turn.get("text") or "")).strip()
                    if not t_text:
                        continue
                    single_body = {
                        "contents": [{"parts": [{"text": f"Read aloud naturally in Korean:\n{t_text}"}]}],
                        "generationConfig": {
                            "responseModalities": ["AUDIO"],
                            "speechConfig": {
                                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vname}}
                            },
                        },
                    }
                    try:
                        t_pcm, t_mime, t_status = await _post_gemini_tts(client, model, api_key, single_body)
                    except Exception:
                        break
                    if t_status != 200 or not t_pcm:
                        break
                    turn_sr = _parse_sample_rate(t_mime, SAMPLE_RATE_HZ)
                    t_dur = _pcm_duration_ms(t_pcm, turn_sr)
                    exact_timings.append(
                        {
                            "turn": int(turn.get("turn") or (idx + 1)),
                            "start_ms": cursor_ms,
                            "end_ms": cursor_ms + t_dur,
                        }
                    )
                    joined_parts.append(t_pcm)
                    ok_turns += 1
                    cursor_ms += t_dur
                    if idx < len(used_turns[:10]) - 1:
                        gap = b"\x00\x00" * int(turn_sr * 0.22) if turn_sr != SAMPLE_RATE_HZ else silence_pcm
                        joined_parts.append(gap)
                        cursor_ms += 220

                if ok_turns >= max(1, min(2, len(used_turns))) and joined_parts:
                    merged_pcm = b"".join(joined_parts)
                    wav_bytes = pcm16_to_wav_bytes(merged_pcm, sample_rate=turn_sr, channels=CHANNELS)
                    duration_ms = _pcm_duration_ms(merged_pcm, turn_sr)
                    peaks = compute_waveform_peaks(merged_pcm, bins=120)
                    if exact_timings:
                        exact_timings[-1]["end_ms"] = duration_ms
                    return _persist_wav(
                        artifact_id,
                        wav_bytes,
                        f"{model}:per_turn",
                        duration_ms,
                        peaks,
                        exact_timings,
                        safe_va,
                        safe_vb,
                        "per_turn_concat",
                    )

    return {
        "audio_ready": False,
        "error": f"AI 음성 합성에 실패했습니다 ({last_error or '응답 없음'}). 브라우저 음성 모드로 재생할 수 있습니다.",
        "fallback": "browser_speech",
    }


def _persist_wav(
    artifact_id: str,
    wav_bytes: bytes,
    used_model: str,
    duration_ms: int,
    peaks: list[int],
    timings: list[dict[str, int]],
    voice_a: str,
    voice_b: str,
    synth_mode: str,
) -> dict[str, Any]:
    digest = hashlib.sha256(wav_bytes).hexdigest()[:10]
    fname = f"{_safe_artifact_stem(artifact_id)}_podcast_{digest}.wav"
    out_path = get_studio_media_dir() / fname
    out_path.write_bytes(wav_bytes)
    return {
        "audio_ready": True,
        "audio_filename": fname,
        "audio_url": f"/api/studio/media/{fname}",
        "audio_model": used_model,
        "audio_synth_mode": synth_mode,
        "duration_ms": duration_ms,
        "waveform_peaks": peaks,
        "turn_timings": timings,
        "voices": {"host_a": voice_a, "host_b": voice_b},
    }
