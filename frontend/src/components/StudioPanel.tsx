import React, { memo, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Clock,
  FileBarChart2,
  FileText,
  GraduationCap,
  Headphones,
  HelpCircle,
  Layers,
  Loader2,
  Network,
  Pin,
  PinOff,
  Presentation,
  Scale,
  Table2,
  Trash2,
} from 'lucide-react';
import { api } from '../api';
import type {
  StudioArtifactDetail,
  StudioArtifactSummary,
  StudioArtifactType,
  StudioGenerateOptions,
} from '../types';
import { ArtifactTypeFilterDropdown } from './studio/ArtifactTypeFilterDropdown';
import { StudioArtifactViewerModal } from './StudioArtifactViewerModal';
import { StudioCustomizeModal } from './StudioCustomizeModal';
import { LxEmptyState } from './ui/LxPrimitives';

interface Props {
  notebookId: string;
  selectedDocIds: string[];
  totalDocCount: number;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onAskInChat: (query: string) => void;
}

const STUDIO_CARDS: Array<{
  type: StudioArtifactType;
  label: string;
  badge: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
}> = [
  { type: 'briefing', label: '브리핑', badge: '위계', icon: FileText },
  { type: 'faq', label: 'FAQ', badge: '10선', icon: HelpCircle },
  { type: 'study_guide', label: '퀴즈', badge: '학습', icon: GraduationCap },
  { type: 'timeline', label: '타임라인', badge: '기한', icon: Clock },
  { type: 'matrix', label: '비교표', badge: 'XLSX', icon: Table2 },
  { type: 'audio_overview', label: '오디오', badge: '2인', icon: Headphones },
  { type: 'mindmap', label: '마인드맵', badge: 'SVG', icon: Network },
  { type: 'visual_deck', label: '슬라이드', badge: 'PPTX', icon: Presentation },
  { type: 'governance_brief', label: '당회보고', badge: '전용', icon: Scale },
];

const CARD_LABEL_MAP = Object.fromEntries(STUDIO_CARDS.map((c) => [c.type, c.label]));
const CARD_ICON_MAP = Object.fromEntries(
  STUDIO_CARDS.map((c) => [c.type, c.icon])
) as Record<string, React.ComponentType<{ className?: string; strokeWidth?: number }>>;

