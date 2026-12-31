import React, { useEffect, useMemo, useState } from 'react';
import { BookOpen, Music, Scale, ScrollText, Search, X } from 'lucide-react';
import { api } from '../../api';
import type { TriPillarGraph } from '../../types';
import { CodexTriPillar } from '../ui/CodexGraphics';
import { LxEmptyState, LxSkeleton } from '../ui/LxPrimitives';

interface Props {
  open: boolean;
  docId: string;
  initialRef?: string;
  onOpenViewer?: (docId: string, pageNo: number, highlightText?: string) => void;
  onClose: () => void;
}

export const TriPillarGraphDrawer: React.FC<Props> = ({
  open,
  docId,
  initialRef = '',
  onOpenViewer,
  onClose,
}) => {
  const [refInput, setRefInput] = useState(initialRef);
  const [loading, setLoading] = useState(false);
  const [graph, setGraph] = useState<TriPillarGraph | null>(null);
  const [error, setError] = useState('');

  const runLookup = async (qRef = refInput) => {
    setLoading(true);
    setError('');
    try {
      const res = await api.lectureTriPillarGraph({ ref: qRef.trim(), doc_id: docId });
      setGraph(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : '삼각 증거 그래프를 불러오지 못했습니다.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    void runLookup(initialRef);
  }, [open, docId, initialRef]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const normalized = useMemo(() => {
    if (!graph) {
      return { scriptures: [], bookHits: [], polityHits: [], resolutions: [], hymns: [] };
    }
    const rawScripture = graph.scripture;
    const scriptures = Array.isArray(rawScripture)
      ? rawScripture
      : rawScripture
        ? [rawScripture]
        : graph.scriptures ?? [];
    return {
      scriptures,
      bookHits: Array.isArray(graph.book_hits) ? graph.book_hits : [],
      polityHits: Array.isArray(graph.polity_hits) ? graph.polity_hits : [],
      resolutions: Array.isArray(graph.resolutions) ? graph.resolutions : [],
      hymns: Array.isArray(graph.hymns) ? graph.hymns : [],
    };
  }, [graph]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/40 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="삼각 증거 그래프"
        data-modal="tri-pillar-graph"
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-xl flex-col border-l border-lx-border bg-lx-elevated shadow-2xl"
      >
        <div className="flex items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <CodexTriPillar className="h-8 w-8 shrink-0 text-lx-accent" />
            <div>
              <h3 className="text-sm font-bold text-lx-ink">삼각 증거 그래프 (교재 · 성경 · 치리법규)</h3>
              <p className="text-[11.5px] text-lx-muted">
                교재 원문 · 66권 성경 · 교회 헌법/결의록 · 찬송가를 교차 연결합니다
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void runLookup(refInput);
          }}
          className="flex items-center gap-2 border-b border-lx-border bg-lx-surface px-5 py-3"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-lx-faint" />
            <input
              type="text"
              value={refInput}
              onChange={(e) => setRefInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.nativeEvent.isComposing || e.keyCode === 229)) {
                  e.preventDefault();
                }
              }}
              placeholder="예: 요 3:16, 롬 12:1, 당회 정족수, 제12조..."
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-rail py-1.5 pr-3 pl-8 text-xs text-lx-ink"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="chip-nowrap rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-45"
          >
            조회
          </button>
        </form>

        <div className="settings-scroll flex-1 space-y-4 overflow-y-auto p-5">
          {loading ? (
            <div className="space-y-3 py-4" aria-label="삼각 증거 연결 탐색 중">
              <LxSkeleton className="h-16 w-full rounded-xl" />
              <LxSkeleton className="h-24 w-full rounded-xl" />
              <LxSkeleton className="h-24 w-full rounded-xl" />
            </div>
          ) : error ? (
            <div className="rounded-xl border border-lx-border bg-lx-warn-bg p-4 text-xs text-lx-warn-ink">
              {error}
            </div>
          ) : graph ? (
            <>
              {/* Pillar 1: Scripture */}
              <section className="space-y-2 rounded-xl border border-lx-scripture-rule/30 bg-lx-scripture-bg p-3.5">
                <h4 className="flex items-center gap-1.5 text-xs font-bold text-lx-scripture-ink">
                  <BookOpen className="h-3.5 w-3.5" />
                  <span>성경 구절 ({normalized.scriptures.length})</span>
                </h4>
                {normalized.scriptures.length === 0 ? (
                  <p className="text-[11.5px] text-lx-muted">연결된 성경 구절이 없습니다.</p>
                ) : (
                  <div className="space-y-1.5 text-xs">
                    {normalized.scriptures.map((s, idx) => (
                      <div key={idx} className="rounded-lg bg-lx-elevated/80 px-3 py-2">
                        <span className="font-semibold text-lx-scripture-ink">{s.ref || s.canonical}</span>
                        {s.text && <p className="mt-0.5 text-lx-ink-2">{s.text}</p>}
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* Pillar 2: Book Hits */}
              <section className="space-y-2 rounded-xl border border-lx-border bg-lx-surface p-3.5">
                <h4 className="flex items-center gap-1.5 text-xs font-bold text-lx-ink">
                  <BookOpen className="h-3.5 w-3.5 text-lx-accent" />
                  <span>교재 원문 연결 ({normalized.bookHits.length})</span>
                </h4>
                {normalized.bookHits.length === 0 ? (
                  <LxEmptyState compact icon={BookOpen} title="일치하는 교재 단락이 없습니다" />
                ) : (
                  <div className="divide-y divide-lx-border">
                    {normalized.bookHits.map((h, idx) => {
                      const titleText = h.title || h.doc_title || '교재 원문';
                      const snippetText = h.snippet || h.excerpt || '';
                      return (
                        <div key={idx} className="py-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-lx-ink">{titleText}</span>
                            {onOpenViewer && (
                              <button
                                type="button"
                                onClick={() => onOpenViewer(h.doc_id, h.page, snippetText)}
                                className="font-mono text-[11.5px] font-semibold text-lx-accent hover:underline"
                              >
                                p.{h.page}
                              </button>
                            )}
                          </div>
                          {snippetText && <p className="mt-0.5 text-[11.5px] text-lx-ink-2">{snippetText}</p>}
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* Pillar 3: Polity & Resolutions & Hymns */}
              <section className="space-y-2 rounded-xl border border-lx-border bg-lx-surface p-3.5">
                <h4 className="flex items-center gap-1.5 text-xs font-bold text-lx-ink">
                  <Scale className="h-3.5 w-3.5 text-lx-accent" />
                  <span>헌법·정관·규정 ({normalized.polityHits.length})</span>
                </h4>
                {normalized.polityHits.length === 0 ? (
                  <p className="text-[11.5px] text-lx-muted">연관 교회 규정이 없습니다.</p>
                ) : (
                  <div className="divide-y divide-lx-border">
                    {normalized.polityHits.map((p, idx) => {
                      const titleText = p.title || p.doc_title || '교회 규정';
                      const snippetText = p.snippet || p.excerpt || '';
                      return (
                        <div key={idx} className="py-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-lx-ink">{titleText} {p.heading ? `· ${p.heading}` : ''}</span>
                            {onOpenViewer && (
                              <button
                                type="button"
                                onClick={() => onOpenViewer(p.doc_id, p.page, snippetText)}
                                className="font-mono text-[11.5px] font-semibold text-lx-accent hover:underline"
                              >
                                p.{p.page}
                              </button>
                            )}
                          </div>
                          {snippetText && <p className="mt-0.5 text-[11.5px] text-lx-ink-2">{snippetText}</p>}
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {(normalized.resolutions.length > 0 || normalized.hymns.length > 0) && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border border-lx-border bg-lx-rail p-3 text-xs">
                    <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-lx-ink">
                      <ScrollText className="h-3.5 w-3.5 text-lx-accent" />
                      <span>관련 결의록 ({normalized.resolutions.length})</span>
                    </div>
                    {normalized.resolutions.map((r) => (
                      <div key={r.id} className="py-1 text-[11.5px] text-lx-ink-2">
                        · {r.title}
                      </div>
                    ))}
                  </div>
                  <div className="rounded-xl border border-lx-border bg-lx-rail p-3 text-xs">
                    <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-lx-ink">
                      <Music className="h-3.5 w-3.5 text-lx-accent" />
                      <span>추천 찬송 ({normalized.hymns.length})</span>
                    </div>
                    {normalized.hymns.map((h, i) => (
                      <div key={i} className="py-1 text-[11.5px] text-lx-ink-2">
                        · {h.number}장 {h.title}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
};
