import React from 'react';
import { Download, X } from 'lucide-react';
import { safeAssetUrl, triggerTicketDownload } from '../../api';
import type { StdSubmission } from '../../types';
import { formatFileSize } from './stdHelpers';

interface StdSubmissionLightboxProps {
  submission: StdSubmission;
  onClose: () => void;
}

export const StdSubmissionLightbox: React.FC<StdSubmissionLightboxProps> = ({
  submission,
  onClose,
}) => {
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
        <div className="flex items-center justify-between gap-2 border-b border-black/[0.08] bg-[#fafaf9] px-4 py-3">
          <div className="min-w-0">
            <h3 className="truncate text-sm font-semibold text-[#18181b]">{submission.title}</h3>
            <p className="text-[11px] text-[#71717a]">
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
              className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-[#18181b] px-3 py-1.5 text-xs font-semibold text-white"
            >
              <Download className="h-3.5 w-3.5" />
              <span>원본 저장</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-[#71717a] hover:bg-black/[0.06]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
        <div className="grid flex-1 grid-cols-1 overflow-y-auto md:grid-cols-12">
          <div className="flex items-center justify-center bg-[#f4f4f2] p-4 md:col-span-8">
            <img
              src={safeAssetUrl(`/api/std/submissions/${encodeURIComponent(submission.id)}/file`)}
              alt={submission.title}
              className="max-h-[68dvh] max-w-full rounded-lg border border-black/[0.08] bg-white object-contain shadow-sm"
            />
          </div>
          <div className="border-t border-black/[0.08] p-4 md:col-span-4 md:border-t-0 md:border-l">
            <p className="mb-2 text-xs font-semibold text-[#0f4c81]">사진 글자인식(OCR) 추출 내용</p>
            <div className="max-h-[60dvh] overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-[#27272a]">
              {submission.extracted_text || '추출된 텍스트가 없습니다.'}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
