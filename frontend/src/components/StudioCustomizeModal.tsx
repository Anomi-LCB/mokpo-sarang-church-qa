import React, { useEffect, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  FileText,
  Loader2,
  Plus,
  X,
} from 'lucide-react';
import { api } from '../api';
import type {
  StudioArtifactType,
  StudioCustomizeMeta,
  StudioGenerateOptions,
} from '../types';
import { LxSkeleton } from './ui/LxPrimitives';

interface SlideThemePreviewPalette {
  bg: string;
  cover_bg: string;
  cover_ink: string;
  cover_sub: string;
  rule: string;
  ink: string;
  accent: string;
  kicker: string;
  bar_muted: string;
  signature: 'editorial' | 'consulting' | 'dark' | 'kinfolk' | 'swiss' | 'parchment';
}

const SLIDE_THEME_PREVIEW_PALETTES: Record<string, SlideThemePreviewPalette> = {
  keynote_ivory: {
    bg: '#F7F5F0',
    cover_bg: '#F4F2EC',
    cover_ink: '#14171F',
    cover_sub: '#535B68',
    rule: '#D2CDC2',
    ink: '#14171F',
    accent: '#163B5C',
    kicker: '#8A6A32',
    bar_muted: '#D8D4CA',
    signature: 'editorial',
  },
  executive_navy: {
    bg: '#FFFFFF',
    cover_bg: '#0E223D',
    cover_ink: '#FFFFFF',
    cover_sub: '#C8D6E8',
    rule: '#CBD6E2',
    ink: '#0F1E33',
    accent: '#1858A8',
    kicker: '#A98223',
    bar_muted: '#D4DEE8',
    signature: 'consulting',
  },
  dark_keynote: {
    bg: '#0B0E14',
    cover_bg: '#090D14',
    cover_ink: '#F4F1EA',
    cover_sub: '#A9B5C7',
    rule: '#283448',
    ink: '#F4F1EA',
    accent: '#6AB4F5',
    kicker: '#DFB977',
    bar_muted: '#232E40',
    signature: 'dark',
  },
  kinfolk_sage: {
    bg: '#F3F1EA',
    cover_bg: '#E9E6DC',
    cover_ink: '#1B2420',
    cover_sub: '#4E5C55',
    rule: '#C8C5B8',
    ink: '#1B2420',
    accent: '#355C4B',
    kicker: '#9A5739',
    bar_muted: '#D1CFC4',
    signature: 'kinfolk',
  },
  swiss_vermilion: {
    bg: '#FAFAFA',
    cover_bg: '#101114',
    cover_ink: '#FAFAFA',
    cover_sub: '#C4C7CE',
    rule: '#D0CECA',
    ink: '#101114',
    accent: '#C83E2B',
    kicker: '#C83E2B',
    bar_muted: '#E1DFDB',
    signature: 'swiss',
  },
  sanctuary_parchment: {
    bg: '#F2ECE1',
    cover_bg: '#2B191C',
    cover_ink: '#F7F1E5',
    cover_sub: '#D9C7BC',
    rule: '#C9BBA4',
    ink: '#201914',
    accent: '#6B2737',
    kicker: '#9A742E',
    bar_muted: '#D8CDBA',
    signature: 'parchment',
  },
};

