import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronLeft, ChevronRight, Code2, Copy, Download, FileCode2, FileText, Highlighter, Image as ImageIcon, Loader2, RefreshCw, X, ZoomIn, ZoomOut } from 'lucide-react';
import { api, safeAssetUrl, triggerTicketDownload } from '../api';
import { getOfflinePageText, type OfflineBundle } from '../offlineStore';
import { MarkdownView } from './MarkdownView';

interface Props {
  docId: string;
  initialPage: number;
  highlightText?: string;
  offlineBundle?: OfflineBundle | null;
  isOfflineMode?: boolean;
  onClose: () => void;
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Extracts meaningful phrases from a citation excerpt so we can accurately highlight
 * the cited clause even when PDF OCR has minor line-break differences.
 */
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
      // Take sliding chunks of up to 48 chars so line wraps don't prevent matches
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

  // Fallback to individual distinctive Korean/numeric tokens >= 3 chars if needed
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
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [textScale, setTextScale] = useState<'sm' | 'md' | 'lg'>('md');
  const [copiedPage, setCopiedPage] = useState(false);
  const textBoxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    if (isOfflineMode && offlineBundle) {
      const localMeta = getOfflinePageText(offlineBundle, docId, pageNo);
      setMeta(localMeta);
      setViewMode('text');
      setLoading(false);
      return;
    }
    api
      .getPageText(docId, pageNo)
      .then((res) => {
        if (!active) return;
        setMeta(res);
        if (res.has_original === false) {
          setViewMode(hasHighlight ? 'text' : 'markdown');
        } else if (res.file_type !== 'pdf') {
          setViewMode('text');
        }
      })
      .catch(() => {
        if (!active || !offlineBundle) return;
        const localMeta = getOfflinePageText(offlineBundle, docId, pageNo);
        if (localMeta) {
          setMeta(localMeta);
          setViewMode('text');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [docId, pageNo, isOfflineMode, offlineBundle]);

  const activeHighlight =
    hasHighlight && (pageNo === initialPage || pageNo === initialPage + 1) ? highlightText.trim() : '';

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
          className="rounded bg-amber-200/90 px-0.5 font-medium text-[#18181b] ring-1 ring-amber-300/80 dark:bg-amber-400/25 dark:text-amber-100 dark:ring-amber-400/40"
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
  }, [pageNo, viewMode, meta?.file_type]);

