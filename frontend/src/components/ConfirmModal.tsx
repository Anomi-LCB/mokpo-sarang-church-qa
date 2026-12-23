import React, { useEffect } from 'react';
import { AlertTriangle, Info, Loader2, Trash2, X } from 'lucide-react';

export interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: string;
  impactNotes?: string[];
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: 'danger' | 'warning' | 'info';
  busy?: boolean;
  onConfirm: () => void | Promise<void>;
  onCancel: () => void;
}

export const ConfirmModal: React.FC<ConfirmModalProps> = ({
  open,
  title,
  description,
  impactNotes,
  confirmLabel = '확인',
  cancelLabel = '취소',
  tone = 'warning',
  busy = false,
  onConfirm,
  onCancel,
}) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onCancel();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;

  const iconCls =
    tone === 'danger'
      ? 'bg-red-50 text-red-600'
      : tone === 'warning'
        ? 'bg-amber-50 text-amber-700'
        : 'bg-[#0f4c81]/10 text-[#0f4c81]';
  const confirmCls =
    tone === 'danger'
      ? 'bg-red-600 text-white hover:bg-red-700'
      : tone === 'warning'
        ? 'bg-[#18181b] text-white hover:bg-black'
        : 'bg-[#0f4c81] text-white hover:bg-[#0c3d68]';

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={() => {
        if (!busy) onCancel();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="modal-enter w-full max-w-md overflow-hidden rounded-xl border border-[#eceae4] bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start gap-3 border-b border-[#eceae4] bg-[#fafaf9] px-5 py-4">
          <div className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${iconCls}`}>
            {tone === 'danger' ? (
              <Trash2 className="h-4 w-4" />
            ) : tone === 'warning' ? (
              <AlertTriangle className="h-4 w-4" />
            ) : (
              <Info className="h-4 w-4" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <h3 className="text-[14px] font-bold text-[#18181b]">{title}</h3>
            <p className="mt-1 whitespace-pre-line text-[12.5px] leading-relaxed text-[#52525b]">
              {description}
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            aria-label="닫기"
            className="rounded-md p-1 text-[#71717a] hover:bg-black/[0.06] disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {impactNotes && impactNotes.length > 0 && (
          <div className="border-b border-[#eceae4] px-5 py-3">
            <ul className="space-y-1 text-[12px] text-[#52525b]">
              {impactNotes.map((note, idx) => (
                <li key={idx} className="flex items-start gap-1.5">
                  <span className="mt-1 h-1 w-1 shrink-0 rounded-full bg-[#9b9a97]" />
                  <span>{note}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 bg-[#fafaf9] px-5 py-3">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="rounded-lg border border-black/[0.1] bg-white px-3.5 py-1.5 text-[12.5px] font-medium text-[#3f3f46] transition hover:bg-[#f7f7f5] disabled:opacity-40"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void onConfirm()}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-[12.5px] font-semibold transition disabled:opacity-50 ${confirmCls}`}
          >
            {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            <span>{confirmLabel}</span>
          </button>
        </div>
      </div>
    </div>
  );
};
