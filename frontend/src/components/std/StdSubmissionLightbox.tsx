import React, { useEffect } from 'react';
import { Download, X } from 'lucide-react';
import { triggerTicketDownload } from '../../api';
import type { StdSubmission } from '../../types';
import { AuthImg } from '../ui/AuthImg';
import { formatFileSize } from './stdHelpers';

interface StdSubmissionLightboxProps {
  submission: StdSubmission;
  onClose: () => void;
}

export const StdSubmissionLightbox: React.FC<StdSubmissionLightboxProps> = ({
  submission,
  onClose,
}) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="flex max-h-[90dvh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-black/[0.12] bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 border-b border-black/[0.08] bg-lx-surface px-4 py-3">
          <div className="min-w-0">
            <h3 className="truncate text-sm font-semibold text-lx-ink">{submission.title}</h3>
            <p className="text-[11.5px] text-lx-muted">
              {submission.file_name}
              {submission.meta?.width && submission.meta?.height
                ? ` · ${submission.meta.width}×${submission.meta.height}px`
                : ''}
              {submission.file_size ? ` · ${formatFileSize(submission.file_size)}` : ''}
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() =>
                void triggerTicketDownload(
                  `/api/std/submissions/${encodeURIComponent(submission.id)}/file?download=1`,
                  submission.file_name || `${submission.title}.png`
                )
              }
              className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-ink px-3 py-1.5 text-xs font-semibold text-lx-surface"
            >
              <Download className="h-3.5 w-3.5" />
              <span>원본 저장</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-lx-muted hover:bg-black/[0.06]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
        <div className="grid flex-1 grid-cols-1 overflow-y-auto md:grid-cols-12">
          <div className="flex items-center justify-center bg-lx-subtle p-4 md:col-span-8">
            <AuthImg
              src={`/api/std/submissions/${encodeURIComponent(submission.id)}/file`}
              alt={submission.title}
              className="max-h-[68dvh] max-w-full rounded-lg border border-black/[0.08] bg-white object-contain shadow-sm"
            />
          </div>
          <div className="border-t border-black/[0.08] p-4 md:col-span-4 md:border-t-0 md:border-l">
            <p className="mb-2 text-xs font-semibold text-lx-accent">사진 글자인식(OCR) 추출 내용</p>
            <div className="max-h-[60dvh] overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-lx-ink">
              {submission.extracted_text || '추출된 텍스트가 없습니다.'}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
