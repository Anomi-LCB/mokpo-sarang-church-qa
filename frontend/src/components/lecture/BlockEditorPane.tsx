import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Feather,
  GripVertical,
  Image as ImageIcon,
  Loader2,
  Lock,
  Plus,
  Trash2,
  Unlock,
  X,
} from 'lucide-react';
import type {
  LectureAiDiff,
  LectureBlock,
  LectureBlockType,
  LecturePlanStatus,
} from '../../types';
import { BLOCK_TYPE_META, BLOCK_TYPE_ORDER, ORIGIN_LABEL, STATUS_META } from './constants';
import { AuthImg } from '../ui/AuthImg';

interface BlockEditorPaneProps {
  title: string;
  onTitleChange: (t: string) => void;
  status: LecturePlanStatus;
  onCycleStatus: () => void;
  targetMinutes: number;
  blocks: LectureBlock[];
  focusedBlockId: string | null;
  onFocusBlock: (id: string) => void;
  onUpdateBlock: (id: string, patch: Partial<LectureBlock>) => void;
  onMoveBlock: (id: string, dir: -1 | 1) => void;
  onReorderBlocks: (fromIdx: number, toIdx: number) => void;
  onDeleteBlock: (id: string) => void;
  onInsertBlockAfter: (afterId: string | null, type: LectureBlockType) => void;
  onJumpToCitation: (docId: string, page: number, excerpt: string) => void;
  onTriggerBlockAi: (
    blockId: string,
    action: 'deepen_source' | 'pulpit_tone' | 'add_questions' | 'condense' | 'custom',
    instruction?: string,
    pageStart?: number,
    pageEnd?: number
  ) => void;
  aiBusyBlockId: string | null;
  pendingDiff: LectureAiDiff | null;
  onApplyDiff: (mode: 'replace' | 'append' | 'cancel') => void;
  forkedFromAuthor?: string;
  readOnly?: boolean;
  onOpenVisualForBlock?: (blockId: string) => void;
  onDetachBlockImage?: (blockId: string) => void;
}

