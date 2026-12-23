import React, { useEffect, useRef, useState } from 'react';
import { FileUp, Loader2, RefreshCw, Save, X } from 'lucide-react';
import { api } from '../api';
import type { DocumentItem } from '../types';
import { pollJobUntilDone } from '../utils/pollJob';

interface Props {
  doc: DocumentItem;
  onUpdated: () => void;
  onClose: () => void;
}

export const UpdateDocumentModal: React.FC<Props> = ({ doc, onUpdated, onClose }) => {
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState(doc.title);
  const [category, setCategory] = useState(doc.category);
  const [priority, setPriority] = useState(doc.priority);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [statusMsg, setStatusMsg] = useState('');
  const [error, setError] = useState('');
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      if (file) {
        abortRef.current?.abort();
        const controller = new AbortController();
        abortRef.current = controller;
        setProgress(6);
        setStatusMsg('새 파일 업로드 및 백업 중...');
        const { job_id } = await api.replaceDocument(doc.id, file, {
          title: title.trim(),
          category: category.trim(),
          priority,
        });
        const st = await pollJobUntilDone(job_id, {
          signal: controller.signal,
          intervalMs: 850,
          onProgress: (j) => {
            setProgress(j.progress);
            setStatusMsg(j.message);
          },
        });
        if (!st) return;
        if (st.status === 'done') {
          onUpdated();
          onClose();
          return;
        }
        throw new Error(st.error || '업데이트 중 오류가 발생했습니다.');
      } else {
        await api.updateDocumentMeta(doc.id, {
          title: title.trim(),
          category: category.trim(),
          priority,
        });
        onUpdated();
        onClose();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '자료 업데이트에 실패했습니다.');
      setBusy(false);
      setStatusMsg('');
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
      onClick={() => !busy && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="modal-enter w-full max-w-[440px] rounded-xl border border-black/[0.08] bg-white p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#0f4c81]/10 text-[#0f4c81]">
              <RefreshCw className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-semibold text-[#191919]">자료 업데이트 · 교체</h3>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="닫기"
            className="rounded-lg p-1 text-[#787774] hover:bg-black/[0.06] disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
          <div>
            <label className="mb-1 block text-[11.5px] font-medium text-[#52514e]">문서 이름</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={busy}
              className="w-full rounded-xl border border-black/[0.12] px-3 py-2 text-xs font-medium text-[#191919] outline-none focus:border-[#0f4c81]"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="mb-1 block text-[11.5px] font-medium text-[#52514e]">분류</label>
              <input
                type="text"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                disabled={busy}
                className="w-full rounded-xl border border-black/[0.12] px-3 py-2 text-xs text-[#191919] outline-none focus:border-[#0f4c81]"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11.5px] font-medium text-[#52514e]">법규 우선순위 (0~100)</label>
              <input
                type="number"
                min={0}
                max={100}
                value={priority}
                onChange={(e) => {
                  const raw = e.target.value;
                  if (raw === '') setPriority(0);
                  else setPriority(Math.max(0, Math.min(100, Number(raw) || 0)));
                }}
                disabled={busy}
                className="w-full rounded-xl border border-black/[0.12] px-3 py-2 text-xs text-[#191919] outline-none focus:border-[#0f4c81]"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11.5px] font-medium text-[#52514e]">개정 파일 교체 (선택)</label>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.zip,.txt,.md,.docx,.hwpx,.xlsx"
              className="hidden"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => fileRef.current?.click()}
                className="flex min-w-0 flex-1 items-center justify-center gap-2 rounded-xl border border-dashed border-black/[0.16] bg-[#f7f6f3]/70 px-3 py-3 text-xs font-medium text-[#52514e] transition hover:border-[#0f4c81] hover:bg-[#0f4c81]/[0.04]"
              >
                <FileUp className="h-4 w-4 shrink-0 text-[#0f4c81]" />
                <span className="truncate">
                  {file ? file.name : '새 PDF · ZIP · DOCX · HWPX · TXT 선택 (비우면 정보만 수정)'}
                </span>
              </button>
              {file && !busy && (
                <button
                  type="button"
                  onClick={() => {
                    setFile(null);
                    if (fileRef.current) fileRef.current.value = '';
                  }}
                  title="선택한 파일 해제"
                  className="chip-nowrap rounded-lg border border-black/[0.1] bg-white px-2.5 py-2 text-[11px] font-medium text-[#52514e] hover:bg-[#f7f6f3]"
                >
                  선택 해제
                </button>
              )}
            </div>
          </div>

          {statusMsg && (
            <div className="rounded-xl border border-[#0f4c81]/20 bg-[#0f4c81]/[0.06] px-3 py-2">
              <div className="flex items-center gap-2 text-[11px] font-medium text-[#191919]">
                <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[#0f4c81]" />
                <span className="truncate">{statusMsg}</span>
              </div>
              <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-black/[0.08]">
                <div className="h-full rounded-full bg-[#0f4c81] transition-all" style={{ width: `${progress}%` }} />
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              disabled={busy}
              onClick={onClose}
              className="chip-nowrap rounded-xl border border-black/[0.1] bg-white px-3.5 py-2 text-xs font-semibold text-[#52514e] hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              취소
            </button>
            <button
              type="submit"
              disabled={!title.trim() || busy}
              className="chip-nowrap inline-flex items-center gap-1.5 rounded-xl bg-[#0f4c81] px-4 py-2 text-xs font-semibold text-white transition hover:bg-[#0c3d68] disabled:opacity-45"
            >
              {busy ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : file ? (
                <RefreshCw className="h-3.5 w-3.5" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              <span>{file ? '파일 교체 · 재색인' : '변경 저장'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
