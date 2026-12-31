import React, { memo, useCallback, useEffect, useMemo, useState } from 'react';
import {
  BookmarkCheck,
  BookMarked,
  BookOpenCheck,
  CalendarHeart,
  FileBarChart2,
  GraduationCap,
  Headphones,
  Layers,
  MessageSquareQuote,
  Music,
  Pin,
  PinOff,
  Presentation,
  ShieldQuestion,
  Table2,
  Trash2,
  Users,
} from 'lucide-react';
import { api } from '../../api';
import type {
  LectureStudioArtifactType,
  StudioArtifactDetail,
  StudioArtifactSummary,
  StudioGenerateOptions,
} from '../../types';
import { ArtifactTypeFilterDropdown } from '../studio/ArtifactTypeFilterDropdown';
import { StudioArtifactViewerModal } from '../StudioArtifactViewerModal';
import { StudioCustomizeModal } from '../StudioCustomizeModal';
import { LxEmptyState } from '../ui/LxPrimitives';

interface LectureStudioPanelProps {
  planId: string;
  planTitle: string;
  blockCount: number;
  boundDocCount: number;
  boundDocIds: string[];
  onFlushAutosave?: () => Promise<void>;
  onInsertIllustrationBlock?: (title: string, body: string) => void;
  onJumpToCitation: (docId: string, pageNo: number, highlightText?: string) => void;
}

const LECTURE_STUDIO_CARDS: Array<{
  type: LectureStudioArtifactType;
  label: string;
  badge: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
}> = [
  // Row 1: 수강생 · 소그룹 배포
  { type: 'lecture_workbook', label: '워크북', badge: 'A4', icon: BookOpenCheck },
  { type: 'lecture_smallgroup', label: '나눔지', badge: '5단계', icon: Users },
  { type: 'lecture_devotional', label: '5일 묵상', badge: '월~금', icon: CalendarHeart },
  // Row 2: 강단 리서치 · 깊이
  { type: 'lecture_illustration', label: '예화·비유', badge: '대지매칭', icon: MessageSquareQuote },
  { type: 'lecture_qa_prep', label: '예상 Q&A', badge: '반론대비', icon: ShieldQuestion },
  { type: 'lecture_glossary', label: '배경·용어', badge: '원어·배경', icon: BookMarked },
  // Row 3: 예배 · 발표 · 홍보
  { type: 'lecture_liturgy', label: '예배·찬양', badge: '순서지', icon: Music },
  { type: 'lecture_slides', label: '슬라이드', badge: 'PPTX', icon: Presentation },
  { type: 'lecture_cuecard', label: '큐카드·홍보', badge: '특화', icon: BookmarkCheck },
  // Row 4: 복습 · 비교 · 음성
  { type: 'lecture_quiz', label: '퀴즈', badge: '3D', icon: GraduationCap },
  { type: 'lecture_matrix', label: '비교표', badge: 'XLSX', icon: Table2 },
  { type: 'lecture_audio', label: '오디오', badge: '2인', icon: Headphones },
];

const CARD_LABEL_MAP = Object.fromEntries(LECTURE_STUDIO_CARDS.map((c) => [c.type, c.label]));
const CARD_ICON_MAP = Object.fromEntries(
  LECTURE_STUDIO_CARDS.map((c) => [c.type, c.icon])
) as Record<string, React.ComponentType<{ className?: string; strokeWidth?: number }>>;