  // Debounced adjacent PDF page prefetch in online mode (avoids flood during rapid flips)
  useEffect(() => {
    if (isOfflineMode || viewMode !== 'image' || meta?.file_type !== 'pdf') return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      for (const target of [pageNo + 1, pageNo - 1]) {
        if (target >= 1 && target <= pageCount) {
          void fetch(safeAssetUrl(`/api/documents/${encodeURIComponent(docId)}/page/${target}.png?dpi=180`), {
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
        onClose();
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA') return;
      if (e.key === 'ArrowLeft') setPageNo((p) => Math.max(1, p - 1));
      else if (e.key === 'ArrowRight') setPageNo((p) => Math.min(pageCount, p + 1));
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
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
        className="modal-enter flex h-[min(90dvh,800px)] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-lx-border bg-lx-surface shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-4 py-3">
          <div className="min-w-[140px] flex-1">
            <h3 className="truncate text-sm font-semibold text-[#18181b]">{meta?.doc_title || '원본 페이지 보기'}</h3>
            <p className="text-[11px] text-[#71717a] tabular-nums-safe">
              {pageNo} / {pageCount}쪽 {meta?.is_ocr ? '· OCR 추출 페이지' : ''}{meta?.has_original === false ? ' · 초경량 .md.gz 보관' : ''}
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-1.5">
            {meta?.file_type === 'pdf' && viewMode === 'image' && (
              <div className="inline-flex items-center gap-0.5 rounded-lg border border-black/[0.08] bg-white px-1 py-0.5">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(75, z - 25))}
                  aria-label="축소"
                  className="rounded p-1 text-[#52525b] hover:bg-black/[0.06]"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setZoom(100)}
                  title="100% 맞춤"
                  className="px-1 text-[10.5px] font-semibold tabular-nums text-[#3f3f46]"
                >
                  {zoom}%
                </button>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(225, z + 25))}
                  aria-label="확대"
                  className="rounded p-1 text-[#52525b] hover:bg-black/[0.06]"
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
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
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
                className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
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
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
                    viewMode === 'markdown' ? 'bg-lx-elevated text-lx-accent shadow-2xs' : 'text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  <FileCode2 className="h-3 w-3" />
                  <span>Markdown</span>
                </button>
              )}
            </div>

            {!isOfflineMode && (
              <button
                type="button"
                title="전체 문서를 Markdown(.md) 파일로 다운로드"
                onClick={() =>
                  void triggerTicketDownload(
                    `/api/documents/${encodeURIComponent(docId)}/markdown/download`,
                    `${meta?.doc_title || 'document'}.md`
                  )
                }
                className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[11px] font-semibold text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
              >
                <Download className="h-3 w-3" />
                <span>.md</span>
              </button>
            )}

            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-[#71717a] hover:bg-black/[0.05] hover:text-[#18181b]"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Cited Excerpt Callout Banner */}
        {activeHighlight && (
          <div className="flex items-start justify-between gap-3 border-b border-amber-200/80 bg-amber-50/85 px-4 py-2.5">
            <div className="flex min-w-0 flex-1 items-start gap-2">
              <Highlighter className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
              <div className="min-w-0 flex-1">
                <p className="text-[11px] font-semibold text-amber-900">
                  인용 근거 구절 {highlightedNodes.matchCount > 0 ? `(본문 내 ${highlightedNodes.matchCount}곳 자동 강조)` : '(이 페이지 발췌)'}
                </p>
                <p className="mt-0.5 line-clamp-2 text-[11.5px] leading-relaxed text-amber-950/90">
                  {activeHighlight}
                </p>
              </div>
            </div>
            {meta?.file_type === 'pdf' && (
              <button
                type="button"
                onClick={() => setViewMode(viewMode === 'text' ? 'image' : 'text')}
                className="chip-nowrap shrink-0 rounded-md border border-amber-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-amber-900 hover:bg-amber-50"
              >
                {viewMode === 'text' ? '원본 스캔 보기' : '하이라이트 보기'}
              </button>
            )}
          </div>
        )}

        <div className="flex-1 overflow-auto bg-lx-rail p-3 sm:p-5">
          {imgNotice && (
            <div className="mx-auto mb-3 max-w-2xl rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-center text-[11px] text-amber-900">
              {imgNotice}
            </div>
          )}
          {viewMode === 'markdown' ? (
            <div className="mx-auto max-w-3xl overflow-hidden rounded-xl border border-lx-border bg-lx-elevated shadow-[var(--lx-shadow-xs)]">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-4 py-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2 text-[11px] text-lx-muted">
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
                    <span className="truncate font-mono text-[10.5px] tabular-nums-safe">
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
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2 py-1 text-[11px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
                  >
                    <RefreshCw className={`h-3 w-3 ${mdLoading ? 'animate-spin' : ''}`} />
                    <span>다시 변환</span>
                  </button>
                  <button
                    type="button"
                    disabled={!mdInfo?.content}
                    onClick={() => {
                      if (!mdInfo?.content) return;
                      navigator.clipboard?.writeText(mdInfo.content).catch(() => {});
                      setCopiedMd(true);
                      window.setTimeout(() => setCopiedMd(false), 1600);
                    }}
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2 py-1 text-[11px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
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
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11px] font-semibold text-lx-accent-ink transition hover:opacity-90"
                  >
                    <Download className="h-3 w-3" />
                    <span>.md 다운로드</span>
                  </button>
                </div>
              </div>
              {mdLoading ? (
                <div className="flex h-64 items-center justify-center gap-2 text-xs text-lx-muted">
                  <Loader2 className="h-5 w-5 animate-spin" />
                  <span>Markdown 변환·불러오는 중…</span>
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
            <div className="flex h-64 items-center justify-center text-[#71717a]">
              <Loader2 className="h-6 w-6 animate-spin" />
            </div>
          ) : viewMode === 'image' && meta?.file_type === 'pdf' ? (
            <div className="relative flex min-h-[200px] justify-center">
              {imgLoading && (
                <div className="pointer-events-none absolute inset-x-0 top-10 flex justify-center">
                  <Loader2 className="h-6 w-6 animate-spin text-[#71717a]" />
                </div>
              )}
              <img
                data-paper="a4"
                src={safeAssetUrl(`/api/documents/${encodeURIComponent(docId)}/page/${pageNo}.png?dpi=180`)}
                alt={`${meta.doc_title} ${pageNo}쪽`}
                onLoad={() => setImgLoading(false)}
                onError={() => {
                  setImgLoading(false);
                  setImgNotice('스캔 이미지를 불러오지 못해 텍스트 원문 보기로 전환했습니다.');
                  setViewMode('text');
                }}
                style={zoom === 100 ? undefined : { width: `${zoom}%`, maxWidth: 'none' }}
                className={`${zoom === 100 ? 'max-w-full' : ''} rounded-lg border border-lx-border bg-white shadow-[0_6px_28px_rgba(17,24,39,0.12)] transition-opacity ${
                  imgLoading ? 'opacity-50' : 'opacity-100'
                }`}
              />
            </div>
          ) : (
            <div className="mx-auto max-w-2xl overflow-hidden rounded-xl border border-lx-border bg-lx-elevated shadow-[var(--lx-shadow-xs)]">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-4 py-2">
                <div className="inline-flex items-center gap-0.5 rounded-md border border-lx-border bg-lx-surface p-0.5 text-[11px]">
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
                    navigator.clipboard?.writeText(meta.text).catch(() => {});
                    setCopiedPage(true);
                    window.setTimeout(() => setCopiedPage(false), 1600);
                  }}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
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
        </div>

        <div className="flex items-center justify-between border-t border-lx-border bg-lx-rail px-4 py-2.5">
          <button
            type="button"
            disabled={pageNo <= 1}
            onClick={() => setPageNo((p) => Math.max(1, p - 1))}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] px-3 py-1.5 text-xs font-semibold text-[#3f3f46] hover:bg-[#f7f7f5] disabled:opacity-40"
          >
            <ChevronLeft className="h-4 w-4" />
            <span>이전 쪽</span>
          </button>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              commitPageJump();
            }}
            className="flex items-center gap-1.5 text-xs font-medium text-[#52525b]"
          >
            <input
              type="text"
              inputMode="numeric"
              aria-label="이동할 페이지 번호"
              value={pageDraft}
              onChange={(e) => setPageDraft(e.target.value.replace(/[^\d]/g, ''))}
              onBlur={commitPageJump}
              className="w-12 rounded-md border border-black/[0.15] bg-[#fafaf9] px-1.5 py-0.5 text-center text-xs font-semibold tabular-nums text-[#18181b] outline-none focus:border-[#0f4c81]"
            />
            <span>/ {pageCount}</span>
          </form>

          <button
            type="button"
            disabled={pageNo >= pageCount}
            onClick={() => setPageNo((p) => Math.min(pageCount, p + 1))}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] px-3 py-1.5 text-xs font-semibold text-[#3f3f46] hover:bg-[#f7f7f5] disabled:opacity-40"
          >
            <span>다음 쪽</span>
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
};
