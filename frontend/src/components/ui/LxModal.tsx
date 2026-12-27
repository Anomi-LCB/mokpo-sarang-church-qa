import React, { useEffect, useRef } from 'react';
import { X } from 'lucide-react';

interface LxModalProps {
  open: boolean;
  onClose: () => void;
  title?: string;
  ariaLabel?: string;
  maxWidthClass?: string;
  zIndexClass?: string;
  children: React.ReactNode;
  headerRight?: React.ReactNode;
  dataModal?: string;
  disableClose?: boolean;
}

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

/**
 * Accessible enterprise modal primitive with:
 * - Real Tab / Shift+Tab focus trap
 * - Trigger focus restoration on close
 * - Stacked Escape handling
 */
export const LxModal: React.FC<LxModalProps> = ({
  open,
  onClose,
  title,
  ariaLabel,
  maxWidthClass = 'max-w-lg',
  zIndexClass = 'z-[75]',
  children,
  headerRight,
  dataModal,
  disableClose = false,
}) => {
  const panelRef = useRef<HTMLDivElement>(null);
  const restoreRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    restoreRef.current = document.activeElement as HTMLElement | null;

    const timer = window.setTimeout(() => {
      const panel = panelRef.current;
      if (!panel) return;
      const first = panel.querySelector<HTMLElement>(FOCUSABLE_SELECTOR);
      (first || panel).focus();
    }, 10);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !disableClose) {
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key === 'Tab' && panelRef.current) {
        const nodes = Array.from(
          panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)
        ).filter((el) => el.offsetParent !== null);
        if (nodes.length === 0) {
          e.preventDefault();
          panelRef.current.focus();
          return;
        }
        const first = nodes[0];
        const last = nodes[nodes.length - 1];
        if (e.shiftKey && (document.activeElement === first || !panelRef.current.contains(document.activeElement))) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('keydown', onKeyDown, true);
      try {
        restoreRef.current?.focus();
      } catch {
        // ignore detached node
      }
    };
  }, [open, onClose, disableClose]);

  if (!open) return null;

  return (
    <div
      className={`fixed inset-0 ${zIndexClass} flex items-center justify-center bg-black/45 p-3 backdrop-blur-[2px] sm:p-5`}
      onClick={() => {
        if (!disableClose) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel || title || '대화 상자'}
        data-modal={dataModal}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className={`modal-enter flex max-h-[88dvh] w-full ${maxWidthClass} flex-col overflow-hidden rounded-2xl border border-lx-border-strong bg-lx-elevated text-lx-ink shadow-2xl lx-focus-ring`}
      >
        {(title || headerRight) && (
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-5 py-3">
            <h3 className="truncate text-[14.5px] font-bold tracking-[-0.02em] text-lx-ink">
              {title}
            </h3>
            <div className="flex shrink-0 items-center gap-1.5">
              {headerRight}
              {!disableClose && (
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="닫기"
                  className="lx-focus-ring rounded-lg p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
                >
                  <X className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>
        )}
        {children}
      </div>
    </div>
  );
};
