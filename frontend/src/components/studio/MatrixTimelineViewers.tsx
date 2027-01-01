import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowUpRight,
  Calendar,
  Check,
  Search,
} from 'lucide-react';
import type { StudioArtifactDetail } from '../../types';

interface MatrixProps {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
}

interface PivotRow {
  criterion: string;
  cells: string[];
  has_diff?: boolean;
  summary?: string;
  doc_id?: string;
  doc_title?: string;
  page_start?: number;
}

export const MatrixViewer: React.FC<MatrixProps> = ({ artifact, onOpenViewer }) => {
  const p = artifact.payload || {};
  const pivotCols = Array.isArray(p.pivot_columns) ? (p.pivot_columns as string[]) : [];
  const pivotRows = Array.isArray(p.pivot_rows) ? (p.pivot_rows as PivotRow[]) : [];
  const legacyCols = Array.isArray(p.columns) ? (p.columns as string[]) : [];
  const legacyRows = Array.isArray(p.rows) ? (p.rows as Array<Record<string, unknown>>) : [];

  const [query, setQuery] = useState('');
  const [diffOnly, setDiffOnly] = useState(false);

  useEffect(() => {
    setQuery('');
    setDiffOnly(false);
  }, [artifact.id]);

  const hasPivot = pivotCols.length >= 2 && pivotRows.length > 0;
  const q = query.trim().toLowerCase();

  const filteredPivot = useMemo(() => {
    return pivotRows.filter((r) => {
      if (diffOnly && !r.has_diff) return false;
      if (!q) return true;
      return (
        String(r.criterion ?? '').toLowerCase().includes(q) ||
        (r.cells || []).some((c) => String(c ?? '').toLowerCase().includes(q)) ||
        String(r.summary ?? '').toLowerCase().includes(q)
      );
    });
  }, [pivotRows, diffOnly, q]);

  const filteredLegacy = useMemo(() => {
    if (!q) return legacyRows;
    return legacyRows.filter((r) =>
      Object.values(r).some((v) => String(v || '').toLowerCase().includes(q))
    );
  }, [legacyRows, q]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-lx-muted" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="비교 항목 검색"
            className="lx-focus-ring w-52 rounded-lg border border-lx-border bg-lx-surface py-1.5 pl-8 pr-3 text-[12px] text-lx-ink placeholder:text-lx-muted"
          />
        </div>
        {hasPivot && (
          <button
            type="button"
            onClick={() => setDiffOnly((v) => !v)}
            className={`lx-focus-ring rounded-lg border px-3 py-1.5 text-[12px] font-semibold transition ${
              diffOnly
                ? 'border-lx-accent bg-lx-accent-soft text-lx-accent'
                : 'border-lx-border bg-lx-surface text-lx-muted hover:text-lx-ink'
            }`}
          >
            차이만 보기
          </button>
        )}
      </div>

      {hasPivot && (
        <div className="overflow-x-auto rounded-2xl border border-lx-border bg-lx-surface">
          <table className="w-full min-w-[640px] border-collapse text-left text-[12.5px]">
            <thead>
              <tr className="border-b border-lx-border bg-lx-rail text-lx-ink">
                {pivotCols.map((col, ci) => (
                  <th key={ci} className="px-3.5 py-2.5 font-bold">
                    {col}
                  </th>
                ))}
                <th className="w-24 px-3 py-2.5 text-center font-bold">구분</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-lx-border">
              {filteredPivot.map((row, ri) => (
                <tr
                  key={ri}
                  className={row.has_diff ? 'bg-lx-warn-bg/45' : 'bg-lx-surface'}
                >
                  <td className="px-3.5 py-3 align-top font-bold text-lx-ink">
                    <div>{row.criterion}</div>
                    {row.doc_id && (
                      <button
                        type="button"
                        onClick={() =>
                          onOpenViewer(row.doc_id || '', row.page_start || 1, row.criterion)
                        }
                        className="lx-focus-ring mt-1 inline-flex items-center gap-0.5 font-mono text-[11.5px] font-medium text-lx-accent hover:underline"
                      >
                        <span>p.{row.page_start || 1}</span>
                        <ArrowUpRight className="h-3 w-3" />
                      </button>
                    )}
                  </td>
                  {(row.cells || []).map((cell, ci) => (
                    <td key={ci} className="px-3.5 py-3 align-top leading-relaxed text-lx-ink-2">
                      {cell}
                    </td>
                  ))}
                  <td className="px-3 py-3 text-center align-top">
                    <span
                      className={`inline-block rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${
                        row.has_diff
                          ? 'bg-lx-warn-bg text-lx-warn-ink'
                          : 'bg-lx-positive-bg text-lx-positive-ink'
                      }`}
                    >
                      {row.has_diff ? '차이' : '일치'}
                    </span>
                  </td>
                </tr>
              ))}
              {filteredPivot.length === 0 && (
                <tr>
                  <td colSpan={pivotCols.length + 1} className="px-4 py-8 text-center text-lx-muted">
                    조건에 맞는 비교 항목이 없습니다.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {!hasPivot && (
        <div className="overflow-x-auto rounded-2xl border border-lx-border bg-lx-surface">
          <table className="w-full min-w-[640px] border-collapse text-left text-[12.5px]">
            <thead>
              <tr className="border-b border-lx-border bg-lx-rail text-lx-ink">
                {legacyCols.map((c, ci) => (
                  <th key={ci} className="px-3 py-2.5 font-bold">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-lx-border">
              {filteredLegacy.map((r, ri) => (
                <tr key={ri} className="hover:bg-lx-hover/50">
                  <td className="px-3 py-2.5 align-top font-semibold text-lx-ink">
                    {String(r.doc_title || '')}
                  </td>
                  <td className="px-3 py-2.5 align-top text-lx-ink-2">{String(r.clause || '')}</td>
                  <td className="px-3 py-2.5 align-top text-lx-accent">{String(r.criteria || '')}</td>
                  <td className="px-3 py-2.5 align-top text-lx-ink-2">{String(r.authority || '')}</td>
                  <td className="px-3 py-2.5 align-top leading-relaxed text-lx-ink-2">
                    {String(r.summary || '')}
                  </td>
                  <td className="px-3 py-2.5 align-top font-mono text-[11.5px]">
                    {r.doc_id ? (
                      <button
                        type="button"
                        onClick={() =>
                          onOpenViewer(
                            String(r.doc_id || ''),
                            Number(r.page_start || 1),
                            String(r.clause || '')
                          )
                        }
                        className="lx-focus-ring text-lx-accent hover:underline"
                      >
                        p.{String(r.page_start || 1)}
                      </button>
                    ) : (
                      <span className="text-lx-muted">-</span>
                    )}
                  </td>
                </tr>
              ))}
              {filteredLegacy.length === 0 && (
                <tr>
                  <td colSpan={Math.max(1, legacyCols.length)} className="px-4 py-8 text-center text-lx-muted">
                    조건에 맞는 비교 항목이 없습니다.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

interface TimelineProps {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onDownloadIcs: () => void;
}

interface TimelineStep {
  step_no?: number;
  phase?: string;
  timing?: string;
  actor?: string;
  heading?: string;
  timing_badges?: string[];
  authority?: string[];
  detail?: string;
  doc_id?: string;
  doc_title?: string;
  page_start?: number;
}

export const TimelineViewer: React.FC<TimelineProps> = ({
  artifact,
  onOpenViewer,
  onDownloadIcs,
}) => {
  const p = artifact.payload || {};
  const steps = useMemo<TimelineStep[]>(
    () => (Array.isArray(p.steps) ? (p.steps as TimelineStep[]) : []),
    [p.steps]
  );
  const [checked, setChecked] = useState<Record<number, boolean>>({});

  useEffect(() => {
    setChecked({});
  }, [artifact.id]);

  const grouped = useMemo(() => {
    const map = new Map<string, Array<{ idx: number; step: TimelineStep }>>();
    steps.forEach((step, idx) => {
      const key = String(step.phase || `STEP ${String(idx + 1).padStart(2, '0')}`);
      const list = map.get(key) || [];
      list.push({ idx, step });
      map.set(key, list);
    });
    return Array.from(map.entries());
  }, [steps]);

  const doneCount = Object.values(checked).filter(Boolean).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-3.5 py-2.5">
        <div className="flex items-center gap-2 text-[12px] text-lx-ink-2">
          <Calendar className="h-4 w-4 text-lx-accent" />
          <span className="font-semibold text-lx-ink">
            총 {steps.length}단계 · 완료 {doneCount}건
          </span>
        </div>
        <button
          type="button"
          onClick={onDownloadIcs}
          className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
        >
          <Calendar className="h-3.5 w-3.5 text-lx-accent" />
          <span>ICS 캘린더</span>
        </button>
      </div>

      <div className="space-y-4">
        {grouped.length === 0 && (
          <div className="rounded-2xl border border-lx-border bg-lx-surface px-4 py-10 text-center text-[13px] text-lx-muted">
            표시할 타임라인 단계가 없습니다.
          </div>
        )}
        {grouped.map(([phaseLabel, items]) => (
          <div key={phaseLabel} className="space-y-2">
            <div className="inline-flex rounded-md bg-lx-accent-soft px-2.5 py-1 text-[11.5px] font-bold text-lx-accent">
              {phaseLabel}
            </div>
            <div className="space-y-2 border-l-2 border-lx-border pl-4">
              {items.map(({ idx, step }) => {
                const isDone = Boolean(checked[idx]);
                const badges = Array.isArray(step.timing_badges) && step.timing_badges.length > 0
                  ? step.timing_badges
                  : step.timing
                    ? [step.timing]
                    : [];
                return (
                  <div
                    key={idx}
                    className={`rounded-2xl border p-3.5 transition ${
                      isDone
                        ? 'border-lx-positive-ink/30 bg-lx-positive-bg/30'
                        : 'border-lx-border bg-lx-surface'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="flex min-w-0 items-start gap-2.5">
                        <button
                          type="button"
                          role="checkbox"
                          aria-checked={isDone}
                          onClick={() =>
                            setChecked((prev) => ({ ...prev, [idx]: !prev[idx] }))
                          }
                          aria-label="단계 완료 표시"
                          className={`lx-focus-ring mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded border transition ${
                            isDone
                              ? 'border-lx-positive-ink bg-lx-positive-ink text-lx-surface'
                              : 'border-lx-border-strong bg-lx-elevated'
                          }`}
                        >
                          {isDone && <Check className="h-3.5 w-3.5" />}
                        </button>
                        <div className="min-w-0">
                          <h4
                            className={`text-[13.5px] font-bold ${
                              isDone ? 'text-lx-muted line-through' : 'text-lx-ink'
                            }`}
                          >
                            {step.heading}
                          </h4>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5">
                            {badges.map((b, bi) => (
                              <span
                                key={bi}
                                className="rounded bg-lx-pill px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent"
                              >
                                {b}
                              </span>
                            ))}
                            {(step.actor || (step.authority && step.authority.length > 0)) && (
                              <span className="text-[11.5px] text-lx-muted">
                                소관: {step.actor || step.authority?.join(', ')}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                      {step.doc_id && (
                        <button
                          type="button"
                          onClick={() =>
                            onOpenViewer(
                              step.doc_id || '',
                              step.page_start || 1,
                              step.heading || ''
                            )
                          }
                          className="lx-focus-ring inline-flex shrink-0 items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 font-mono text-[11.5px] text-lx-ink-2 hover:border-lx-accent-border hover:text-lx-accent"
                        >
                          <span>{step.doc_title} p.{step.page_start}</span>
                          <ArrowUpRight className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                    {step.detail && (
                      <p className="mt-2 pl-7 text-[12.5px] leading-relaxed text-lx-ink-2">
                        {step.detail}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