const SlideThemePreview: React.FC<{ themeId: string }> = ({ themeId }) => {
  const p = SLIDE_THEME_PREVIEW_PALETTES[themeId] ?? SLIDE_THEME_PREVIEW_PALETTES.keynote_ivory;

  return (
    <div
      className="relative aspect-[16/9] w-full overflow-hidden rounded-xl border"
      style={{ borderColor: p.rule, backgroundColor: p.cover_bg }}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 160 90"
        className="block h-full w-full"
        preserveAspectRatio="xMidYMid slice"
      >
        {/* Cover canvas */}
        <rect x="0" y="0" width="160" height="90" fill={p.cover_bg} />

        {/* Subtle theme-specific editorial geometry */}
        {p.signature === 'editorial' && (
          <>
            <line x1="12" y1="13" x2="148" y2="13" stroke={p.rule} strokeWidth="0.7" />
            <line x1="12" y1="78" x2="80" y2="78" stroke={p.rule} strokeWidth="0.7" />
          </>
        )}
        {p.signature === 'consulting' && (
          <>
            <rect x="0" y="0" width="4" height="90" fill={p.kicker} />
            <line x1="14" y1="15" x2="146" y2="15" stroke={p.cover_sub} strokeOpacity="0.24" strokeWidth="0.7" />
            <line x1="14" y1="77" x2="72" y2="77" stroke={p.accent} strokeWidth="1.2" />
          </>
        )}
        {p.signature === 'dark' && (
          <>
            <circle cx="132" cy="18" r="32" fill={p.accent} fillOpacity="0.1" />
            <circle cx="28" cy="76" r="24" fill={p.kicker} fillOpacity="0.06" />
            <line x1="12" y1="14" x2="148" y2="14" stroke={p.rule} strokeWidth="0.7" />
          </>
        )}
        {p.signature === 'kinfolk' && (
          <>
            <rect x="7" y="7" width="146" height="76" fill="none" stroke={p.rule} strokeWidth="0.65" />
            <rect x="13" y="13" width="10" height="10" rx="5" fill={p.accent} fillOpacity="0.22" />
          </>
        )}
        {p.signature === 'swiss' && (
          <>
            <rect x="12" y="11" width="16" height="3" fill={p.accent} />
            <line x1="12" y1="20" x2="148" y2="20" stroke={p.cover_sub} strokeOpacity="0.2" strokeWidth="0.6" />
            <line x1="88" y1="0" x2="88" y2="90" stroke={p.cover_sub} strokeOpacity="0.12" strokeWidth="0.6" />
          </>
        )}
        {p.signature === 'parchment' && (
          <>
            <rect x="6" y="6" width="148" height="78" fill="none" stroke={p.kicker} strokeOpacity="0.45" strokeWidth="0.7" />
            <rect x="9" y="9" width="142" height="72" fill="none" stroke={p.kicker} strokeOpacity="0.22" strokeWidth="0.5" />
          </>
        )}

        {/* Cover kicker */}
        <rect
          x={p.signature === 'kinfolk' ? 28 : 13}
          y={p.signature === 'swiss' ? 28 : 22}
          width="24"
          height="2.4"
          rx="1.2"
          fill={p.kicker}
        />

        {/* Cover title lines */}
        <rect x="13" y="34" width="66" height="6.2" rx="1.6" fill={p.cover_ink} />
        <rect x="13" y="44" width="48" height="6.2" rx="1.6" fill={p.cover_ink} fillOpacity="0.9" />

        {/* Cover subtitle lines */}
        <rect x="13" y="56" width="54" height="2.4" rx="1.2" fill={p.cover_sub} fillOpacity="0.75" />
        <rect x="13" y="61.5" width="38" height="2.4" rx="1.2" fill={p.cover_sub} fillOpacity="0.55" />

        {/* Soft shadow behind overlapping interior slide */}
        <rect x="78" y="30" width="76" height="53" rx="3.5" fill="#000000" fillOpacity="0.18" />

        {/* Interior slide miniature */}
        <rect
          x="76"
          y="28"
          width="76"
          height="52"
          rx="3"
          fill={p.bg}
          stroke={p.rule}
          strokeWidth="0.8"
        />

        {/* Interior slide header */}
        <rect x="82" y="34" width="14" height="1.8" rx="0.9" fill={p.kicker} />
        <rect x="82" y="39" width="38" height="3.2" rx="1" fill={p.ink} />
        <line x1="82" y1="45.5" x2="146" y2="45.5" stroke={p.rule} strokeWidth="0.6" />

        {/* Interior hairline rows */}
        <rect x="82" y="50" width="28" height="2" rx="0.8" fill={p.ink} fillOpacity="0.6" />
        <line x1="82" y1="54.5" x2="112" y2="54.5" stroke={p.rule} strokeWidth="0.55" />
        <rect x="82" y="58" width="24" height="2" rx="0.8" fill={p.ink} fillOpacity="0.48" />
        <line x1="82" y1="62.5" x2="112" y2="62.5" stroke={p.rule} strokeWidth="0.55" />
        <rect x="82" y="66" width="20" height="2" rx="0.8" fill={p.ink} fillOpacity="0.38" />

        {/* Mini proportional horizontal bar chart */}
        <rect x="119" y="50" width="27" height="3.4" rx="1" fill={p.bar_muted} />
        <rect x="119" y="50" width="21" height="3.4" rx="1" fill={p.accent} />

        <rect x="119" y="57.5" width="27" height="3.4" rx="1" fill={p.bar_muted} />
        <rect x="119" y="57.5" width="15" height="3.4" rx="1" fill={p.accent} fillOpacity="0.8" />

        <rect x="119" y="65" width="27" height="3.4" rx="1" fill={p.bar_muted} />
        <rect x="119" y="65" width="9" height="3.4" rx="1" fill={p.kicker} />

        {/* Tiny slide page index */}
        <rect x="139" y="73.5" width="7" height="1.8" rx="0.9" fill={p.rule} />
      </svg>
    </div>
  );
};

