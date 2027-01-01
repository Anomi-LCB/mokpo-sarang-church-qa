import React, { useEffect, useState } from 'react';
import { BookOpen, Feather, Layers, Loader2, Plus, Search, X } from 'lucide-react';
import { api } from '../../api';
import { LectureStudioPanel } from './LectureStudioPanel';
import type {
  LectureBlock,
  LectureBoundDoc,
  LectureCrossHit,
  ScriptureLookupResponse,
} from '../../types';

interface CrossSearchAiDrawerProps {
  open: boolean;
  onClose: () => void;
  planId: string;
  planTitle: string;
  blockCount: number;
  boundDocs: LectureBoundDoc[];
  focusedBlock: LectureBlock | null;
  onFlushAutosave?: () => Promise<void>;
  onInsertIllustrationBlock?: (title: string, body: string) => void;
  onTriggerBlockAi: (
    blockId: string,
    action: 'deepen_source' | 'pulpit_tone' | 'add_questions' | 'condense' | 'custom',
    instruction?: string
  ) => void;
  aiBusy: boolean;
  onInsertCrossHit: (hit: LectureCrossHit) => void;
  onJumpToCitation: (docId: string, page: number, excerpt: string) => void;
}

export const CrossSearchAiDrawer: React.FC<CrossSearchAiDrawerProps> = ({
  open,
  onClose,
  planId,
  planTitle,
  blockCount,
  boundDocs,
  focusedBlock,
  onFlushAutosave,
  onInsertIllustrationBlock,
  onTriggerBlockAi,
  aiBusy,
  onInsertCrossHit,
  onJumpToCitation,
}) => {
  const [drawerTab, setDrawerTab] = useState<'studio' | 'search'>('studio');
  const [searchMode, setSearchMode] = useState<'cross' | 'scripture'>('cross');
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<LectureCrossHit[]>([]);
  const [scriptureRes, setScriptureRes] = useState<ScriptureLookupResponse | null>(null);
  const [searchErr, setSearchErr] = useState('');
  const [searching, setSearching] = useState(false);
  const [customPrompt, setCustomPrompt] = useState('');

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && typeof window !== 'undefined' && window.innerWidth < 1024) {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [open, onClose]);

  if (!open) return null;

  const runSearch = async () => {
    const q = query.trim();
    if (!q) return;
    setSearchErr('');
    if (searchMode === 'scripture') {
      setSearching(true);
      try {
        const res = await api.lectureScriptureLookup(q, { limit: 20 });
        setScriptureRes(res);
        if (!res.parsed) {
          setSearchErr('유효한 성경 구절을 입력하세요 (예: 요 3:16, 시편 23:1-6, 창 1장)');
        }
      } catch (e) {
        setSearchErr(e instanceof Error ? e.message : '성경 구절 조회에 실패했습니다.');
      } finally {
        setSearching(false);
      }
      return;
    }

    if (boundDocs.length === 0) {
      setSearchErr('먼저 왼쪽에서 교재를 연결하세요.');
      return;
    }
    setSearching(true);
    try {
      const res = await api.lectureCrossSearch(
        boundDocs.map((d) => d.doc_id),
        q,
        10
      );
      setHits(res.hits);
    } catch (e) {
      setSearchErr(e instanceof Error ? e.message : '교차 검색에 실패했습니다.');
    } finally {
      setSearching(false);
    }
  };

  return (
    <>
      <div
        aria-hidden="true"
        onClick={onClose}
        className="fixed inset-0 top-[48px] z-30 bg-black/25 backdrop-blur-[1px] lg:hidden"
      />
      <aside className="fixed top-[48px] bottom-0 right-0 z-40 flex w-[320px] max-w-[90vw] shrink-0 flex-col border-l border-lx-border bg-lx-rail shadow-xl lg:static lg:top-auto lg:bottom-auto lg:z-auto lg:h-full lg:shadow-none">
      {/* Unified Two-Tab Header matching Admin Q&A Studio */}
      <div className="flex shrink-0 items-center border-b border-lx-border px-1">
        <div className="flex min-w-0 flex-1">
          <button
            type="button"
            onClick={() => setDrawerTab('studio')}
            className={`lx-focus-ring flex flex-1 items-center justify-center gap-1.5 border-b-2 px-2 py-2.5 text-[12px] font-semibold transition ${
              drawerTab === 'studio'
                ? 'border-lx-accent text-lx-accent'
                : 'border-transparent text-lx-muted hover:text-lx-ink'
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            <span>강의 스튜디오</span>
          </button>
          <button
            type="button"
            onClick={() => setDrawerTab('search')}
            className={`lx-focus-ring flex flex-1 items-center justify-center gap-1.5 border-b-2 px-2 py-2.5 text-[12px] font-semibold transition ${
              drawerTab === 'search'
                ? 'border-lx-accent text-lx-accent'
                : 'border-transparent text-lx-muted hover:text-lx-ink'
            }`}
          >
            <Feather className="h-3.5 w-3.5" />
            <span>교차검색 · AI</span>
          </button>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="lx-focus-ring mr-1 rounded p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
          title="패널 닫기"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {drawerTab === 'studio' ? (
        <div className="min-h-0 flex-1 overflow-hidden">
          <LectureStudioPanel
            planId={planId}
            planTitle={planTitle}
            blockCount={blockCount}
            boundDocCount={boundDocs.length}
            boundDocIds={boundDocs.map((d) => d.doc_id)}
            onFlushAutosave={onFlushAutosave}
            onInsertIllustrationBlock={onInsertIllustrationBlock}
            onJumpToCitation={(did, pg, ex) => onJumpToCitation(did, pg, ex || '')}
          />
        </div>
      ) : (
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        {/* Focused Block AI Co-Author */}
        <div className="rounded-[8px] border border-lx-border bg-lx-subtle p-2.5">
          <div className="text-[11.5px] font-semibold text-lx-faint">현재 선택된 블록</div>
          <div className="mt-0.5 truncate text-[12.5px] font-bold text-lx-ink">
            {focusedBlock ? focusedBlock.title || '(제목 없음)' : '블록을 선택하세요'}
          </div>
          {focusedBlock && (
            <>
              <div className="mt-2 flex flex-wrap gap-1">
                {(
                  [
                    ['deepen_source', '+ 원문 보강'],
                    ['pulpit_tone', '구어체 톤'],
                    ['add_questions', '+ 토의 질문'],
                    ['condense', '간결 압축'],
                  ] as const
                ).map(([act, lbl]) => (
                  <button
                    key={act}
                    type="button"
                    disabled={aiBusy}
                    onClick={() => onTriggerBlockAi(focusedBlock.id, act)}
                    className="rounded-full border border-lx-border bg-lx-rail px-2.5 py-0.5 text-[11.5px] font-medium text-lx-ink hover:border-lx-accent hover:text-lx-accent disabled:opacity-50"
                  >
                    {lbl}
                  </button>
                ))}
              </div>
              <div className="mt-2 flex gap-1">
                <input
                  type="text"
                  value={customPrompt}
                  onChange={(e) => setCustomPrompt(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && customPrompt.trim() && !aiBusy) {
                      if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                      onTriggerBlockAi(focusedBlock.id, 'custom', customPrompt.trim());
                      setCustomPrompt('');
                    }
                  }}
                  placeholder="예: p.11~14 근거로 깊이 보강"
                  className="h-7 flex-1 rounded-[6px] border border-lx-border bg-lx-rail px-2 text-[11.5px] lx-focus-ring"
                />
                <button
                  type="button"
                  disabled={aiBusy || !customPrompt.trim()}
                  onClick={() => {
                    onTriggerBlockAi(focusedBlock.id, 'custom', customPrompt.trim());
                    setCustomPrompt('');
                  }}
                  className="rounded-[6px] bg-lx-ink px-2.5 text-[11.5px] font-semibold text-lx-surface disabled:opacity-40"
                >
                  {aiBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : '지시'}
                </button>
              </div>
            </>
          )}
        </div>

        {/* Multi-Book Cross-Search & Scripture Lookup */}
        <div>
          <div className="mb-2 flex items-center gap-1 rounded-[7px] border border-lx-border bg-lx-pill p-0.5">
            <button
              type="button"
              onClick={() => {
                setSearchMode('cross');
                setSearchErr('');
              }}
              className={`flex flex-1 items-center justify-center gap-1 rounded-[5px] py-1 text-[11.5px] font-semibold transition ${
                searchMode === 'cross'
                  ? 'bg-lx-canvas text-lx-ink shadow-xs'
                  : 'text-lx-muted hover:text-lx-ink'
              }`}
            >
              <Search className="h-3 w-3" />
              <span>교차 검색</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setSearchMode('scripture');
                setSearchErr('');
              }}
              className={`flex flex-1 items-center justify-center gap-1 rounded-[5px] py-1 text-[11.5px] font-semibold transition ${
                searchMode === 'scripture'
                  ? 'bg-lx-canvas text-lx-ink shadow-xs'
                  : 'text-lx-muted hover:text-lx-ink'
              }`}
            >
              <BookOpen className="h-3 w-3" />
              <span>성경 구절</span>
            </button>
          </div>

          <div className="mb-1.5 text-[11.5px] font-semibold text-lx-muted">
            {searchMode === 'scripture'
              ? '전체 서고 66권 정경·약어 교차 조회'
              : `다중 교재 교차 검색 (${boundDocs.length}권 대상)`}
          </div>

          <div className="flex gap-1">
            <div className="relative flex-1">
              {searchMode === 'scripture' ? (
                <BookOpen className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-lx-faint" />
              ) : (
                <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-lx-faint" />
              )}
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                    void runSearch();
                  }
                }}
                placeholder={
                  searchMode === 'scripture'
                    ? '예: 요 3:16, 시편 23:1-6, 창 1장'
                    : '키워드·성경구절 검색...'
                }
                className="h-8 w-full rounded-[6px] border border-lx-border bg-lx-subtle pl-7 pr-2 text-[12px] lx-focus-ring"
              />
            </div>
            <button
              type="button"
              disabled={searching || !query.trim()}
              onClick={() => void runSearch()}
              className="rounded-[6px] bg-lx-ink px-2.5 text-[12px] font-semibold text-lx-surface disabled:opacity-40 bg-lx-ink "
            >
              {searching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : '검색'}
            </button>
          </div>

          {searchErr && (
            <div className="mt-2 rounded-[6px] border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11.5px] text-amber-800 dark:border-amber-900/50 dark:bg-amber-950/40 dark:text-amber-200">
              {searchErr}
            </div>
          )}

          {searchMode === 'scripture' ? (
            <div className="mt-2.5 space-y-2">
              {scriptureRes?.parsed && (
                <div className="flex flex-wrap items-center gap-1.5 rounded-[7px] border border-lx-accent-border bg-lx-accent-soft px-2.5 py-1.5 text-[11.5px] font-semibold text-lx-accent border-lx-accent-border bg-lx-accent-soft text-lx-accent">
                  <span>{scriptureRes.parsed.canonical}</span>
                  <span className="opacity-60">·</span>
                  <span>{scriptureRes.parsed.testament === 'OT' ? '구약' : '신약'}</span>
                  <span className="opacity-60">·</span>
                  <span>{scriptureRes.total}곳</span>
                </div>
              )}

              {(scriptureRes?.hits || []).map((h, i) => (
                <div
                  key={`${h.doc_id}-${h.page_start}-${i}`}
                  className="rounded-[8px] border border-lx-border bg-lx-subtle p-2.5"
                >
                  <div className="flex items-center justify-between gap-1">
                    <button
                      type="button"
                      onClick={() => onJumpToCitation(h.doc_id, h.page_start, h.snippet)}
                      className="truncate rounded-full border border-lx-accent-border bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent hover:underline border-lx-accent-border bg-lx-accent-soft text-lx-accent"
                    >
                      {h.doc_title} p.{h.page_start}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        onInsertCrossHit({
                          doc_id: h.doc_id,
                          book_title: h.doc_title,
                          page: h.page_start,
                          snippet: h.snippet,
                          score: 1,
                        })
                      }
                      className="inline-flex shrink-0 items-center gap-0.5 rounded bg-lx-ink px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-surface hover:opacity-90"
                    >
                      <Plus className="h-3 w-3" /> 추가
                    </button>
                  </div>
                  <p className="mt-1.5 line-clamp-4 text-[11.5px] leading-[1.55] text-lx-ink-2">
                    {h.snippet}
                  </p>
                  {h.matched_refs.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {h.matched_refs.slice(0, 5).map((r) => (
                        <span
                          key={r}
                          className="rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-medium text-lx-ink-2 bg-lx-rail text-lx-ink-2"
                        >
                          {r}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}

              {scriptureRes && scriptureRes.parsed && scriptureRes.hits.length === 0 && !searching && (
                <div className="rounded-[8px] border border-dashed border-lx-border-strong p-3 text-center text-[11.5px] text-lx-faint">
                  서고 자료에서 해당 성경 구절 인용을 찾지 못했습니다.
                </div>
              )}

              {!scriptureRes && !searching && !searchErr && (
                <div className="rounded-[8px] border border-dashed border-lx-border-strong p-3 text-center text-[11.5px] text-lx-faint">
                  약어(`요 3:16`) 또는 정식명(`요한복음 3:16`)으로 검색하면 서고 전체에서 인용 위치를 찾아줍니다.
                </div>
              )}
            </div>
          ) : (
            <div className="mt-2.5 space-y-2">
              {hits.map((h, i) => (
                <div
                  key={`${h.doc_id}-${h.page}-${i}`}
                  className="rounded-[8px] border border-lx-border bg-lx-subtle p-2.5"
                >
                  <div className="flex items-center justify-between gap-1">
                    <button
                      type="button"
                      onClick={() => onJumpToCitation(h.doc_id, h.page, h.snippet)}
                      className="truncate rounded-full border border-lx-accent-border bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent hover:underline border-lx-accent-border bg-lx-accent-soft text-lx-accent"
                    >
                      {h.book_title} p.{h.page}
                    </button>
                    <button
                      type="button"
                      onClick={() => onInsertCrossHit(h)}
                      className="inline-flex shrink-0 items-center gap-0.5 rounded bg-lx-ink px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-surface hover:opacity-90"
                    >
                      <Plus className="h-3 w-3" /> 추가
                    </button>
                  </div>
                  <p className="mt-1.5 line-clamp-4 text-[11.5px] leading-[1.55] text-lx-ink-2">
                    {h.snippet}
                  </p>
                </div>
              ))}
              {hits.length === 0 && !searching && (
                <div className="rounded-[8px] border border-dashed border-lx-border-strong p-3 text-center text-[11.5px] text-lx-faint">
                  연결된 여러 권에서 핵심 단어나 성경구절을 한 번에 찾아 블록으로 넣을 수 있습니다.
                </div>
              )}
            </div>
          )}
        </div>
      </div>
      )}
    </aside>
    </>
  );
};
