import React, { useEffect, useRef, useState } from 'react';
import {
  Copy,
  Download,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Maximize2,
  Minimize2,
  Moon,
  Pause,
  Play,
  Plus,
  Printer,
  RotateCcw,
  Sparkles,
  Sun,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../../api';
import { ConfirmModal } from '../ConfirmModal';
import type {
  BookBlueprint,
  CollabGroup,
  LectureBlock,
  LectureBookSummary,
  LectureMetaResponse,
  LecturePlan,
  LectureSnapshot,
  LibraryFolder,
} from '../../types';
import { BLOCK_TYPE_META } from './constants';

/* ── 1. Lectern Presenter View Modal (A Warm Paper ↔ B Dark Teleprompter, Wake Lock, Clicker, Overtime) ── */
const LECTERN_PREFS_KEY = 'lexia_lectern_prefs_v1';
type WakeLockSentinelLike = { release: () => Promise<void> };
type NavigatorWithWakeLock = Navigator & { wakeLock?: { request: (type: 'screen') => Promise<WakeLockSentinelLike> } };

export const LecternViewModal: React.FC<{
  open: boolean;
  onClose: () => void;
  title: string;
  targetMinutes: number;
  blocks: LectureBlock[];
}> = ({ open, onClose, title, targetMinutes, blocks }) => {
  const loadPrefs = () => {
    try {
      const raw = localStorage.getItem(LECTERN_PREFS_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as { theme?: 'warm' | 'dark'; fontSize?: number; ipadMode?: boolean };
        return {
          theme: parsed.theme === 'dark' ? ('dark' as const) : ('warm' as const),
          fontSize: typeof parsed.fontSize === 'number' ? Math.min(42, Math.max(14, parsed.fontSize)) : 18,
          ipadMode: Boolean(parsed.ipadMode),
        };
      }
    } catch {
      // ignore
    }
    return { theme: 'warm' as const, fontSize: 18, ipadMode: false };
  };

  const initialPrefs = loadPrefs();
  const [theme, setTheme] = useState<'warm' | 'dark'>(initialPrefs.theme);
  const [fontSize, setFontSize] = useState(initialPrefs.fontSize);
  const [ipadMode, setIpadMode] = useState(initialPrefs.ipadMode);
  const [showPrivate, setShowPrivate] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const [sec, setSec] = useState(targetMinutes * 60);
  const [running, setRunning] = useState(false);
  const [activeBlockIdx, setActiveBlockIdx] = useState(0);
  const endTsRef = useRef<number | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const blockRefs = useRef<Array<HTMLDivElement | null>>([]);
  const modalBoxRef = useRef<HTMLDivElement>(null);
  const wakeLockRef = useRef<WakeLockSentinelLike | null>(null);

  const visibleBlocks = showPrivate ? blocks : blocks.filter((b) => b.type !== 'private_note' && !b.private);

  const requestClose = () => {
    if (running) setConfirmClose(true);
    else onClose();
  };

  useEffect(() => {
    const onFs = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', onFs);
    return () => document.removeEventListener('fullscreenchange', onFs);
  }, []);

  const toggleFullscreen = () => {
    if (document.fullscreenElement) {
      void document.exitFullscreen().catch(() => {});
    } else {
      void modalBoxRef.current?.requestFullscreen?.().catch(() => {});
    }
  };

  useEffect(() => {
    try {
      localStorage.setItem(LECTERN_PREFS_KEY, JSON.stringify({ theme, fontSize, ipadMode }));
    } catch {
      // ignore
    }
  }, [theme, fontSize, ipadMode]);

  useEffect(() => {
    setSec(targetMinutes * 60);
    setRunning(false);
    endTsRef.current = null;
  }, [open, targetMinutes]);

  // Drift-free Date.now() countdown supporting negative overtime (+MM:SS)
  useEffect(() => {
    if (!running) {
      endTsRef.current = null;
      return;
    }
    if (endTsRef.current === null) {
      endTsRef.current = Date.now() + sec * 1000;
    }
    const id = window.setInterval(() => {
      if (endTsRef.current === null) return;
      const remain = Math.round((endTsRef.current - Date.now()) / 1000);
      setSec(remain);
    }, 250);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  // Screen Wake Lock while lectern is open
  useEffect(() => {
    if (!open) return;
    let active = true;
    const acquire = async () => {
      try {
        const wl = (navigator as NavigatorWithWakeLock).wakeLock;
        if (wl && active && !document.hidden) {
          wakeLockRef.current = await wl.request('screen');
        }
      } catch {
        // unsupported or denied
      }
    };
    void acquire();
    const onVis = () => {
      if (!document.hidden && active) void acquire();
    };
    document.addEventListener('visibilitychange', onVis);
    return () => {
      active = false;
      document.removeEventListener('visibilitychange', onVis);
      void wakeLockRef.current?.release().catch(() => {});
      wakeLockRef.current = null;
    };
  }, [open]);

  // Keyboard / Bluetooth clicker block-step navigation & Escape close
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (confirmClose) setConfirmClose(false);
        else requestClose();
      } else if (e.key === ' ' && (e.target as HTMLElement | null)?.tagName !== 'BUTTON') {
        e.preventDefault();
        setRunning((r) => !r);
      } else if (e.key === 'PageDown' || e.key === 'ArrowDown') {
        e.preventDefault();
        setActiveBlockIdx((cur) => {
          const next = Math.min(Math.max(0, visibleBlocks.length - 1), cur + 1);
          blockRefs.current[next]?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          return next;
        });
      } else if (e.key === 'PageUp' || e.key === 'ArrowUp') {
        e.preventDefault();
        setActiveBlockIdx((cur) => {
          const next = Math.max(0, cur - 1);
          blockRefs.current[next]?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          return next;
        });
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, running, confirmClose, visibleBlocks.length, onClose]);

  if (!open) return null;
  const isOver = sec < 0;
  const absSec = Math.abs(sec);
  const mm = String(Math.floor(absSec / 60)).padStart(2, '0');
  const ss = String(absSec % 60).padStart(2, '0');

  let cumMin = 0;
  const pacingLabels = visibleBlocks.map((b) => {
    const startM = cumMin;
    const dur = Math.max(0, b.minutes || 0);
    cumMin += dur;
    const fmt = (m: number) => `${String(Math.floor(m)).padStart(2, '0')}:00`;
    return dur > 0 ? `${fmt(startM)} ~ ${fmt(cumMin)}` : fmt(startM);
  });

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`강단 발표 뷰: ${title}`}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      onClick={requestClose}
    >
      <div
        ref={modalBoxRef}
        onClick={(e) => e.stopPropagation()}
        className={`modal-enter flex w-full flex-col overflow-hidden border shadow-2xl transition-all ${
          isFullscreen ? 'h-screen max-h-screen max-w-none rounded-none' : 'max-h-[90vh] rounded-[14px]'
        } ${
          !isFullscreen && (ipadMode ? 'max-w-[768px]' : 'max-w-[920px]')
        } ${
          theme === 'dark'
            ? 'border-[#2d3039] bg-[#111317] text-[#f2f0e9]'
            : 'border-[#e3dcce] bg-[#faf7f0] text-[#1e1c18]'
        }`}
      >
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-current/15 px-5 py-3">
          <div className="min-w-0">
            <div className="text-[11px] opacity-65">강단 발표 원고 뷰 · PageUp/PageDown 블록 이동 · 화면 꺼짐 방지</div>
            <h2 className="truncate text-[16px] font-bold">{title}</h2>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
            <button
              type="button"
              onClick={() => setShowPrivate((v) => !v)}
              className="inline-flex items-center gap-1 rounded border border-current/25 px-2 py-1"
              title="강사 전용 메모 표시/숨김"
            >
              {showPrivate ? <><Eye className="h-3.5 w-3.5" /> 메모 표시</> : <><EyeOff className="h-3.5 w-3.5" /> 메모 숨김</>}
            </button>
            <button type="button" onClick={() => setTheme((t) => (t === 'warm' ? 'dark' : 'warm'))} className="inline-flex items-center gap-1 rounded border border-current/25 px-2 py-1">
              {theme === 'dark' ? <><Sun className="h-3.5 w-3.5" /> 웜페이퍼</> : <><Moon className="h-3.5 w-3.5" /> 저눈부심 다크</>}
            </button>
            <button type="button" onClick={() => setFontSize((f) => Math.max(14, f - 2))} className="rounded border border-current/25 px-2 py-1">A-</button>
            <button type="button" onClick={() => setFontSize((f) => Math.min(42, f + 2))} className="rounded border border-current/25 px-2 py-1">A+</button>
            <button type="button" onClick={() => setIpadMode((v) => !v)} className={`rounded border border-current/25 px-2 py-1 ${ipadMode ? 'bg-current/15 font-bold' : ''}`}>
              768px
            </button>
            <button type="button" onClick={toggleFullscreen} className="rounded border border-current/25 p-1" title="전체화면 전환">
              {isFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            </button>
            <span className={`px-2 font-mono text-[14px] font-bold tabular-nums ${isOver ? 'text-red-500' : sec <= 60 ? 'text-amber-500' : ''}`}>
              {isOver ? `+${mm}:${ss}` : `${mm}:${ss}`}
            </span>
            <button type="button" onClick={() => setRunning((r) => !r)} className="inline-flex items-center gap-1 rounded bg-[#c8a464] px-2.5 py-1 font-bold text-[#121419]">
              {running ? <><Pause className="h-3.5 w-3.5" /> 정지</> : <><Play className="h-3.5 w-3.5" /> 시작</>}
            </button>
            <button
              type="button"
              onClick={() => {
                setRunning(false);
                endTsRef.current = null;
                setSec(targetMinutes * 60);
              }}
              className="rounded border border-current/25 px-2 py-1"
              title="타이머 초기화"
            >
              초기화
            </button>
            <button type="button" onClick={requestClose} className="rounded p-1 hover:bg-current/10" aria-label="강단 뷰 닫기">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
        <div ref={scrollRef} className="min-h-0 flex-1 space-y-6 overflow-y-auto px-8 py-6">
          {visibleBlocks.map((b, i) => {
            const isPriv = b.type === 'private_note' || b.private;
            const isCurrent = i === activeBlockIdx;
            return (
              <div
                key={b.id}
                ref={(el) => {
                  blockRefs.current[i] = el;
                }}
                onClick={() => setActiveBlockIdx(i)}
                className={
                  isPriv
                    ? `rounded-[8px] border-l-4 px-4 py-3 ${
                        theme === 'dark' ? 'border-[#c8a464] bg-[#262013] text-[#fcd34d]' : 'border-[#d97706] bg-[#fef3c7] text-[#78350f]'
                      }`
                    : `border-b border-current/10 pb-5 ${isCurrent ? 'opacity-100' : 'opacity-90'}`
                }
              >
                <div className="mb-1 flex items-center justify-between gap-2 text-[11.5px] font-bold opacity-70">
                  <span>
                    {String(i + 1).padStart(2, '0')} · {BLOCK_TYPE_META[b.type]?.label || b.type} · {b.minutes}분
                  </span>
                  <span className="font-mono text-[11px] tabular-nums">{pacingLabels[i]}</span>
                </div>
                {b.title && <h3 className="mb-2 font-bold" style={{ fontSize: fontSize + 3 }}>{b.title}</h3>}
                {b.quote && (
                  <blockquote className="mb-2 border-l-2 border-[#c8a464] pl-3 font-serif italic opacity-90" style={{ fontSize }}>
                    “{b.quote}”
                  </blockquote>
                )}
                <div className="whitespace-pre-wrap leading-[1.85]" style={{ fontSize }}>{b.body}</div>
              </div>
            );
          })}
        </div>
      </div>
      <ConfirmModal
        open={confirmClose}
        title="타이머가 실행 중입니다"
        description="강단 발표 타이머가 진행 중입니다. 강단 뷰를 닫으시겠습니까?"
        confirmLabel="닫기"
        tone="warning"
        onConfirm={() => {
          setConfirmClose(false);
          setRunning(false);
          onClose();
        }}
        onCancel={() => setConfirmClose(false)}
      />
    </div>
  );
};

