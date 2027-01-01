import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpRight,
  Download,
  Headphones,
  Loader2,
  Pause,
  Play,
  SkipBack,
  SkipForward,
  Square,
  Volume2,
} from 'lucide-react';
import { api } from '../../api';
import type { StudioArtifactDetail } from '../../types';

export interface AudioDialogueTurn {
  turn: number;
  speaker: string;
  voice_role: string;
  text: string;
  doc_id: string;
  doc_title: string;
  page_start: number;
  cite_idx: number;
}

interface TurnTiming {
  turn: number;
  start_ms: number;
  end_ms: number;
}

interface Props {
  artifact: StudioArtifactDetail;
  onArtifactUpdate: (updated: StudioArtifactDetail) => void;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onDownloadWav: () => void;
}

const VOICE_PRESETS = [
  { id: 'anchor', label: '차분한 앵커', voice_a: 'Kore', voice_b: 'Puck' },
  { id: 'warm', label: '따뜻한 대담', voice_a: 'Aoede', voice_b: 'Charon' },
] as const;

function fmtMs(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

export const AudioOverviewViewer: React.FC<Props> = ({
  artifact,
  onArtifactUpdate,
  onOpenViewer,
  onDownloadWav,
}) => {
  const p = artifact.payload || {};
  const dialogue = useMemo<AudioDialogueTurn[]>(
    () => (Array.isArray(p.dialogue) ? (p.dialogue as AudioDialogueTurn[]) : []),
    [p.dialogue]
  );
  const timings = useMemo<TurnTiming[]>(
    () => (Array.isArray(p.turn_timings) ? (p.turn_timings as TurnTiming[]) : []),
    [p.turn_timings]
  );
  const peaks = useMemo<number[]>(() => {
    if (Array.isArray(p.waveform_peaks) && p.waveform_peaks.length >= 16) {
      return p.waveform_peaks as number[];
    }
    return Array.from({ length: 120 }, (_, i) => 16 + ((i * 19 + 11) % 36));
  }, [p.waveform_peaks]);

  const audioUrl = typeof p.audio_url === 'string' ? p.audio_url : '';
  const audioReady = Boolean(p.audio_ready && audioUrl);
  const audioModel = typeof p.audio_model === 'string' ? p.audio_model : '';

  const [blobUrl, setBlobUrl] = useState<string>('');
  const [loadingBlob, setLoadingBlob] = useState(false);
  const [blobErr, setBlobErr] = useState<string | null>(null);
  const [synthBusy, setSynthBusy] = useState(false);
  const [synthErr, setSynthErr] = useState<string | null>(null);
  const [voicePresetId, setVoicePresetId] = useState<string>('anchor');
  const [playing, setPlaying] = useState(false);
  const [activeTurnIdx, setActiveTurnIdx] = useState(0);
  const [currentMs, setCurrentMs] = useState(0);
  const [durationMs, setDurationMs] = useState(Number(p.duration_ms || 0));
  const [speechRate, setSpeechRate] = useState(1.0);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const activeTurnRef = useRef<HTMLDivElement | null>(null);
  const cancelSpeechRef = useRef(false);

  // Reset playback state & stop audio/TTS when switching artifacts
  useEffect(() => {
    cancelSpeechRef.current = true;
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    setPlaying(false);
    setActiveTurnIdx(0);
    setCurrentMs(0);
    setDurationMs(Number(p.duration_ms || 0));
    setSynthErr(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [artifact.id]);

  // Authenticated Blob fetch for neural WAV playback
  useEffect(() => {
    let alive = true;
    let localUrl = '';
    if (!audioReady || !audioUrl) {
      setBlobUrl('');
      setBlobErr(null);
      setLoadingBlob(false);
      return;
    }
    setLoadingBlob(true);
    setBlobErr(null);
    api
      .fetchStudioMediaBlobUrl(audioUrl)
      .then((u) => {
        if (!alive) {
          URL.revokeObjectURL(u);
          return;
        }
        localUrl = u;
        setBlobUrl(u);
      })
      .catch((err) => {
        if (alive) setBlobErr(err instanceof Error ? err.message : '음성 불러오기 실패');
      })
      .finally(() => {
        if (alive) setLoadingBlob(false);
      });
    return () => {
      alive = false;
      setLoadingBlob(false);
      if (localUrl) {
        try {
          URL.revokeObjectURL(localUrl);
        } catch {
          // ignore
        }
      }
    };
  }, [audioReady, audioUrl]);

  // Cleanup browser speech on unmount
  useEffect(() => {
    return () => {
      cancelSpeechRef.current = true;
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  // Apply playbackRate to real audio element
  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = speechRate;
    }
  }, [speechRate, blobUrl]);

  // Auto-scroll active transcript turn
  useEffect(() => {
    if (playing && activeTurnRef.current) {
      activeTurnRef.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [activeTurnIdx, playing]);

  const stopSpeech = () => {
    cancelSpeechRef.current = true;
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setPlaying(false);
  };

  const playSpeechFrom = (startIdx: number) => {
    if (audioRef.current) {
      audioRef.current.pause();
    }
    if (typeof window === 'undefined' || !('speechSynthesis' in window) || !dialogue.length) return;
    window.speechSynthesis.cancel();
    cancelSpeechRef.current = false;
    setPlaying(true);

    const speakStep = (idx: number) => {
      if (cancelSpeechRef.current || idx >= dialogue.length) {
        setPlaying(false);
        return;
      }
      setActiveTurnIdx(idx);
      const turn = dialogue[idx];
      const utt = new SpeechSynthesisUtterance(turn.text);
      utt.lang = 'ko-KR';
      utt.rate = speechRate;
      utt.pitch = turn.voice_role === 'host_a' ? 1.05 : 0.92;
      utt.onend = () => {
        if (!cancelSpeechRef.current) speakStep(idx + 1);
      };
      utt.onerror = () => setPlaying(false);
      window.speechSynthesis.speak(utt);
    };
    speakStep(Math.max(0, Math.min(startIdx, dialogue.length - 1)));
  };

  const handleTogglePlay = () => {
    if (blobUrl && audioRef.current) {
      if (audioRef.current.paused) {
        void audioRef.current
          .play()
          .then(() => setPlaying(true))
          .catch(() => setPlaying(false));
      } else {
        audioRef.current.pause();
        setPlaying(false);
      }
      return;
    }
    if (playing) {
      stopSpeech();
    } else {
      playSpeechFrom(activeTurnIdx);
    }
  };

  const handleStop = () => {
    if (blobUrl && audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
      setCurrentMs(0);
      setActiveTurnIdx(0);
      setPlaying(false);
      return;
    }
    stopSpeech();
    setActiveTurnIdx(0);
  };

  const seekToTurn = (idx: number) => {
    if (dialogue.length === 0) return;
    const safeIdx = Math.max(0, Math.min(idx, dialogue.length - 1));
    setActiveTurnIdx(safeIdx);
    if (blobUrl && audioRef.current) {
      if (timings.length > 0) {
        const targetTurnNo = dialogue[safeIdx]?.turn;
        const t = timings.find((item) => item.turn === targetTurnNo) || timings[safeIdx];
        if (t) {
          audioRef.current.currentTime = t.start_ms / 1000;
          setCurrentMs(t.start_ms);
        }
      } else if (durationMs > 0) {
        const approxMs = Math.round((safeIdx / dialogue.length) * durationMs);
        audioRef.current.currentTime = approxMs / 1000;
        setCurrentMs(approxMs);
      }
      void audioRef.current
        .play()
        .then(() => setPlaying(true))
        .catch(() => setPlaying(false));
      return;
    }
    playSpeechFrom(safeIdx);
  };

  const handleWaveformClick = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
    if (blobUrl && audioRef.current && durationMs > 0) {
      const nextMs = Math.round(durationMs * ratio);
      audioRef.current.currentTime = nextMs / 1000;
      setCurrentMs(nextMs);
      return;
    }
    const targetIdx = Math.min(dialogue.length - 1, Math.floor(ratio * dialogue.length));
    seekToTurn(targetIdx);
  };

  const handleAudioTimeUpdate = () => {
    if (!audioRef.current) return;
    const ms = Math.round(audioRef.current.currentTime * 1000);
    setCurrentMs(ms);
    if (timings.length > 0) {
      const hitIdx = timings.findIndex((t) => ms >= t.start_ms && ms <= t.end_ms);
      if (hitIdx >= 0) {
        const turnNo = timings[hitIdx].turn;
        const dIdx = dialogue.findIndex((d) => d.turn === turnNo);
        if (dIdx >= 0 && dIdx !== activeTurnIdx) setActiveTurnIdx(dIdx);
      }
    }
  };

  const handleSynthesize = async () => {
    const preset = VOICE_PRESETS.find((v) => v.id === voicePresetId) || VOICE_PRESETS[0];
    if (audioRef.current) {
      audioRef.current.pause();
    }
    stopSpeech();
    setSynthBusy(true);
    setSynthErr(null);
    try {
      const res = await api.synthesizeStudioAudio(artifact.id, {
        voice_a: preset.voice_a,
        voice_b: preset.voice_b,
      });
      if (res.artifact) onArtifactUpdate(res.artifact);
      if (!res.audio_ready) {
        setSynthErr(res.error || '음성 합성에 실패했습니다.');
      }
    } catch (err) {
      setSynthErr(err instanceof Error ? err.message : '음성 합성 요청 실패');
    } finally {
      setSynthBusy(false);
    }
  };

  const totalDur = durationMs || Number(p.duration_ms || 0);
  const progressRatio =
    blobUrl && totalDur > 0
      ? Math.max(0, Math.min(1, currentMs / totalDur))
      : dialogue.length > 0
        ? (activeTurnIdx + (playing ? 0.5 : 0)) / dialogue.length
        : 0;

  return (
    <div className="space-y-4">
      {blobUrl && (
        <audio
          ref={audioRef}
          src={blobUrl}
          preload="metadata"
          onLoadedMetadata={() => {
            if (audioRef.current && Number.isFinite(audioRef.current.duration)) {
              setDurationMs(Math.round(audioRef.current.duration * 1000));
            }
          }}
          onTimeUpdate={handleAudioTimeUpdate}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
        />
      )}

      {/* Podcast Player Console */}
      <div className="rounded-2xl border border-lx-border bg-lx-surface p-4 shadow-[var(--lx-shadow-xs)]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-lx-accent-soft text-lx-accent">
              <Headphones className="h-5 w-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-[13.5px] font-bold text-lx-ink">2인 한국어 팟캐스트</p>
                <span
                  className={`rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${
                    blobUrl
                      ? 'bg-lx-positive-bg text-lx-positive-ink'
                      : 'bg-lx-pill text-lx-muted'
                  }`}
                >
                  {blobUrl ? 'AI 스튜디오 WAV' : '브라우저 음성'}
                </span>
                {audioModel && blobUrl && (
                  <span className="font-mono text-[11.5px] text-lx-muted">{audioModel}</span>
                )}
              </div>
              <p className="mt-0.5 text-[11.5px] text-lx-muted">
                {blobUrl && totalDur > 0
                  ? `${fmtMs(currentMs)} / ${fmtMs(totalDur)} · ${dialogue.length}턴`
                  : `약 ${String(p.estimated_minutes || 3)}분 · ${dialogue.length}턴 · 대사 클릭 즉시 이동`}
              </p>
            </div>
          </div>

          {/* AI Voice Synthesis Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={voicePresetId}
              onChange={(e) => setVoicePresetId(e.target.value)}
              aria-label="음성 프리셋"
              className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] text-lx-ink"
            >
              {VOICE_PRESETS.map((vp) => (
                <option key={vp.id} value={vp.id}>
                  {vp.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={synthBusy}
              onClick={() => void handleSynthesize()}
              className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink transition hover:opacity-90 disabled:opacity-60"
            >
              {synthBusy ? <Loader2 className="h-3.5 w-3.5 animate-pulse" /> : <Volume2 className="h-3.5 w-3.5" />}
              <span>{blobUrl ? '음성 재생성' : 'AI 음성 생성'}</span>
            </button>
            {audioReady && (
              <button
                type="button"
                onClick={onDownloadWav}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                <Download className="h-3.5 w-3.5" />
                <span>WAV</span>
              </button>
            )}
          </div>
        </div>

        {(synthErr || blobErr) && (
          <div className="mt-3 rounded-lg border border-lx-danger-ink/25 bg-lx-danger-bg px-3 py-2 text-[12px] text-lx-danger-ink">
            {synthErr || blobErr}
          </div>
        )}

        {/* Interactive 120-bin SVG Waveform Scrub Bar */}
        <div className="mt-4 rounded-xl border border-lx-border bg-lx-elevated px-3 py-2.5">
          {loadingBlob ? (
            <div className="flex h-12 items-center justify-center gap-2 text-[12px] text-lx-muted">
              <Loader2 className="h-4 w-4 animate-pulse" />
              <span>음성 파형 불러오는 중…</span>
            </div>
          ) : (
            <svg
              viewBox="0 0 600 56"
              preserveAspectRatio="none"
              className="lx-focus-ring h-12 w-full cursor-pointer rounded"
              onClick={handleWaveformClick}
              onKeyDown={(e) => {
                if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                  e.preventDefault();
                  const dir = e.key === 'ArrowRight' ? 1 : -1;
                  if (blobUrl && audioRef.current && durationMs > 0) {
                    const nextMs = Math.max(0, Math.min(durationMs, currentMs + dir * 5000));
                    audioRef.current.currentTime = nextMs / 1000;
                    setCurrentMs(nextMs);
                  } else if (dialogue.length > 0) {
                    seekToTurn(activeTurnIdx + dir);
                  }
                }
              }}
              tabIndex={0}
              role="slider"
              aria-label="오디오 재생 위치"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(progressRatio * 100)}
            >
              {peaks.map((pk, i) => {
                const bw = 600 / peaks.length;
                const bh = Math.max(4, (Math.min(100, Math.max(6, pk)) / 100) * 48);
                const y = (56 - bh) / 2;
                const played = i / peaks.length <= progressRatio;
                return (
                  <rect
                    key={i}
                    x={i * bw + 0.8}
                    y={y}
                    width={Math.max(1.5, bw - 1.6)}
                    height={bh}
                    rx={1.5}
                    fill={played ? 'var(--lx-accent)' : 'var(--lx-border-strong)'}
                    opacity={played ? 0.95 : 0.5}
                  />
                );
              })}
            </svg>
          )}
        </div>

        {/* Transport Controls */}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => seekToTurn(Math.max(0, activeTurnIdx - 1))}
              className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-2 text-lx-ink hover:bg-lx-hover"
              title="이전 대사"
              aria-label="이전 대사"
            >
              <SkipBack className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={handleTogglePlay}
              className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-4 py-2 text-[12px] font-semibold text-lx-elevated hover:opacity-90"
            >
              {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
              <span>{playing ? '일시정지' : '재생'}</span>
            </button>
            <button
              type="button"
              onClick={handleStop}
              className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-2 text-lx-ink hover:bg-lx-hover"
              title="정지"
              aria-label="정지"
            >
              <Square className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => seekToTurn(Math.min(dialogue.length - 1, activeTurnIdx + 1))}
              className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-2 text-lx-ink hover:bg-lx-hover"
              title="다음 대사"
              aria-label="다음 대사"
            >
              <SkipForward className="h-4 w-4" />
            </button>
          </div>

          <div className="flex items-center gap-1">
            {[0.8, 1.0, 1.2, 1.5].map((spd) => (
              <button
                key={spd}
                type="button"
                onClick={() => setSpeechRate(spd)}
                className={`lx-focus-ring rounded-md px-2 py-1 font-mono text-[11.5px] font-semibold transition ${
                  Math.abs(speechRate - spd) < 0.05
                    ? 'bg-lx-accent-soft text-lx-accent'
                    : 'text-lx-muted hover:bg-lx-hover'
                }`}
              >
                {spd}x
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Synchronized Karaoke Transcript */}
      <div className="space-y-2.5">
        {dialogue.length === 0 && (
          <div className="rounded-2xl border border-lx-border bg-lx-surface px-4 py-10 text-center text-[13px] text-lx-muted">
            표시할 팟캐스트 대사가 없습니다.
          </div>
        )}
        {dialogue.map((t, idx) => {
          const isHostA = t.voice_role === 'host_a';
          const isActive = idx === activeTurnIdx;
          const tm = timings.find((item) => item.turn === t.turn);
          return (
            <div
              key={t.turn}
              ref={isActive ? activeTurnRef : null}
              role="button"
              tabIndex={0}
              onClick={() => seekToTurn(idx)}
              onKeyDown={(e) => {
                if (e.target !== e.currentTarget) return;
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  seekToTurn(idx);
                }
              }}
              className={`lx-focus-ring cursor-pointer rounded-2xl border p-3.5 transition ${
                isActive
                  ? 'border-lx-accent bg-lx-accent-soft/65 shadow-[var(--lx-shadow-xs)]'
                  : 'border-lx-border bg-lx-surface hover:border-lx-border-strong'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-md px-2 py-0.5 text-[11.5px] font-semibold ${
                      isHostA ? 'bg-lx-accent-soft text-lx-accent' : 'bg-lx-pill text-lx-ink'
                    }`}
                  >
                    {t.speaker}
                  </span>
                  {tm && (
                    <span className="font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
                      {fmtMs(tm.start_ms)}
                    </span>
                  )}
                </div>
                {t.doc_id && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenViewer(t.doc_id, t.page_start || 1, t.text.slice(0, 26));
                    }}
                    className="lx-focus-ring inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 font-mono text-[11.5px] font-medium text-lx-ink-2 hover:border-lx-accent-border hover:text-lx-accent"
                  >
                    <span>{t.doc_title} p.{t.page_start}</span>
                    <ArrowUpRight className="h-3 w-3" />
                  </button>
                )}
              </div>
              <p className="mt-2 text-[13.5px] leading-[1.68] text-lx-ink">{t.text}</p>
            </div>
          );
        })}
      </div>
    </div>
  );
};