export const LectureStudioPanel: React.FC<LectureStudioPanelProps> = memo(
  ({
    planId,
    planTitle,
    blockCount,
    boundDocCount,
    boundDocIds,
    onFlushAutosave,
    onInsertIllustrationBlock,
    onJumpToCitation,
  }) => {
    const [topic, setTopic] = useState('');
    const [items, setItems] = useState<StudioArtifactSummary[]>([]);
    const [typeFilter, setTypeFilter] = useState<string>('all');
    const [generatingType, setGeneratingType] = useState<string>('');
    const [batchBusy, setBatchBusy] = useState(false);
    const [activeArtifact, setActiveArtifact] = useState<StudioArtifactDetail | null>(null);
    const [customizeType, setCustomizeType] = useState<LectureStudioArtifactType | null>(null);
    const [confirmDeleteId, setConfirmDeleteId] = useState<string>('');
    const [notice, setNotice] = useState('');

    const loadList = useCallback(async () => {
      if (!planId) return;
      try {
        const res = await api.lectureStudioListArtifacts(planId);
        setItems(res.items || []);
      } catch (err) {
        setNotice(err instanceof Error ? err.message : '생성된 자료 목록을 불러오지 못했습니다.');
      }
    }, [planId]);

    useEffect(() => {
      if (!confirmDeleteId) return;
      const onDown = () => setConfirmDeleteId('');
      const onKey = (e: KeyboardEvent) => {
        if (e.key === 'Escape') setConfirmDeleteId('');
      };
      window.addEventListener('click', onDown);
      window.addEventListener('keydown', onKey);
      return () => {
        window.removeEventListener('click', onDown);
        window.removeEventListener('keydown', onKey);
      };
    }, [confirmDeleteId]);

    useEffect(() => {
      setTopic('');
      setTypeFilter('all');
      setNotice('');
      setActiveArtifact(null);
      setCustomizeType(null);
      setConfirmDeleteId('');
      void loadList();
    }, [planId, loadList]);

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
      atype: LectureStudioArtifactType,
      _docIds?: string[],
      options?: StudioGenerateOptions
    ) => {
      if (!planId || generatingType || batchBusy) return;
      setGeneratingType(atype);
      setNotice('');
      try {
        if (onFlushAutosave) {
          await onFlushAutosave();
        }
        const res = await api.lectureStudioGenerate(planId, {
          artifact_type: atype,
          topic: (options?.focus_prompt || topic).trim(),
          use_ai: Boolean(options?.use_ai),
          options: options || {},
        });
        setCustomizeType(null);
        setActiveArtifact(res.artifact);
        await loadList();
      } catch (err) {
        setNotice(err instanceof Error ? err.message : '강의 자료 생성 실패');
      } finally {
        setGeneratingType('');
      }
    };

    const handleBatchPack = async () => {
      if (!planId || generatingType || batchBusy) return;
      setBatchBusy(true);
      setNotice('');
      try {
        if (onFlushAutosave) {
          await onFlushAutosave();
        }
        const res = await api.lectureStudioGenerateBatch(planId, {
          artifact_types: [
            'lecture_slides',
            'lecture_workbook',
            'lecture_smallgroup',
            'lecture_audio',
          ],
          topic: topic.trim(),
        });
        await loadList();
        if (res.artifacts?.length) {
          setActiveArtifact(res.artifacts[0]);
          setNotice(`강의 4종 팩(${res.artifacts.length}건)을 즉시 생성했습니다.`);
        }
      } catch (err) {
        setNotice(err instanceof Error ? err.message : '강의 팩 생성 실패');
      } finally {
        setBatchBusy(false);
      }
    };

    const handleOpenItem = async (id: string) => {
      try {
        const res = await api.getStudioArtifact(id);
        setActiveArtifact(res.artifact);
      } catch (err) {
        setNotice(err instanceof Error ? err.message : '자료를 불러오지 못했습니다.');
      }
    };

    const handleTogglePin = async (item: StudioArtifactSummary) => {
      try {
        await api.updateStudioArtifact(item.id, { pinned: !item.pinned });
        await loadList();
      } catch (err) {
        setNotice(err instanceof Error ? err.message : '고정 상태를 변경하지 못했습니다.');
      }
    };

    const handleDelete = async (id: string) => {
      try {
        await api.deleteStudioArtifact(id);
        setConfirmDeleteId('');
        await loadList();
      } catch (err) {
        setConfirmDeleteId('');
        setNotice(err instanceof Error ? err.message : '자료를 삭제하지 못했습니다.');
      }
    };

    const canGenerate = Boolean(planId) && (blockCount > 0 || boundDocCount > 0);
    const activeCardMeta = customizeType
      ? LECTURE_STUDIO_CARDS.find((c) => c.type === customizeType)
      : null;

    return (
      <div className="flex h-full min-h-0 flex-col bg-lx-rail">
        <div className="space-y-2.5 border-b border-lx-border px-3.5 py-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <h2 className="text-[12px] font-semibold tracking-tight text-lx-ink">강의 스튜디오</h2>
              <span className="chip-nowrap rounded-full bg-lx-accent-soft px-1.5 py-0.5 font-mono text-[11.5px] font-semibold text-lx-accent tabular-nums-safe">
                12종
              </span>
            </div>
            <span
              className="font-mono text-[11.5px] text-lx-muted tabular-nums-safe"
              title={`${planTitle} · 블록 ${blockCount}개 · 교재 ${boundDocCount}권`}
            >
              {blockCount}블록 · {boundDocCount}권
            </span>
          </div>

          <input
            type="text"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="주제 집중 (선택: 핵심 적용, 새가족용...)"
            aria-label="강의 스튜디오 주제 집중 키워드"
            className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] text-lx-ink placeholder:text-lx-faint transition focus:border-lx-accent-border"
          />

          {/* 3x3 Clean Lecture One-Click Studio Grid */}
          <div className="grid grid-cols-3 gap-1.5">
            {LECTURE_STUDIO_CARDS.map(({ type, label, badge, icon: Icon }) => {
              const busy = generatingType === type;
              return (
                <button
                  key={type}
                  type="button"
                  title={`${label} (${badge})`}
                  disabled={!canGenerate || Boolean(generatingType) || batchBusy}
                  onClick={() => setCustomizeType(type)}
                  className="lx-focus-ring group flex flex-col items-center justify-center gap-1.5 rounded-xl border border-lx-border bg-lx-elevated px-1.5 py-2.5 text-center transition hover:border-lx-accent-border hover:bg-lx-accent-soft/40 disabled:opacity-45"
                >
                  <Icon
                    className={`h-4 w-4 text-lx-accent ${busy ? 'animate-pulse' : ''}`}
                    strokeWidth={1.75}
                  />
                  <span className="truncate text-[11.5px] font-semibold text-lx-ink">
                    {label}
                  </span>
                </button>
              );
            })}
          </div>

          <button
            type="button"
            disabled={!canGenerate || Boolean(generatingType) || batchBusy}
            onClick={() => void handleBatchPack()}
            className="chip-nowrap flex w-full items-center justify-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink transition hover:opacity-90 disabled:opacity-45"
          >
            <Layers className={`h-3.5 w-3.5 ${batchBusy ? 'animate-pulse' : ''}`} />
            <span>{batchBusy ? '강의 4종 팩 생성 중...' : '1클릭 강의 4종 종합 팩 생성'}</span>
          </button>

          {notice && (
            <p className="rounded-lg bg-lx-accent-soft px-2.5 py-1.5 text-[11.5px] font-medium text-lx-accent">
              {notice}
            </p>
          )}
        </div>

        {/* Saved Lecture Studio Artifacts Header (outside scroll container so dropdown never clips) */}
        <div className="flex shrink-0 items-center justify-between gap-2 px-3.5 pt-2.5 pb-1">
          <span className="text-[11.5px] font-semibold text-lx-muted">
            {typeFilter === 'all'
              ? `생성된 강의 자료 (${items.length})`
              : `생성된 강의 자료 (${filteredItems.length} / ${items.length})`}
          </span>
          <ArtifactTypeFilterDropdown
            value={typeFilter}
            onChange={setTypeFilter}
            items={items}
            catalog={LECTURE_STUDIO_CARDS}
          />
        </div>

        {/* Saved Lecture Studio Artifacts List */}
        <div className="flex-1 overflow-y-auto px-2 pb-2">
          {items.length === 0 ? (
            <LxEmptyState
              compact
              icon={FileBarChart2}
              title="아직 생성된 자료가 없습니다"
              hint="위 12종 카드를 눌러 묵상집·예화·Q&A·순서지·워크북·슬라이드를 바로 만들어보세요."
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
                    <div className="flex items-start gap-2">
                      <span
                        title={typeLabel}
                        className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-lx-accent-soft/75 text-lx-accent"
                      >
                        <ItemIcon className="h-3.5 w-3.5" strokeWidth={1.8} />
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleOpenItem(it.id)}
                        className="min-w-0 flex-1 text-left"
                      >
                        <div className="truncate text-[12px] font-semibold text-lx-ink group-hover:text-lx-accent">
                          {it.title}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[11.5px] text-lx-faint">
                          <span>{typeLabel}</span>
                          <span>·</span>
                          <span>{it.created_at.slice(5, 16).replace('T', ' ')}</span>
                        </div>
                      </button>

                      <div className="flex shrink-0 items-center gap-0.5 opacity-80 transition group-hover:opacity-100">
                        <button
                          type="button"
                          onClick={() => void handleTogglePin(it)}
                          title={it.pinned ? '고정 해제' : '상단 고정'}
                          className="rounded p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-accent"
                        >
                          {it.pinned ? (
                            <PinOff className="h-3.5 w-3.5 text-lx-accent" />
                          ) : (
                            <Pin className="h-3.5 w-3.5" />
                          )}
                        </button>
                        {confirmDeleteId === it.id ? (
                          <span className="inline-flex items-center gap-0.5" onClick={(e) => e.stopPropagation()}>
                            <button
                              type="button"
                              onClick={() => void handleDelete(it.id)}
                              className="rounded bg-red-600 px-1.5 py-0.5 text-[11.5px] font-semibold text-white"
                            >
                              확인
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId('')}
                              className="rounded border border-lx-border px-1.5 py-0.5 text-[11.5px] text-lx-muted hover:text-lx-ink"
                            >
                              취소
                            </button>
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(it.id)}
                            title="삭제"
                            className="rounded p-1 text-lx-muted hover:bg-lx-hover hover:text-red-600"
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

        {customizeType && activeCardMeta && (
          <StudioCustomizeModal
            open
            notebookId={`lecture:${planId}`}
            planId={planId}
            artifactType={customizeType}
            artifactLabel={activeCardMeta.label}
            Icon={activeCardMeta.icon}
            initialDocIds={boundDocIds}
            initialTopic={topic}
            busy={generatingType === customizeType}
            onClose={() => {
              if (!generatingType) setCustomizeType(null);
            }}
            onGenerate={(docIds, opts) => void handleGenerate(customizeType, docIds, opts)}
          />
        )}

        {activeArtifact && (
          <StudioArtifactViewerModal
            artifact={activeArtifact}
            onOpenViewer={onJumpToCitation}
            onAskInChat={() => setActiveArtifact(null)}
            onInsertIllustrationBlock={onInsertIllustrationBlock}
            onClose={() => setActiveArtifact(null)}
          />
        )}
      </div>
    );
  }
);
LectureStudioPanel.displayName = 'LectureStudioPanel';
