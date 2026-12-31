import React, { memo, useCallback, useDeferredValue, useEffect, useMemo, useState } from 'react';
import {
  ChevronRight,
  Download,
  Eye,
  FileEdit,
  FileText,
  Search,
  Table,
  X,
} from 'lucide-react';
import { triggerTicketDownload } from '../api';
import type { FormItem } from '../types';
import { LxEmptyState } from './ui/LxPrimitives';

interface Props {
  forms: FormItem[];
  onOpenViewer: (docId: string, pageNo: number) => void;
  onOpenAutofill: (form: FormItem) => void;
}

const FormRow = memo<{
  form: FormItem;
  isActive: boolean;
  onToggleActive: (id: string) => void;
  onCloseActive: () => void;
  onOpenViewer: (docId: string, pageNo: number) => void;
  onOpenAutofill: (form: FormItem) => void;
}>(({ form: f, isActive, onToggleActive, onCloseActive, onOpenViewer, onOpenAutofill }) => (
  <div
    data-form-card={f.id}
    className={`cv-auto relative transition-colors ${isActive ? 'z-20 py-0.5' : ''}`}
  >
    {/* Clean Resting Form Card (expands inline drawer without duplicate title) */}
    <div
      className={`group rounded-xl border transition ${
        isActive
          ? 'border-[var(--lx-accent-border)] bg-lx-elevated shadow-[var(--lx-shadow-xs)]'
          : 'border-transparent hover:border-lx-border hover:bg-lx-elevated/80'
      }`}
    >
      <div
        role="button"
        tabIndex={0}
        aria-expanded={isActive}
        onClick={(e) => {
          e.stopPropagation();
          onToggleActive(f.id);
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            onToggleActive(f.id);
          }
        }}
        className="flex cursor-pointer items-center justify-between gap-2.5 rounded-xl px-2 py-2 lx-focus-ring focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--lx-focus-ring)]"
      >
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <span
            aria-hidden="true"
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition ${
              isActive
                ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                : f.form_type === 'table'
                  ? 'border-lx-border bg-lx-elevated text-lx-ink-2 group-hover:border-lx-border-strong group-hover:text-lx-ink'
                  : 'border-lx-border bg-lx-elevated text-lx-accent group-hover:border-lx-accent-border group-hover:bg-lx-accent-soft/60'
            }`}
          >
            {f.form_type === 'table' ? (
              <Table className="h-4 w-4" strokeWidth={1.75} />
            ) : (
              <FileText className="h-4 w-4" strokeWidth={1.75} />
            )}
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="truncate text-[12.5px] font-semibold tracking-[-0.01em] text-lx-ink">{f.title}</h3>
            <p className="mt-0.5 truncate text-[11.5px] text-lx-muted">
              {f.doc_title}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <span className="font-mono text-[11.5px] text-lx-faint tabular-nums-safe">
            p.{f.page_start}
          </span>
          <ChevronRight
            className={`h-3.5 w-3.5 shrink-0 text-lx-faint transition-transform ${
              isActive ? 'rotate-90 text-lx-accent' : 'group-hover:translate-x-0.5 group-hover:text-lx-accent'
            }`}
          />
        </div>
      </div>

      {/* Inline expanded 5-action drawer (single title, no redundant frosted overlay) */}
      {isActive && (
        <div
          data-form-overlay={f.id}
          onClick={(e) => e.stopPropagation()}
          className="lx-tray-enter space-y-2 border-t border-lx-border px-2.5 pt-2 pb-2.5"
        >
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => {
                onCloseActive();
                onOpenAutofill(f);
              }}
              title="서식 항목 입력 및 실시간 A4 미리보기"
              className="chip-nowrap inline-flex items-center justify-center gap-1 rounded-lg bg-lx-accent px-2 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink transition hover:opacity-90"
            >
              <FileEdit className="h-3 w-3 shrink-0" />
              <span>작성·미리보기</span>
            </button>
            <button
              type="button"
              onClick={() => {
                onCloseActive();
                void triggerTicketDownload(`/api/forms/${f.id}/download/pdf`, `${f.title}.pdf`);
              }}
              title="원본 서식 PDF 다운로드"
              className="chip-nowrap inline-flex items-center justify-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-2 py-1.5 text-[11.5px] font-semibold text-lx-ink transition hover:bg-lx-hover"
            >
              <Download className="h-3 w-3 shrink-0 text-lx-accent" />
              <span>PDF 다운</span>
            </button>
          </div>

          <div className="grid grid-cols-4 gap-1">
            <button
              type="button"
              onClick={() => {
                onCloseActive();
                void triggerTicketDownload(`/api/forms/${f.id}/download/docx`, `${f.title}.docx`);
              }}
              title="편집용 워드(DOCX) 파일 다운로드"
              className="chip-nowrap inline-flex items-center justify-center rounded-md bg-lx-pill px-1 py-1.5 font-mono text-[11.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-accent-soft hover:text-lx-accent"
            >
              DOCX
            </button>
            <button
              type="button"
              onClick={() => {
                onCloseActive();
                void triggerTicketDownload(`/api/forms/${f.id}/download/hwpx`, `${f.title}.hwpx`);
              }}
              title="한컴 한글(HWPX) 편집 서식 다운로드"
              className="chip-nowrap inline-flex items-center justify-center rounded-md bg-lx-pill px-1 py-1.5 font-mono text-[11.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-accent-soft hover:text-lx-accent"
            >
              HWPX
            </button>
            <button
              type="button"
              onClick={() => {
                onCloseActive();
                void triggerTicketDownload(`/api/forms/${f.id}/download/xlsx`, `${f.title}.xlsx`);
              }}
              title="엑셀(XLSX) 표 파일 다운로드"
              className="chip-nowrap inline-flex items-center justify-center rounded-md bg-lx-pill px-1 py-1.5 font-mono text-[11.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-accent-soft hover:text-lx-accent"
            >
              XLSX
            </button>
            <button
              type="button"
              onClick={() => {
                onCloseActive();
                onOpenViewer(f.doc_id, f.page_start);
              }}
              title="원본 PDF 페이지 보기"
              aria-label="원본 페이지 보기"
              className="chip-nowrap inline-flex items-center justify-center rounded-md bg-lx-pill px-1 py-1.5 text-[11.5px] font-semibold text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
            >
              <Eye className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  </div>
));
FormRow.displayName = 'FormRow';

export const FormsVault: React.FC<Props> = memo(({ forms, onOpenViewer, onOpenAutofill }) => {
  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);
  const [category, setCategory] = useState('전체');
  const [activeFormId, setActiveFormId] = useState<string | null>(null);

  useEffect(() => {
    if (!activeFormId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setActiveFormId(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeFormId]);

  const categories = useMemo(() => {
    const set = new Set<string>(['전체']);
    forms.forEach((f) => set.add(f.category));
    return Array.from(set);
  }, [forms]);

  useEffect(() => {
    if (category !== '전체' && !categories.includes(category)) {
      setCategory('전체');
    }
  }, [categories, category]);

  const filtered = useMemo(() => {
    const q = deferredQuery.trim().toLowerCase();
    return forms.filter((f) => {
      if (category !== '전체' && f.category !== category) return false;
      if (!q) return true;
      return (
        f.title.toLowerCase().includes(q) ||
        f.category.toLowerCase().includes(q) ||
        f.doc_title.toLowerCase().includes(q) ||
        (f.sample_text || '').toLowerCase().includes(q)
      );
    });
  }, [forms, deferredQuery, category]);

  const handleToggleActive = useCallback((id: string) => {
    setActiveFormId((prev) => (prev === id ? null : id));
  }, []);
  const handleCloseActive = useCallback(() => setActiveFormId(null), []);

  return (
    <div
      className="flex h-full min-h-0 flex-col bg-lx-rail"
      onClick={() => {
        if (activeFormId) setActiveFormId(null);
      }}
    >
      <div className="space-y-2.5 border-b border-lx-border px-3.5 py-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <h2 className="text-[12px] font-semibold tracking-tight text-lx-ink">서식 · 표</h2>
            <span className="chip-nowrap tabular-nums-safe font-mono text-[11.5px] font-medium text-lx-muted">{filtered.length}</span>
          </div>
        </div>

        {/* Quiet minimal search */}
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-lx-faint" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="서식 검색..."
            className="w-full rounded-lg border border-lx-border bg-lx-elevated py-1.5 pr-8 pl-8 text-[16px] text-lx-ink placeholder:text-lx-faint lx-focus-ring transition focus:border-lx-accent-border lg:text-xs"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="검색어 지우기"
              className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-0.5 text-lx-faint hover:bg-lx-hover hover:text-lx-ink"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        <div className="scroll-fade-r flex gap-1 overflow-x-auto pb-0.5">
          {categories.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => {
                setCategory(cat);
                setActiveFormId(null);
              }}
              className={`chip-nowrap rounded-md px-2 py-1 text-[11.5px] font-medium transition ${
                category === cat
                  ? 'bg-lx-ink text-lx-surface'
                  : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {/* Calm hairline list with inline expandable drawer */}
      <div className="flex-1 space-y-0.5 overflow-y-auto px-2 py-1.5">
        {filtered.length === 0 ? (
          <LxEmptyState
            compact
            icon={FileText}
            title="일치하는 서식이 없습니다"
            hint="다른 키워드나 전체 분류로 다시 확인해 보세요."
          />
        ) : (
          filtered.map((f) => (
            <FormRow
              key={f.id}
              form={f}
              isActive={activeFormId === f.id}
              onToggleActive={handleToggleActive}
              onCloseActive={handleCloseActive}
              onOpenViewer={onOpenViewer}
              onOpenAutofill={onOpenAutofill}
            />
          ))
        )}
      </div>
    </div>
  );
});
FormsVault.displayName = 'FormsVault';
