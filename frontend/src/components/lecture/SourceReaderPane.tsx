import React, { useEffect, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Highlighter,
  Image as ImageIcon,
  Maximize2,
  Minimize2,
  Plus,
  RotateCcw,
  Trash2,
} from 'lucide-react';
import { api } from '../../api';
import type { LectureBoundDoc, LecturePageContent, LecturePageParagraph } from '../../types';
import { LxSkeleton, reflowKoreanPdfText } from '../ui/LxPrimitives';

interface SourceReaderPaneProps {
  planId?: string;
  boundDocs: LectureBoundDoc[];
  activeBookId: string;
  onSelectBook: (docId: string) => void;
  pageNo: number;
  onPageChange: (page: number) => void;
  pulsedExcerpt?: string;
  onInsertQuote: (para: LecturePageParagraph, bookTitle: string, docId: string) => void;
  onOpenViewer?: (docId: string, pageNo: number, highlightText?: string) => void;
}

interface SourceHighlightItem {
  id: string;
  plan_id: string;
  doc_id: string;
  page_no: number;
  quote: string;
  note: string;
  color: string;
  created_at: string;
}

export const SourceReaderPane: React.FC<SourceReaderPaneProps> = ({
  planId,
  boundDocs,
  activeBookId,
  onSelectBook,
  pageNo,
  onPageChange,
  pulsedExcerpt,
  onInsertQuote,
  onOpenViewer,
}) => {
  const [highlights, setHighlights] = useState<SourceHighlightItem[]>([]);
  const [hlBusy, setHlBusy] = useState(false);

  useEffect(() => {
    if (!planId || !activeBookId) {
      setHighlights([]);
      return;
    }
    let alive = true;
    api
      .lectureListHighlights(planId, activeBookId, pageNo)
      .then((res) => {
        if (alive) setHighlights(res.highlights || []);
      })
      .catch(() => {
        if (alive) setHighlights([]);
      });
    return () => {
      alive = false;
    };
  }, [planId, activeBookId, pageNo]);

  const handleSaveHighlight = async (quoteText: string, color: string = 'amber') => {
    if (!planId || !activeBookId || !quoteText.trim() || hlBusy) return;
    setHlBusy(true);
    try {
      const res = await api.lectureCreateHighlight(planId, {
        doc_id: activeBookId,
        page_no: pageNo,
        quote: quoteText.trim().slice(0, 600),
        color,
      });
      if (res.highlight) setHighlights((prev) => [...prev, res.highlight]);
    } catch {
      // ignore
    } finally {
      setHlBusy(false);
    }
  };

  const handleRemoveHighlight = async (hid: string) => {
    if (!planId) return;
    try {
      await api.lectureDeleteHighlight(planId, hid);
      setHighlights((prev) => prev.filter((h) => h.id !== hid));
    } catch {
      // ignore
    }
  };
  const [viewMode, setViewMode] = useState<'text' | 'image'>('text');
  const [pageData, setPageData] = useState<LecturePageContent | null>(null);
  const [loading, setLoading] = useState(false);
  const [imgUrl, setImgUrl] = useState<string>('');
  const [imgLoading, setImgLoading] = useState(false);
  const [err, setErr] = useState('');
  const [pageInput, setPageInput] = useState(String(pageNo));
  const [selectedParaId, setSelectedParaId] = useState<string | null>(null);
  const [cardWidth, setCardWidth] = useState<number | null>(() => {
    try {
      const v = Number(localStorage.getItem('lexia_source_card_w'));
      return Number.isFinite(v) && v >= 420 && v <= 1280 ? Math.round(v) : null;
    } catch {
      return null;
    }
  });
  const [cardHeight, setCardHeight] = useState<number | null>(() => {
    try {
      const v = Number(localStorage.getItem('lexia_source_card_h'));
      return Number.isFinite(v) && v >= 320 && v <= 1400 ? Math.round(v) : null;
    } catch {
      return null;
    }
  });
  const [fullWidth, setFullWidth] = useState<boolean>(() => {
    try {
      return localStorage.getItem('lexia_source_card_full') === '1';
    } catch {
      return false;
    }
  });
  const [fontSize, setFontSize] = useState<number>(() => {
    try {
      const v = Number(localStorage.getItem('lexia_source_font_size'));
      return Number.isFinite(v) && v >= 13 && v <= 18 ? Math.round(v) : 15;
    } catch {
      return 15;
    }
  });
  const cardRef = useRef<HTMLDivElement | null>(null);
  const pulsedRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setSelectedParaId(null);
  }, [activeBookId, pageNo]);

  const persistCardWidth = (w: number | null) => {
    setCardWidth(w);
    try {
      if (w === null) localStorage.removeItem('lexia_source_card_w');
      else localStorage.setItem('lexia_source_card_w', String(w));
    } catch {
      // ignore
    }
  };

  const persistCardHeight = (h: number | null) => {
    setCardHeight(h);
    try {
      if (h === null) localStorage.removeItem('lexia_source_card_h');
      else localStorage.setItem('lexia_source_card_h', String(h));
    } catch {
      // ignore
    }
  };

  const toggleFullWidth = () => {
    setFullWidth((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('lexia_source_card_full', next ? '1' : '0');
      } catch {
        // ignore
      }
      if (next) persistCardWidth(null);
      return next;
    });
  };

  const changeFontSize = (delta: number) => {
    setFontSize((prev) => {
      const next = Math.min(18, Math.max(13, prev + delta));
      try {
        localStorage.setItem('lexia_source_font_size', String(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const startCardResize = (axis: 'x' | 'y' | 'xy', e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const el = cardRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const startX = e.clientX;
    const startY = e.clientY;
    const startW = rect.width;
    const startH = rect.height;

    const onMove = (ev: MouseEvent) => {
      if (axis === 'x' || axis === 'xy') {
        const nextW = Math.round(Math.min(1280, Math.max(420, startW + (ev.clientX - startX) * 2)));
        setFullWidth(false);
        try {
          localStorage.setItem('lexia_source_card_full', '0');
        } catch {
          // ignore
        }
        persistCardWidth(nextW);
      }
      if (axis === 'y' || axis === 'xy') {
        const nextH = Math.round(Math.min(1400, Math.max(320, startH + (ev.clientY - startY))));
        persistCardHeight(nextH);
      }
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  useEffect(() => {
    if (pulsedExcerpt && pulsedExcerpt.trim()) {
      setViewMode('text');
    }
  }, [pulsedExcerpt, pageNo, activeBookId]);

  useEffect(() => {
    if (pageData && !pageData.has_pdf_image && viewMode === 'image') {
      setViewMode('text');
    }
  }, [pageData, viewMode]);

  useEffect(() => {
    if (!pulsedExcerpt || viewMode !== 'text') return;
    const t = window.setTimeout(() => {
      pulsedRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 120);
    return () => window.clearTimeout(t);
  }, [pulsedExcerpt, pageData, viewMode]);

  useEffect(() => {
    setPageInput(String(pageNo));
  }, [pageNo]);

  useEffect(() => {
    if (!activeBookId) return;
    let alive = true;
    setLoading(true);
    setErr('');
    api
      .lectureGetPage(activeBookId, pageNo)
      .then((res) => {
        if (alive) setPageData(res);
      })
      .catch((e) => {
        if (alive) setErr(e?.message || '원문 페이지를 불러오지 못했습니다.');
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [activeBookId, pageNo]);

  useEffect(() => {
    if (viewMode !== 'image' || !activeBookId) return;
    let alive = true;
    let created = '';
    setImgLoading(true);
    api
      .lectureFetchPageImageBlob(activeBookId, pageNo, 1.45)
      .then((blob) => {
        if (!alive) return;
        created = URL.createObjectURL(blob);
        setImgUrl((prev) => {
          if (prev) URL.revokeObjectURL(prev);
          return created;
        });
      })
      .catch(() => {
        if (alive) setImgUrl('');
      })
      .finally(() => {
        if (alive) setImgLoading(false);
      });
    return () => {
      alive = false;
      if (created) URL.revokeObjectURL(created);
    };
  }, [viewMode, activeBookId, pageNo]);

  const totalPages = pageData?.total_pages || 1;
  const activeBookTitle = pageData?.book_title || boundDocs.find((d) => d.doc_id === activeBookId)?.title || '원문';
  const pulseNeedle = (pulsedExcerpt || '').replace(/\s+/g, '').slice(0, 18);

  return (
    <div className="flex h-full min-w-0 flex-col bg-lx-subtle">
      {/* Reader Toolbar */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-canvas px-3.5 py-2">
        <div className="flex min-w-0 items-center gap-1.5">
          {boundDocs.length > 1 ? (
            <select
              value={activeBookId}
              onChange={(e) => onSelectBook(e.target.value)}
              className="lx-focus-ring max-w-[180px] truncate rounded-[6px] border border-lx-border bg-lx-elevated px-2 py-1 text-[12px] font-semibold text-lx-ink"
            >
              {boundDocs.map((d) => (
                <option key={d.doc_id} value={d.doc_id}>
                  {d.title}
                </option>
              ))}
            </select>
          ) : (
            <span className="max-w-[180px] truncate text-[12.5px] font-bold text-lx-ink">
              {activeBookTitle}
            </span>
          )}
          <div className="flex shrink-0 rounded-[6px] border border-lx-border bg-lx-rail p-0.5">
            <button
              type="button"
              onClick={() => setViewMode('text')}
              className={`chip-nowrap inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[11.5px] font-medium transition ${
                viewMode === 'text'
                  ? 'bg-lx-elevated text-lx-ink shadow-[var(--lx-shadow-xs)]'
                  : 'text-lx-muted hover:text-lx-ink'
              }`}
              title="텍스트 문단 뷰 (호버/탭 인용 삽입)"
            >
              <FileText className="h-3 w-3" /> 텍스트
            </button>
            <button
              type="button"
              onClick={() => setViewMode('image')}
              disabled={pageData ? !pageData.has_pdf_image : false}
              className={`chip-nowrap inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[11.5px] font-medium transition disabled:opacity-40 ${
                viewMode === 'image'
                  ? 'bg-lx-elevated text-lx-ink shadow-[var(--lx-shadow-xs)]'
                  : 'text-lx-muted hover:text-lx-ink'
              }`}
              title="실제 PDF 페이지 이미지 보기"
            >
              <ImageIcon className="h-3 w-3" /> PDF
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          <button
            type="button"
            disabled={pageNo <= 1}
            onClick={() => onPageChange(Math.max(1, pageNo - 1))}
            className="rounded p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-35"
            title="이전 쪽"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <input
            type="number"
            min={1}
            max={totalPages}
            value={pageInput}
            onChange={(e) => setPageInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                const n = Math.max(1, Math.min(totalPages, Number(pageInput) || 1));
                onPageChange(n);
              }
            }}
            onBlur={() => {
              const n = Math.max(1, Math.min(totalPages, Number(pageInput) || 1));
              if (n !== pageNo) onPageChange(n);
            }}
            aria-label="현재 페이지 번호"
            className="lx-focus-ring w-12 rounded border border-lx-border bg-lx-elevated px-1 py-0.5 text-center font-mono text-[11.5px] text-lx-ink tabular-nums-safe"
          />
          <span className="font-mono text-[11.5px] text-lx-faint tabular-nums-safe">/ {totalPages}</span>
          <button
            type="button"
            disabled={pageNo >= totalPages}
            onClick={() => onPageChange(Math.min(totalPages, pageNo + 1))}
            className="rounded p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-35"
            title="다음 쪽"
          >
            <ChevronRight className="h-4 w-4" />
          </button>

          {viewMode === 'text' && (
            <>
              <span className="mx-1 h-4 w-px bg-lx-border" aria-hidden="true" />
              <div className="inline-flex items-center rounded-[6px] border border-lx-border bg-lx-rail p-0.5">
                <button
                  type="button"
                  disabled={fontSize <= 13}
                  onClick={() => changeFontSize(-1)}
                  title="글자 작게"
                  aria-label="글자 작게"
                  className="rounded-[4px] px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-elevated hover:text-lx-ink disabled:opacity-35"
                >
                  A-
                </button>
                <button
                  type="button"
                  disabled={fontSize >= 18}
                  onClick={() => changeFontSize(1)}
                  title="글자 크게"
                  aria-label="글자 크게"
                  className="rounded-[4px] px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-elevated hover:text-lx-ink disabled:opacity-35"
                >
                  A+
                </button>
              </div>
              <button
                type="button"
                onClick={toggleFullWidth}
                title={fullWidth ? '기본 읽기 폭으로' : '폭 맞춤 (전체 너비)'}
                aria-label={fullWidth ? '기본 읽기 폭으로' : '폭 맞춤'}
                className={`rounded p-1 transition ${
                  fullWidth
                    ? 'bg-lx-accent-soft text-lx-accent'
                    : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                }`}
              >
                {fullWidth ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              </button>
              {(cardWidth !== null || cardHeight !== null) && (
                <button
                  type="button"
                  onClick={() => {
                    persistCardWidth(null);
                    persistCardHeight(null);
                  }}
                  title="카드 크기 초기화"
                  aria-label="카드 크기 초기화"
                  className="rounded p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                </button>
              )}
            </>
          )}

          {onOpenViewer && activeBookId && (
            <button
              type="button"
              onClick={() => onOpenViewer(activeBookId, pageNo, pulsedExcerpt || undefined)}
              className="ml-0.5 rounded p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
              title="전체화면 원본 뷰어로 크게 보기"
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Body */}
      <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
        {!activeBookId ? (
          <div className="flex h-full items-center justify-center text-[12.5px] text-lx-faint">
            좌측 [교재 · 목차]에서 교재를 선택하세요.
          </div>
        ) : viewMode === 'image' ? (
          <div className="flex justify-center">
            {imgLoading ? (
              <div className="w-full max-w-[420px] space-y-2 py-12 text-center text-[12.5px] text-lx-muted">
                <LxSkeleton lines={4} />
                <div>PDF 페이지 렌더링 중...</div>
              </div>
            ) : imgUrl ? (
              <img
                src={imgUrl}
                alt={`${activeBookTitle} p.${pageNo}`}
                className="max-w-full rounded-xl border border-lx-border bg-white shadow-sm"
              />
            ) : (
              <div className="py-16 text-[12.5px] text-lx-faint">PDF 원본 이미지를 표시할 수 없습니다.</div>
            )}
          </div>
        ) : loading ? (
          <div className="mx-auto max-w-[680px] space-y-2 py-12 text-center text-[12.5px] text-lx-muted">
            <LxSkeleton lines={5} />
            <div>원문 불러오는 중...</div>
          </div>
        ) : err ? (
          <div className="rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg p-3 text-[12px] text-lx-danger-ink">
            {err}
          </div>
        ) : (
          <div
            ref={cardRef}
            style={{
              width: '100%',
              maxWidth: fullWidth ? '100%' : cardWidth ? `${cardWidth}px` : '760px',
              height: cardHeight ? `${cardHeight}px` : undefined,
            }}
            className="group/card relative mx-auto flex flex-col rounded-xl border border-lx-border bg-lx-surface shadow-[var(--lx-shadow-xs)]"
          >
            {/* Card Running Header */}
            <div className="flex shrink-0 items-center justify-between border-b border-lx-border px-6 py-3 text-[11.5px] text-lx-faint">
              <span className="truncate">{pageData?.running_header || activeBookTitle}</span>
              <span className="shrink-0 font-mono font-semibold tabular-nums-safe">p.{pageNo}</span>
            </div>

            {/* Scrollable Reading Body */}
            <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5 sm:px-7">
              {(pageData?.paragraphs || []).length === 0 ? (
                <div className="py-10 text-center text-[12.5px] text-lx-faint">
                  이 페이지에 추출된 텍스트가 없습니다. 상단 [PDF] 보기로 전환해 확인해 보세요.
                </div>
              ) : (
                <div className="space-y-3.5">
                  {pageData?.paragraphs.map((para) => {
                    const isPulsed =
                      Boolean(pulseNeedle) &&
                      para.text.replace(/\s+/g, '').includes(pulseNeedle);
                    const isSelected = selectedParaId === para.id;
                    const showActions = isPulsed || isSelected;
                    return (
                      <div
                        key={para.id}
                        ref={isPulsed ? pulsedRef : undefined}
                        onClick={() => setSelectedParaId((cur) => (cur === para.id ? null : para.id))}
                        className={`group relative cursor-pointer rounded-lg border px-3 py-2 transition ${
                          isPulsed
                            ? 'lx-citation-pulse border-lx-warn-ink/40 bg-lx-warn-bg'
                            : isSelected
                              ? 'border-lx-accent-border bg-lx-accent-soft/35'
                              : 'border-transparent hover:border-lx-border hover:bg-lx-hover/60'
                        }`}
                      >
                        {para.kind === 'verse' ? (
                          <div className="lx-scripture-callout px-3.5 py-2.5">
                            {para.ref && (
                              <div className="mb-1 font-mono text-[11.5px] font-semibold text-lx-scripture-ink">
                                {para.ref}
                              </div>
                            )}
                            <div
                              style={{ fontSize: `${fontSize}px` }}
                              className="font-serif leading-[1.88] text-lx-ink"
                            >
                              {para.text}
                            </div>
                          </div>
                        ) : (
                          <p
                            style={{ fontSize: `${fontSize}px` }}
                            className="font-serif leading-[1.88] text-lx-ink-2"
                          >
                            {reflowKoreanPdfText(para.text)}
                          </p>
                        )}

                        <div
                          className={`mt-2 flex items-center justify-between gap-2 transition ${
                            showActions
                              ? 'flex'
                              : 'hidden lg:flex lg:max-h-0 lg:overflow-hidden lg:opacity-0 lg:group-hover:mt-2 lg:group-hover:max-h-10 lg:group-hover:opacity-100 lg:group-focus-within:max-h-10 lg:group-focus-within:opacity-100'
                          }`}
                        >
                          <span className="truncate text-[11.5px] text-lx-muted">
                            {activeBookTitle}{' '}
                            <span className="font-mono tabular-nums-safe">p.{para.page}</span>
                          </span>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onInsertQuote(para, activeBookTitle, activeBookId);
                            }}
                            className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-accent-border bg-lx-accent-soft px-2.5 py-0.5 text-[11.5px] font-semibold text-lx-accent transition hover:bg-lx-accent hover:text-lx-accent-ink"
                          >
                            <Plus className="h-3 w-3" /> 인용 넣기
                          </button>
                          {planId && (
                            <button
                              type="button"
                              disabled={hlBusy}
                              onClick={() => void handleSaveHighlight(para.text, 'amber')}
                              title="이 문단 형광펜 저장 (Logos 하이라이트)"
                              className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 text-[11.5px] font-medium text-lx-ink-2 transition hover:border-lx-warn-ink/40 hover:bg-lx-warn-bg hover:text-lx-warn-ink disabled:opacity-50"
                            >
                              <Highlighter className="h-3 w-3" /> 형광펜
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                  {highlights.length > 0 && (
                    <div className="mt-4 space-y-1.5 rounded-xl border border-lx-border bg-lx-rail p-3">
                      <div className="flex items-center gap-1.5 text-[11.5px] font-bold text-lx-ink">
                        <Highlighter className="h-3.5 w-3.5 text-lx-warn-ink" />
                        <span>이 페이지 하이라이트 ({highlights.length})</span>
                      </div>
                      {highlights.map((hl) => (
                        <div
                          key={hl.id}
                          className="flex items-start justify-between gap-2 rounded-lg border border-lx-warn-ink/25 bg-lx-warn-bg/45 px-2.5 py-1.5 text-[11.5px]"
                        >
                          <p className="line-clamp-2 text-lx-ink">{hl.quote}</p>
                          <button
                            type="button"
                            onClick={() => void handleRemoveHighlight(hl.id)}
                            aria-label="하이라이트 삭제"
                            className="shrink-0 rounded p-0.5 text-lx-muted hover:text-lx-danger-ink"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Book-Style Bottom Page-Turn Footer */}
            <div className="flex shrink-0 items-center justify-between gap-2 border-t border-lx-border px-6 py-3 text-[12px] text-lx-muted">
              <button
                type="button"
                disabled={pageNo <= 1}
                onClick={() => onPageChange(Math.max(1, pageNo - 1))}
                className="chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 font-medium transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-35"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                <span>이전 쪽</span>
              </button>
              <span className="font-mono text-[11.5px] text-lx-faint tabular-nums-safe">
                p.{pageNo} / {totalPages}
              </span>
              <button
                type="button"
                disabled={pageNo >= totalPages}
                onClick={() => onPageChange(Math.min(totalPages, pageNo + 1))}
                className="chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 font-medium text-lx-accent transition hover:bg-lx-accent-soft disabled:opacity-35"
              >
                <span>다음 쪽 (p.{Math.min(totalPages, pageNo + 1)})</span>
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>

            {/* Right-edge Width Resize Handle */}
            <div
              onMouseDown={(e) => startCardResize('x', e)}
              onDoubleClick={() => persistCardWidth(null)}
              title="박스 너비 드래그 조절 (더블클릭 초기화)"
              aria-hidden="true"
              className="group/rx absolute inset-y-4 -right-1.5 z-10 hidden w-3 cursor-ew-resize items-center justify-center sm:flex"
            >
              <span className="h-12 w-1 rounded-full bg-lx-border-strong opacity-0 transition group-hover/card:opacity-60 group-hover/rx:h-16 group-hover/rx:bg-lx-accent group-hover/rx:opacity-100" />
            </div>

            {/* Bottom-edge Height Resize Handle */}
            <div
              onMouseDown={(e) => startCardResize('y', e)}
              onDoubleClick={() => persistCardHeight(null)}
              title="박스 높이 드래그 조절 (더블클릭 초기화)"
              aria-hidden="true"
              className="group/ry absolute inset-x-6 -bottom-1.5 z-10 flex h-3 cursor-ns-resize items-center justify-center"
            >
              <span className="h-1 w-14 rounded-full bg-lx-border-strong opacity-0 transition group-hover/card:opacity-60 group-hover/ry:w-20 group-hover/ry:bg-lx-accent group-hover/ry:opacity-100" />
            </div>

            {/* Bottom-right Corner Dual Resize Handle */}
            <div
              onMouseDown={(e) => startCardResize('xy', e)}
              onDoubleClick={() => {
                persistCardWidth(null);
                persistCardHeight(null);
              }}
              title="박스 너비·높이 동시 조절 (더블클릭 초기화)"
              aria-hidden="true"
              className="group/rxy absolute right-0 bottom-0 z-20 flex h-5 w-5 cursor-nwse-resize items-end justify-end p-1 opacity-45 transition hover:opacity-100"
            >
              <svg width="10" height="10" viewBox="0 0 10 10" className="text-lx-faint transition group-hover/rxy:text-lx-accent">
                <path d="M9 1L1 9M9 5L5 9" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
              </svg>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
