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
import {
  HIGHLIGHTER_COLORS,
  type HighlighterColorId,
  encodePdfRectNote,
  getHighlighterMeta,
  parsePdfRectNote,
  splitTextByHighlights,
} from './highlighterPalette';

interface SourceReaderPaneProps {
  planId?: string;
  boundDocs: LectureBoundDoc[];
  activeBookId: string;
  onSelectBook: (docId: string) => void;
  pageNo: number;
  onPageChange: (page: number) => void;
  pulsedExcerpt?: string;
  readOnly?: boolean;
  onToast?: (msg: string) => void;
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
  readOnly = false,
  onToast,
  onInsertQuote,
  onOpenViewer,
}) => {
  const [highlights, setHighlights] = useState<SourceHighlightItem[]>([]);
  const [hlBusy, setHlBusy] = useState(false);
  const [highlightMode, setHighlightMode] = useState(false);
  const [activeHlColor, setActiveHlColor] = useState<HighlighterColorId>(() => {
    try {
      const saved = localStorage.getItem('lexia_hl_color');
      if (saved && ['amber', 'emerald', 'sky', 'rose', 'violet'].includes(saved)) {
        return saved as HighlighterColorId;
      }
    } catch {
      /* ignore */
    }
    return 'amber';
  });
  const [selectionPopup, setSelectionPopup] = useState<{
    text: string;
    x: number;
    y: number;
  } | null>(null);
  const [pdfDragRect, setPdfDragRect] = useState<{
    startX: number;
    startY: number;
    curX: number;
    curY: number;
  } | null>(null);
  const readingBodyRef = useRef<HTMLDivElement | null>(null);
  const pdfWrapRef = useRef<HTMLDivElement | null>(null);

  const selectHlColor = (cid: HighlighterColorId) => {
    setActiveHlColor(cid);
    try {
      localStorage.setItem('lexia_hl_color', cid);
    } catch {
      /* ignore */
    }
  };

  useEffect(() => {
    setSelectionPopup(null);
    setPdfDragRect(null);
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

  useEffect(() => {
    if (!selectionPopup) return;
    const onDown = (e: MouseEvent) => {
      const el = e.target as HTMLElement | null;
      if (!el?.closest('[data-hl-popup="true"]')) {
        setSelectionPopup(null);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelectionPopup(null);
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [selectionPopup]);

  const handleSaveHighlight = async (
    quoteText: string,
    color: string = activeHlColor,
    note: string = ''
  ) => {
    if (!planId || readOnly || !activeBookId || !quoteText.trim() || hlBusy) return;
    setHlBusy(true);
    try {
      const res = await api.lectureCreateHighlight(planId, {
        doc_id: activeBookId,
        page_no: pageNo,
        quote: quoteText.trim().slice(0, 600),
        note,
        color,
      });
      if (res.highlight) setHighlights((prev) => [...prev, res.highlight]);
    } catch (e) {
      onToast?.(e instanceof Error ? e.message : '형광펜 저장에 실패했습니다.');
    } finally {
      setHlBusy(false);
    }
  };

  const textHighlights = highlights.filter((h) => !parsePdfRectNote(h.note));
  const pdfHighlights = highlights
    .map((h) => ({ hl: h, rect: parsePdfRectNote(h.note) }))
    .filter((item): item is { hl: SourceHighlightItem; rect: NonNullable<ReturnType<typeof parsePdfRectNote>> } =>
      Boolean(item.rect)
    );

  const handleTextMouseUp = () => {
    if (!planId || readOnly || !activeBookId || typeof window === 'undefined') return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed) return;
    const anchorEl = (sel.anchorNode?.nodeType === 1 ? sel.anchorNode : sel.anchorNode?.parentElement) as HTMLElement | null;
    if (anchorEl?.closest?.('[data-hl-list="true"]')) return;
    const picked = sel.toString().replace(/\s+/g, ' ').trim();
    if (picked.length < 2) return;
    const container = readingBodyRef.current;
    if (container && sel.anchorNode && !container.contains(sel.anchorNode)) return;

    if (highlightMode) {
      sel.removeAllRanges();
      setSelectionPopup(null);
      void handleSaveHighlight(picked, activeHlColor);
      return;
    }

    try {
      const range = sel.getRangeAt(0);
      const r = range.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) return;
      const x = Math.max(96, Math.min(window.innerWidth - 96, r.left + r.width / 2));
      const y = Math.max(52, r.top - 10);
      setSelectionPopup({ text: picked, x, y });
    } catch {
      setSelectionPopup(null);
    }
  };

  const getRelPdfPoint = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = pdfWrapRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    return {
      x: Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)),
    };
  };

  const handlePdfPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!highlightMode || !planId || !activeBookId || e.button !== 0) return;
    const pt = getRelPdfPoint(e);
    if (!pt) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    setPdfDragRect({ startX: pt.x, startY: pt.y, curX: pt.x, curY: pt.y });
  };

  const handlePdfPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!pdfDragRect) return;
    const pt = getRelPdfPoint(e);
    if (!pt) return;
    setPdfDragRect((prev) => (prev ? { ...prev, curX: pt.x, curY: pt.y } : null));
  };

  const handlePdfPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!pdfDragRect) return;
    const pt = getRelPdfPoint(e) || { x: pdfDragRect.curX, y: pdfDragRect.curY };
    const x = Math.min(pdfDragRect.startX, pt.x);
    const y = Math.min(pdfDragRect.startY, pt.y);
    const w = Math.abs(pt.x - pdfDragRect.startX);
    const h = Math.abs(pt.y - pdfDragRect.startY);
    setPdfDragRect(null);
    try {
      e.currentTarget.releasePointerCapture?.(e.pointerId);
    } catch {
      /* ignore */
    }
    if (w >= 0.02 || h >= 0.012) {
      const safeW = Math.max(0.025, w);
      const safeH = Math.max(0.018, h);
      void handleSaveHighlight(
        `p.${pageNo} PDF 영역 형광펜`,
        activeHlColor,
        encodePdfRectNote({ x, y, w: safeW, h: safeH })
      );
    }
  };

  const renderHighlightedText = (text: string) => {
    const segments = splitTextByHighlights(text, textHighlights);
    if (segments.length === 1 && !segments[0].highlight) return text;
    return segments.map((seg, idx) => {
      if (!seg.highlight) return <React.Fragment key={idx}>{seg.text}</React.Fragment>;
      const meta = getHighlighterMeta(seg.highlight.color);
      return (
        <mark
          key={`${seg.highlight.id}_${idx}`}
          className={`rounded-[3px] px-0.5 ${meta.markClass}`}
        >
          {seg.text}
        </mark>
      );
    });
  };

  const handleRemoveHighlight = async (hid: string) => {
    if (!planId || readOnly) return;
    try {
      await api.lectureDeleteHighlight(planId, hid);
      setHighlights((prev) => prev.filter((h) => h.id !== hid));
    } catch (e) {
      onToast?.(e instanceof Error ? e.message : '형광펜 삭제에 실패했습니다.');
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

          {planId && !readOnly && activeBookId && (
            <>
              <span className="mx-1 h-4 w-px bg-lx-border" aria-hidden="true" />
              <div
                className="inline-flex items-center gap-1 rounded-[8px] border border-lx-border bg-lx-rail px-1.5 py-0.5"
                role="group"
                aria-label="형광펜 도구 및 색상 선택"
              >
                <button
                  type="button"
                  aria-pressed={highlightMode}
                  onClick={() => setHighlightMode((v) => !v)}
                  title={highlightMode ? '형광펜 직접 긋기 끄기' : '형광펜 직접 긋기 켜기 (드래그)'}
                  className={`lx-focus-ring chip-nowrap inline-flex items-center gap-1 rounded-[5px] px-1.5 py-0.5 text-[11.5px] font-semibold transition ${
                    highlightMode
                      ? 'bg-lx-ink text-lx-surface shadow-[var(--lx-shadow-xs)]'
                      : 'text-lx-ink-2 hover:bg-lx-elevated hover:text-lx-ink'
                  }`}
                >
                  <Highlighter className="h-3 w-3 shrink-0" />
                  <span>형광펜</span>
                </button>
                <div className="flex items-center gap-1 pl-0.5">
                  {HIGHLIGHTER_COLORS.map((c) => {
                    const selected = activeHlColor === c.id;
                    return (
                      <button
                        key={c.id}
                        type="button"
                        aria-label={`형광펜 색상 ${c.label}`}
                        aria-pressed={selected}
                        title={c.label}
                        onClick={() => selectHlColor(c.id)}
                        className={`lx-focus-ring h-3.5 w-3.5 rounded-full transition ${c.dotClass} ${
                          selected
                            ? 'scale-110 ring-2 ring-lx-ink ring-offset-1 ring-offset-lx-rail'
                            : 'opacity-75 hover:opacity-100'
                        }`}
                      />
                    );
                  })}
                </div>
              </div>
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
      <div
        onScroll={() => {
          if (selectionPopup) setSelectionPopup(null);
        }}
        className="relative min-h-0 flex-1 overflow-y-auto p-4 sm:p-5"
      >
        {highlightMode && planId && !readOnly && activeBookId && (
          <div className="mx-auto mb-3 flex max-w-[760px] items-center justify-between gap-2 rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-[11.5px] text-lx-ink-2 shadow-[var(--lx-shadow-xs)]">
            <span className="inline-flex items-center gap-2">
              <span
                className={`h-2.5 w-2.5 rounded-full ${getHighlighterMeta(activeHlColor).dotClass}`}
                aria-hidden="true"
              />
              <span>
                {viewMode === 'image'
                  ? `PDF 위를 드래그하면 ${getHighlighterMeta(activeHlColor).label} 형광펜이 직접 그어집니다.`
                  : `텍스트 위를 드래그하면 ${getHighlighterMeta(activeHlColor).label} 형광펜이 바로 칠해집니다.`}
              </span>
            </span>
            <button
              type="button"
              onClick={() => setHighlightMode(false)}
              className="lx-focus-ring chip-nowrap rounded px-1.5 py-0.5 font-semibold text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
            >
              완료
            </button>
          </div>
        )}

        {selectionPopup && (
          <div
            data-hl-popup="true"
            style={{ left: `${selectionPopup.x}px`, top: `${selectionPopup.y}px` }}
            className="fixed z-50 flex -translate-x-1/2 -translate-y-full items-center gap-1.5 rounded-full border border-lx-border bg-lx-elevated px-2.5 py-1.5 shadow-[var(--lx-shadow-popover)]"
          >
            <Highlighter className="h-3.5 w-3.5 shrink-0 text-lx-muted" />
            {HIGHLIGHTER_COLORS.map((c) => (
              <button
                key={c.id}
                type="button"
                aria-label={`${c.label} 형광펜 칠하기`}
                title={`${c.label} 형광펜`}
                onClick={() => {
                  const txt = selectionPopup.text;
                  selectHlColor(c.id);
                  setSelectionPopup(null);
                  window.getSelection()?.removeAllRanges();
                  void handleSaveHighlight(txt, c.id);
                }}
                className={`lx-focus-ring h-4 w-4 rounded-full transition hover:scale-110 ${c.dotClass} ${
                  activeHlColor === c.id ? 'ring-2 ring-lx-ink ring-offset-1' : ''
                }`}
              />
            ))}
          </div>
        )}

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
              <div className="flex w-full flex-col items-center gap-4">
              <div
                ref={pdfWrapRef}
                onPointerDown={handlePdfPointerDown}
                onPointerMove={handlePdfPointerMove}
                onPointerUp={handlePdfPointerUp}
                onPointerCancel={() => setPdfDragRect(null)}
                className={`relative inline-block select-none overflow-hidden rounded-xl border border-lx-border bg-white shadow-sm ${
                  highlightMode ? 'cursor-crosshair touch-none' : ''
                }`}
              >
                <img
                  src={imgUrl}
                  alt={`${activeBookTitle} p.${pageNo}`}
                  draggable={false}
                  className="block max-w-full"
                />
                {pdfHighlights.map(({ hl, rect }) => {
                  const meta = getHighlighterMeta(hl.color);
                  return (
                    <div
                      key={hl.id}
                      style={{
                        left: `${rect.x * 100}%`,
                        top: `${rect.y * 100}%`,
                        width: `${rect.w * 100}%`,
                        height: `${rect.h * 100}%`,
                      }}
                      className={`group/hl absolute rounded-[3px] border mix-blend-multiply ${meta.pdfFillClass}`}
                    >
                      {!readOnly && (
                        <button
                          type="button"
                          aria-label="PDF 형광펜 삭제"
                          onPointerDown={(e) => e.stopPropagation()}
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleRemoveHighlight(hl.id);
                          }}
                          className="absolute right-0.5 top-0.5 hidden h-4 w-4 items-center justify-center rounded-full bg-lx-ink text-[11.5px] leading-none text-lx-surface shadow group-hover/hl:flex"
                        >
                          ×
                        </button>
                      )}
                    </div>
                  );
                })}
                {pdfDragRect && (
                  <div
                    style={{
                      left: `${Math.min(pdfDragRect.startX, pdfDragRect.curX) * 100}%`,
                      top: `${Math.min(pdfDragRect.startY, pdfDragRect.curY) * 100}%`,
                      width: `${Math.abs(pdfDragRect.curX - pdfDragRect.startX) * 100}%`,
                      height: `${Math.abs(pdfDragRect.curY - pdfDragRect.startY) * 100}%`,
                    }}
                    className={`pointer-events-none absolute rounded-[3px] border mix-blend-multiply ${
                      getHighlighterMeta(activeHlColor).pdfFillClass
                    }`}
                  />
                )}
              </div>
              {pdfHighlights.length > 0 && (
                <div
                  data-hl-list="true"
                  className="w-full max-w-[680px] space-y-1.5 rounded-xl border border-lx-border bg-lx-rail p-3"
                >
                  <div className="flex items-center gap-1.5 text-[11.5px] font-bold text-lx-ink">
                    <Highlighter className="h-3.5 w-3.5 text-lx-muted" />
                    <span>이 페이지 PDF 형광펜 ({pdfHighlights.length})</span>
                  </div>
                  {pdfHighlights.map(({ hl }) => {
                    const meta = getHighlighterMeta(hl.color);
                    return (
                      <div
                        key={hl.id}
                        className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-[11.5px] ${meta.cardClass}`}
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${meta.dotClass}`} aria-hidden="true" />
                          <span className="truncate text-lx-ink">{meta.label} 영역 표시</span>
                        </div>
                        {!readOnly && (
                          <button
                            type="button"
                            onClick={() => void handleRemoveHighlight(hl.id)}
                            aria-label="PDF 형광펜 삭제"
                            className="shrink-0 rounded p-0.5 text-lx-muted hover:text-lx-danger-ink"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
              </div>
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
            <div
              ref={readingBodyRef}
              onMouseUp={handleTextMouseUp}
              className={`min-h-0 flex-1 overflow-y-auto px-6 py-5 sm:px-7 ${
                highlightMode ? 'cursor-text selection:bg-amber-200/70' : ''
              }`}
            >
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
                        onClick={() => {
                          if (typeof window !== 'undefined' && window.getSelection()?.toString().trim()) return;
                          setSelectedParaId((cur) => (cur === para.id ? null : para.id));
                        }}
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
                              {renderHighlightedText(para.text)}
                            </div>
                          </div>
                        ) : (
                          <p
                            style={{ fontSize: `${fontSize}px` }}
                            className="font-serif leading-[1.88] text-lx-ink-2"
                          >
                            {renderHighlightedText(reflowKoreanPdfText(para.text))}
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
                            disabled={!planId || readOnly}
                            title={!planId ? '강의안을 열거나 만든 뒤 인용을 넣을 수 있습니다.' : readOnly ? '읽기 전용 공유 강의안은 복제 후 편집하세요.' : '현재 강의안에 인용 블록 추가'}
                            onClick={(e) => {
                              e.stopPropagation();
                              onInsertQuote(para, activeBookTitle, activeBookId);
                            }}
                            className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-accent-border bg-lx-accent-soft px-2.5 py-0.5 text-[11.5px] font-semibold text-lx-accent transition hover:bg-lx-accent hover:text-lx-accent-ink disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            <Plus className="h-3 w-3" /> 인용 넣기
                          </button>
                          {planId && !readOnly && (
                            <button
                              type="button"
                              disabled={hlBusy}
                              onClick={(e) => {
                                e.stopPropagation();
                                const targetText = para.kind === 'verse' ? para.text : reflowKoreanPdfText(para.text);
                                void handleSaveHighlight(targetText, activeHlColor);
                              }}
                              title={`선택한 색상(${getHighlighterMeta(activeHlColor).label})으로 문단 형광펜 저장`}
                              className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 text-[11.5px] font-medium text-lx-ink-2 transition hover:border-lx-border-strong hover:bg-lx-hover hover:text-lx-ink disabled:opacity-50"
                            >
                              <span
                                className={`h-2 w-2 rounded-full ${getHighlighterMeta(activeHlColor).dotClass}`}
                                aria-hidden="true"
                              />
                              <Highlighter className="h-3 w-3" /> 형광펜
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                  {highlights.length > 0 && (
                    <div data-hl-list="true" className="mt-4 space-y-1.5 rounded-xl border border-lx-border bg-lx-rail p-3">
                      <div className="flex items-center gap-1.5 text-[11.5px] font-bold text-lx-ink">
                        <Highlighter className="h-3.5 w-3.5 text-lx-muted" />
                        <span>이 페이지 하이라이트 ({highlights.length})</span>
                      </div>
                      {highlights.map((hl) => {
                        const meta = getHighlighterMeta(hl.color);
                        return (
                          <div
                            key={hl.id}
                            className={`flex items-start justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-[11.5px] ${meta.cardClass}`}
                          >
                            <div className="flex min-w-0 items-start gap-2">
                              <span
                                className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${meta.dotClass}`}
                                title={meta.label}
                                aria-hidden="true"
                              />
                              <p className="line-clamp-2 text-lx-ink">{hl.quote}</p>
                            </div>
                            <button
                              type="button"
                              onClick={() => void handleRemoveHighlight(hl.id)}
                              aria-label="하이라이트 삭제"
                              className="shrink-0 rounded p-0.5 text-lx-muted hover:text-lx-danger-ink"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        );
                      })}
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
