import React, { useEffect, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Copy,
  Edit3,
  Loader2,
  Plus,
  Save,
  Trash2,
} from 'lucide-react';

const ALL_LAYOUTS = [
  { id: 'cover', label: '표지' },
  { id: 'hero_metric', label: '핵심 수치' },
  { id: 'stat_trio', label: '3대 지표' },
  { id: 'image_spotlight', label: '비주얼 스포트' },
  { id: 'asymmetric_split', label: '비대칭 요약' },
  { id: 'pull_quote', label: '원문 인용' },
  { id: 'comparison_matrix', label: '비교표' },
  { id: 'process_rail', label: '절차 레일' },
  { id: 'visual_bar_chart', label: '막대 차트' },
  { id: 'donut_composition', label: '원형 비중' },
  { id: 'hierarchy_tree', label: '위계도' },
  { id: 'quadrant_matrix', label: '사분면' },
  { id: 'decision_flow', label: '판단 흐름' },
  { id: 'contrast_duet', label: '양면 대조' },
  { id: 'section_breather', label: '섹션 구분' },
  { id: 'closing_thesis', label: '마무리' },
] as const;

interface Props {
  editing: boolean;
  onToggleEdit: () => void;
  slideIndex: number;
  slideCount: number;
  slide: Record<string, unknown>;
  saving: boolean;
  dirty: boolean;
  savedMsg: string | null;
  onUpdateSlide: (patch: Record<string, unknown>) => void;
  onMoveSlide: (dir: -1 | 1) => void;
  onDuplicateSlide: () => void;
  onAddSlide: () => void;
  onDeleteSlide: () => void;
  onSave: () => void;
}

export const SlideInlineEditorBar: React.FC<Props> = ({
  editing,
  onToggleEdit,
  slideIndex,
  slideCount,
  slide,
  saving,
  dirty,
  savedMsg,
  onUpdateSlide,
  onMoveSlide,
  onDuplicateSlide,
  onAddSlide,
  onDeleteSlide,
  onSave,
}) => {
  const bullets = Array.isArray(slide.bullets) ? (slide.bullets as string[]) : [];
  const bulletsJoined = bullets.join('\n');
  const [bulletsDraft, setBulletsDraft] = useState(bulletsJoined);

  useEffect(() => {
    setBulletsDraft(bulletsJoined);
  }, [slideIndex, bulletsJoined]);

  return (
    <div className="space-y-2.5">
      {/* Compact Slide Action Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-3 py-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={onToggleEdit}
            className={`lx-focus-ring inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11.5px] font-semibold transition ${
              editing
                ? 'border-lx-accent bg-lx-accent-soft text-lx-accent'
                : 'border-lx-border bg-lx-elevated text-lx-ink hover:bg-lx-hover'
            }`}
          >
            <Edit3 className="h-3.5 w-3.5" />
            <span>{editing ? '편집 닫기' : '편집'}</span>
          </button>
          <button
            type="button"
            disabled={slideIndex <= 0}
            onClick={() => onMoveSlide(-1)}
            title="앞으로 이동"
            aria-label="슬라이드 앞으로 이동"
            className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-1.5 text-lx-ink hover:bg-lx-hover disabled:opacity-40"
          >
            <ArrowUp className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={slideIndex >= slideCount - 1}
            onClick={() => onMoveSlide(1)}
            title="뒤로 이동"
            aria-label="슬라이드 뒤로 이동"
            className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-1.5 text-lx-ink hover:bg-lx-hover disabled:opacity-40"
          >
            <ArrowDown className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onDuplicateSlide}
            title="복제"
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2 py-1 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover"
          >
            <Copy className="h-3 w-3" />
            <span>복제</span>
          </button>
          <button
            type="button"
            onClick={onAddSlide}
            title="새 슬라이드 추가"
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2 py-1 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover"
          >
            <Plus className="h-3 w-3" />
            <span>추가</span>
          </button>
          <button
            type="button"
            disabled={slideCount <= 1}
            onClick={onDeleteSlide}
            title="삭제"
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2 py-1 text-[11.5px] font-medium text-lx-danger-ink hover:bg-lx-danger-bg disabled:opacity-40"
          >
            <Trash2 className="h-3 w-3" />
            <span>삭제</span>
          </button>
        </div>

        <div className="flex items-center gap-2">
          {savedMsg && (
            <span className="text-[11.5px] font-semibold text-lx-positive-ink">{savedMsg}</span>
          )}
          <button
            type="button"
            disabled={saving || !dirty}
            onClick={onSave}
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3 py-1 text-[11.5px] font-semibold text-lx-accent-ink transition hover:opacity-90 disabled:opacity-50"
          >
            {saving ? <Loader2 className="h-3.5 w-3.5 animate-pulse" /> : <Save className="h-3.5 w-3.5" />}
            <span>저장</span>
          </button>
        </div>
      </div>

      {/* Inline Editor Drawer */}
      {editing && (
        <div className="grid grid-cols-1 gap-3 rounded-2xl border border-lx-accent-border bg-lx-elevated p-4 sm:grid-cols-2">
          <label className="space-y-1 sm:col-span-2">
            <span className="text-[11.5px] font-semibold text-lx-muted">제목</span>
            <input
              type="text"
              value={String(slide.title || '')}
              onChange={(e) => onUpdateSlide({ title: e.target.value })}
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[13px] text-lx-ink"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11.5px] font-semibold text-lx-muted">레이아웃</span>
            <select
              value={String(slide.layout || 'asymmetric_split')}
              onChange={(e) => onUpdateSlide({ layout: e.target.value })}
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[12.5px] text-lx-ink"
            >
              {ALL_LAYOUTS.map((lt) => (
                <option key={lt.id} value={lt.id}>
                  {lt.label}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11.5px] font-semibold text-lx-muted">핵심 리드</span>
            <input
              type="text"
              value={String(slide.lead || '')}
              onChange={(e) => onUpdateSlide({ lead: e.target.value })}
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[12.5px] text-lx-ink"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11.5px] font-semibold text-lx-muted">본문 요점 (줄바꿈 구분)</span>
            <textarea
              rows={3}
              value={bulletsDraft}
              onChange={(e) => {
                const raw = e.target.value;
                setBulletsDraft(raw);
                onUpdateSlide({ bullets: raw.split('\n') });
              }}
              onBlur={() => {
                const cleaned = bulletsDraft.split('\n').map((s) => s.trim()).filter(Boolean);
                setBulletsDraft(cleaned.join('\n'));
                onUpdateSlide({ bullets: cleaned });
              }}
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[12.5px] leading-relaxed text-lx-ink"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11.5px] font-semibold text-lx-muted">발표자 노트</span>
            <textarea
              rows={3}
              value={String(slide.speaker_notes || '')}
              onChange={(e) => onUpdateSlide({ speaker_notes: e.target.value })}
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[12.5px] leading-relaxed text-lx-ink"
            />
          </label>
        </div>
      )}
    </div>
  );
};
