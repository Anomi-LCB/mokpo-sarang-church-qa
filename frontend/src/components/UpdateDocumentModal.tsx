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
      if (e.key === 'Escape') {
        e.stopPropagation();
        if (!busy) onClose();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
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
        aria-label="자료 업데이트 및 교체"
        className="modal-enter w-full max-w-[440px] rounded-xl border border-lx-border bg-lx-elevated p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-lx-accent-soft text-lx-accent">
              <RefreshCw className="h-4 w-4" />
            </div>
            <h3 className="text-sm font-semibold text-lx-ink">자료 업데이트 · 교체</h3>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="닫기"
            className="rounded-lg p-1 text-lx-muted hover:bg-black/[0.06] disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
          <div>
            <label htmlFor="upd-doc-title" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">문서 이름</label>
            <input
              id="upd-doc-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={busy}
              className="w-full rounded-xl border border-lx-border-strong bg-lx-surface px-3 py-2 text-xs font-medium text-lx-ink lx-focus-ring focus:border-lx-accent"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label htmlFor="upd-doc-category" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">분류</label>
              <input
                id="upd-doc-category"
                type="text"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                disabled={busy}
                className="w-full rounded-xl border border-lx-border-strong bg-lx-surface px-3 py-2 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent"
              />
            </div>
            <div>
              <label htmlFor="upd-doc-priority" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">법규 우선순위 (0~100)</label>
              <input
                id="upd-doc-priority"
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
                className="w-full rounded-xl border border-lx-border-strong bg-lx-surface px-3 py-2 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent"
              />
            </div>
          </div>

          <div>
            <label htmlFor="upd-doc-file" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">개정 파일 교체 (선택)</label>
            <input
              id="upd-doc-file"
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
                className="flex min-w-0 flex-1 items-center justify-center gap-2 rounded-xl border border-dashed border-lx-border-strong bg-lx-subtle/70 px-3 py-3 text-xs font-medium text-lx-ink-2 transition hover:border-lx-accent hover:bg-lx-accent-soft"
              >
                <FileUp className="h-4 w-4 shrink-0 text-lx-accent" />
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
                  className="chip-nowrap rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-2 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover"
                >
                  선택 해제
                </button>
              )}
            </div>
          </div>

          {statusMsg && (
            <div className="rounded-xl border border-lx-accent-border bg-lx-accent/[0.06] px-3 py-2">
              <div className="flex items-center gap-2 text-[11.5px] font-medium text-lx-ink">
                <span className="h-2 w-2 shrink-0 rounded-full bg-lx-accent" />
                <span className="truncate">{statusMsg}</span>
              </div>
              <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-lx-pill">
                <div className="h-full rounded-full bg-lx-accent transition-all" style={{ width: `${progress}%` }} />
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-xs text-lx-danger-ink">{error}</div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              disabled={busy}
              onClick={onClose}
              className="chip-nowrap rounded-xl border border-lx-border bg-lx-elevated px-3.5 py-2 text-xs font-semibold text-lx-ink-2 hover:bg-lx-hover disabled:opacity-40"
            >
              취소
            </button>
            <button
              type="submit"
              disabled={!title.trim() || busy}
              className="chip-nowrap inline-flex items-center gap-1.5 rounded-xl bg-lx-accent px-4 py-2 text-xs font-semibold text-lx-accent-ink transition hover:bg-lx-accent-hover disabled:opacity-45"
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
