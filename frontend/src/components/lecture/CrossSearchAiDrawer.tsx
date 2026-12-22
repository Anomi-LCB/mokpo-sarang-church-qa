import React, { useState } from 'react';
import { Loader2, Plus, Search, Sparkles, X } from 'lucide-react';
import { api } from '../../api';
import type { LectureBlock, LectureBoundDoc, LectureCrossHit } from '../../types';

interface CrossSearchAiDrawerProps {
  open: boolean;
  onClose: () => void;
  boundDocs: LectureBoundDoc[];
  focusedBlock: LectureBlock | null;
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
  boundDocs,
  focusedBlock,
  onTriggerBlockAi,
  aiBusy,
  onInsertCrossHit,
  onJumpToCitation,
}) => {
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<LectureCrossHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [customPrompt, setCustomPrompt] = useState('');

  if (!open) return null;

  const runSearch = async () => {
    const q = query.trim();
    if (!q || boundDocs.length === 0) return;
    setSearching(true);
    try {
      const res = await api.lectureCrossSearch(
        boundDocs.map((d) => d.doc_id),
        q,
        10
      );
      setHits(res.hits);
    } finally {
      setSearching(false);
    }
  };

  return (
    <aside className="flex h-full w-[304px] shrink-0 flex-col border-l border-[#e6e3dc] bg-[#f1efea] dark:border-[#333330] dark:bg-[#1e1e1c]">
      <div className="flex shrink-0 items-center justify-between border-b border-[#e6e3dc] px-3 py-2.5 dark:border-[#333330]">
        <span className="flex items-center gap-1.5 text-[12px] font-bold text-[#191919] dark:text-[#ecebe6]">
          <Sparkles className="h-3.5 w-3.5 text-[#2b5b84] dark:text-[#7cb3e0]" />
          교차검색 · AI 공동 집필
        </span>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-[#787774] hover:bg-[#e5e2db] hover:text-[#191919] dark:hover:bg-[#2d2d29]"
          title="패널 닫기"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        {/* Focused Block AI Co-Author */}
        <div className="rounded-[8px] border border-[#e6e3dc] bg-white p-2.5 dark:border-[#333330] dark:bg-[#202020]">
          <div className="text-[10.5px] font-semibold text-[#9b9a97]">현재 선택된 블록</div>
          <div className="mt-0.5 truncate text-[12.5px] font-bold text-[#191919] dark:text-[#ecebe6]">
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
                    className="rounded-full border border-[#e6e3dc] bg-[#f7f6f3] px-2.5 py-0.5 text-[11px] font-medium text-[#191919] hover:border-[#2b5b84] hover:text-[#2b5b84] disabled:opacity-50 dark:border-[#3a3934] dark:bg-[#2a2a26] dark:text-[#ecebe6]"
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
                    if (e.key === 'Enter' && customPrompt.trim()) {
                      onTriggerBlockAi(focusedBlock.id, 'custom', customPrompt.trim());
                      setCustomPrompt('');
                    }
                  }}
                  placeholder="예: p.11~14 근거로 깊이 보강"
                  className="h-7 flex-1 rounded-[6px] border border-[#e6e3dc] bg-[#f7f6f3] px-2 text-[11.5px] outline-none dark:border-[#3a3934] dark:bg-[#2a2a26]"
                />
                <button
                  type="button"
                  disabled={aiBusy || !customPrompt.trim()}
                  onClick={() => {
                    onTriggerBlockAi(focusedBlock.id, 'custom', customPrompt.trim());
                    setCustomPrompt('');
                  }}
                  className="rounded-[6px] bg-[#191919] px-2.5 text-[11.5px] font-semibold text-white disabled:opacity-40 dark:bg-[#ecebe6] dark:text-[#191919]"
                >
                  {aiBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : '지시'}
                </button>
              </div>
            </>
          )}
        </div>

        {/* Multi-Book Cross-Search */}
        <div>
          <div className="mb-1.5 text-[11px] font-semibold text-[#787774]">
            다중 교재 교차 검색 ({boundDocs.length}권 대상)
          </div>
          <div className="flex gap-1">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-[#9b9a97]" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void runSearch();
                }}
                placeholder="키워드·성경구절 검색..."
                className="h-8 w-full rounded-[6px] border border-[#e6e3dc] bg-white pl-7 pr-2 text-[12px] outline-none dark:border-[#3a3934] dark:bg-[#202020]"
              />
            </div>
            <button
              type="button"
              disabled={searching || !query.trim()}
              onClick={() => void runSearch()}
              className="rounded-[6px] bg-[#191919] px-2.5 text-[12px] font-semibold text-white disabled:opacity-40 dark:bg-[#ecebe6] dark:text-[#191919]"
            >
              {searching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : '검색'}
            </button>
          </div>

          <div className="mt-2.5 space-y-2">
            {hits.map((h, i) => (
              <div
                key={`${h.doc_id}-${h.page}-${i}`}
                className="rounded-[8px] border border-[#e6e3dc] bg-white p-2.5 dark:border-[#333330] dark:bg-[#202020]"
              >
                <div className="flex items-center justify-between gap-1">
                  <button
                    type="button"
                    onClick={() => onJumpToCitation(h.doc_id, h.page, h.snippet)}
                    className="truncate rounded-full border border-[#d3e0ec] bg-[#ebf1f6] px-2 py-0.5 text-[10.5px] font-semibold text-[#2b5b84] hover:underline dark:border-[#2c4154] dark:bg-[#1e2c38] dark:text-[#7cb3e0]"
                  >
                    {h.book_title} p.{h.page}
                  </button>
                  <button
                    type="button"
                    onClick={() => onInsertCrossHit(h)}
                    className="inline-flex shrink-0 items-center gap-0.5 rounded bg-[#191919] px-1.5 py-0.5 text-[10.5px] font-semibold text-white hover:opacity-90 dark:bg-[#ecebe6] dark:text-[#191919]"
                  >
                    <Plus className="h-3 w-3" /> 추가
                  </button>
                </div>
                <p className="mt-1.5 line-clamp-4 text-[11.5px] leading-[1.55] text-[#55534e] dark:text-[#bdbbb5]">
                  {h.snippet}
                </p>
              </div>
            ))}
            {hits.length === 0 && !searching && (
              <div className="rounded-[8px] border border-dashed border-[#d5d1c8] p-3 text-center text-[11.5px] text-[#9b9a97]">
                연결된 여러 권에서 핵심 단어나 성경구절을 한 번에 찾아 블록으로 넣을 수 있습니다.
              </div>
            )}
          </div>
        </div>
      </div>
    </aside>
  );
};
