import React from 'react';
import { Loader2, Sparkles, Upload, X } from 'lucide-react';
import type { LibraryFolder } from '../../types';

interface TitleCleanPreview {
  id: string;
  before: string;
  after: string;
}

interface BatchUpdateModalProps {
  selectedCount: number;
  folders: LibraryFolder[];
  batchReplaceInputRef: React.RefObject<HTMLInputElement | null>;
  batchFiles: File[];
  setBatchFiles: (files: File[]) => void;
  batchCategory: string;
  setBatchCategory: (v: string) => void;
  batchPriority: string;
  setBatchPriority: (v: string) => void;
  batchFolderMove: string;
  setBatchFolderMove: (v: string) => void;
  batchCleanUnderscore: boolean;
  setBatchCleanUnderscore: (v: boolean) => void;
  batchStripSuffixes: boolean;
  setBatchStripSuffixes: (v: boolean) => void;
  batchTitlePrefix: string;
  setBatchTitlePrefix: (v: string) => void;
  batchFindText: string;
  setBatchFindText: (v: string) => void;
  batchReplaceText: string;
  setBatchReplaceText: (v: string) => void;
  titleCleanPreviews: TitleCleanPreview[];
  hasTitleCleanRule: boolean;
  batchProgressMsg: string;
  batchBusy: boolean;
  onRunBatchUpdate: () => void;
  onClose: () => void;
}

