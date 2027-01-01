import React, { useEffect, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  X,
} from 'lucide-react';
import { api } from '../api';
import { AuthImg } from './ui/AuthImg';
import { LxSkeleton, renderHighlightedText } from './ui/LxPrimitives';

export interface EvidenceRefItem {
  doc_id: string;
  doc_title: string;
  page_start: number;
  heading?: string;
  excerpt?: string;
}

interface Props {
  citations: EvidenceRefItem[];
  activeIdx: number;
  onSelectIdx: (idx: number) => void;
  onPopOut: (docId: string, pageNo: number, highlightText?: string) => void;
  onClose: () => void;
}

/**
 * Dockable Side-by-Side Live Evidence Reader (Perplexity / NotebookLM / Harvey pattern).
 * Lets desktop users verify [1]..[N] citations directly beside the Q&A answer without obscuring it.
 */
export const EvidenceReaderPane: React.FC<Props> = ({
  citations,
  activeIdx,
  onSelectIdx,
  onPopOut,
  onClose,
}) => {
  const safeIdx = Math.max(0, Math.min(citations.length - 1, activeIdx));
  const cur = citations[safeIdx];
  const [viewMode, setViewMode] = useState<'text' | 'pdf'>('text');
  const [loading, setLoading] = useState(false);
  const [pageText, setPageText] = useState('');
  const [pageTotal, setPageTotal] = useState(1);
  const [hasOriginalPdf, setHasOriginalPdf] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!cur?.doc_id) return;
    let alive = true;
    setLoading(true);
    setError('');
    setPageText('');
    setPageTotal(1);
    setHasOriginalPdf(false);
    api
      .getPageDetail(cur.doc_id, Math.max(1, cur.page_start || 1))
      .then((res) => {
        if (!alive) return;
        setPageText(res.text || '');
        setPageTotal(res.page_count || res.page_no || 1);
        const hasOrig = Boolean(res.has_original);
        setHasOriginalPdf(hasOrig);
        if (!hasOrig) setViewMode('text');
      })
      .catch((e) => {
        if (!alive) return;
        setError(e instanceof Error ? e.message : '원문을 불러오지 못했습니다.');
        setViewMode('text');
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [cur?.doc_id, cur?.page_start]);

  if (!cur) return null;

  const displayPage = Math.max(1, cur.page_start || 1);
  const pdfImgUrl = `/api/documents/${encodeURIComponent(cur.doc_id)}/page/${displayPage}.png?dpi=140`;

  return (
    <div className="flex h-full min-h-0 flex-col bg-lx-rail text-lx-ink">
      {/* Header */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-surface px-3 py-2.5">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="shrink-0 rounded bg-lx-accent px-1.5 py-0.5 font-mono text-[11.5px] font-bold text-lx-accent-ink">
              [{safeIdx + 1}]
            </span>
            <span className="truncate text-[12.5px] font-bold text-lx-ink">{cur.doc_title}</span>
          </div>
          <div className="mt-0.5 flex items-center gap-2 text-[11.5px] text-lx-muted">
            <span className="font-mono tabular-nums-safe">
              p.{displayPage} / {pageTotal}
            </span>
            {cur.heading && <span className="truncate">· {cur.heading}</span>}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            title="전체 창으로 열기"
            aria-label="전체 창으로 열기"
            onClick={() => onPopOut(cur.doc_id, displayPage, cur.excerpt)}
            className="lx-focus-ring rounded-md p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
          >
            <ExternalLink className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="원문 패널 닫기"
            aria-label="원문 패널 닫기"
            onClick={onClose}
            className="lx-focus-ring rounded-md p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Stepper + View Mode Bar */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-3 py-1.5">
        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={safeIdx <= 0}
            onClick={() => onSelectIdx(safeIdx - 1)}
            aria-label="이전 근거"
            className="lx-focus-ring rounded border border-lx-border bg-lx-elevated p-1 text-lx-ink-2 transition hover:bg-lx-hover disabled:opacity-35"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <span className="px-1.5 font-mono text-[11.5px] font-semibold text-lx-ink tabular-nums-safe">
            {safeIdx + 1} / {citations.length}
          </span>
          <button
            type="button"
            disabled={safeIdx >= citations.length - 1}
            onClick={() => onSelectIdx(safeIdx + 1)}
            aria-label="다음 근거"
            className="lx-focus-ring rounded border border-lx-border bg-lx-elevated p-1 text-lx-ink-2 transition hover:bg-lx-hover disabled:opacity-35"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="inline-flex rounded-md border border-lx-border bg-lx-elevated p-0.5 text-[11.5px]">
          <button
            type="button"
            onClick={() => setViewMode('text')}
            className={`lx-focus-ring inline-flex items-center gap-1 rounded px-2 py-0.5 font-medium transition ${
              viewMode === 'text' ? 'bg-lx-accent-soft text-lx-accent font-semibold' : 'text-lx-muted'
            }`}
          >
            <FileText className="h-3 w-3" />
            <span>텍스트</span>
          </button>
          <button
            type="button"
            disabled={!hasOriginalPdf}
            onClick={() => setViewMode('pdf')}
            className={`lx-focus-ring inline-flex items-center gap-1 rounded px-2 py-0.5 font-medium transition disabled:opacity-40 ${
              viewMode === 'pdf' ? 'bg-lx-accent-soft text-lx-accent font-semibold' : 'text-lx-muted'
            }`}
          >
            <ImageIcon className="h-3 w-3" />
            <span>원본</span>
          </button>
        </div>
      </div>

      {/* Body */}
      <div className="settings-scroll min-h-0 flex-1 overflow-y-auto p-3.5">
        {cur.excerpt && (
          <div className="mb-3 rounded-xl border-l-2 border-l-lx-accent bg-lx-accent-soft/60 px-3 py-2 text-[12px] leading-relaxed text-lx-ink">
            {cur.excerpt}
          </div>
        )}
        {loading ? (
          <div className="space-y-2 py-2">
            <LxSkeleton lines={6} />
          </div>
        ) : error ? (
          <div className="rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-[12px] text-lx-danger-ink">
            {error}
          </div>
        ) : viewMode === 'pdf' && hasOriginalPdf ? (
          <div className="overflow-hidden rounded-xl border border-lx-border bg-lx-elevated">
            <AuthImg
              src={pdfImgUrl}
              alt={`${cur.doc_title} ${cur.page_start}쪽`}
              className="w-full object-contain"
            />
          </div>
        ) : (
          <div className="rounded-xl border border-lx-border bg-lx-surface p-3.5 text-[12.5px] leading-[1.78] text-lx-ink-2 whitespace-pre-wrap break-words">
            {pageText.trim()
              ? cur.excerpt
                ? renderHighlightedText(pageText, cur.excerpt.slice(0, 28))
                : pageText
              : <span className="text-lx-muted">이 페이지에서 추출된 텍스트가 없습니다. 원본 보기 탭을 확인해 주세요.</span>}
          </div>
        )}
      </div>
    </div>
  );
};
