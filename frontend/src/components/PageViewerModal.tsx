import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  BookmarkPlus,
  Check,
  ChevronLeft,
  ChevronRight,
  Code2,
  Copy,
  Download,
  FileCode2,
  FileText,
  Highlighter,
  History,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Trash2,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { api, authHeaders, copyTextSafe, triggerTicketDownload } from '../api';
import { getOfflinePageText, type OfflineBundle } from '../offlineStore';
import type { AnnotationItem, DocVersionItem, KeyCiteStatus, OcrBbox } from '../types';
import { MarkdownView } from './MarkdownView';
import { AuthImg } from './ui/AuthImg';
import { LxSkeleton } from './ui/LxPrimitives';

interface Props {
  docId: string;
  notebookId?: string;
  initialPage: number;
  highlightText?: string;
  offlineBundle?: OfflineBundle | null;
  isOfflineMode?: boolean;
  onClose: () => void;
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function buildHighlightRegex(excerpt: string): RegExp | null {
  const cleaned = excerpt
    .replace(/\.\.\./g, ' ')
    .replace(/[•·※▪■◆●]/g, ' ')
    .trim();
  if (!cleaned) return null;

  const rawLines = cleaned
    .split(/[\n\r]+|(?<=[.?!다])\s+/)
    .map((s) => s.trim())
    .filter((s) => s.length >= 6);

  const candidates: string[] = [];
  for (const ln of rawLines) {
    if (ln.length <= 72) {
      candidates.push(ln);
    } else {
      const words = ln.split(/\s+/).filter(Boolean);
      let chunk = '';
      for (const w of words) {
        if ((chunk + ' ' + w).trim().length > 42 && chunk.length >= 10) {
          candidates.push(chunk.trim());
          chunk = w;
        } else {
          chunk = (chunk + ' ' + w).trim();
        }
      }
      if (chunk.length >= 6) candidates.push(chunk.trim());
    }
    if (candidates.length >= 10) break;
  }

  if (candidates.length === 0 && cleaned.length >= 4) {
    candidates.push(cleaned.slice(0, 60));
  }

  const patterns = candidates
    .sort((a, b) => b.length - a.length)
    .slice(0, 8)
    .map((phrase) =>
      phrase
        .split(/\s+/)
        .filter(Boolean)
        .map(escapeRegExp)
        .join('\\s+')
    )
    .filter(Boolean);

  if (patterns.length === 0) return null;
  try {
    return new RegExp(`(${patterns.join('|')})`, 'gi');
  } catch {
    return null;
  }
}

export const PageViewerModal: React.FC<Props> = ({
  docId,
  notebookId = 'mokpo-sarang-church',
  initialPage,
  highlightText = '',
  offlineBundle = null,
  isOfflineMode = false,
  onClose,
}) => {
  const hasHighlight = Boolean(highlightText && highlightText.trim().length >= 4);
  const [pageNo, setPageNo] = useState(initialPage);
  const [viewMode, setViewMode] = useState<'image' | 'text' | 'markdown'>(
    isOfflineMode || hasHighlight ? 'text' : 'image'
  );
  const [mdInfo, setMdInfo] = useState<{
    file_name: string;
    size_bytes: number;
    char_count: number;
    page_count: number;
    updated_at: string;
    content: string;
  } | null>(null);
  const [mdLoading, setMdLoading] = useState(false);
  const [mdError, setMdError] = useState('');
  const [mdSubMode, setMdSubMode] = useState<'preview' | 'raw'>('preview');
  const [copiedMd, setCopiedMd] = useState(false);
  const [meta, setMeta] = useState<{
    doc_title: string;
    file_type: string;
    page_count: number;
    is_ocr: boolean;
    has_original?: boolean;
    text: string;
    bboxes?: OcrBbox[];
    page_offset?: number;
    keycite?: KeyCiteStatus;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [textScale, setTextScale] = useState<'sm' | 'md' | 'lg'>('md');
  const [copiedPage, setCopiedPage] = useState(false);
  const textBoxRef = useRef<HTMLDivElement>(null);
  const scrollAreaRef = useRef<HTMLDivElement>(null);
  const wheelAccumRef = useRef<{ dir: 1 | -1 | 0; sum: number; lastTs: number }>({ dir: 0, sum: 0, lastTs: 0 });
  const pageTurnCooldownRef = useRef(0);
  const touchStartYRef = useRef<number | null>(null);
  const pendingScrollPosRef = useRef<'top' | 'bottom' | null>(null);
  const edgeHintTimerRef = useRef<number | null>(null);
  const [edgeHint, setEdgeHint] = useState<'next' | 'prev' | null>(null);

  // Annotations & Versions drawer state
  const [sideTab, setSideTab] = useState<'none' | 'annotations' | 'versions'>('none');
  const [annotations, setAnnotations] = useState<AnnotationItem[]>([]);
  const [versions, setVersions] = useState<DocVersionItem[]>([]);
  const [newAnnNote, setNewAnnNote] = useState('');
  const [newAnnQuote, setNewAnnQuote] = useState('');
  const [newAnnColor, setNewAnnColor] = useState<'brass' | 'prussian' | 'rose'>('brass');
  const [savingAnn, setSavingAnn] = useState(false);
  const [sideError, setSideError] = useState('');
  const [pageError, setPageError] = useState('');

  useEffect(() => {
    setPageNo(initialPage);
  }, [docId, initialPage]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setPageError('');
    if (isOfflineMode && offlineBundle) {
      const localMeta = getOfflinePageText(offlineBundle, docId, pageNo);
      setMeta(localMeta);
      setViewMode('text');
      setLoading(false);
      return;
    }
    Promise.all([
      api.getPageText(docId, pageNo),
      api.getPageDetail(docId, pageNo).catch(() => null),
    ])
      .then(([res, detail]) => {
        if (!active) return;
        const merged = {
          ...res,
          bboxes: detail?.bboxes || res.bboxes || [],
          page_offset: detail?.page_offset ?? res.page_offset ?? 0,
          keycite: detail?.keycite || res.keycite,
        };
        setMeta(merged);
        if (res.has_original === false) {
          setViewMode((prev) => (prev === 'image' ? (hasHighlight ? 'text' : 'markdown') : prev));
        } else if (res.file_type !== 'pdf') {
          setViewMode('text');
        }
      })
      .catch((err) => {
        if (!active) return;
        if (offlineBundle) {
          const localMeta = getOfflinePageText(offlineBundle, docId, pageNo);
          if (localMeta) {
            setMeta(localMeta);
            setViewMode('text');
            return;
          }
        }
        setPageError(err instanceof Error ? err.message : '페이지 내용을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [docId, pageNo, isOfflineMode, offlineBundle, hasHighlight]);

  useEffect(() => {
    if (isOfflineMode || sideTab === 'none') return;
    setSideError('');
    if (sideTab === 'annotations') {
      api
        .listDocAnnotations(docId)
        .then((r) => setAnnotations(r.annotations || []))
        .catch(() => {
          setAnnotations([]);
          setSideError('주석 목록을 불러오지 못했습니다.');
        });
    } else if (sideTab === 'versions') {
      api
        .listDocVersions(docId)
        .then((r) => setVersions(r.versions || []))
        .catch(() => {
          setVersions([]);
          setSideError('문서 개정 이력을 불러오지 못했습니다.');
        });
    }
  }, [docId, sideTab, isOfflineMode]);

  const activeHighlight =
    hasHighlight && (pageNo === initialPage || pageNo === initialPage + 1) ? highlightText.trim() : '';

  const matchedBboxes = useMemo(() => {
    const boxes = meta?.bboxes || [];
    if (!boxes.length || !activeHighlight) return [] as Array<{ x: number; y: number; w: number; h: number; text?: string }>;
    const normalized = boxes
      .map((b) => {
        const tuple = Array.isArray(b.bbox) && b.bbox.length >= 4 ? b.bbox : null;
        const x = Number(tuple ? tuple[0] : b.x);
        const y = Number(tuple ? tuple[1] : b.y);
        const w = Number(tuple ? tuple[2] : b.w);
        const h = Number(tuple ? tuple[3] : b.h);
        if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(w) || !Number.isFinite(h) || w <= 0 || h <= 0) {
          return null;
        }
        return { x, y, w, h, text: b.text };
      })
      .filter((b): b is { x: number; y: number; w: number; h: number; text: string | undefined } => b !== null);
    if (!normalized.length) return [];
    const tokens = activeHighlight
      .replace(/[^\w가-힣\s]/g, ' ')
      .split(/\s+/)
      .filter((t) => t.length >= 2)
      .slice(0, 12);
    if (tokens.length === 0) return normalized.slice(0, 6);
    const hits = normalized.filter((b) => {
      const txt = (b.text || '').toLowerCase();
      return txt && tokens.some((tk) => txt.includes(tk.toLowerCase()));
    });
    return hits.length > 0 ? hits : normalized.slice(0, 3);
  }, [meta?.bboxes, activeHighlight]);

  const highlightedNodes = useMemo(() => {
    const rawText = meta?.text || '';
    if (!rawText) return { nodes: null as React.ReactNode, matchCount: 0 };
    if (!activeHighlight) return { nodes: rawText, matchCount: 0 };

    const regex = buildHighlightRegex(activeHighlight);
    if (!regex) return { nodes: rawText, matchCount: 0 };

    const parts: React.ReactNode[] = [];
    let lastIndex = 0;
    let matchCount = 0;
    let m: RegExpExecArray | null;
    regex.lastIndex = 0;
    while ((m = regex.exec(rawText)) !== null) {
      if (m[0].length === 0) {
        regex.lastIndex += 1;
        continue;
      }
      if (m.index > lastIndex) {
        parts.push(rawText.slice(lastIndex, m.index));
      }
      matchCount += 1;
      parts.push(
        <mark
          key={`hl_${m.index}_${matchCount}`}
          data-cite-hit={matchCount === 1 ? '1' : undefined}
          className="rounded bg-amber-200/90 px-0.5 font-medium text-lx-ink ring-1 ring-amber-300/80 dark:bg-amber-400/25 dark:text-amber-100 dark:ring-amber-400/40"
        >
          {m[0]}
        </mark>
      );
      lastIndex = m.index + m[0].length;
      if (matchCount >= 40) break;
    }
    if (lastIndex < rawText.length) {
      parts.push(rawText.slice(lastIndex));
    }
    return { nodes: matchCount > 0 ? parts : rawText, matchCount };
  }, [meta?.text, activeHighlight]);

  useEffect(() => {
    if (viewMode === 'text' && highlightedNodes.matchCount > 0 && textBoxRef.current) {
      const hit = textBoxRef.current.querySelector('[data-cite-hit="1"]');
      if (hit) {
        hit.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  }, [viewMode, highlightedNodes.matchCount, pageNo]);

  const pageCount = meta?.page_count || pageNo;
  const [zoom, setZoom] = useState(100);
  const [imgLoading, setImgLoading] = useState(false);

  const loadDocumentMarkdown = (refresh = false) => {
    if (isOfflineMode) {
      setMdError('오프라인 모드에서는 전체 .md 파일 로드를 지원하지 않습니다.');
      return;
    }
    setMdLoading(true);
    setMdError('');
    api
      .getDocumentMarkdown(docId, refresh)
      .then((res) => {
        setMdInfo({
          file_name: res.file_name,
          size_bytes: res.size_bytes,
          char_count: res.char_count,
          page_count: res.page_count,
          updated_at: res.updated_at,
          content: res.content,
        });
      })
      .catch((e) => {
        setMdError(e instanceof Error ? e.message : 'Markdown 변환을 불러오지 못했습니다.');
      })
      .finally(() => setMdLoading(false));
  };

  useEffect(() => {
    if (viewMode === 'markdown' && !mdInfo && !mdLoading && !mdError) {
      loadDocumentMarkdown(false);
    }
  }, [viewMode, docId]);

  useEffect(() => {
    setMdInfo(null);
    setMdError('');
  }, [docId]);

  const [imgNotice, setImgNotice] = useState('');
  const [pageDraft, setPageDraft] = useState(String(pageNo));

  useEffect(() => {
    setPageDraft(String(pageNo));
    if (viewMode === 'image' && meta?.file_type === 'pdf') {
      setImgLoading(true);
      setImgNotice('');
    }
    if (scrollAreaRef.current) {
      const targetPos = pendingScrollPosRef.current;
      if (targetPos === 'bottom' && viewMode !== 'image') {
        window.requestAnimationFrame(() => {
          if (scrollAreaRef.current) {
            scrollAreaRef.current.scrollTop = scrollAreaRef.current.scrollHeight;
          }
          pendingScrollPosRef.current = null;
        });
      } else if (targetPos === 'top' || targetPos === null) {
        scrollAreaRef.current.scrollTop = 0;
        if (viewMode !== 'image') pendingScrollPosRef.current = null;
      }
    }
  }, [pageNo, viewMode, meta?.file_type]);

  useEffect(() => {
    return () => {
      if (edgeHintTimerRef.current !== null) {
        window.clearTimeout(edgeHintTimerRef.current);
      }
    };
  }, []);

  const showEdgeHintBrief = (dir: 'next' | 'prev') => {
    setEdgeHint(dir);
    if (edgeHintTimerRef.current !== null) {
      window.clearTimeout(edgeHintTimerRef.current);
    }
    edgeHintTimerRef.current = window.setTimeout(() => setEdgeHint(null), 900);
  };

  const triggerEdgePageTurn = (dir: 'next' | 'prev') => {
    const now = Date.now();
    if (now < pageTurnCooldownRef.current) return;
    if (dir === 'next' && pageNo < pageCount) {
      pageTurnCooldownRef.current = now + 520;
      wheelAccumRef.current = { dir: 0, sum: 0, lastTs: 0 };
      pendingScrollPosRef.current = 'top';
      setEdgeHint(null);
      setPageNo((p) => Math.min(pageCount, p + 1));
    } else if (dir === 'prev' && pageNo > 1) {
      pageTurnCooldownRef.current = now + 520;
      wheelAccumRef.current = { dir: 0, sum: 0, lastTs: 0 };
      pendingScrollPosRef.current = 'bottom';
      setEdgeHint(null);
      setPageNo((p) => Math.max(1, p - 1));
    }
  };

  const handleViewerWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    if (viewMode === 'markdown' || loading || e.ctrlKey || e.metaKey) return;
    const el = scrollAreaRef.current;
    if (!el) return;
    const now = Date.now();
    if (now < pageTurnCooldownRef.current) return;

    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 6;
    const atTop = el.scrollTop <= 4;

    if (e.deltaY > 0 && atBottom && pageNo < pageCount) {
      const prev = wheelAccumRef.current;
      const sum = prev.dir === 1 && now - prev.lastTs < 380 ? prev.sum + e.deltaY : e.deltaY;
      wheelAccumRef.current = { dir: 1, sum, lastTs: now };
      if (sum >= 150) {
        triggerEdgePageTurn('next');
      } else if (sum >= 35) {
        showEdgeHintBrief('next');
      }
    } else if (e.deltaY < 0 && atTop && pageNo > 1) {
      const prev = wheelAccumRef.current;
      const absDelta = Math.abs(e.deltaY);
      const sum = prev.dir === -1 && now - prev.lastTs < 380 ? prev.sum + absDelta : absDelta;
      wheelAccumRef.current = { dir: -1, sum, lastTs: now };
      if (sum >= 150) {
        triggerEdgePageTurn('prev');
      } else if (sum >= 35) {
        showEdgeHintBrief('prev');
      }
    } else {
      wheelAccumRef.current = { dir: 0, sum: 0, lastTs: now };
    }
  };

  const handleViewerTouchStart = (e: React.TouchEvent<HTMLDivElement>) => {
    if (viewMode === 'markdown' || loading || e.touches.length !== 1) return;
    touchStartYRef.current = e.touches[0].clientY;
  };

  const handleViewerTouchEnd = (e: React.TouchEvent<HTMLDivElement>) => {
    if (viewMode === 'markdown' || loading || touchStartYRef.current === null || e.changedTouches.length !== 1) return;
    const el = scrollAreaRef.current;
    const startY = touchStartYRef.current;
    touchStartYRef.current = null;
    if (!el) return;
    const endY = e.changedTouches[0].clientY;
    const diff = startY - endY;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 8;
    const atTop = el.scrollTop <= 4;
    if (atBottom && diff >= 70 && pageNo < pageCount) {
      triggerEdgePageTurn('next');
    } else if (atTop && diff <= -70 && pageNo > 1) {
      triggerEdgePageTurn('prev');
    }
  };

  useEffect(() => {
    if (isOfflineMode || viewMode !== 'image' || meta?.file_type !== 'pdf') return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      for (const target of [pageNo + 1, pageNo - 1]) {
        if (target >= 1 && target <= pageCount) {
          void fetch(`/api/documents/${encodeURIComponent(docId)}/page/${target}.png?dpi=180`, {
            headers: authHeaders(),
            credentials: 'include',
            signal: controller.signal,
          }).catch(() => {});
        }
      }
    }, 300);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [docId, pageNo, pageCount, viewMode, meta?.file_type, isOfflineMode]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopImmediatePropagation();
        onClose();
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA') return;
      if (e.key === 'ArrowLeft') setPageNo((p) => Math.max(1, p - 1));
      else if (e.key === 'ArrowRight') setPageNo((p) => Math.min(pageCount, p + 1));
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [onClose, pageCount]);

  const commitPageJump = () => {
    const parsed = parseInt(pageDraft, 10);
    if (!Number.isNaN(parsed)) {
      const clamped = Math.min(pageCount, Math.max(1, parsed));
      setPageNo(clamped);
      setPageDraft(String(clamped));
    } else {
      setPageDraft(String(pageNo));
    }
  };

  const handleAddAnnotation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newAnnNote.trim() || savingAnn) return;
    setSavingAnn(true);
    setSideError('');
    try {
      const res = await api.createDocAnnotation(docId, {
        notebook_id: notebookId,
        page_no: pageNo,
        quote_selector: newAnnQuote.trim() || activeHighlight.slice(0, 120),
        color: newAnnColor,
        note: newAnnNote.trim(),
      });
      setAnnotations((prev) => [res.annotation, ...prev]);
      setNewAnnNote('');
      setNewAnnQuote('');
    } catch (err) {
      setSideError(err instanceof Error ? err.message : '주석을 저장하지 못했습니다.');
    } finally {
      setSavingAnn(false);
    }
  };

  const handleDeleteAnnotation = async (annId: string) => {
    setSideError('');
    try {
      await api.deleteDocAnnotation(docId, annId);
      setAnnotations((prev) => prev.filter((a) => a.id !== annId));
    } catch (err) {
      setSideError(err instanceof Error ? err.message : '주석을 삭제하지 못했습니다.');
    }
  };

  const printedPageNum = meta?.page_offset ? pageNo - meta.page_offset : null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={meta?.doc_title || '원본 페이지 보기'}
        data-modal="page-viewer"
        className="modal-enter flex h-[min(90dvh,820px)] w-full max-w-5xl flex-col overflow-hidden rounded-xl border border-lx-border bg-lx-surface shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-4 py-3">
          <div className="min-w-[140px] flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="truncate text-sm font-semibold text-lx-ink">{meta?.doc_title || '원본 페이지 보기'}</h3>
              {meta?.keycite?.status && (
                <span
                  className={`chip-nowrap rounded px-2 py-0.5 text-[11.5px] font-semibold ${
                    meta.keycite.status === 'superseded'
                      ? 'bg-lx-danger-bg text-lx-danger-ink'
                      : meta.keycite.status === 'valid'
                        ? 'bg-lx-positive-bg text-lx-positive-ink'
                        : 'bg-lx-warn-bg text-lx-warn-ink'
                  }`}
                >
                  {meta.keycite.status === 'superseded'
                    ? '개정 대체됨'
                    : meta.keycite.status === 'has_proviso'
                      ? '단서 조항 있음'
                      : meta.keycite.status === 'valid'
                        ? '현행 유효'
                        : meta.keycite.tier_label || meta.keycite.status}
                </span>
              )}
            </div>
            <p className="text-[11.5px] text-lx-muted tabular-nums-safe">
              {pageNo} / {pageCount}쪽
              {printedPageNum && printedPageNum > 0 ? ` (인쇄 본문 ${printedPageNum}쪽)` : ''}
              {meta?.is_ocr ? ' · OCR 추출 페이지' : ''}
              {meta?.has_original === false ? ' · 초경량 .md.gz 보관' : ''}
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-1.5">
            {meta?.file_type === 'pdf' && viewMode === 'image' && (
              <div className="inline-flex items-center gap-0.5 rounded-lg border border-lx-border bg-lx-elevated px-1 py-0.5">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(75, z - 25))}
                  aria-label="축소"
                  className="rounded p-1 text-lx-muted hover:bg-lx-hover"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setZoom(100)}
                  title="100% 맞춤"
                  className="px-1 font-mono text-[11.5px] font-semibold tabular-nums text-lx-ink-2"
                >
                  {zoom}%
                </button>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(225, z + 25))}
                  aria-label="확대"
                  className="rounded p-1 text-lx-muted hover:bg-lx-hover"
                >
                  <ZoomIn className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
            <div className="inline-flex rounded-lg border border-lx-border bg-lx-subtle p-0.5">
              {meta?.file_type === 'pdf' && meta?.has_original !== false && (
                <button
                  type="button"
                  onClick={() => setViewMode('image')}
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                    viewMode === 'image' ? 'bg-lx-elevated text-lx-ink shadow-2xs' : 'text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  <ImageIcon className="h-3 w-3" />
                  <span>원본 스캔</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => setViewMode('text')}
                className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                  viewMode === 'text' ? 'bg-lx-elevated text-lx-accent shadow-2xs' : 'text-lx-muted hover:text-lx-ink'
                }`}
              >
                <FileText className="h-3 w-3" />
                <span>{activeHighlight ? '원문 하이라이트' : '텍스트'}</span>
              </button>
              {!isOfflineMode && (
                <button
                  type="button"
                  onClick={() => setViewMode('markdown')}
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                    viewMode === 'markdown' ? 'bg-lx-elevated text-lx-accent shadow-2xs' : 'text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  <FileCode2 className="h-3 w-3" />
                  <span>Markdown</span>
                </button>
              )}
            </div>

            {!isOfflineMode && (
              <>
                <button
                  type="button"
                  onClick={() => setSideTab((t) => (t === 'annotations' ? 'none' : 'annotations'))}
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition ${
                    sideTab === 'annotations'
                      ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                      : 'border-lx-border bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover'
                  }`}
                >
                  <BookmarkPlus className="h-3.5 w-3.5" />
                  <span>주석</span>
                </button>
                <button
                  type="button"
                  onClick={() => setSideTab((t) => (t === 'versions' ? 'none' : 'versions'))}
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition ${
                    sideTab === 'versions'
                      ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                      : 'border-lx-border bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover'
                  }`}
                >
                  <History className="h-3.5 w-3.5" />
                  <span>이력</span>
                </button>
                <button
                  type="button"
                  title="전체 문서를 Markdown(.md) 파일로 다운로드"
                  onClick={() =>
                    void triggerTicketDownload(
                      `/api/documents/${encodeURIComponent(docId)}/markdown/download`,
                      `${meta?.doc_title || 'document'}.md`
                    )
                  }
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 font-mono text-[11.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
                >
                  <Download className="h-3 w-3" />
                  <span>.md</span>
                </button>
              </>
            )}

            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Cited Excerpt Callout Banner */}
        {activeHighlight && (
          <div className="flex items-start justify-between gap-3 border-b border-lx-border bg-lx-warn-bg px-4 py-2.5">
            <div className="flex min-w-0 flex-1 items-start gap-2">
              <Highlighter className="mt-0.5 h-3.5 w-3.5 shrink-0 text-lx-warn-ink" />
              <div className="min-w-0 flex-1">
                <p className="text-[11.5px] font-semibold text-lx-warn-ink">
                  인용 근거 구절 {highlightedNodes.matchCount > 0 ? `(본문 내 ${highlightedNodes.matchCount}곳 자동 강조)` : '(이 페이지 발췌)'}
                  {matchedBboxes.length > 0 ? ` · 스캔 영역 ${matchedBboxes.length}곳 좌표 표식` : ''}
                </p>
                <p className="mt-0.5 line-clamp-2 text-[11.5px] leading-relaxed text-lx-ink-2">
                  {activeHighlight}
                </p>
              </div>
            </div>
            {meta?.file_type === 'pdf' && meta?.has_original !== false && !isOfflineMode && (
              <button
                type="button"
                onClick={() => setViewMode(viewMode === 'text' ? 'image' : 'text')}
                className="chip-nowrap shrink-0 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                {viewMode === 'text' ? '원본 스캔 보기' : '하이라이트 보기'}
              </button>
            )}
          </div>
        )}

        <div className="relative flex min-h-0 flex-1 overflow-hidden">
          {edgeHint && (
            <div className="pointer-events-none absolute inset-x-0 z-20 flex justify-center px-4" style={{ [edgeHint === 'next' ? 'bottom' : 'top']: '16px' }}>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-lx-accent-border bg-lx-elevated/95 px-3.5 py-1.5 text-[12px] font-semibold text-lx-accent shadow-lg backdrop-blur-xs">
                {edgeHint === 'next'
                  ? `계속 내리면 다음 쪽 (${Math.min(pageCount, pageNo + 1)}쪽)`
                  : `계속 올리면 이전 쪽 (${Math.max(1, pageNo - 1)}쪽)`}
              </span>
            </div>
          )}
          <div
            ref={scrollAreaRef}
            onWheel={handleViewerWheel}
            onTouchStart={handleViewerTouchStart}
            onTouchEnd={handleViewerTouchEnd}
            className="flex-1 overflow-auto bg-lx-rail p-3 sm:p-5"
          >
            {imgNotice && (
              <div className="mx-auto mb-3 max-w-2xl rounded-lg border border-lx-border bg-lx-warn-bg px-3 py-1.5 text-center text-[11.5px] text-lx-warn-ink">
                {imgNotice}
              </div>
            )}
            {pageError && (
              <div className="mx-auto mb-3 max-w-2xl rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-center text-[11.5px] font-medium text-lx-danger-ink">
                {pageError}
              </div>
            )}
            {viewMode === 'markdown' ? (
              <div className="mx-auto max-w-3xl overflow-hidden rounded-xl border border-lx-border bg-lx-elevated shadow-[var(--lx-shadow-xs)]">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-4 py-2">
                  <div className="flex min-w-0 flex-wrap items-center gap-2 text-[11.5px] text-lx-muted">
                    <div className="inline-flex items-center gap-0.5 rounded-md border border-lx-border bg-lx-surface p-0.5">
                      <button
                        type="button"
                        onClick={() => setMdSubMode('preview')}
                        className={`rounded px-2 py-0.5 font-medium transition ${
                          mdSubMode === 'preview'
                            ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)]'
                            : 'text-lx-muted hover:text-lx-ink'
                        }`}
                      >
                        미리보기
                      </button>
                      <button
                        type="button"
                        onClick={() => setMdSubMode('raw')}
                        className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-medium transition ${
                          mdSubMode === 'raw'
                            ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)]'
                            : 'text-lx-muted hover:text-lx-ink'
                        }`}
                      >
                        <Code2 className="h-3 w-3" />
                        <span>원문 코드</span>
                      </button>
                    </div>
                    {mdInfo && (
                      <span className="truncate font-mono text-[11.5px] tabular-nums-safe">
                        {mdInfo.file_name} · {(mdInfo.size_bytes / 1024).toFixed(1)} KB · {mdInfo.char_count.toLocaleString()}자
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={mdLoading}
                      onClick={() => loadDocumentMarkdown(true)}
                      title="페이지 원문에서 .md 다시 생성"
                      className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2 py-1 text-[11.5px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
                    >
                      <RefreshCw className={`h-3 w-3 ${mdLoading ? 'animate-spin' : ''}`} />
                      <span>다시 변환</span>
                    </button>
                    <button
                      type="button"
                      disabled={!mdInfo?.content}
                      onClick={() => {
                        if (!mdInfo?.content) return;
                        void copyTextSafe(mdInfo.content).then((ok) => {
                          if (ok) {
                            setCopiedMd(true);
                            window.setTimeout(() => setCopiedMd(false), 1600);
                          }
                        });
                      }}
                      className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2 py-1 text-[11.5px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
                    >
                      {copiedMd ? <Check className="h-3 w-3 text-lx-positive-ink" /> : <Copy className="h-3 w-3" />}
                      <span>{copiedMd ? '복사됨' : '복사'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void triggerTicketDownload(
                          `/api/documents/${encodeURIComponent(docId)}/markdown/download`,
                          `${meta?.doc_title || 'document'}.md`
                        )
                      }
                      className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink transition hover:opacity-90"
                    >
                      <Download className="h-3 w-3" />
                      <span>.md 다운로드</span>
                    </button>
                  </div>
                </div>
                {mdLoading ? (
                  <div className="space-y-3 p-8 text-xs text-lx-muted">
                    <LxSkeleton lines={5} />
                    <div className="text-center">Markdown 변환·불러오는 중…</div>
                  </div>
                ) : mdError ? (
                  <div className="p-8 text-center text-xs text-lx-danger-ink">{mdError}</div>
                ) : mdSubMode === 'raw' ? (
                  <pre className="max-h-[62vh] overflow-auto p-5 font-mono text-[12px] leading-relaxed whitespace-pre-wrap text-lx-ink-2">
                    {mdInfo?.content || ''}
                  </pre>
                ) : (
                  <div className="max-h-[62vh] overflow-auto p-5 sm:p-6">
                    <MarkdownView
                      content={(mdInfo?.content || '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n+/, '')}
                    />
                  </div>
                )}
              </div>
            ) : loading ? (
              <div className="p-8">
                <LxSkeleton lines={6} />
              </div>
            ) : viewMode === 'image' && meta?.file_type === 'pdf' ? (
              <div className="relative flex min-h-[200px] justify-center">
                {imgLoading && (
                  <div className="pointer-events-none absolute inset-x-0 top-10 flex justify-center">
                    <span className="rounded-full bg-lx-surface px-3 py-1 text-xs text-lx-muted shadow-xs">
                      페이지 이미지 불러오는 중...
                    </span>
                  </div>
                )}
                <div
                  data-paper="a4"
                  style={zoom === 100 ? undefined : { width: `${zoom}%`, maxWidth: 'none' }}
                  className={`relative ${zoom === 100 ? 'max-w-full' : ''} overflow-hidden rounded-lg border border-lx-border bg-white shadow-[0_6px_28px_rgba(17,24,39,0.12)]`}
                >
                  <AuthImg
                    src={`/api/documents/${encodeURIComponent(docId)}/page/${pageNo}.png?dpi=180`}
                    alt={`${meta.doc_title} ${pageNo}쪽`}
                    onLoad={() => {
                      setImgLoading(false);
                      if (scrollAreaRef.current) {
                        if (pendingScrollPosRef.current === 'bottom') {
                          scrollAreaRef.current.scrollTop = scrollAreaRef.current.scrollHeight;
                        } else if (pendingScrollPosRef.current === 'top') {
                          scrollAreaRef.current.scrollTop = 0;
                        }
                        pendingScrollPosRef.current = null;
                      }
                    }}
                    onError={() => {
                      setImgLoading(false);
                      setImgNotice('스캔 이미지를 불러오지 못해 텍스트 원문 보기로 전환했습니다.');
                      setViewMode('text');
                    }}
                    className={`block w-full transition-opacity ${
                      imgLoading ? 'opacity-50' : 'opacity-100'
                    }`}
                  />
                  {/* Yellow Bbox Highlight Overlay from pages.ocr_bboxes_json */}
                  {matchedBboxes.map((box, bIdx) => (
                    <div
                      key={bIdx}
                      title={box.text || '근거 영역'}
                      style={{
                        left: `${Math.max(0, Math.min(1, box.x)) * 100}%`,
                        top: `${Math.max(0, Math.min(1, box.y)) * 100}%`,
                        width: `${Math.max(0.01, Math.min(1, box.w)) * 100}%`,
                        height: `${Math.max(0.01, Math.min(1, box.h)) * 100}%`,
                      }}
                      className="pointer-events-none absolute rounded-[2px] border border-amber-500/80 bg-amber-300/35 mix-blend-multiply"
                    />
                  ))}
                </div>
              </div>
            ) : (
              <div className="mx-auto max-w-2xl overflow-hidden rounded-xl border border-lx-border bg-lx-elevated shadow-[var(--lx-shadow-xs)]">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-4 py-2">
                  <div className="inline-flex items-center gap-0.5 rounded-md border border-lx-border bg-lx-surface p-0.5 text-[11.5px]">
                    {(
                      [
                        { id: 'sm', label: '작게' },
                        { id: 'md', label: '보통' },
                        { id: 'lg', label: '크게' },
                      ] as const
                    ).map((sz) => (
                      <button
                        key={sz.id}
                        type="button"
                        onClick={() => setTextScale(sz.id)}
                        className={`rounded px-2 py-0.5 font-medium transition ${
                          textScale === sz.id
                            ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)]'
                            : 'text-lx-muted hover:text-lx-ink'
                        }`}
                      >
                        {sz.label}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    disabled={!meta?.text}
                    onClick={() => {
                      if (!meta?.text) return;
                      void copyTextSafe(meta.text).then((ok) => {
                        if (ok) {
                          setCopiedPage(true);
                          window.setTimeout(() => setCopiedPage(false), 1600);
                        }
                      });
                    }}
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
                  >
                    {copiedPage ? <Check className="h-3 w-3 text-lx-positive-ink" /> : <Copy className="h-3 w-3" />}
                    <span>{copiedPage ? '복사됨' : '페이지 복사'}</span>
                  </button>
                </div>
                <div
                  ref={textBoxRef}
                  className={`p-5 whitespace-pre-wrap font-serif text-lx-ink-2 sm:p-6 ${
                    textScale === 'sm'
                      ? 'text-[13px] leading-[1.72]'
                      : textScale === 'lg'
                        ? 'text-[16px] leading-[1.88]'
                        : 'text-[14.5px] leading-[1.82]'
                  }`}
                >
                  {highlightedNodes.nodes || '추출된 텍스트가 없습니다.'}
                </div>
              </div>
            )}
            {viewMode !== 'markdown' && !loading && pageNo < pageCount && (
              <div className="mt-4 flex justify-center">
                <span className="text-[11.5px] text-lx-muted">
                  맨 아래에서 스크롤을 내리면 다음 쪽({pageNo + 1}쪽)으로 이동합니다
                </span>
              </div>
            )}
          </div>

          {/* Annotations / Version History Side Drawer */}
          {sideTab !== 'none' && (
            <aside className="absolute inset-y-0 right-0 z-30 w-[min(86vw,320px)] overflow-y-auto border-l border-lx-border bg-lx-surface p-3.5 shadow-xl md:static md:w-80 md:shrink-0 md:shadow-none">
              {sideError && (
                <div className="mb-2.5 flex items-center justify-between gap-2 rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-2.5 py-1.5 text-[11.5px] text-lx-danger-ink">
                  <span className="min-w-0 flex-1">{sideError}</span>
                  <button type="button" onClick={() => setSideError('')} aria-label="오류 닫기" className="shrink-0">
                    <X className="h-3 w-3" />
                  </button>
                </div>
              )}
              {sideTab === 'annotations' ? (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-xs font-semibold text-lx-ink">원문 주석 · 형광펜 ({annotations.length})</h4>
                    <button
                      type="button"
                      onClick={() => setSideTab('none')}
                      aria-label="주석 창 닫기"
                      className="rounded p-1 text-lx-muted hover:bg-lx-hover"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <form onSubmit={handleAddAnnotation} className="space-y-2 rounded-lg border border-lx-border bg-lx-rail p-2.5">
                    <input
                      type="text"
                      value={newAnnQuote}
                      onChange={(e) => setNewAnnQuote(e.target.value)}
                      placeholder="인용 구절 (선택)"
                      className="lx-focus-ring w-full rounded border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs text-lx-ink"
                    />
                    <textarea
                      rows={2}
                      value={newAnnNote}
                      onChange={(e) => setNewAnnNote(e.target.value)}
                      placeholder={`${pageNo}쪽 주석 메모 입력...`}
                      className="lx-focus-ring w-full rounded border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs text-lx-ink"
                    />
                    <div className="flex items-center justify-between gap-2">
                      <select
                        aria-label="주석 강조 색상"
                        value={newAnnColor}
                        onChange={(e) => setNewAnnColor(e.target.value as 'brass' | 'prussian' | 'rose')}
                        className="rounded border border-lx-border bg-lx-surface px-2 py-1 text-[11.5px] text-lx-ink"
                      >
                        <option value="brass">황동색 (성경·조문)</option>
                        <option value="prussian">프러시안 (실무)</option>
                        <option value="rose">주의 강조</option>
                      </select>
                      <button
                        type="submit"
                        disabled={!newAnnNote.trim() || savingAnn}
                        className="chip-nowrap rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink disabled:opacity-45"
                      >
                        {savingAnn ? '저장 중...' : '주석 추가'}
                      </button>
                    </div>
                  </form>

                  {annotations.length === 0 ? (
                    <p className="py-4 text-center text-[11.5px] text-lx-muted">등록된 주석이 없습니다.</p>
                  ) : (
                    <div className="space-y-2">
                      {annotations.map((ann) => (
                        <div key={ann.id} className="rounded-lg border border-lx-border bg-lx-rail p-2.5 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => setPageNo(ann.page_no)}
                              className="font-mono text-[11.5px] font-semibold text-lx-accent hover:underline"
                            >
                              p.{ann.page_no}
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleDeleteAnnotation(ann.id)}
                              aria-label="주석 삭제"
                              className="rounded p-1 text-lx-muted hover:text-lx-danger-ink"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                          {ann.quote_selector && (
                            <p className="mt-1 rounded bg-lx-scripture-bg px-2 py-1 text-[11.5px] text-lx-scripture-ink">
                              “{ann.quote_selector}”
                            </p>
                          )}
                          <p className="mt-1 text-xs leading-relaxed text-lx-ink">{ann.note}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-xs font-semibold text-lx-ink">문서 개정 이력 ({versions.length})</h4>
                    <button
                      type="button"
                      onClick={() => setSideTab('none')}
                      aria-label="이력 창 닫기"
                      className="rounded p-1 text-lx-muted hover:bg-lx-hover"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  {versions.length === 0 ? (
                    <p className="py-4 text-center text-[11.5px] text-lx-muted">저장된 개정 스냅샷이 없습니다.</p>
                  ) : (
                    <div className="space-y-2">
                      {versions.map((v) => (
                        <div key={v.id} className="rounded-lg border border-lx-border bg-lx-rail p-2.5 text-xs">
                          <div className="flex items-center justify-between">
                            <span className="font-mono font-semibold text-lx-accent">v{v.version_no}</span>
                            <span className="font-mono text-[11.5px] text-lx-muted">{v.created_at.slice(0, 10)}</span>
                          </div>
                          {v.note && <p className="mt-1 font-medium text-lx-ink">{v.note}</p>}
                          {v.diff_summary && <p className="mt-0.5 text-[11.5px] text-lx-muted">{v.diff_summary}</p>}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </aside>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-lx-border bg-lx-rail px-4 py-2.5">
          <button
            type="button"
            disabled={pageNo <= 1}
            onClick={() => setPageNo((p) => Math.max(1, p - 1))}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-semibold text-lx-ink-2 hover:bg-lx-hover disabled:opacity-40"
          >
            <ChevronLeft className="h-4 w-4" />
            <span>이전 쪽</span>
          </button>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              commitPageJump();
            }}
            className="flex items-center gap-1.5 text-xs font-medium text-lx-muted"
          >
            <input
              type="text"
              inputMode="numeric"
              aria-label="이동할 페이지 번호"
              value={pageDraft}
              onChange={(e) => setPageDraft(e.target.value.replace(/[^\d]/g, ''))}
              onBlur={commitPageJump}
              className="lx-focus-ring w-12 rounded-md border border-lx-border-strong bg-lx-surface px-1.5 py-0.5 text-center text-xs font-semibold tabular-nums text-lx-ink focus:border-lx-accent-border"
            />
            <span>/ {pageCount}</span>
          </form>

          <button
            type="button"
            disabled={pageNo >= pageCount}
            onClick={() => setPageNo((p) => Math.min(pageCount, p + 1))}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-semibold text-lx-ink-2 hover:bg-lx-hover disabled:opacity-40"
          >
            <span>다음 쪽</span>
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
};
