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

interface StudioCustomizeModalProps {
  open: boolean;
  notebookId: string;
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
    api
      .getStudioCustomizeMeta(notebookId, artifactType, initialDocIds)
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
  }, [open, notebookId, artifactType]);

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
                  <span className="text-[12px] font-semibold text-lx-ink-2">형식 · 아트 디렉션</span>
                  {meta.formats.length > 3 && (
                    <span className="font-mono text-[11.5px] text-lx-muted">{meta.formats.length}종</span>
                  )}
                </div>
                <div className={`grid gap-2.5 ${meta.formats.length > 3 ? 'grid-cols-2 sm:grid-cols-3' : 'grid-cols-1 sm:grid-cols-3'}`}>
                  {meta.formats.map((fmt) => {
                    const active = formatId === fmt.id;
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
