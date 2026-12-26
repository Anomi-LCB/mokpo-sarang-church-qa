import React, { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, ExternalLink, FileText, Image as ImageIcon, Loader2, Plus } from 'lucide-react';
import { api } from '../../api';
import type { LectureBoundDoc, LecturePageContent, LecturePageParagraph } from '../../types';
import { LxSkeleton, reflowKoreanPdfText } from '../ui/LxPrimitives';

interface SourceReaderPaneProps {
  boundDocs: LectureBoundDoc[];
  activeBookId: string;
  onSelectBook: (docId: string) => void;
  pageNo: number;
  onPageChange: (page: number) => void;
  pulsedExcerpt?: string;
  onInsertQuote: (para: LecturePageParagraph, bookTitle: string, docId: string) => void;
  onOpenViewer?: (docId: string, pageNo: number, highlightText?: string) => void;
}

export const SourceReaderPane: React.FC<SourceReaderPaneProps> = ({
  boundDocs,
  activeBookId,
  onSelectBook,
  pageNo,
  onPageChange,
  pulsedExcerpt,
  onInsertQuote,
  onOpenViewer,
}) => {
  const [viewMode, setViewMode] = useState<'text' | 'image'>('text');
  const [pageData, setPageData] = useState<LecturePageContent | null>(null);
  const [loading, setLoading] = useState(false);
  const [imgUrl, setImgUrl] = useState<string>('');
  const [imgLoading, setImgLoading] = useState(false);
  const [err, setErr] = useState('');
  const [pageInput, setPageInput] = useState(String(pageNo));
  const pulsedRef = useRef<HTMLDivElement | null>(null);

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
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-white px-4 py-2 dark:border-white/10 bg-lx-subtle">
        <div className="flex min-w-0 items-center gap-1.5">
          {boundDocs.length > 1 ? (
            <select
              value={activeBookId}
              onChange={(e) => onSelectBook(e.target.value)}
              className="max-w-[180px] truncate rounded-[6px] border border-lx-border bg-lx-subtle px-2 py-1 text-[12px] font-semibold text-lx-ink lx-focus-ring dark:border-white/12 bg-lx-rail text-lx-ink"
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
          <div className="flex rounded-[6px] border border-lx-border bg-lx-subtle p-0.5 dark:border-white/12 bg-lx-rail">
            <button
              type="button"
              onClick={() => setViewMode('text')}
              className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[11.5px] font-medium ${
                viewMode === 'text'
                  ? 'bg-white text-lx-ink shadow-sm bg-lx-subtle text-lx-ink'
                  : 'text-lx-muted'
              }`}
              title="텍스트 문단 뷰 (호버 인용 삽입)"
            >
              <FileText className="h-3 w-3" /> 텍스트
            </button>
            <button
              type="button"
              onClick={() => setViewMode('image')}
              disabled={pageData ? !pageData.has_pdf_image : false}
              className={`inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[11.5px] font-medium disabled:opacity-40 ${
                viewMode === 'image'
                  ? 'bg-white text-lx-ink shadow-sm bg-lx-subtle text-lx-ink'
                  : 'text-lx-muted'
              }`}
              title="실제 PDF 페이지 이미지 보기"
            >
              <ImageIcon className="h-3 w-3" /> PDF
            </button>
          </div>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={pageNo <= 1}
            onClick={() => onPageChange(Math.max(1, pageNo - 1))}
            className="rounded p-1 text-lx-muted hover:bg-lx-hover disabled:opacity-35 dark:hover:bg-white/6"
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
            className="w-12 rounded border border-lx-border bg-white px-1 py-0.5 text-center text-[11.5px] tabular-nums lx-focus-ring dark:border-white/12 bg-lx-surface"
          />
          <span className="text-[11.5px] text-lx-faint">/ {totalPages}</span>
          <button
            type="button"
            disabled={pageNo >= totalPages}
            onClick={() => onPageChange(Math.min(totalPages, pageNo + 1))}
            className="rounded p-1 text-lx-muted hover:bg-lx-hover disabled:opacity-35 dark:hover:bg-white/6"
            title="다음 쪽"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
          {onOpenViewer && activeBookId && (
            <button
              type="button"
              onClick={() => onOpenViewer(activeBookId, pageNo, pulsedExcerpt || undefined)}
              className="ml-0.5 rounded p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-ink dark:hover:bg-white/6"
              title="전체화면 원본 뷰어로 크게 보기"
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Body */}
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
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
                className="max-w-full rounded-[8px] border border-lx-border bg-white shadow-sm"
              />
            ) : (
              <div className="py-16 text-[12.5px] text-lx-faint">PDF 원본 이미지를 표시할 수 없습니다.</div>
            )}
          </div>
        ) : loading ? (
          <div className="mx-auto max-w-[540px] space-y-2 py-12 text-center text-[12.5px] text-lx-muted">
            <LxSkeleton lines={5} />
            <div>원문 불러오는 중...</div>
          </div>
        ) : err ? (
          <div className="rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg p-3 text-[12px] text-lx-danger-ink">
            {err}
          </div>
        ) : (
          <div className="mx-auto max-w-[640px] rounded-[10px] border border-lx-border bg-lx-surface p-5 shadow-sm">
            <div className="mb-4 flex items-center justify-between border-b border-lx-border pb-2 text-[11.5px] text-lx-faint dark:border-white/10">
              <span className="truncate">{pageData?.running_header}</span>
              <span className="shrink-0 font-semibold">p.{pageNo}</span>
            </div>
            {(pageData?.paragraphs || []).length === 0 ? (
              <div className="py-8 text-center text-[12.5px] text-lx-faint">
                이 페이지에 추출된 텍스트가 없습니다. 상단 [PDF] 보기로 전환해 확인해 보세요.
              </div>
            ) : (
              <div className="space-y-2">
                {pageData?.paragraphs.map((para) => {
                  const isPulsed =
                    Boolean(pulseNeedle) &&
                    para.text.replace(/\s+/g, '').includes(pulseNeedle);
                  return (
                    <div
                      key={para.id}
                      ref={isPulsed ? pulsedRef : undefined}
                      className={`group relative rounded-[6px] border p-2.5 transition ${
                        isPulsed
                          ? 'lx-citation-pulse border-lx-warn-ink/40 bg-lx-warn-bg bg-lx-warn-bg'
                          : 'border-transparent hover:border-lx-border-strong hover:bg-lx-hover hover:border-lx-border-strong hover:bg-lx-hover'
                      }`}
                    >
                      {para.kind === 'verse' ? (
                        <div className="lx-scripture-callout px-3.5 py-2.5">
                          {para.ref && (
                            <div className="mb-1 font-mono text-[11.5px] font-semibold text-lx-scripture-ink">
                              {para.ref}
                            </div>
                          )}
                          <div className="font-serif text-[14px] leading-[1.86] text-lx-ink">
                            {para.text}
                          </div>
                        </div>
                      ) : (
                        <p className="font-serif text-[14px] leading-[1.86] text-lx-ink-2">
                          {reflowKoreanPdfText(para.text)}
                        </p>
                      )}
                      <div
                        className={`mt-1.5 flex items-center justify-between transition ${
                          isPulsed ? 'opacity-100' : 'mac-hover-reveal'
                        }`}
                      >
                        <span className="font-mono text-[11.5px] text-lx-muted">
                          [{activeBookTitle} p.{para.page}]
                        </span>
                        <button
                          type="button"
                          onClick={() => onInsertQuote(para, activeBookTitle, activeBookId)}
                          className="inline-flex items-center gap-1 rounded-[5px] bg-lx-ink px-2 py-0.5 text-[11.5px] font-semibold text-lx-surface hover:opacity-90 bg-lx-ink "
                        >
                          <Plus className="h-3 w-3" /> 강의안에 인용 넣기
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