export const BlockEditorPane: React.FC<BlockEditorPaneProps> = ({
  title,
  onTitleChange,
  status,
  onCycleStatus,
  targetMinutes,
  blocks,
  focusedBlockId,
  onFocusBlock,
  onUpdateBlock,
  onMoveBlock,
  onReorderBlocks,
  onDeleteBlock,
  onInsertBlockAfter,
  onJumpToCitation,
  onTriggerBlockAi,
  aiBusyBlockId,
  pendingDiff,
  onApplyDiff,
  forkedFromAuthor,
  readOnly = false,
  onOpenVisualForBlock,
  onDetachBlockImage,
}) => {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [dragIdx, setDragIdx] = useState<number | null>(null);
  const [overIdx, setOverIdx] = useState<number | null>(null);
  const [openAiId, setOpenAiId] = useState<string | null>(null);
  const [aiInput, setAiInput] = useState('');
  const [slashBlockId, setSlashBlockId] = useState<string | null>(null);

  useEffect(() => {
    if (!slashBlockId) return;
    const onDown = (e: MouseEvent) => {
      if (!(e.target as HTMLElement | null)?.closest('[data-slash-menu="true"]')) {
        setSlashBlockId(null);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        setSlashBlockId(null);
      }
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [slashBlockId]);

  const totalMin = blocks.reduce((acc, b) => acc + (b.minutes || 0), 0);
  // Calm Korean pulpit/lecture speaking cadence (~330 non-whitespace chars/min, excluding private_note)
  const spokenChars = blocks
    .filter((b) => b.type !== 'private_note' && !b.private)
    .reduce((acc, b) => acc + `${b.title || ''} ${b.quote || ''} ${b.body || ''}`.replace(/\s+/g, '').length, 0);
  const estSpeechMin = Math.max(0, +(spokenChars / 330).toFixed(1));
  const speechDiffRatio = targetMinutes > 0 ? Math.abs(estSpeechMin - targetMinutes) / targetMinutes : 0;
  const pct = Math.min(100, Math.round((totalMin / Math.max(1, targetMinutes)) * 100));
  const sm = STATUS_META[status] || STATUS_META.draft;

  const handleDragOverList = (e: React.DragEvent) => {
    e.preventDefault();
    const box = scrollRef.current;
    if (!box) return;
    const rect = box.getBoundingClientRect();
    const edge = 56;
    if (e.clientY < rect.top + edge) box.scrollTop -= 12;
    else if (e.clientY > rect.bottom - edge) box.scrollTop += 12;
  };

  return (
    <div
      ref={scrollRef}
      onDragOver={handleDragOverList}
      className="h-full min-w-0 flex-1 overflow-y-auto bg-lx-subtle px-7 py-6 pb-24"
    >
      <div className="mx-auto max-w-[780px]">
        {/* Header */}
        <div className="mb-5 border-b border-lx-border pb-4 dark:border-white/10">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={readOnly}
              onClick={() => { if (!readOnly) onCycleStatus(); }}
              title={readOnly ? '읽기 전용 공유 강의안' : '클릭하여 진행 상태 전환'}
              className={`rounded-full border px-2.5 py-0.5 text-[11.5px] font-semibold transition hover:opacity-85 disabled:cursor-default ${sm.cls}`}
            >
              {sm.label}
            </button>
            <div className="flex items-center gap-2 text-[11.5px] text-lx-muted">
              <span className="tabular-nums-safe">
                배정 <strong className={totalMin > targetMinutes ? 'text-lx-danger-ink' : 'text-lx-ink'}>{totalMin}분</strong> / 목표 {targetMinutes}분
              </span>
              {totalMin > targetMinutes && (
                <span className="chip-nowrap rounded-full bg-lx-danger-bg px-1.5 py-0.5 font-mono text-[11.5px] font-semibold text-lx-danger-ink tabular-nums-safe">
                  +{totalMin - targetMinutes}분 초과
                </span>
              )}
              <span className="inline-block h-1.5 w-20 overflow-hidden rounded-full bg-lx-pill">
                <span
                  className={`block h-full rounded-full transition-[width] duration-200 ${
                    totalMin > targetMinutes ? 'bg-lx-danger-ink' : totalMin >= targetMinutes * 0.9 ? 'bg-lx-positive-ink' : 'bg-lx-accent'
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </span>
              {spokenChars > 0 && (
                <span
                  title="공개 블록 기준 한국어 강단 발화 속도(분당 330자) 추정"
                  className={`chip-nowrap rounded-full px-2 py-0.5 font-mono text-[11.5px] font-semibold tabular-nums-safe ${
                    estSpeechMin > targetMinutes * 1.15
                      ? 'bg-lx-danger-bg text-lx-danger-ink'
                      : speechDiffRatio <= 0.15
                        ? 'bg-lx-positive-bg text-lx-positive-ink'
                        : 'bg-lx-pill text-lx-ink-2'
                  }`}
                >
                  발화 약 {estSpeechMin.toFixed(1)}분
                </span>
              )}
            </div>
            {forkedFromAuthor && (
              <span className="rounded bg-lx-rail px-2 py-0.5 text-[11.5px] text-lx-muted">
                원작: {forkedFromAuthor}
              </span>
            )}
          </div>
          <textarea
            rows={1}
            spellCheck={false}
            value={title}
            readOnly={readOnly}
            disabled={readOnly}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                e.preventDefault();
                e.currentTarget.blur();
              }
            }}
            onChange={(e) => {
              if (readOnly) return;
              onTitleChange(e.target.value);
              e.currentTarget.style.height = 'auto';
              e.currentTarget.style.height = `${e.currentTarget.scrollHeight}px`;
            }}
            ref={(el) => {
              if (!el) return;
              el.style.height = 'auto';
              el.style.height = `${el.scrollHeight}px`;
            }}
            placeholder="강의 제목을 입력하세요"
            className="w-full resize-none overflow-hidden rounded bg-transparent px-1 py-0.5 font-serif text-[22px] font-bold leading-[1.35] tracking-[-0.02em] text-lx-ink lx-focus-ring focus:bg-lx-rail disabled:cursor-default"
          />
        </div>

        {/* Blocks */}
        <div className="space-y-2">
          {blocks.map((blk, i) => {
            const meta = BLOCK_TYPE_META[blk.type] || BLOCK_TYPE_META.thesis;
            const isPrivate = blk.type === 'private_note' || blk.private;
            const isFocused = focusedBlockId === blk.id;
            const showDiffHere = pendingDiff && pendingDiff.block_id === blk.id;

            return (
              <div
                key={blk.id}
                onDragEnter={() => {
                  if (!readOnly && dragIdx !== null) setOverIdx(i);
                }}
                onDragOver={(e) => {
                  if (!readOnly && dragIdx !== null) e.preventDefault();
                }}
                onDrop={() => {
                  if (!readOnly && dragIdx !== null && dragIdx !== i) {
                    onReorderBlocks(dragIdx, i);
                  }
                  setDragIdx(null);
                  setOverIdx(null);
                }}
                onClick={() => onFocusBlock(blk.id)}
                onKeyDown={(e) => {
                  if (readOnly || !e.altKey) return;
                  if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    onMoveBlock(blk.id, -1);
                  } else if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    onMoveBlock(blk.id, 1);
                  }
                }}
                className={`group relative rounded-xl border-l-2 py-3 ${readOnly ? 'pl-4' : 'pl-8'} pr-3.5 transition ${
                  isPrivate
                    ? 'border-l-lx-scripture-rule border border-lx-scripture-rule/30 bg-lx-scripture-bg'
                    : isFocused
                      ? 'border-l-lx-accent border border-lx-border-strong bg-lx-elevated shadow-[var(--lx-shadow-xs)]'
                      : 'border-l-transparent border-y border-y-transparent border-r border-r-transparent bg-lx-surface hover:border-y-lx-border hover:bg-lx-hover/40'
                } ${overIdx === i && dragIdx !== null && dragIdx !== i ? 'ring-2 ring-lx-accent/40' : ''}`}
              >
                {/* 6-dot Drag Handle (hidden in readOnly mode) */}
                {!readOnly && (
                  <span
                    draggable
                    onDragStart={(e) => {
                      setDragIdx(i);
                      setOverIdx(i);
                      e.dataTransfer.effectAllowed = 'move';
                      try {
                        e.dataTransfer.setData('text/plain', blk.id);
                      } catch {
                        // ignore browsers restricting setData in synthetic drags
                      }
                    }}
                    onDragEnd={() => {
                      setDragIdx(null);
                      setOverIdx(null);
                    }}
                    onClick={(e) => e.stopPropagation()}
                    className={`absolute left-1.5 top-3.5 cursor-grab text-lx-faint transition active:cursor-grabbing ${
                      isFocused ? 'opacity-100' : 'mac-hover-reveal'
                    }`}
                    title="드래그하여 순서 이동"
                    aria-label="드래그하여 순서 이동"
                  >
                    <GripVertical className="h-4 w-4" />
                  </span>
                )}

                {/* Block Meta + Hover Actions */}
                <div className="mb-1.5 flex flex-wrap items-center justify-between gap-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <select
                      value={blk.type}
                      disabled={readOnly}
                      onChange={(e) => {
                        if (readOnly) return;
                        const nt = e.target.value as LectureBlockType;
                        onUpdateBlock(blk.id, { type: nt, private: nt === 'private_note' });
                      }}
                      onClick={(e) => e.stopPropagation()}
                      className={`chip-nowrap shrink-0 rounded-md border px-1.5 py-0.5 text-[11.5px] font-semibold lx-focus-ring disabled:cursor-default ${
                        isPrivate
                          ? 'border-lx-scripture-rule/50 bg-lx-scripture-bg text-lx-scripture-ink'
                          : 'border-lx-border bg-lx-rail text-lx-ink-2'
                      }`}
                    >
                      {BLOCK_TYPE_ORDER.map((bt) => (
                        <option key={bt} value={bt}>
                          {BLOCK_TYPE_META[bt].label}
                        </option>
                      ))}
                    </select>
                    <span className="inline-flex items-center rounded-md bg-lx-rail px-1 py-0.5">
                      <input
                        type="number"
                        min={0}
                        max={180}
                        readOnly={readOnly}
                        disabled={readOnly}
                        value={blk.minutes}
                        aria-label="블록 배정 시간(분)"
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => {
                          if (readOnly) return;
                          onUpdateBlock(blk.id, { minutes: Math.max(0, Number(e.target.value) || 0) });
                        }}
                        className="w-8 bg-transparent text-right font-mono text-[11.5px] font-semibold tabular-nums-safe text-lx-ink-2 lx-focus-ring disabled:cursor-default"
                      />
                      <span className="pr-0.5 text-[11.5px] text-lx-muted">분</span>
                    </span>
                    <span className="text-[11.5px] text-lx-faint">· {ORIGIN_LABEL[blk.origin] || '편집'}</span>
                    {isPrivate && (
                      <span className="inline-flex items-center gap-0.5 rounded bg-lx-warn-bg px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-warn-ink">
                        <Lock className="h-2.5 w-2.5" /> 학습지·PPT·공유 제외
                      </span>
                    )}
                  </div>

                  {/* Hover-only Row Actions (hidden in readOnly mode) */}
                  {!readOnly && (
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className={`flex items-center gap-1 transition ${
                      isFocused || openAiId === blk.id ? 'opacity-100' : 'mac-hover-reveal'
                    }`}
                  >
                    <button
                      type="button"
                      disabled={readOnly || i === 0}
                      onClick={() => onMoveBlock(blk.id, -1)}
                      className="rounded border border-lx-border bg-lx-surface p-1 text-lx-muted hover:bg-lx-hover disabled:opacity-30"
                      title="위로 이동"
                    >
                      <ArrowUp className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      disabled={readOnly || i === blocks.length - 1}
                      onClick={() => onMoveBlock(blk.id, 1)}
                      className="rounded border border-lx-border bg-lx-surface p-1 text-lx-muted hover:bg-lx-hover disabled:opacity-30"
                      title="아래로 이동"
                    >
                      <ArrowDown className="h-3 w-3" />
                    </button>
                    {!isPrivate && !readOnly && (
                      <button
                        type="button"
                        onClick={() => onUpdateBlock(blk.id, { locked_by_human: !blk.locked_by_human })}
                        className={`rounded border p-1 transition ${
                          blk.locked_by_human
                            ? 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-600/40 dark:bg-amber-950/30 dark:text-amber-300'
                            : 'border-lx-border bg-lx-surface text-lx-muted hover:bg-lx-hover'
                        }`}
                        title={blk.locked_by_human ? '잠금 해제 (밀도 변환 대상에 포함)' : '잠금 (밀도 변환 시 보호)'}
                      >
                        {blk.locked_by_human ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
                      </button>
                    )}
                    {!isPrivate && onOpenVisualForBlock && !readOnly && (
                      <button
                        type="button"
                        onClick={() => onOpenVisualForBlock(blk.id)}
                        className="chip-nowrap shrink-0 inline-flex items-center gap-1 rounded border border-lx-border bg-lx-surface px-2 py-0.5 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover"
                        title="이 블록에 이미지·카드뉴스 만들기/삽입"
                      >
                        <ImageIcon className="h-3 w-3 shrink-0" /> 이미지
                      </button>
                    )}
                    {!isPrivate && !readOnly && (
                      <button
                        type="button"
                        onClick={() => setOpenAiId((cur) => (cur === blk.id ? null : blk.id))}
                        className="chip-nowrap shrink-0 inline-flex items-center gap-1 rounded border border-lx-accent-border bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent hover:opacity-90"
                      >
                        <Feather className="h-3 w-3 shrink-0" /> AI 다듬기
                      </button>
                    )}
                    {!readOnly && (
                      <button
                        type="button"
                        onClick={() => onDeleteBlock(blk.id)}
                        className="rounded border border-lx-border bg-lx-surface p-1 text-lx-faint hover:border-lx-danger-ink/40 hover:text-lx-danger-ink"
                        title="블록 삭제"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                  )}
                </div>

                {/* Editable Title */}
                <input
                  type="text"
                  readOnly={readOnly}
                  disabled={readOnly}
                  value={blk.title}
                  onChange={(e) => {
                    if (readOnly) return;
                    onUpdateBlock(blk.id, {
                      title: e.target.value,
                      origin: blk.origin === 'ai_draft' ? 'human_edited' : blk.origin,
                      locked_by_human: true,
                    });
                  }}
                  placeholder={`${meta.label} 제목...`}
                  className="mb-1 w-full rounded bg-transparent px-1 py-0.5 text-[15px] font-bold text-lx-ink lx-focus-ring focus:bg-lx-subtle disabled:cursor-default"
                />

                {/* Verified Quote / Scripture Box (2-track editorial distinction, inline editable) */}
                {(blk.quote || blk.type === 'quote' || blk.type === 'scripture') && (
                  <div
                    className={`mb-2 px-3.5 py-2 font-serif text-[13.5px] leading-[1.8] ${
                      blk.type === 'scripture'
                        ? 'lx-scripture-callout text-lx-ink'
                        : 'lx-legal-callout text-lx-ink-2'
                    }`}
                  >
                    <textarea
                      rows={Math.max(1, Math.min(8, Math.ceil((blk.quote || '').length / 54) + (blk.quote || '').split('\n').length - 1))}
                      value={blk.quote || ''}
                      readOnly={readOnly}
                      onChange={(e) =>
                        onUpdateBlock(blk.id, {
                          quote: e.target.value,
                          origin: blk.origin === 'ai_draft' ? 'human_edited' : blk.origin,
                        })
                      }
                      placeholder="핵심 원문 인용구 또는 성경 본문 (선택)"
                      className="w-full resize-none bg-transparent lx-focus-ring"
                    />
                  </div>
                )}

                {/* Attached Visual Asset (embedded in PPTX / DOCX / HTML exports) */}
                {blk.image_url && (
                  <div className="mb-2 overflow-hidden rounded-lg border border-lx-border bg-lx-rail p-2">
                    <div className="relative flex justify-center">
                      <AuthImg
                        src={blk.image_url}
                        alt={blk.image_caption || blk.title || '삽입 이미지'}
                        fallbackClassName="min-h-[160px] w-full"
                        className="max-h-64 rounded object-contain"
                        loading="lazy"
                      />
                      {!readOnly && onDetachBlockImage && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onDetachBlockImage(blk.id);
                          }}
                          title="이미지 연결 해제"
                          className="absolute right-1 top-1 rounded-full bg-black/60 p-1 text-white hover:bg-black/80"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                    <input
                      type="text"
                      readOnly={readOnly}
                      value={blk.image_caption || ''}
                      onClick={(e) => e.stopPropagation()}
                      onChange={(e) => onUpdateBlock(blk.id, { image_caption: e.target.value })}
                      placeholder="이미지 설명(캡션) 입력 · PPT/DOCX/인쇄물에 함께 표시됩니다"
                      className="mt-1.5 w-full rounded bg-transparent px-1.5 py-0.5 text-center text-[11.5px] text-lx-muted lx-focus-ring focus:bg-lx-elevated"
                    />
                  </div>
                )}

                {/* Editable Body with auto-sizing height & "/" quick-insert menu */}
                <div className="relative">
                  <textarea
                    value={blk.body}
                    readOnly={readOnly}
                    rows={Math.max(2, Math.min(14, (blk.body || '').split('\n').length + Math.ceil((blk.body || '').length / 56)))}
                    onInput={(e) => {
                      const el = e.currentTarget;
                      el.style.height = 'auto';
                      el.style.height = `${Math.max(52, el.scrollHeight)}px`;
                    }}
                    onChange={(e) => {
                      const val = e.target.value;
                      if (!readOnly && (val === '/' || val.endsWith('\n/'))) {
                        setSlashBlockId(blk.id);
                      } else if (slashBlockId === blk.id) {
                        setSlashBlockId(null);
                      }
                      onUpdateBlock(blk.id, {
                        body: val,
                        origin: blk.origin === 'ai_draft' ? 'human_edited' : blk.origin,
                        locked_by_human: true,
                      });
                    }}
                    placeholder={meta.placeholder + ' (빈 줄에 / 입력 시 빠른 삽입)'}
                    className="w-full resize-none rounded bg-transparent px-1 py-1 text-[13.5px] leading-[1.7] text-lx-ink lx-focus-ring focus:bg-lx-subtle text-lx-ink focus:bg-lx-subtle"
                  />
                  {slashBlockId === blk.id && (
                    <div
                      data-slash-menu="true"
                      className="absolute left-1 top-8 z-20 w-52 rounded-[8px] border border-lx-border bg-lx-elevated p-1 shadow-lg"
                    >
                      <div className="px-2 py-1 text-[11.5px] font-semibold text-lx-faint">블록 빠른 삽입</div>
                      {BLOCK_TYPE_ORDER.map((bt) => (
                        <button
                          key={bt}
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            const stripped = blk.body.endsWith('\n/')
                              ? blk.body.slice(0, -2)
                              : blk.body === '/'
                                ? ''
                                : blk.body;
                            onUpdateBlock(blk.id, { body: stripped });
                            onInsertBlockAfter(blk.id, bt);
                            setSlashBlockId(null);
                          }}
                          className="flex w-full items-center justify-between rounded px-2 py-1 text-left text-[12px] hover:bg-lx-hover dark:hover:bg-white/8"
                        >
                          <span>{BLOCK_TYPE_META[bt].label}</span>
                          <span className="text-[11.5px] text-lx-faint">{BLOCK_TYPE_META[bt].short}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {/* Citations */}
                {blk.citations && blk.citations.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5" onClick={(e) => e.stopPropagation()}>
                    {blk.citations.map((c, ci) => (
                      <button
                        key={`${c.doc_id}-${c.page}-${ci}`}
                        type="button"
                        onClick={() => onJumpToCitation(c.doc_id, c.page, c.excerpt || blk.quote)}
                        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11.5px] font-semibold transition hover:-translate-y-0.5 ${
                          c.verified
                            ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                            : 'border-lx-border bg-lx-subtle text-lx-muted dark:border-white/12 bg-lx-rail'
                        }`}
                        title={c.verified ? '실제 원문 검증됨 · 클릭 시 해당 쪽 이동' : '참고 쪽수 · 클릭 시 이동'}
                      >
                        <BookOpen className="h-3 w-3" />
                        {c.book_title || '원문'} p.{c.page}
                        {c.verified && <span className="text-[11.5px]">✓</span>}
                      </button>
                    ))}
                  </div>
                )}

                {/* Inline AI Popover */}
                {openAiId === blk.id && (
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="mt-3 rounded-[8px] border border-lx-border bg-lx-subtle p-3"
                  >
                    <div className="mb-2 flex items-center justify-between text-[12px] font-bold">
                      <span className="flex items-center gap-1 text-lx-accent">
                        <Feather className="h-3.5 w-3.5" /> 이 블록 AI 공동 집필
                      </span>
                      <button
                        type="button"
                        onClick={() => setOpenAiId(null)}
                        className="text-[11.5px] text-lx-muted hover:text-lx-ink"
                      >
                        닫기
                      </button>
                    </div>
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {(
                        [
                          ['deepen_source', '+ 원문 근거 보강'],
                          ['pulpit_tone', '구어체 강단 톤'],
                          ['add_questions', '+ 토의 질문 2개'],
                          ['condense', '간결하게 압축'],
                        ] as const
                      ).map(([act, lbl]) => (
                        <button
                          key={act}
                          type="button"
                          disabled={aiBusyBlockId === blk.id}
                          onClick={() => {
                            onTriggerBlockAi(blk.id, act);
                            setOpenAiId(null);
                          }}
                          className="rounded-full border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-medium text-lx-ink hover:border-lx-accent hover:text-lx-accent"
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>
                    <div className="flex gap-1.5">
                      <input
                        type="text"
                        value={aiInput}
                        onChange={(e) => setAiInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && aiInput.trim() && aiBusyBlockId !== blk.id) {
                            if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                            onTriggerBlockAi(blk.id, 'custom', aiInput.trim());
                            setAiInput('');
                            setOpenAiId(null);
                          }
                        }}
                        placeholder="예: 원문 p.11~14 반영해서 직분자 예화 1개 추가해 줘"
                        className="h-8 flex-1 rounded-[6px] border border-lx-border bg-lx-surface px-2.5 text-[12px] lx-focus-ring"
                      />
                      <button
                        type="button"
                        disabled={aiBusyBlockId === blk.id || !aiInput.trim()}
                        onClick={() => {
                          onTriggerBlockAi(blk.id, 'custom', aiInput.trim());
                          setAiInput('');
                          setOpenAiId(null);
                        }}
                        className="rounded-[6px] bg-lx-ink px-3 text-[12px] font-semibold text-lx-surface disabled:opacity-40"
                      >
                        제안 받기
                      </button>
                    </div>
                  </div>
                )}

                {aiBusyBlockId === blk.id && (
                  <div className="mt-2 inline-flex items-center gap-1.5 text-[11.5px] text-lx-accent">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" /> AI가 해당 블록 제안을 작성 중입니다...
                  </div>
                )}

                {/* Non-destructive Inline AI Diff Comparison Card */}
                {showDiffHere && pendingDiff && (
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="mt-3 rounded-[8px] border border-lx-accent-border bg-lx-accent-soft p-3"
                  >
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-[11.5px] font-bold text-lx-accent">
                        AI 제안 비교 · {pendingDiff.summary}
                      </span>
                      <span className="text-[11.5px] text-lx-muted">{pendingDiff.ai_engine}</span>
                    </div>
                    <div className="grid gap-2 md:grid-cols-2">
                      <div className="rounded bg-lx-subtle p-2 text-[12px] text-lx-muted">
                        <div className="mb-1 text-[11.5px] font-bold">기존 내용</div>
                        <div className="whitespace-pre-wrap">{pendingDiff.original_body || '(비어 있음)'}</div>
                      </div>
                      <div className="rounded border border-lx-accent-border bg-lx-elevated p-2 text-[12px] text-lx-ink">
                        <div className="mb-1 text-[11.5px] font-bold text-lx-accent">AI 새 제안</div>
                        <div className="whitespace-pre-wrap">{pendingDiff.proposed_body}</div>
                      </div>
                    </div>
                    <div className="mt-2.5 flex justify-end gap-1.5">
                      <button
                        type="button"
                        onClick={() => onApplyDiff('cancel')}
                        className="rounded-[6px] border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover"
                      >
                        취소
                      </button>
                      <button
                        type="button"
                        onClick={() => onApplyDiff('append')}
                        className="rounded-[6px] border border-lx-accent bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-accent-soft"
                      >
                        아래에 덧붙이기
                      </button>
                      <button
                        type="button"
                        onClick={() => onApplyDiff('replace')}
                        className="rounded-[6px] bg-lx-ink px-3 py-1 text-[11.5px] font-semibold text-lx-surface hover:opacity-90"
                      >
                        교체 적용
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Add Block Bar (hidden in readOnly mode) */}
        {!readOnly && (
        <div className="mt-4 flex flex-wrap items-center justify-center gap-1.5 rounded-[10px] border border-dashed border-lx-border-strong p-2.5 dark:border-white/12">
          <span className="mr-1 inline-flex items-center gap-1 text-[11.5px] font-medium text-lx-muted">
            <Plus className="h-3.5 w-3.5" /> 블록 추가:
          </span>
          {BLOCK_TYPE_ORDER.map((bt) => (
            <button
              key={bt}
              type="button"
              onClick={() => onInsertBlockAfter(blocks[blocks.length - 1]?.id || null, bt)}
              className={`rounded-[5px] px-2 py-1 text-[11.5px] font-medium transition ${
                bt === 'private_note'
                  ? 'bg-lx-warn-bg text-lx-warn-ink hover:opacity-90'
                  : 'bg-lx-rail text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink'
              }`}
            >
              {BLOCK_TYPE_META[bt].label}
            </button>
          ))}
        </div>
        )}
      </div>
    </div>
  );
};