export const StudioPanel: React.FC<Props> = memo(({
  notebookId,
  selectedDocIds,
  totalDocCount,
  onOpenViewer,
  onAskInChat,
}) => {
  const [topic, setTopic] = useState('');
  const [items, setItems] = useState<StudioArtifactSummary[]>([]);
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [generatingType, setGeneratingType] = useState<string>('');
  const [batchBusy, setBatchBusy] = useState(false);
  const [activeArtifact, setActiveArtifact] = useState<StudioArtifactDetail | null>(null);
  const [customizeType, setCustomizeType] = useState<StudioArtifactType | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string>('');
  const [notice, setNotice] = useState<{ text: string; tone: 'info' | 'error' } | null>(null);
  const [generateError, setGenerateError] = useState('');

  const loadList = useCallback(async () => {
    if (!notebookId) return;
    try {
      const res = await api.listStudioArtifacts(notebookId);
      setItems(res.items || []);
    } catch (err) {
      setNotice({
        text: err instanceof Error ? err.message : '생성된 자료 목록을 불러오지 못했습니다.',
        tone: 'error',
      });
    }
  }, [notebookId]);

  useEffect(() => {
    setTypeFilter('all');
    setConfirmDeleteId('');
    setNotice(null);
    setGenerateError('');
    setTopic('');
    setActiveArtifact(null);
    setCustomizeType(null);
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (!confirmDeleteId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setConfirmDeleteId('');
    };
    const onDown = (e: MouseEvent) => {
      const el = e.target as HTMLElement | null;
      if (!el?.closest('[data-studio-del-confirm="true"]')) setConfirmDeleteId('');
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('mousedown', onDown);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('mousedown', onDown);
    };
  }, [confirmDeleteId]);

  useEffect(() => {
    if (typeFilter !== 'all' && items.length > 0 && !items.some((it) => it.artifact_type === typeFilter)) {
      setTypeFilter('all');
    }
  }, [items, typeFilter]);

  const filteredItems = useMemo(
    () => (typeFilter === 'all' ? items : items.filter((it) => it.artifact_type === typeFilter)),
    [items, typeFilter]
  );

  const handleGenerate = async (
    atype: StudioArtifactType,
    docIds?: string[],
    options?: StudioGenerateOptions
  ) => {
    const ids = docIds && docIds.length > 0 ? docIds : selectedDocIds;
    if (ids.length === 0 || generatingType || batchBusy) return;
    setGeneratingType(atype);
    setNotice(null);
    setGenerateError('');
    try {
      const res = await api.generateStudioArtifact({
        notebook_id: notebookId,
        artifact_type: atype,
        doc_ids: ids,
        topic: (options?.focus_prompt || topic).trim(),
        use_ai: Boolean(options?.use_ai),
        options: options || {},
      });
      setCustomizeType(null);
      setActiveArtifact(res.artifact);
      await loadList();
    } catch (err) {
      const msg = err instanceof Error ? err.message : '자료 생성 실패';
      setGenerateError(msg);
      setNotice({ text: msg, tone: 'error' });
    } finally {
      setGeneratingType('');
    }
  };

  const handleBatchPack = async () => {
    if (selectedDocIds.length === 0 || generatingType || batchBusy) return;
    setBatchBusy(true);
    setNotice(null);
    try {
      const res = await api.generateStudioBatch({
        notebook_id: notebookId,
        artifact_types: ['briefing', 'faq', 'audio_overview', 'mindmap'],
        doc_ids: selectedDocIds,
        topic: topic.trim(),
      });
      await loadList();
      if (res.artifacts?.length) {
        setActiveArtifact(res.artifacts[0]);
        setNotice({ text: `4종 종합 팩(${res.artifacts.length}건)이 즉시 생성되었습니다.`, tone: 'info' });
      }
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : '팩 생성 실패', tone: 'error' });
    } finally {
      setBatchBusy(false);
    }
  };

  const handleOpenItem = async (id: string) => {
    try {
      const res = await api.getStudioArtifact(id);
      setActiveArtifact(res.artifact);
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : '자료를 불러오지 못했습니다.', tone: 'error' });
    }
  };

  const handleTogglePin = async (item: StudioArtifactSummary) => {
    try {
      await api.updateStudioArtifact(item.id, { pinned: !item.pinned });
      await loadList();
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : '고정 상태 변경 실패', tone: 'error' });
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteStudioArtifact(id);
      setConfirmDeleteId('');
      await loadList();
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : '자료 삭제 실패', tone: 'error' });
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col bg-lx-rail">
      <div className="space-y-2.5 border-b border-lx-border px-3.5 py-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <h2 className="text-[12px] font-semibold tracking-tight text-lx-ink">스튜디오</h2>
            <span className="chip-nowrap rounded-full bg-lx-accent-soft px-1.5 py-0.5 font-mono text-[11.5px] font-semibold text-lx-accent tabular-nums-safe">
              9종
            </span>
          </div>
          <span className="font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
            {selectedDocIds.length}/{totalDocCount}권
          </span>
        </div>

        <input
          type="text"
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="주제 집중 (선택: 장로 임직, 휴가...)"
          aria-label="스튜디오 주제 집중 키워드"
          className="w-full rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] text-lx-ink placeholder:text-lx-faint transition focus:border-lx-accent-border lx-focus-ring"
        />

        {selectedDocIds.length === 0 && (
          <p className="rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[11.5px] text-lx-muted">
            좌측 [자료·대화]에서 문서를 1권 이상 체크하면 생성할 수 있습니다.
          </p>
        )}

        {/* 3x3 Clean One-Click Studio Grid */}
        <div className="grid grid-cols-3 gap-1.5">
          {STUDIO_CARDS.map(({ type, label, badge, icon: Icon }) => {
            const busy = generatingType === type;
            return (
              <button
                key={type}
                type="button"
                title={
                  selectedDocIds.length === 0
                    ? '좌측에서 문서를 1권 이상 선택해 주세요'
                    : badge
                      ? `${label} (${badge})`
                      : label
                }
                disabled={selectedDocIds.length === 0 || Boolean(generatingType) || batchBusy}
                onClick={() => {
                  setGenerateError('');
                  setCustomizeType(type);
                }}
                className="lx-focus-ring group flex flex-col items-center justify-center gap-1.5 rounded-xl border border-lx-border bg-lx-elevated px-2 py-2.5 text-center transition hover:border-lx-accent-border hover:bg-lx-accent-soft/40 disabled:opacity-45"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin text-lx-accent" />
                ) : (
                  <Icon className="h-4 w-4 text-lx-accent" strokeWidth={1.75} />
                )}
                <span className="truncate text-[11.5px] font-semibold text-lx-ink">
                  {label}
                </span>
              </button>
            );
          })}
        </div>

        <button
          type="button"
          disabled={selectedDocIds.length === 0 || Boolean(generatingType) || batchBusy}
          onClick={() => void handleBatchPack()}
          className="chip-nowrap flex w-full items-center justify-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink transition hover:opacity-90 disabled:opacity-45"
        >
          {batchBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Layers className="h-3.5 w-3.5" />}
          <span>{batchBusy ? '4종 팩 생성 중...' : '1클릭 4종 종합 팩 생성'}</span>
        </button>

        {notice && (
          <div
            className={`flex items-start justify-between gap-2 rounded-lg px-2.5 py-1.5 text-[11.5px] font-medium ${
              notice.tone === 'error'
                ? 'bg-lx-danger-bg text-lx-danger-ink'
                : 'bg-lx-accent-soft text-lx-accent'
            }`}
          >
            <span className="min-w-0 flex-1">{notice.text}</span>
            <button
              type="button"
              onClick={() => setNotice(null)}
              aria-label="알림 닫기"
              className="shrink-0 opacity-75 hover:opacity-100"
            >
              ×
            </button>
          </div>
        )}
      </div>

      {/* Saved Studio Artifacts Header (outside scroll container so dropdown never clips) */}
      <div className="flex shrink-0 items-center justify-between gap-2 px-3.5 pt-2.5 pb-1">
        <span className="text-[11.5px] font-semibold text-lx-muted">
          {typeFilter === 'all'
            ? `생성된 자료 (${items.length})`
            : `생성된 자료 (${filteredItems.length} / ${items.length})`}
        </span>
        <ArtifactTypeFilterDropdown
          value={typeFilter}
          onChange={setTypeFilter}
          items={items}
          catalog={STUDIO_CARDS}
        />
      </div>

      {/* Saved Studio Artifacts List */}
      <div className="flex-1 overflow-y-auto px-2 pb-2">
        {items.length === 0 ? (
          <LxEmptyState
            compact
            icon={FileBarChart2}
            title="아직 생성된 자료가 없습니다"
            hint="위 카드를 누르면 원문 검증 기반으로 1초 내 즉시 생성됩니다."
          />
        ) : (
          <div className="space-y-0.5">
            {filteredItems.map((it) => {
              const ItemIcon = CARD_ICON_MAP[it.artifact_type] || FileBarChart2;
              const typeLabel = CARD_LABEL_MAP[it.artifact_type] || it.artifact_type;
              return (
              <div
                key={it.id}
                className="group rounded-xl border border-transparent px-2 py-2 transition hover:border-lx-border hover:bg-lx-elevated"
              >
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => void handleOpenItem(it.id)}
                    className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                  >
                    <span
                      title={typeLabel}
                      aria-hidden="true"
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-lx-border bg-lx-elevated text-lx-accent transition group-hover:border-lx-accent-border group-hover:bg-lx-accent-soft/60"
                    >
                      <ItemIcon className="h-4 w-4" strokeWidth={1.75} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <p className="truncate text-[12px] font-semibold text-lx-ink">{it.title}</p>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11.5px] text-lx-muted">
                        <span className="font-medium text-lx-accent">{typeLabel}</span>
                        <span>·</span>
                        <span>
                          검증 <span className="font-mono tabular-nums-safe">{it.grounding_score.toFixed(0)}%</span>
                        </span>
                        <span>·</span>
                        <span className="font-mono tabular-nums-safe">{Math.round(it.generation_ms)}ms</span>
                      </div>
                    </span>
                  </button>

                  <div className="flex shrink-0 items-center gap-0.5">
                    <button
                      type="button"
                      onClick={() => void handleTogglePin(it)}
                      aria-label={it.pinned ? '고정 해제' : '상단 고정'}
                      className={`rounded p-1 transition hover:bg-lx-hover ${
                        it.pinned ? 'text-lx-accent' : 'text-lx-faint mac-hover-reveal'
                      }`}
                    >
                      {it.pinned ? <PinOff className="h-3.5 w-3.5" /> : <Pin className="h-3.5 w-3.5" />}
                    </button>
                    {confirmDeleteId === it.id ? (
                      <span data-studio-del-confirm="true" className="inline-flex items-center gap-0.5">
                        <button
                          type="button"
                          onClick={() => void handleDelete(it.id)}
                          className="chip-nowrap rounded bg-lx-danger-bg px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-danger-ink"
                        >
                          삭제확인
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId('')}
                          className="chip-nowrap rounded px-1 py-0.5 text-[11.5px] text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
                        >
                          취소
                        </button>
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(it.id)}
                        aria-label="자료 삭제"
                        className="rounded p-1 text-lx-faint transition hover:bg-lx-danger-bg hover:text-lx-danger-ink mac-hover-reveal"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
              );
            })}
          </div>
        )}
      </div>

      {customizeType && (() => {
        const cardMeta = STUDIO_CARDS.find((c) => c.type === customizeType) || STUDIO_CARDS[0];
        return (
          <StudioCustomizeModal
            open
            notebookId={notebookId}
            artifactType={customizeType}
            artifactLabel={cardMeta.label}
            Icon={cardMeta.icon}
            initialDocIds={selectedDocIds}
            initialTopic={topic}
            busy={generatingType === customizeType}
            error={generateError}
            onClose={() => {
              if (!generatingType) {
                setGenerateError('');
                setCustomizeType(null);
              }
            }}
            onGenerate={(docIds, opts) => void handleGenerate(customizeType, docIds, opts)}
          />
        );
      })()}

      {activeArtifact && (
        <StudioArtifactViewerModal
          artifact={activeArtifact}
          onOpenViewer={onOpenViewer}
          onAskInChat={onAskInChat}
          onClose={() => setActiveArtifact(null)}
        />
      )}
    </div>
  );
});
StudioPanel.displayName = 'StudioPanel';