interface StudioCustomizeModalProps {
  open: boolean;
  notebookId: string;
  planId?: string;
  artifactType: StudioArtifactType;
  artifactLabel: string;
  Icon: React.ElementType;
  initialDocIds: string[];
  initialTopic: string;
  busy: boolean;
  onClose: () => void;
  onGenerate: (docIds: string[], options: StudioGenerateOptions) => void | Promise<void>;
}

export const StudioCustomizeModal: React.FC<StudioCustomizeModalProps> = ({
  open,
  notebookId,
  planId,
  artifactType,
  artifactLabel,
  Icon,
  initialDocIds,
  initialTopic,
  busy,
  onClose,
  onGenerate,
}) => {
  const [meta, setMeta] = useState<StudioCustomizeMeta | null>(null);
  const [loading, setLoading] = useState(false);
  const [formatId, setFormatId] = useState('');
  const [tone, setTone] = useState('정중한 공식체');
  const [length, setLength] = useState('기본값');
  const [focusPrompt, setFocusPrompt] = useState(initialTopic);
  const [selectedIds, setSelectedIds] = useState<string[]>(initialDocIds);
  const [showSources, setShowSources] = useState(false);
  const [useAi, setUseAi] = useState(true);

  useEffect(() => {
    if (!open) return;
    setFocusPrompt(initialTopic);
    setSelectedIds(initialDocIds);
    setShowSources(false);
    setLoading(true);
    const req = planId
      ? api.lectureStudioCustomizeMeta(planId, artifactType)
      : api.getStudioCustomizeMeta(notebookId, artifactType, initialDocIds);
    req
      .then((res) => {
        setMeta(res);
        if (res.formats.length > 0) setFormatId(res.formats[0].id);
        if (res.tones.length > 0) setTone(res.tones[0]);
        if (res.lengths.length > 0) setLength(res.lengths.includes('기본값') ? '기본값' : res.lengths[0]);
        const pre = res.sources.filter((s) => s.selected).map((s) => s.id);
        if (pre.length > 0) setSelectedIds(pre);
        setUseAi(Boolean(res.ai_status?.configured));
      })
      .catch(() => {
        setMeta(null);
      })
      .finally(() => setLoading(false));
  }, [open, notebookId, planId, artifactType]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onClose]);

  if (!open) return null;

  const toggleSource = (docId: string) => {
    setSelectedIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const appendSuggested = (topicChip: string) => {
    setFocusPrompt((prev) => {
      const trimmed = prev.trim();
      if (!trimmed) return topicChip;
      if (trimmed.includes(topicChip)) return trimmed;
      return `${trimmed}, ${topicChip}`;
    });
  };

  const aiStatus = meta?.ai_status;
  const estPct = useAi && aiStatus?.configured ? aiStatus.usage_pct : 8;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-3 backdrop-blur-[2px] sm:p-5"
      onClick={() => {
        if (!busy) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`${artifactLabel} 맞춤설정`}
        data-modal="studio-customize"
        onClick={(e) => e.stopPropagation()}
        className="modal-enter flex max-h-[90dvh] w-full max-w-[720px] flex-col overflow-hidden rounded-3xl border border-lx-border-strong bg-lx-elevated text-lx-ink shadow-2xl"
      >
        {/* Top Bar — NotebookLM inspired calm header */}
        <div className="flex shrink-0 items-center justify-between gap-3 px-6 pt-5 pb-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-lx-accent-soft text-lx-accent">
              <Icon className="h-[18px] w-[18px]" strokeWidth={1.85} />
            </span>
            <h2 className="truncate text-[17px] font-bold tracking-[-0.02em] text-lx-ink">
              {artifactLabel} 맞춤설정
            </h2>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="닫기"
            className="lx-focus-ring flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-lx-border bg-lx-surface text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-45"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-5 pt-2">
          {loading || !meta ? (
            <div className="space-y-4 py-4">
              <LxSkeleton className="h-24 w-full rounded-2xl" />
              <LxSkeleton className="h-10 w-72 rounded-full" />
              <LxSkeleton className="h-28 w-full rounded-2xl" />
            </div>
          ) : (
            <div className="space-y-5">
              {/* Format / Art-Direction Picker (3-card or 6-theme grid) */}
              <div>
                <div className="mb-2.5 flex items-center justify-between">
                  <span className="text-[12px] font-semibold text-lx-ink-2">스타일</span>
                  {meta.formats.length > 3 && (
                    <span className="font-mono text-[11.5px] text-lx-muted">{meta.formats.length}종</span>
                  )}
                </div>
                <div className={`grid gap-2.5 ${meta.formats.length > 3 ? 'grid-cols-2 sm:grid-cols-3' : 'grid-cols-1 sm:grid-cols-3'}`}>
                  {meta.formats.map((fmt) => {
                    const active = formatId === fmt.id;
                    if (artifactType === 'visual_deck' || artifactType === 'lecture_slides') {
                      return (
                        <button
                          key={fmt.id}
                          type="button"
                          title={fmt.desc}
                          aria-pressed={active}
                          onClick={() => setFormatId(fmt.id)}
                          className={`lx-focus-ring group flex h-full flex-col rounded-2xl border p-2 text-left transition ${
                            active
                              ? 'border-lx-accent bg-lx-accent-soft/80 text-lx-ink shadow-[var(--lx-shadow-xs)]'
                              : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:border-lx-border-strong hover:bg-lx-hover'
                          }`}
                        >
                          <SlideThemePreview themeId={fmt.id} />
                          <div className="mt-2 flex items-center justify-between gap-2 px-1 pb-0.5">
                            <div className="flex min-w-0 items-center gap-1.5">
                              <span className="truncate text-[12.5px] font-bold text-lx-ink">
                                {fmt.label}
                              </span>
                              {fmt.badge && (
                                <span className="shrink-0 rounded-md bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-semibold leading-none text-lx-ink-2">
                                  {fmt.badge}
                                </span>
                              )}
                            </div>
                            <span
                              className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border transition ${
                                active
                                  ? 'border-lx-accent bg-lx-accent text-lx-accent-ink'
                                  : 'border-lx-border-strong bg-lx-elevated'
                              }`}
                            >
                              {active && <Check className="h-2.5 w-2.5" strokeWidth={2.75} />}
                            </span>
                          </div>
                        </button>
                      );
                    }
                    return (
                      <button
                        key={fmt.id}
                        type="button"
                        onClick={() => setFormatId(fmt.id)}
                        className={`lx-focus-ring flex h-full flex-col rounded-2xl border p-3.5 text-left transition ${
                          active
                            ? 'border-lx-accent bg-lx-accent-soft/80 text-lx-ink shadow-[var(--lx-shadow-xs)]'
                            : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:border-lx-border-strong hover:bg-lx-hover'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-[13px] font-bold text-lx-ink">{fmt.label}</span>
                            {fmt.badge && (
                              <span className="rounded-md bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                                {fmt.badge}
                              </span>
                            )}
                          </div>
                          <span
                            className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border transition ${
                              active
                                ? 'border-lx-accent bg-lx-accent text-lx-accent-ink'
                                : 'border-lx-border-strong bg-lx-elevated'
                            }`}
                          >
                            {active && <Check className="h-3 w-3" strokeWidth={2.5} />}
                          </span>
                        </div>
                        <p className="mt-2 text-[11.5px] leading-relaxed text-lx-muted">
                          {fmt.desc}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* 2. Pill Select Row (Tone / Length / Sources) */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1.5 block text-[12px] font-semibold text-lx-ink-2">
                    어조
                  </label>
                  <select
                    value={tone}
                    onChange={(e) => setTone(e.target.value)}
                    aria-label="어조 선택"
                    className="lx-focus-ring w-full cursor-pointer rounded-full border border-lx-border-strong bg-lx-surface px-3.5 py-2 text-[12.5px] font-medium text-lx-ink transition hover:border-lx-accent-border"
                  >
                    {meta.tones.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1.5 block text-[12px] font-semibold text-lx-ink-2">
                    길이
                  </label>
                  <select
                    value={length}
                    onChange={(e) => setLength(e.target.value)}
                    aria-label="길이 선택"
                    className="lx-focus-ring w-full cursor-pointer rounded-full border border-lx-border-strong bg-lx-surface px-3.5 py-2 text-[12.5px] font-medium text-lx-ink transition hover:border-lx-accent-border"
                  >
                    {meta.lengths.map((ln) => (
                      <option key={ln} value={ln}>
                        {ln}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <span className="mb-1.5 block text-[12px] font-semibold text-lx-ink-2">
                    소스
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowSources((v) => !v)}
                    aria-expanded={showSources}
                    className="lx-focus-ring flex w-full items-center justify-between rounded-full border border-lx-border-strong bg-lx-surface px-3.5 py-2 text-[12.5px] font-medium text-lx-ink transition hover:border-lx-accent-border"
                  >
                    <span>소스 {selectedIds.length}개</span>
                    {showSources ? (
                      <ChevronDown className="h-4 w-4 text-lx-muted" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-lx-muted" />
                    )}
                  </button>
                </div>
              </div>

              {/* Expandable Inline Source Picker */}
              {showSources && (
                <div className="max-h-44 overflow-y-auto rounded-2xl border border-lx-border bg-lx-rail/70 p-2.5">
                  <div className="mb-1.5 flex items-center justify-between px-1.5">
                    <span className="text-[11.5px] font-semibold text-lx-muted">
                      분석할 문서 선택 ({selectedIds.length}/{meta.sources.length})
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedIds(
                          selectedIds.length === meta.sources.length
                            ? []
                            : meta.sources.map((s) => s.id)
                        )
                      }
                      className="lx-focus-ring rounded px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-hover"
                    >
                      {selectedIds.length === meta.sources.length ? '전체 해제' : '전체 선택'}
                    </button>
                  </div>
                  <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
                    {meta.sources.map((src) => {
                      const checked = selectedIds.includes(src.id);
                      return (
                        <button
                          key={src.id}
                          type="button"
                          onClick={() => toggleSource(src.id)}
                          className={`lx-focus-ring flex items-center gap-2 rounded-xl border px-2.5 py-1.5 text-left text-[12px] transition ${
                            checked
                              ? 'border-lx-accent-border bg-lx-elevated text-lx-ink'
                              : 'border-transparent text-lx-muted hover:bg-lx-hover'
                          }`}
                        >
                          <FileText className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                          <span className="min-w-0 flex-1 truncate">{src.title}</span>
                          {checked && <Check className="h-3.5 w-3.5 shrink-0 text-lx-accent" />}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 3. Focus Prompt + Suggested Chips */}
              <div>
                <label className="mb-2 block text-[12.5px] font-semibold text-lx-ink">
                  {meta.prompt_label}
                </label>
                <textarea
                  rows={3}
                  value={focusPrompt}
                  onChange={(e) => setFocusPrompt(e.target.value)}
                  placeholder={meta.prompt_placeholder}
                  className="lx-focus-ring w-full resize-none rounded-2xl border border-lx-border-strong bg-lx-surface px-4 py-3 text-[13px] leading-relaxed text-lx-ink placeholder:text-lx-faint transition focus:border-lx-accent"
                />
                {meta.suggested_topics.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {meta.suggested_topics.map((chip) => (
                      <button
                        key={chip}
                        type="button"
                        onClick={() => appendSuggested(chip)}
                        className="lx-focus-ring inline-flex items-center gap-1 rounded-full border border-lx-border bg-lx-rail px-3 py-1 text-[11.5px] font-medium text-lx-ink-2 transition hover:border-lx-accent-border hover:bg-lx-accent-soft hover:text-lx-accent"
                      >
                        <Plus className="h-3 w-3" />
                        <span>{chip}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Bottom Action Bar — AI Usage Meter & Generate Trigger */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-lx-border bg-lx-rail/70 px-6 py-3.5">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <label
              title="연결된 AI 엔진으로 심층 생성합니다 (미연결 시 오프라인 정밀 엔진 자동 폴백)"
              className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 text-[12px] font-semibold text-lx-ink-2"
            >
              <input
                type="checkbox"
                checked={useAi}
                onChange={(e) => setUseAi(e.target.checked)}
                className="accent-[var(--lx-accent)]"
              />
              <Cpu className="h-3.5 w-3.5 text-lx-accent" />
              <span>{useAi && aiStatus?.configured ? 'AI 심층' : '오프라인'}</span>
            </label>

            <div className="hidden min-w-0 flex-1 flex-col gap-1 sm:flex">
              <div className="h-1.5 w-full max-w-[190px] overflow-hidden rounded-full bg-lx-border">
                <div
                  className="h-full rounded-full bg-lx-accent transition-all duration-300"
                  style={{ width: `${estPct}%` }}
                />
              </div>
              <span className="truncate text-[11.5px] text-lx-muted">
                {useAi && aiStatus?.configured
                  ? `${aiStatus.provider_label} · 예상 약 ${(aiStatus.estimated_tokens / 1000).toFixed(1)}k 토큰`
                  : '무료 오프라인 정밀 추출 · 원문 100% 검증'}
              </span>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={onClose}
              className="lx-focus-ring rounded-full px-4 py-2 text-[12.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-45"
            >
              취소
            </button>
            <button
              type="button"
              disabled={busy || selectedIds.length === 0}
              onClick={() =>
                void onGenerate(selectedIds, {
                  format_id: formatId || undefined,
                  tone,
                  length,
                  focus_prompt: focusPrompt.trim() || undefined,
                  use_ai: useAi,
                })
              }
              className="lx-focus-ring inline-flex items-center gap-1.5 rounded-full bg-lx-ink px-5 py-2 text-[12.5px] font-bold text-lx-elevated transition hover:opacity-90 disabled:opacity-45"
            >
              {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>{busy ? '생성 중…' : '지금 생성'}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
