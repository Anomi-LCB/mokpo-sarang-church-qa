import React, { useEffect, useMemo, useState } from 'react';
import { Maximize2, Minimize2, Moon, Sun } from 'lucide-react';
import { api, authHeaders } from '../../api';
import type { LecternBroadcastState, LectureBlock, LecturePlan } from '../../types';
import { AuthImg } from '../ui/AuthImg';

interface Props {
  planId: string;
}

export const StageProjectionView: React.FC<Props> = ({ planId }) => {
  const [plan, setPlan] = useState<LecturePlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [activeIdx, setActiveIdx] = useState(0);
  const [blackScreen, setBlackScreen] = useState(false);
  const [pushedCite, setPushedCite] = useState<LecternBroadcastState['pushed_citation']>(null);
  const [dark, setDark] = useState(true);
  const [isFs, setIsFs] = useState(false);

  // Strictly strip ALL private_note blocks on audience projection!
  const audienceBlocks = useMemo<LectureBlock[]>(() => {
    const raw = Array.isArray(plan?.blocks) ? plan.blocks : [];
    return raw.filter((b) => b.type !== 'private_note' && !b.private);
  }, [plan?.blocks]);

  const applySyncPayload = (data: Partial<LecternBroadcastState> & { active_block_id?: string }) => {
    if (typeof data.black_screen === 'boolean') setBlackScreen(data.black_screen);
    if (data.pushed_citation !== undefined) setPushedCite(data.pushed_citation);
    if (data.active_block_id && audienceBlocks.length > 0) {
      const hit = audienceBlocks.findIndex((b) => b.id === data.active_block_id);
      if (hit >= 0) {
        setActiveIdx(hit);
        return;
      }
    }
    if (typeof data.active_block_idx === 'number') {
      setActiveIdx(Math.max(0, data.active_block_idx));
    }
  };

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr('');
    Promise.all([api.lectureGetPlan(planId), api.lectureGetLecternState(planId)])
      .then(([pRes, sRes]) => {
        if (!alive) return;
        setPlan(pRes.plan || null);
        if (sRes) {
          setBlackScreen(Boolean(sRes.black_screen));
          setPushedCite(sRes.pushed_citation ?? null);
          setActiveIdx(Math.max(0, Number(sRes.active_block_idx || 0)));
        }
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : '강단 화면을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [planId]);

  // Dual real-time sync: BroadcastChannel (same browser) + SSE /api/events + 5s poll fallback
  useEffect(() => {
    let alive = true;
    let bc: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== 'undefined') {
      bc = new BroadcastChannel(`lexia_lectern_${planId}`);
      bc.onmessage = (ev: MessageEvent<Partial<LecternBroadcastState> & { active_block_id?: string }>) => {
        if (alive && ev.data) applySyncPayload(ev.data);
      };
    }

    const abortCtrl = new AbortController();
    const startSse = async () => {
      try {
        const res = await fetch('/api/events', {
          headers: authHeaders(),
          signal: abortCtrl.signal,
        });
        if (!res.ok || !res.body) return;
        const reader = res.body.getReader();
        const dec = new TextDecoder();
        let buf = '';
        while (alive) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          const parts = buf.split('\n\n');
          buf = parts.pop() || '';
          for (const rawEv of parts) {
            if (!rawEv.includes('lectern_state')) continue;
            const dataLine = rawEv
              .split('\n')
              .find((l) => l.startsWith('data:'));
            if (!dataLine) continue;
            try {
              const parsed = JSON.parse(dataLine.slice(5).trim()) as {
                plan_id?: string;
                state?: Partial<LecternBroadcastState> & { active_block_id?: string };
              };
              if (parsed.plan_id === planId && parsed.state) {
                applySyncPayload(parsed.state);
              }
            } catch {
              // ignore malformed SSE chunk
            }
          }
        }
      } catch {
        // fallback poll handles disconnect
      }
    };
    void startSse();

    const poll = window.setInterval(() => {
      void api
        .lectureGetLecternState(planId)
        .then((r) => {
          if (alive && r) applySyncPayload(r);
        })
        .catch(() => {});
    }, 5000);

    return () => {
      alive = false;
      abortCtrl.abort();
      bc?.close();
      window.clearInterval(poll);
    };
  }, [planId, audienceBlocks.length]);

  useEffect(() => {
    const onFs = () => setIsFs(Boolean(document.fullscreenElement));
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'f') {
        if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
        else void document.documentElement.requestFullscreen?.().catch(() => {});
      } else if (e.key.toLowerCase() === 'b') {
        setBlackScreen((v) => !v);
      } else if (e.key === 'Escape') {
        if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
        else if (blackScreen) setBlackScreen(false);
      }
    };
    document.addEventListener('fullscreenchange', onFs);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('fullscreenchange', onFs);
      window.removeEventListener('keydown', onKey);
    };
  }, [blackScreen]);

  if (blackScreen) {
    return (
      <div className="fixed inset-0 flex items-center justify-center bg-black text-white/30">
        <span className="font-mono text-[12px]">B 키로 화면 복귀</span>
      </div>
    );
  }

  const safeIdx = audienceBlocks.length > 0 ? Math.min(activeIdx, audienceBlocks.length - 1) : 0;
  const curBlock = audienceBlocks[safeIdx];

  return (
    <div
      style={{
        backgroundColor: dark ? '#0B0E14' : '#FAF7F0',
        color: dark ? '#F4F1EA' : '#1A1D24',
      }}
      className="flex h-dvh w-full flex-col justify-between p-8 transition-colors sm:p-14"
    >
      {/* Top minimal chrome */}
      <div className="flex items-center justify-between gap-4 opacity-60">
        <div className="truncate font-mono text-[12px] tracking-wider">
          {plan?.title || 'LEXIA STAGE'}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setDark((v) => !v)}
            aria-label="테마 전환"
            className="lx-focus-ring rounded-lg border border-current/25 p-1.5 hover:opacity-100"
          >
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={() => {
              if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
              else void document.documentElement.requestFullscreen?.().catch(() => {});
            }}
            aria-label="전체화면"
            className="lx-focus-ring rounded-lg border border-current/25 p-1.5 hover:opacity-100"
          >
            {isFs ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {/* Center Stage Content */}
      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center gap-6 py-8">
        {loading ? (
          <p className="text-center text-lg opacity-60">강단 화면 연결 중…</p>
        ) : err ? (
          <p className="text-center text-lg text-lx-danger-ink">{err}</p>
        ) : pushedCite ? (
          <blockquote className="space-y-4 border-l-4 border-current/60 pl-8">
            <p className="font-serif text-3xl leading-relaxed sm:text-4xl">
              “{String(pushedCite.excerpt || '')}”
            </p>
            <footer className="font-mono text-base opacity-70">
              — {String(pushedCite.title || pushedCite.ref || '')} {pushedCite.page ? `p.${String(pushedCite.page)}` : ''}
            </footer>
          </blockquote>
        ) : curBlock ? (
          <div className="space-y-6">
            <h1 className="font-serif text-4xl font-bold leading-tight sm:text-5xl">
              {curBlock.title}
            </h1>
            {curBlock.quote && (
              <blockquote className="border-l-4 border-current/50 pl-6 font-serif text-2xl leading-relaxed opacity-90 sm:text-3xl">
                “{curBlock.quote}”
              </blockquote>
            )}
            {curBlock.image_url && (
              <div className="flex flex-col items-center gap-2">
                <AuthImg
                  src={curBlock.image_url}
                  alt={curBlock.image_caption || curBlock.title || '강의 이미지'}
                  className="max-h-[42vh] rounded-xl object-contain shadow-xl"
                />
                {curBlock.image_caption && (
                  <p className="text-base opacity-70">{curBlock.image_caption}</p>
                )}
              </div>
            )}
            {curBlock.body && (
              <p className="whitespace-pre-wrap text-xl leading-[1.7] opacity-85 sm:text-2xl">
                {curBlock.body}
              </p>
            )}
          </div>
        ) : (
          <p className="text-center text-2xl opacity-60">표시할 강의 블록이 없습니다.</p>
        )}
      </main>

      {/* Subtle Progress Footer */}
      <div className="flex items-center justify-between border-t border-current/15 pt-4 font-mono text-[12px] opacity-60">
        <span>LEXIA · 청중 투사 화면</span>
        <span>
          {audienceBlocks.length > 0 ? `${safeIdx + 1} / ${audienceBlocks.length}` : '0 / 0'}
        </span>
      </div>
    </div>
  );
};