/* ── 2. Inline TOC Calibration Modal ────────────────────────────────────────── */
export const TocEditorModal: React.FC<{
  open: boolean;
  onClose: () => void;
  blueprint: BookBlueprint | null;
  isAdmin?: boolean;
  onSaved: (bp: BookBlueprint) => void;
}> = ({ open, onClose, blueprint, isAdmin = true, onSaved }) => {
  const [rows, setRows] = useState<Array<{ title: string; page_start: number; page_end: number; part?: string }>>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (blueprint) {
      setRows(
        blueprint.chapters.map((c) => ({
          title: c.title,
          page_start: c.page_start,
          page_end: c.page_end,
          part: c.part || '',
        }))
      );
    }
  }, [blueprint, open]);

  if (!open || !blueprint) return null;

  const save = async (resetAuto = false) => {
    setSaving(true);
    try {
      const res = await api.lectureUpdateToc(
        blueprint.doc_id,
        resetAuto ? { reset_auto: true } : { chapters: rows, lock: true }
      );
      onSaved(res.blueprint);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="목차 보정" onClick={(e) => e.stopPropagation()} className="modal-enter flex max-h-[85vh] w-full max-w-[660px] flex-col rounded-[12px] border border-[#dfe2dd] bg-white shadow-xl dark:border-white/12 dark:bg-[#161b23]">
        <div className="flex items-center justify-between border-b border-[#dfe2dd] px-5 py-3.5 dark:border-white/10">
          <div>
            <div className="text-[11px] text-[#787774]">4단 하이브리드 목차 보정 · 잠금 ({blueprint.toc_source})</div>
            <h3 className="text-[15px] font-bold">{blueprint.book_title}</h3>
          </div>
          <button type="button" onClick={onClose}><X className="h-4 w-4" /></button>
        </div>
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto px-5 py-4">
          {rows.map((r, i) => (
            <div key={i} className="flex items-center gap-2">
              <input
                type="text"
                value={r.title}
                onChange={(e) => setRows((prev) => prev.map((x, idx) => (idx === i ? { ...x, title: e.target.value } : x)))}
                className="h-8 flex-1 rounded border border-[#dfe2dd] px-2 text-[12.5px] dark:border-white/12 dark:bg-[#1f2632]"
              />
              <input
                type="number"
                value={r.page_start}
                onChange={(e) => setRows((prev) => prev.map((x, idx) => (idx === i ? { ...x, page_start: Number(e.target.value) || 1 } : x)))}
                className="h-8 w-16 rounded border border-[#dfe2dd] px-1.5 text-center text-[12px] dark:border-white/12 dark:bg-[#1f2632]"
              />
              <span className="text-[11px] text-[#9b9a97]">~</span>
              <input
                type="number"
                value={r.page_end}
                onChange={(e) => setRows((prev) => prev.map((x, idx) => (idx === i ? { ...x, page_end: Number(e.target.value) || 1 } : x)))}
                className="h-8 w-16 rounded border border-[#dfe2dd] px-1.5 text-center text-[12px] dark:border-white/12 dark:bg-[#1f2632]"
              />
              <button
                type="button"
                onClick={() => setRows((prev) => prev.filter((_, idx) => idx !== i))}
                className="rounded p-1 text-[#9b9a97] hover:text-[#b42318]"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
          <button
            type="button"
            onClick={() => setRows((prev) => [...prev, { title: '새 단원', page_start: 1, page_end: blueprint.total_pages || 10 }])}
            className="inline-flex items-center gap-1 rounded border border-dashed border-[#cfd4cc] px-3 py-1.5 text-[12px] text-[#6b6963]"
          >
            <Plus className="h-3.5 w-3.5" /> 단원 추가
          </button>
        </div>
        <div className="flex items-center justify-between border-t border-[#dfe2dd] px-5 py-3 dark:border-white/10">
          <button
            type="button"
            disabled={saving || !isAdmin}
            onClick={() => void save(true)}
            className="inline-flex items-center gap-1 rounded border border-[#cfd4cc] px-3 py-1.5 text-[12px] font-medium hover:bg-[#f2f3f0] disabled:opacity-45 dark:border-white/12"
          >
            <RotateCcw className="h-3.5 w-3.5" /> 자동 재추출
          </button>
          <div className="flex items-center gap-2">
            {!isAdmin && <span className="text-[11px] text-[#9b9a97]">목차 보정·잠금은 관리자만 가능합니다</span>}
            <button type="button" onClick={onClose} className="rounded border border-[#cfd4cc] px-3 py-1.5 text-[12px]">취소</button>
            <button
              type="button"
              disabled={saving || !isAdmin}
              onClick={() => void save(false)}
              className="inline-flex items-center gap-1 rounded bg-[#191919] px-3.5 py-1.5 text-[12px] font-semibold text-white disabled:opacity-45 dark:bg-[#ecebe6] dark:text-[#191919]"
            >
              <Lock className="h-3.5 w-3.5" /> 보정 목차 잠금 저장
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 3. Version Snapshots Modal ─────────────────────────────────────────────── */
export const SnapshotsModal: React.FC<{
  open: boolean;
  onClose: () => void;
  planId: string;
  onRestored: (plan: LecturePlan) => void;
}> = ({ open, onClose, planId, onRestored }) => {
  const [snaps, setSnaps] = useState<LectureSnapshot[]>([]);
  const [label, setLabel] = useState('');
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.lectureListSnapshots(planId);
      setSnaps(r.snapshots);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (open && planId) void load();
  }, [open, planId]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="버전 스냅샷 복원" onClick={(e) => e.stopPropagation()} className="modal-enter flex max-h-[80vh] w-full max-w-[520px] flex-col rounded-[12px] border border-[#dfe2dd] bg-white shadow-xl dark:border-white/12 dark:bg-[#161b23]">
        <div className="flex items-center justify-between border-b border-[#dfe2dd] px-5 py-3.5 dark:border-white/10">
          <h3 className="text-[15px] font-bold">버전 스냅샷 복원</h3>
          <button type="button" onClick={onClose}><X className="h-4 w-4" /></button>
        </div>
        <div className="flex gap-2 border-b border-[#dfe2dd] px-5 py-3 dark:border-white/10">
          <input
            type="text"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="예: 주일 전 최종본"
            className="h-8 flex-1 rounded border border-[#dfe2dd] px-2.5 text-[12.5px] dark:border-white/12 dark:bg-[#1f2632]"
          />
          <button
            type="button"
            onClick={async () => {
              await api.lectureCreateSnapshot(planId, label);
              setLabel('');
              await load();
            }}
            className="rounded bg-[#191919] px-3 text-[12px] font-semibold text-white dark:bg-[#ecebe6] dark:text-[#191919]"
          >
            현재 버전 저장
          </button>
        </div>
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto px-5 py-4">
          {loading ? (
            <div className="py-8 text-center text-[12px] text-[#787774]">불러오는 중...</div>
          ) : snaps.length === 0 ? (
            <div className="py-8 text-center text-[12px] text-[#9b9a97]">저장된 스냅샷이 없습니다.</div>
          ) : (
            snaps.map((s) => (
              <div key={s.id} className="flex items-center justify-between rounded-[8px] border border-[#dfe2dd] p-2.5 dark:border-white/12">
                <div>
                  <div className="text-[13px] font-semibold">{s.label}</div>
                  <div className="text-[11px] text-[#787774]">
                    {s.created_at.replace('T', ' ').slice(0, 16)} · 블록 {s.blocks.length}개
                  </div>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    const r = await api.lectureRestoreSnapshot(planId, s.id);
                    onRestored(r.plan);
                    onClose();
                  }}
                  className="rounded border border-[#134b7a] bg-[#eaf1f6] px-2.5 py-1 text-[11.5px] font-semibold text-[#134b7a]"
                >
                  이 버전으로 복원
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};

/* ── 4. Export Preview Modal (A4 Worksheet 5-Variants / Summary PDF+Illust / Print / Kakao) ── */
const HANDOUT_VARIANTS = [
  { id: 'student_worksheet', label: '수강생용 빈칸 학습지' },
  { id: 'teacher_answer_key', label: '강사용 학습지 정답지' },
  { id: 'teacher', label: '강사용 마스터 강의안' },
  { id: 'group_guide', label: '소그룹 나눔 가이드지' },
  { id: 'homework_card', label: '한 주간 실천 카드' },
] as const;

export const ExportPreviewModal: React.FC<{
  open: boolean;
  onClose: () => void;
  plan: LecturePlan | null;
  mode: 'worksheet' | 'summary' | 'kakao';
}> = ({ open, onClose, plan, mode }) => {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [variant, setVariant] = useState<string>('student_worksheet');
  const [wsTheme, setWsTheme] = useState<'academy_workbook' | 'bw_copier'>('academy_workbook');
  const [sumTheme, setSumTheme] = useState<'academy_quadrant' | 'sanctuary_card'>('academy_quadrant');
  const [html, setHtml] = useState('');
  const [kakao, setKakao] = useState<{ pre_notice: string; post_review: string } | null>(null);
  const [copied, setCopied] = useState('');
  const [illustBusy, setIllustBusy] = useState(false);
  const [illustMsg, setIllustMsg] = useState('');

  useEffect(() => {
    if (!open || !plan) return;
    setIllustMsg('');
    if (mode === 'worksheet') {
      api.lectureGetHandoutHtml(plan.id, variant, wsTheme).then((r) => setHtml(r.html));
    } else if (mode === 'summary') {
      api.lectureGetInfographicHtml(plan.id, sumTheme).then((r) => setHtml(r.html));
    } else {
      api.lectureGetKakao(plan.id).then((r) => setKakao(r.kakao_cards));
    }
  }, [open, plan, mode, variant, wsTheme, sumTheme]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open || !plan) return null;

  const copyText = (text: string, tag: string) => {
    void navigator.clipboard.writeText(text);
    setCopied(tag);
    window.setTimeout(() => setCopied(''), 1800);
  };

  const runIllust = async () => {
    setIllustBusy(true);
    setIllustMsg('');
    try {
      const res = await api.lectureGenerateIllustration(plan.id);
      setIllustMsg(res.message || (res.ok ? '삽화가 추가되었습니다.' : '이미지 API 미연결'));
      if (res.ok) {
        const refreshed = await api.lectureGetInfographicHtml(plan.id, sumTheme);
        setHtml(refreshed.html);
      }
    } catch {
      setIllustMsg('삽화 생성 중 오류가 발생했습니다.');
    } finally {
      setIllustBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="출력물 미리보기" onClick={(e) => e.stopPropagation()} className="modal-enter flex h-[88vh] w-full max-w-[960px] flex-col overflow-hidden rounded-[12px] border border-[#dfe2dd] bg-white shadow-2xl dark:border-white/12 dark:bg-[#161b23]">
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#dfe2dd] px-5 py-3 dark:border-white/10">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[15px] font-bold">
              {mode === 'worksheet' ? 'A4 학습지 · 출력물 미리보기' : mode === 'summary' ? '1장 핵심 요약 시각화' : '카톡 예습 · 복습 안내 복사'}
            </h3>
            <span className="inline-flex items-center gap-1 rounded-full bg-[#fef3c7] px-2 py-0.5 text-[10.5px] font-bold text-[#92400e]">
              <Lock className="h-3 w-3" /> 강사 전용 메모 자동 제외됨
            </span>
            {illustMsg && <span className="text-[11px] text-[#134b7a]">{illustMsg}</span>}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {mode === 'worksheet' && (
              <>
                <select
                  value={variant}
                  onChange={(e) => setVariant(e.target.value)}
                  className="h-7 rounded border border-[#cfd4cc] bg-white px-2 text-[11.5px] font-semibold outline-none dark:border-white/12 dark:bg-[#1f2632]"
                >
                  {HANDOUT_VARIANTS.map((v) => (
                    <option key={v.id} value={v.id}>{v.label}</option>
                  ))}
                </select>
                <button type="button" onClick={() => setWsTheme(wsTheme === 'academy_workbook' ? 'bw_copier' : 'academy_workbook')} className="h-7 rounded border border-[#cfd4cc] px-2 text-[11.5px]">
                  {wsTheme === 'academy_workbook' ? '2열 워크북' : '흑백 복사형'}
                </button>
                <button
                  type="button"
                  onClick={() => iframeRef.current?.contentWindow?.print()}
                  className="inline-flex h-7 items-center gap-1 rounded border border-[#cfd4cc] px-2 text-[11.5px] font-medium hover:bg-[#f2f3f0]"
                  title="브라우저에서 바로 인쇄"
                >
                  <Printer className="h-3 w-3" /> 인쇄
                </button>
                <button type="button" onClick={() => void api.lectureDownloadExport(plan.id, { format: 'docx', variant, theme: wsTheme })} className="inline-flex h-7 items-center gap-1 rounded bg-[#191919] px-2.5 text-[11.5px] font-semibold text-white">
                  <Download className="h-3 w-3" /> DOCX
                </button>
                <button type="button" onClick={() => void api.lectureDownloadExport(plan.id, { format: 'pdf', variant, theme: wsTheme })} className="inline-flex h-7 items-center gap-1 rounded border border-[#191919] px-2.5 text-[11.5px] font-semibold">
                  PDF
                </button>
                <button type="button" onClick={() => void api.lectureDownloadExport(plan.id, { format: 'hwpx', variant, theme: wsTheme })} className="inline-flex h-7 items-center gap-1 rounded border border-[#cfd4cc] px-2.5 text-[11.5px] font-semibold">
                  HWPX
                </button>
              </>
            )}
            {mode === 'summary' && (
              <>
                <button type="button" onClick={() => setSumTheme(sumTheme === 'academy_quadrant' ? 'sanctuary_card' : 'academy_quadrant')} className="h-7 rounded border border-[#cfd4cc] px-2 text-[11.5px] font-semibold">
                  {sumTheme === 'academy_quadrant' ? '2x2 사분면' : '다크 카드'}
                </button>
                <button
                  type="button"
                  disabled={illustBusy}
                  onClick={() => void runIllust()}
                  className="inline-flex h-7 items-center gap-1 rounded border border-[#134b7a] bg-[#eaf1f6] px-2 text-[11.5px] font-semibold text-[#134b7a] disabled:opacity-50"
                >
                  {illustBusy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />} AI 삽화 보강
                </button>
                <button
                  type="button"
                  onClick={() => iframeRef.current?.contentWindow?.print()}
                  className="inline-flex h-7 items-center gap-1 rounded border border-[#cfd4cc] px-2 text-[11.5px]"
                >
                  <Printer className="h-3 w-3" /> 인쇄
                </button>
                <button type="button" onClick={() => void api.lectureDownloadExport(plan.id, { format: 'png', theme: sumTheme })} className="inline-flex h-7 items-center gap-1 rounded bg-[#191919] px-2.5 text-[11.5px] font-semibold text-white">
                  <Download className="h-3 w-3" /> PNG
                </button>
                <button type="button" onClick={() => void api.lectureDownloadExport(plan.id, { format: 'infographic_pdf', theme: sumTheme })} className="inline-flex h-7 items-center gap-1 rounded border border-[#191919] px-2.5 text-[11.5px] font-semibold">
                  A4 PDF
                </button>
              </>
            )}
            <button type="button" onClick={onClose} className="rounded p-1 hover:bg-[#f2f3f0]"><X className="h-4 w-4" /></button>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto bg-[#f7f6f3] p-4 dark:bg-[#161b23]">
          {mode === 'kakao' ? (
            <div className="mx-auto grid max-w-[780px] gap-4 md:grid-cols-2">
              {(['pre_notice', 'post_review'] as const).map((k) => (
                <div key={k} className="rounded-[10px] border border-[#dfe2dd] bg-white p-4 dark:border-white/10 dark:bg-[#161b23]">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-[13px] font-bold">{k === 'pre_notice' ? '예습 안내 문구' : '복습 · 실천 안내 문구'}</span>
                    <button
                      type="button"
                      onClick={() => copyText(kakao?.[k] || '', k)}
                      className="inline-flex items-center gap-1 rounded bg-[#191919] px-2.5 py-1 text-[11px] font-semibold text-white"
                    >
                      <Copy className="h-3 w-3" /> {copied === k ? '복사됨!' : '복사'}
                    </button>
                  </div>
                  <pre className="whitespace-pre-wrap font-sans text-[12.5px] leading-[1.7] text-[#333] dark:text-[#ecebe6]">
                    {kakao?.[k] || ''}
                  </pre>
                </div>
              ))}
            </div>
          ) : (
            <iframe
              ref={iframeRef}
              title="preview"
              srcDoc={html}
              className="h-full w-full rounded-[8px] border border-[#dfe2dd] bg-white shadow-sm"
            />
          )}
        </div>
      </div>
    </div>
  );
};

/* ── 4.5 Book Blueprint Viewer & AI Dissection Modal ────────────────────────── */
export const BookBlueprintModal: React.FC<{
  open: boolean;
  onClose: () => void;
  blueprint: BookBlueprint | null;
  onUpdated: (bp: BookBlueprint) => void;
}> = ({ open, onClose, blueprint, onUpdated }) => {
  const [busyMode, setBusyMode] = useState<string>('');
  const [msg, setMsg] = useState('');

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open || !blueprint) return null;

  const runAnalyze = async (mode: 'quick' | 'hybrid' | 'full') => {
    setBusyMode(mode);
    setMsg('');
    try {
      const res = await api.lectureAnalyzeBook(blueprint.doc_id, {
        mode,
        use_ai: true,
        page_start: mode === 'quick' ? 1 : undefined,
        page_end: mode === 'quick' ? Math.min(20, blueprint.total_pages || 20) : undefined,
      });
      onUpdated(res.blueprint);
      setMsg(`분석 완료 (${res.blueprint.ai_engine || 'offline'})`);
    } catch {
      setMsg('도서 해부 중 오류가 발생했습니다.');
    } finally {
      setBusyMode('');
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="도서 저자 의도 지도" onClick={(e) => e.stopPropagation()} className="modal-enter flex max-h-[88vh] w-full max-w-[780px] flex-col overflow-hidden rounded-[12px] border border-[#dfe2dd] bg-white shadow-2xl dark:border-white/12 dark:bg-[#161b23]">
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#dfe2dd] px-5 py-3.5 dark:border-white/10">
          <div>
            <div className="text-[11px] text-[#787774]">
              도서 저자 의도 지도 (Book Blueprint) · {blueprint.toc_source}
              {blueprint.toc_locked ? ' · 목차 잠금' : ''}
            </div>
            <h3 className="text-[16px] font-bold">{blueprint.book_title}</h3>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {msg && <span className="text-[11px] text-[#134b7a]">{msg}</span>}
            <button type="button" disabled={Boolean(busyMode)} onClick={() => void runAnalyze('quick')} className="inline-flex h-7 items-center gap-1 rounded border border-[#cfd4cc] px-2.5 text-[11.5px] font-medium hover:bg-[#f2f3f0] disabled:opacity-50">
              {busyMode === 'quick' && <Loader2 className="h-3 w-3 animate-spin" />} 빠른 해부
            </button>
            <button type="button" disabled={Boolean(busyMode)} onClick={() => void runAnalyze('hybrid')} className="inline-flex h-7 items-center gap-1 rounded border border-[#134b7a] bg-[#eaf1f6] px-2.5 text-[11.5px] font-semibold text-[#134b7a] disabled:opacity-50">
              {busyMode === 'hybrid' && <Loader2 className="h-3 w-3 animate-spin" />} 단계 해부
            </button>
            <button type="button" disabled={Boolean(busyMode)} onClick={() => void runAnalyze('full')} className="inline-flex h-7 items-center gap-1 rounded bg-[#191919] px-2.5 text-[11.5px] font-semibold text-white disabled:opacity-50 dark:bg-[#ecebe6] dark:text-[#191919]">
              {busyMode === 'full' && <Loader2 className="h-3 w-3 animate-spin" />} 전체 정밀 해부
            </button>
            <button type="button" onClick={onClose} className="rounded p-1 hover:bg-[#f2f3f0]"><X className="h-4 w-4" /></button>
          </div>
        </div>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4 text-[13px]">
          <div className="rounded-[8px] border border-[#dfe2dd] bg-[#f7f6f3] p-3.5 dark:border-white/10 dark:bg-[#1f2632]">
            <div className="mb-1 text-[11px] font-bold text-[#787774]">저자의 집필 의도</div>
            <p className="leading-[1.65]">{blueprint.author_intent || '아직 분석되지 않았습니다.'}</p>
            {blueprint.core_thesis && (
              <p className="mt-2 border-t border-[#dfe2dd] pt-2 text-[12.5px] font-semibold dark:border-white/12">
                핵심 명제: {blueprint.core_thesis}
              </p>
            )}
          </div>

          {(blueprint.common_misconceptions || []).length > 0 && (
            <div>
              <div className="mb-1.5 text-[11.5px] font-bold text-[#787774]">저자가 바로잡으려는 흔한 오해</div>
              <ul className="list-disc space-y-1 pl-5 text-[12.5px]">
                {blueprint.common_misconceptions.map((m, i) => <li key={i}>{m}</li>)}
              </ul>
            </div>
          )}

          {(blueprint.narrative_arc || []).length > 0 && (
            <div>
              <div className="mb-1.5 text-[11.5px] font-bold text-[#787774]">전체 논지 전개 아크</div>
              <div className="grid gap-2 sm:grid-cols-2">
                {blueprint.narrative_arc.map((a, i) => (
                  <div key={i} className="rounded-[7px] border border-[#dfe2dd] p-2.5 dark:border-white/10">
                    <div className="flex items-center justify-between text-[11px] font-semibold text-[#134b7a]">
                      <span>{a.stage}</span>
                      <span className="text-[#9b9a97]">{a.pages}</span>
                    </div>
                    <div className="mt-0.5 text-[12.5px] font-bold">{a.chapter_title}</div>
                    <div className="mt-1 text-[11.5px] text-[#6b6963] dark:text-[#a1a09a]">{a.flow}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {(blueprint.scripture_index || []).length > 0 && (
            <div>
              <div className="mb-1.5 text-[11.5px] font-bold text-[#787774]">인용 성경구절 색인 ({blueprint.scripture_index.length})</div>
              <div className="flex flex-wrap gap-1.5">
                {blueprint.scripture_index.map((s, i) => (
                  <span key={i} className="rounded-full border border-[#c5d8ea] bg-[#eaf1f6] px-2 py-0.5 text-[11px] font-medium text-[#134b7a] dark:border-[#66b2d8]/40 dark:bg-[#66b2d8]/15 dark:text-[#66b2d8]">
                    {s}
                  </span>
                ))}
              </div>
            </div>
          )}

          {(blueprint.key_quotes || []).length > 0 && (
            <div>
              <div className="mb-1.5 text-[11.5px] font-bold text-[#787774]">대표 원문 인용구</div>
              <div className="space-y-2">
                {blueprint.key_quotes.map((q, i) => (
                  <blockquote key={i} className="rounded-r border-l-2 border-[#134b7a] bg-[#f7f6f3] px-3 py-2 font-serif text-[12.5px] dark:bg-[#1f2632]">
                    “{q.quote}” <span className="ml-1 font-sans text-[11px] text-[#787774]">(p.{q.page})</span>
                  </blockquote>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

/* ── 5. New Lecture / New Series Creation Modal ─────────────────────────────── */
export const CreateStudioModal: React.FC<{
  open: boolean;
  kind: 'lecture' | 'series';
  onClose: () => void;
  meta: LectureMetaResponse | null;
  folders: LibraryFolder[];
  books: LectureBookSummary[];
  groups: CollabGroup[];
  defaultDocId: string;
  onCreatedPlan: (plan: LecturePlan) => void;
  onCreatedCourse: (courseId: string) => void;
}> = ({ open, kind, onClose, meta, folders, books, groups, defaultDocId, onCreatedPlan, onCreatedCourse }) => {
  const [folderFilter, setFolderFilter] = useState('');
  const [primaryDocId, setPrimaryDocId] = useState(defaultDocId);
  const [extraDocIds, setExtraDocIds] = useState<string[]>([]);
  const [chapterIdx, setChapterIdx] = useState<number | ''>('');
  const [chapters, setChapters] = useState<Array<{ index: number; title: string; page_start: number; page_end: number }>>([]);
  const [lectureMode, setLectureMode] = useState('expository');
  const [audiencePreset, setAudiencePreset] = useState('discipleship');
  const [density, setDensity] = useState('pulpit_spoken');
  const [genMode, setGenMode] = useState<'fast_draft' | 'deep_write'>('fast_draft');
  const [duration, setDuration] = useState(50);
  const [weeks, setWeeks] = useState(8);
  const [startDate, setStartDate] = useState('');
  const [title, setTitle] = useState('');
  const [focus, setFocus] = useState('');
  const [useAi, setUseAi] = useState(true);
  const [groupId, setGroupId] = useState('');
  const [isShared, setIsShared] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (defaultDocId) setPrimaryDocId(defaultDocId);
    else if (books[0]?.doc_id) setPrimaryDocId(books[0].doc_id);
  }, [defaultDocId, books, open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (!open || !primaryDocId) return;
    api
      .lectureGetBlueprint(primaryDocId)
      .then((r) => setChapters(r.blueprint.chapters || []))
      .catch(() => setChapters([]));
  }, [open, primaryDocId]);

  if (!open) return null;

  const filteredBooks = folderFilter ? books.filter((b) => b.folder_id === folderFilter) : books;

  const submit = async () => {
    if (!primaryDocId) return;
    setBusy(true);
    try {
      const boundIds = Array.from(new Set([primaryDocId, ...extraDocIds]));
      if (kind === 'lecture') {
        const res = await api.lectureGeneratePlan({
          doc_id: primaryDocId,
          bound_doc_ids: boundIds,
          chapter_index: chapterIdx === '' ? undefined : Number(chapterIdx),
          generation_mode: genMode,
          lecture_mode: lectureMode,
          density,
          audience_preset: audiencePreset,
          duration_minutes: duration,
          custom_focus: focus,
          group_id: groupId,
          is_shared: isShared,
          use_ai: useAi,
        });
        onCreatedPlan(res.plan);
      } else {
        const res = await api.lectureGenerateCourse({
          doc_ids: boundIds,
          title,
          total_weeks: weeks,
          lecture_mode: lectureMode,
          audience_preset: audiencePreset,
          duration_minutes: duration,
          start_date: startDate,
          group_id: groupId,
          is_shared: isShared,
          use_ai: useAi,
        });
        onCreatedCourse(res.course.id);
      }
      onClose();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={kind === 'lecture' ? '새 강의안 만들기' : '새 시리즈 만들기'} onClick={(e) => e.stopPropagation()} className="modal-enter flex max-h-[88vh] w-full max-w-[580px] flex-col rounded-[12px] border border-[#dfe2dd] bg-white shadow-2xl dark:border-white/12 dark:bg-[#161b23]">
        <div className="flex items-center justify-between border-b border-[#dfe2dd] px-5 py-3.5 dark:border-white/10">
          <h3 className="text-[15px] font-bold">{kind === 'lecture' ? '새 강의안 만들기' : '새 다중 교재 시리즈 만들기'}</h3>
          <button type="button" onClick={onClose}><X className="h-4 w-4" /></button>
        </div>
        <div className="min-h-0 flex-1 space-y-3.5 overflow-y-auto px-5 py-4 text-[12.5px]">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">서고 폴더 필터</label>
              <select value={folderFilter} onChange={(e) => setFolderFilter(e.target.value)} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]">
                <option value="">전체 서고</option>
                {folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">주 교재</label>
              <select value={primaryDocId} onChange={(e) => { setPrimaryDocId(e.target.value); setChapterIdx(''); }} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]">
                {filteredBooks.map((b) => <option key={b.doc_id} value={b.doc_id}>{b.title}</option>)}
              </select>
            </div>
          </div>

          {kind === 'lecture' && (
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">단원 선택 (정확한 인쇄 목차)</label>
              <select value={chapterIdx} onChange={(e) => setChapterIdx(e.target.value === '' ? '' : Number(e.target.value))} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]">
                <option value="">전체 앞부분 / 자동 선택</option>
                {chapters.map((c) => (
                  <option key={c.index} value={c.index}>{c.title} (p.{c.page_start}~{c.page_end})</option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="mb-1 block font-semibold text-[#6b6963]">연결할 보조 교재 (다중 교차 참조 · 선택)</label>
            <div className="max-h-28 overflow-y-auto rounded border border-[#dfe2dd] p-2 dark:border-white/12">
              {filteredBooks.filter((b) => b.doc_id !== primaryDocId).map((b) => (
                <label key={b.doc_id} className="flex cursor-pointer items-center gap-2 py-0.5 text-[12px]">
                  <input
                    type="checkbox"
                    checked={extraDocIds.includes(b.doc_id)}
                    onChange={(e) =>
                      setExtraDocIds((prev) => (e.target.checked ? [...prev, b.doc_id] : prev.filter((x) => x !== b.doc_id)))
                    }
                  />
                  <span className="truncate">{b.title}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">청중 대상 (7종)</label>
              <select value={audiencePreset} onChange={(e) => setAudiencePreset(e.target.value)} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]">
                {(meta?.audience_presets || [{ id: 'discipleship', label: '행복아카데미 · 제자대학' }]).map((a) => (
                  <option key={a.id} value={a.id}>{a.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">강의 유형 (4종)</label>
              <select value={lectureMode} onChange={(e) => setLectureMode(e.target.value)} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]">
                {(meta?.lecture_modes || []).map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {kind === 'lecture' ? (
              <div>
                <label className="mb-1 block font-semibold text-[#6b6963]">출력 밀도 (3종)</label>
                <select value={density} onChange={(e) => setDensity(e.target.value)} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]">
                  {(meta?.density_modes || []).map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
                </select>
              </div>
            ) : (
              <div>
                <label className="mb-1 block font-semibold text-[#6b6963]">총 주차</label>
                <input type="number" min={1} max={52} value={weeks} onChange={(e) => setWeeks(Number(e.target.value) || 8)} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]" />
              </div>
            )}
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">목표 시간 (분)</label>
              <input type="number" min={10} max={240} value={duration} onChange={(e) => setDuration(Number(e.target.value) || 50)} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]" />
            </div>
          </div>

          {kind === 'lecture' ? (
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">생성 깊이</label>
              <div className="flex rounded border border-[#dfe2dd] bg-[#f2f3f0] p-0.5 dark:border-white/12 dark:bg-[#1c232d]">
                <button type="button" onClick={() => setGenMode('fast_draft')} className={`flex-1 rounded py-1 text-[11.5px] font-semibold ${genMode === 'fast_draft' ? 'bg-white shadow-sm dark:bg-[#161b23]' : 'text-[#6b6963]'}`}>빠른 초안</button>
                <button type="button" onClick={() => setGenMode('deep_write')} className={`flex-1 rounded py-1 text-[11.5px] font-semibold ${genMode === 'deep_write' ? 'bg-white shadow-sm dark:bg-[#161b23]' : 'text-[#6b6963]'}`}>심층 집필</button>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block font-semibold text-[#6b6963]">시리즈 제목 (선택)</label>
                <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="자동 생성" className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]" />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#6b6963]">개강일 (선택 · +7일 자동)</label>
                <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]" />
              </div>
            </div>
          )}

          {kind === 'lecture' && (
            <div>
              <label className="mb-1 block font-semibold text-[#6b6963]">강사 추가 강조 사항 (선택)</label>
              <input type="text" value={focus} onChange={(e) => setFocus(e.target.value)} placeholder="예: 직분자 헌신과 연결해서 설명" className="h-8 w-full rounded border border-[#dfe2dd] px-2 dark:border-white/12 dark:bg-[#1f2632]" />
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 rounded bg-[#f7f6f3] px-3 py-2 dark:bg-[#1c232d]">
            <label className="flex items-center gap-2 text-[12px]">
              <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />
              AI 심층 초안 사용 (끄면 원문 발췌 뼈대 즉시 생성)
            </label>
            <div className="flex items-center gap-2">
              <select value={groupId} onChange={(e) => setGroupId(e.target.value)} className="rounded border border-[#dfe2dd] bg-white px-2 py-0.5 text-[11.5px] dark:border-white/12 dark:bg-[#161b23]">
                <option value="">그룹 없음</option>
                {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
              </select>
              <label className="flex items-center gap-1 text-[11.5px]">
                <input type="checkbox" checked={isShared} onChange={(e) => setIsShared(e.target.checked)} /> 팀 공유
              </label>
            </div>
          </div>
        </div>
        <div className="flex justify-end gap-2 border-t border-[#dfe2dd] px-5 py-3 dark:border-white/10">
          <button type="button" onClick={onClose} className="rounded border border-[#cfd4cc] px-3 py-1.5 text-[12px]">취소</button>
          <button
            type="button"
            disabled={busy || !primaryDocId}
            onClick={() => void submit()}
            className="inline-flex items-center gap-1.5 rounded bg-[#191919] px-4 py-1.5 text-[12px] font-semibold text-white disabled:opacity-50 dark:bg-[#ecebe6] dark:text-[#191919]"
          >
            {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {kind === 'lecture' ? '강의안 생성' : '시리즈 생성'}
          </button>
        </div>
      </div>
    </div>
  );
};