export const BatchUpdateModal: React.FC<BatchUpdateModalProps> = ({
  selectedCount,
  folders,
  batchReplaceInputRef,
  batchFiles,
  setBatchFiles,
  batchCategory,
  setBatchCategory,
  batchPriority,
  setBatchPriority,
  batchFolderMove,
  setBatchFolderMove,
  batchCleanUnderscore,
  setBatchCleanUnderscore,
  batchStripSuffixes,
  setBatchStripSuffixes,
  batchTitlePrefix,
  setBatchTitlePrefix,
  batchFindText,
  setBatchFindText,
  batchReplaceText,
  setBatchReplaceText,
  titleCleanPreviews,
  hasTitleCleanRule,
  batchProgressMsg,
  batchBusy,
  onRunBatchUpdate,
  onClose,
}) => {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
      onClick={() => !batchBusy && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="w-full max-w-lg overflow-hidden rounded-xl border border-[#eceae4] bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-[#eceae4] bg-[#fbfbf9] px-5 py-3.5">
          <div>
            <h4 className="text-[14px] font-bold text-[#191919]">
              선택 자료 일괄 업데이트 · 파일 교체 ({selectedCount}권)
            </h4>
            <p className="mt-0.5 text-[11.5px] text-[#787774]">
              파일명 일치 자동 교체 또는 분류·중요도·폴더를 한 번에 수정합니다.
            </p>
          </div>
          <button
            type="button"
            disabled={batchBusy}
            onClick={onClose}
            className="rounded-md p-1 text-[#787774] hover:bg-[#efeee9]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 p-5 text-[12.5px]">
          {/* Batch File Replacement */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-[#191919]">새 파일 일괄 교체 (선택)</span>
              <button
                type="button"
                onClick={() => batchReplaceInputRef.current?.click()}
                className="inline-flex items-center gap-1 rounded-md border border-[#dcdad3] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-[#191919] hover:bg-[#f7f6f3]"
              >
                <Upload className="h-3.5 w-3.5" />
                <span>교체할 파일 선택</span>
              </button>
              <input
                ref={batchReplaceInputRef}
                type="file"
                multiple
                accept=".pdf,.zip,.txt,.md,.docx,.hwpx,.xlsx"
                className="hidden"
                onChange={(e) => {
                  setBatchFiles(e.target.files ? Array.from(e.target.files) : []);
                  e.target.value = '';
                }}
              />
            </div>
            <p className="text-[11px] text-[#787774]">
              원본 파일명(또는 제목)이 일치하는 항목끼리 자동 매칭하여 교체합니다.
            </p>
            {batchFiles.length > 0 && (
              <div className="rounded-md border border-[#eceae4] bg-[#f7f6f3] px-3 py-2 text-[11.5px] text-[#37352f]">
                선택된 교체 파일 {batchFiles.length}개:{' '}
                {batchFiles
                  .slice(0, 3)
                  .map((f) => f.name)
                  .join(', ')}
                {batchFiles.length > 3 ? ` 외 ${batchFiles.length - 3}개` : ''}
              </div>
            )}
          </div>

          {/* Batch Metadata */}
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-[11.5px] font-semibold text-[#52514e]">
              <span>분류(카테고리) 일괄 변경</span>
              <input
                type="text"
                value={batchCategory}
                onChange={(e) => setBatchCategory(e.target.value)}
                placeholder="비우면 기존 유지"
                className="w-full rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12.5px] font-normal text-[#191919] outline-none focus:border-[#2f3437]"
              />
            </label>

            <label className="space-y-1 text-[11.5px] font-semibold text-[#52514e]">
              <span>중요도(0~100) 일괄 변경</span>
              <input
                type="number"
                min={0}
                max={100}
                value={batchPriority}
                onChange={(e) => setBatchPriority(e.target.value)}
                placeholder="비우면 기존 유지"
                className="w-full rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12.5px] font-normal text-[#191919] outline-none focus:border-[#2f3437]"
              />
            </label>
          </div>

          {folders.length > 0 && (
            <label className="block space-y-1 text-[11.5px] font-semibold text-[#52514e]">
              <span>폴더 일괄 이동</span>
              <select
                value={batchFolderMove}
                onChange={(e) => setBatchFolderMove(e.target.value)}
                className="w-full rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12.5px] font-normal text-[#191919]"
              >
                <option value="__keep__">현재 폴더 유지</option>
                <option value="">미분류로 이동</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.path}
                  </option>
                ))}
              </select>
            </label>
          )}

          {/* Batch Title Cleaner */}
          <div className="space-y-2 rounded-lg border border-[#eceae4] bg-[#fbfbf9] p-3">
            <div className="flex items-center gap-1.5 font-semibold text-[#191919]">
              <Sparkles className="h-3.5 w-3.5 text-[#52514e]" />
              <span>제목 일괄 정리 (선택)</span>
            </div>
            <div className="flex flex-wrap gap-3 text-[11.5px] text-[#37352f]">
              <label className="flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={batchCleanUnderscore}
                  onChange={(e) => setBatchCleanUnderscore(e.target.checked)}
                />
                <span>밑줄(_) → 공백 변환</span>
              </label>
              <label className="flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={batchStripSuffixes}
                  onChange={(e) => setBatchStripSuffixes(e.target.checked)}
                />
                <span>꼬리표 제거 (_최종·배포용·인쇄·교정·날짜)</span>
              </label>
            </div>
            <div className="grid gap-2 sm:grid-cols-3">
              <input
                type="text"
                value={batchTitlePrefix}
                onChange={(e) => setBatchTitlePrefix(e.target.value)}
                placeholder="접두사 추가 (예: [제자] )"
                className="rounded-md border border-[#dcdad3] bg-white px-2 py-1 text-[11.5px] outline-none focus:border-[#2f3437]"
              />
              <input
                type="text"
                value={batchFindText}
                onChange={(e) => setBatchFindText(e.target.value)}
                placeholder="찾을 문자"
                className="rounded-md border border-[#dcdad3] bg-white px-2 py-1 text-[11.5px] outline-none focus:border-[#2f3437]"
              />
              <input
                type="text"
                value={batchReplaceText}
                onChange={(e) => setBatchReplaceText(e.target.value)}
                placeholder="바꿀 문자 (비우면 삭제)"
                className="rounded-md border border-[#dcdad3] bg-white px-2 py-1 text-[11.5px] outline-none focus:border-[#2f3437]"
              />
            </div>
            {titleCleanPreviews.length > 0 && (
              <div className="max-h-24 space-y-1 overflow-y-auto rounded border border-[#eceae4] bg-white px-2.5 py-1.5 text-[11px]">
                {titleCleanPreviews.slice(0, 5).map((p) => (
                  <div key={p.id} className="flex items-center gap-1.5 truncate">
                    <span className="truncate text-[#9b9a97] line-through">{p.before}</span>
                    <span className="text-[#787774]">→</span>
                    <span className="truncate font-semibold text-[#191919]">{p.after}</span>
                  </div>
                ))}
                {titleCleanPreviews.length > 5 && (
                  <div className="text-[10.5px] text-[#9b9a97]">
                    외 {titleCleanPreviews.length - 5}건 미리보기 생략
                  </div>
                )}
              </div>
            )}
          </div>

          {batchProgressMsg && (
            <div className="flex items-center gap-2 rounded-md border border-[#eceae4] bg-[#f7f6f3] px-3 py-2 text-[12px] text-[#191919]">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>{batchProgressMsg}</span>
            </div>
          )}

          <div className="flex justify-end gap-2 border-t border-[#eceae4] pt-3">
            <button
              type="button"
              disabled={batchBusy}
              onClick={onClose}
              className="rounded-md border border-[#dcdad3] bg-white px-3.5 py-1.5 text-[12px] font-semibold text-[#52514e] hover:bg-[#f7f6f3]"
            >
              취소
            </button>
            <button
              type="button"
              disabled={
                batchBusy ||
                (batchFiles.length === 0 &&
                  !batchCategory.trim() &&
                  !batchPriority.trim() &&
                  batchFolderMove === '__keep__' &&
                  !hasTitleCleanRule)
              }
              onClick={onRunBatchUpdate}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#2f3437] px-4 py-1.5 text-[12px] font-semibold text-white hover:bg-[#191919] disabled:opacity-40"
            >
              {batchBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>일괄 적용</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
