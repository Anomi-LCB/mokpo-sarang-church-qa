import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, FileBarChart2, ListFilter } from 'lucide-react';

export interface ArtifactFilterCatalogItem {
  type: string;
  label: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
}

interface Props {
  value: string;
  onChange: (nextType: string) => void;
  items: Array<{ artifact_type: string }>;
  catalog: ArtifactFilterCatalogItem[];
}

export const ArtifactTypeFilterDropdown: React.FC<Props> = ({
  value,
  onChange,
  items,
  catalog,
}) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const options = useMemo(() => {
    const counts = new Map<string, number>();
    for (const it of items) {
      counts.set(it.artifact_type, (counts.get(it.artifact_type) || 0) + 1);
    }
    const ordered: Array<{
      type: string;
      label: string;
      count: number;
      Icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
    }> = [];
    const seen = new Set<string>();
    for (const c of catalog) {
      const cnt = counts.get(c.type) || 0;
      if (cnt > 0) {
        ordered.push({ type: c.type, label: c.label, count: cnt, Icon: c.icon });
        seen.add(c.type);
      }
    }
    for (const [type, cnt] of counts.entries()) {
      if (!seen.has(type) && cnt > 0) {
        ordered.push({ type, label: type, count: cnt, Icon: FileBarChart2 });
      }
    }
    return ordered;
  }, [items, catalog]);

  if (items.length === 0) return null;

  const activeOpt = options.find((o) => o.type === value);
  const ActiveIcon = activeOpt ? activeOpt.Icon : ListFilter;
  const isFiltered = value !== 'all' && Boolean(activeOpt);

  return (
    <div ref={rootRef} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="자료 종류별 보기"
        className={`lx-focus-ring chip-nowrap inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11.5px] font-semibold transition ${
          isFiltered
            ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
            : 'border-lx-border bg-lx-elevated text-lx-ink-2 hover:border-lx-border-strong hover:text-lx-ink'
        }`}
      >
        <ActiveIcon className="h-3.5 w-3.5 shrink-0" strokeWidth={1.8} />
        <span className="max-w-[78px] truncate">{isFiltered ? activeOpt!.label : '전체'}</span>
        <ChevronDown
          className={`h-3 w-3 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
          strokeWidth={2}
        />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="생성된 자료 종류 목록"
          className="absolute right-0 top-full z-30 mt-1 max-h-64 w-48 overflow-y-auto rounded-xl border border-lx-border bg-lx-elevated p-1 shadow-[var(--lx-shadow-popover)]"
        >
          <button
            type="button"
            role="option"
            aria-selected={!isFiltered}
            onClick={() => {
              onChange('all');
              setOpen(false);
            }}
            className={`lx-focus-ring flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] transition ${
              !isFiltered
                ? 'bg-lx-accent-soft font-semibold text-lx-accent'
                : 'text-lx-ink hover:bg-lx-hover'
            }`}
          >
            <span className="inline-flex min-w-0 items-center gap-2">
              <ListFilter className="h-3.5 w-3.5 shrink-0" strokeWidth={1.8} />
              <span className="truncate">전체 보기</span>
            </span>
            <span className="inline-flex shrink-0 items-center gap-1.5">
              <span className="font-mono text-[11.5px] tabular-nums-safe text-lx-muted">
                {items.length}
              </span>
              {!isFiltered && <Check className="h-3.5 w-3.5 text-lx-accent" strokeWidth={2.2} />}
            </span>
          </button>

          {options.length > 0 && <div className="my-1 border-t border-lx-border" />}

          {options.map((opt) => {
            const selected = value === opt.type;
            const OptIcon = opt.Icon;
            return (
              <button
                key={opt.type}
                type="button"
                role="option"
                aria-selected={selected}
                onClick={() => {
                  onChange(opt.type);
                  setOpen(false);
                }}
                className={`lx-focus-ring flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] transition ${
                  selected
                    ? 'bg-lx-accent-soft font-semibold text-lx-accent'
                    : 'text-lx-ink hover:bg-lx-hover'
                }`}
              >
                <span className="inline-flex min-w-0 items-center gap-2">
                  <OptIcon className="h-3.5 w-3.5 shrink-0 text-lx-accent" strokeWidth={1.8} />
                  <span className="truncate">{opt.label}</span>
                </span>
                <span className="inline-flex shrink-0 items-center gap-1.5">
                  <span className="font-mono text-[11.5px] tabular-nums-safe text-lx-muted">
                    {opt.count}
                  </span>
                  {selected && <Check className="h-3.5 w-3.5 text-lx-accent" strokeWidth={2.2} />}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};
