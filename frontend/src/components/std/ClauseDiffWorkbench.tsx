import React, { useMemo, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Check,
  CheckCircle2,
  Copy,
} from 'lucide-react';
import { copyTextSafe } from '../../api';
import type { StdDiffReport } from '../../types';
import { diffTokensLcs } from '../../utils/lcsDiff';

interface Props {
  diffReport: StdDiffReport;
}

type DiffFilter = 'all' | '신설' | '개정' | '삭제';

function renderInlineWordDiff(beforeText: string, afterText: string) {
  const { beforeTokens, afterTokens } = diffTokensLcs(beforeText, afterText);
  return {
    beforeNodes: beforeTokens.map((tok, i) =>
      tok.kind === 'delete' ? (
        <del
          key={i}
          className="rounded-[2px] bg-lx-danger-bg px-0.5 text-lx-danger-ink line-through decoration-lx-danger-ink/70"
        >
          {tok.text}
        </del>
      ) : (
        <React.Fragment key={i}>{tok.text}</React.Fragment>
      )
    ),
    afterNodes: afterTokens.map((tok, i) =>
      tok.kind === 'insert' ? (
        <ins
          key={i}
          className="rounded-[2px] bg-lx-positive-bg px-0.5 font-medium text-lx-positive-ink no-underline"
        >
          {tok.text}
        </ins>
      ) : (
        <React.Fragment key={i}>{tok.text}</React.Fragment>
      )
    ),
  };
}

export const ClauseDiffWorkbench: React.FC<Props> = ({ diffReport }) => {
  const rows = useMemo(() => diffReport.rows || [], [diffReport.rows]);
  const [viewMode, setViewMode] = useState<'split' | 'unified'>('split');
  const [filter, setFilter] = useState<DiffFilter>('all');
  const [activeIdx, setActiveIdx] = useState(0);
  const [copied, setCopied] = useState(false);
  const rowRefs = useRef<Array<HTMLTableRowElement | HTMLDivElement | null>>([]);

  const counts = useMemo(() => {
    const c = { all: rows.length, 신설: 0, 개정: 0, 삭제: 0 };
    rows.forEach((r) => {
      if (r.status === '신설') c.신설 += 1;
      else if (r.status === '삭제') c.삭제 += 1;
      else c.개정 += 1;
    });
    return c;
  }, [rows]);

  const filtered = useMemo(() => {
    if (filter === 'all') return rows;
    if (filter === '개정') return rows.filter((r) => r.status !== '신설' && r.status !== '삭제');
    return rows.filter((r) => r.status === filter);
  }, [rows, filter]);

  const jumpChange = (dir: -1 | 1) => {
    if (filtered.length === 0) return;
    const next = Math.max(0, Math.min(filtered.length - 1, activeIdx + dir));
    setActiveIdx(next);
    rowRefs.current[next]?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };

  const handleCopyMarkdown = async () => {
    const md = [
      `## 신·구조문 대조표 (${diffReport.prev_version || '이전'} → ${diffReport.curr_version || '현재'})`,
      '',
      '| 조항 | 구분 | 현행 | 개정안 |',
      '| --- | --- | --- | --- |',
      ...filtered.map(
        (r) =>
          `| ${r.article} | ${r.status} | ${(r.before || '').replace(/\n/g, ' ').replace(/\|/g, '/')} | ${(r.after || '').replace(/\n/g, ' ').replace(/\|/g, '/')} |`
      ),
    ].join('\n');
    const ok = await copyTextSafe(md);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } else {
      window.dispatchEvent(new CustomEvent('lexia:notice', { detail: '표 복사에 실패했습니다. 직접 선택해 복사해 주세요.' }));
    }
  };

  if (rows.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-lx-border-strong p-10 text-center text-[12.5px] text-lx-muted">
        <CheckCircle2 className="h-6 w-6 text-lx-positive-ink" />
        <span>이전 판본과 비교하여 변경된 조항이 없습니다.</span>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Workbench Control Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-3 py-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              ['all', `전체 ${counts.all}`],
              ['신설', `+신설 ${counts.신설}`],
              ['개정', `~개정 ${counts.개정}`],
              ['삭제', `-삭제 ${counts.삭제}`],
            ] as Array<[DiffFilter, string]>
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => {
                setFilter(key);
                setActiveIdx(0);
              }}
              className={`lx-focus-ring rounded-full px-2.5 py-0.5 text-[11.5px] font-semibold transition ${
                filter === key
                  ? 'bg-lx-ink text-lx-elevated'
                  : 'bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="inline-flex rounded-lg border border-lx-border bg-lx-elevated p-0.5">
            <button
              type="button"
              onClick={() => setViewMode('split')}
              className={`lx-focus-ring rounded-md px-2 py-0.5 text-[11.5px] font-semibold ${
                viewMode === 'split' ? 'bg-lx-accent text-lx-accent-ink' : 'text-lx-muted'
              }`}
            >
              좌우 비교
            </button>
            <button
              type="button"
              onClick={() => setViewMode('unified')}
              className={`lx-focus-ring rounded-md px-2 py-0.5 text-[11.5px] font-semibold ${
                viewMode === 'unified' ? 'bg-lx-accent text-lx-accent-ink' : 'text-lx-muted'
              }`}
            >
              통합 보기
            </button>
          </div>
          <button
            type="button"
            disabled={activeIdx <= 0}
            onClick={() => jumpChange(-1)}
            aria-label="이전 변경"
            className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-1 text-lx-ink hover:bg-lx-hover disabled:opacity-40"
          >
            <ArrowUp className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={activeIdx >= filtered.length - 1}
            onClick={() => jumpChange(1)}
            aria-label="다음 변경"
            className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-1 text-lx-ink hover:bg-lx-hover disabled:opacity-40"
          >
            <ArrowDown className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => void handleCopyMarkdown()}
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            {copied ? <Check className="h-3 w-3 text-lx-positive-ink" /> : <Copy className="h-3 w-3" />}
            <span>{copied ? '복사됨' : '표 복사'}</span>
          </button>
        </div>
      </div>

      {/* Side-by-Side Split View */}
      {viewMode === 'split' ? (
        <div className="overflow-x-auto rounded-xl border border-lx-border">
          <table className="w-full min-w-[640px] border-collapse text-[12px]">
            <thead>
              <tr className="bg-lx-rail text-left text-lx-ink">
                <th className="w-[18%] border-b border-lx-border px-3 py-2.5 font-semibold">
                  조항 / 구분
                </th>
                <th className="w-[41%] border-b border-l border-lx-border px-3 py-2.5 font-semibold">
                  현행 ({diffReport.prev_version || '이전'})
                </th>
                <th className="w-[41%] border-b border-l border-lx-border px-3 py-2.5 font-semibold">
                  개정안 ({diffReport.curr_version || '신규'})
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-lx-border">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={3} className="px-4 py-8 text-center text-lx-muted">
                    선택한 구분에 해당하는 조항이 없습니다.
                  </td>
                </tr>
              ) : filtered.map((r, idx) => {
                const diff = renderInlineWordDiff(r.before || '', r.after || '');
                const focused = idx === activeIdx;
                return (
                  <tr
                    key={idx}
                    ref={(el) => {
                      rowRefs.current[idx] = el;
                    }}
                    onClick={() => setActiveIdx(idx)}
                    className={`align-top ${focused ? 'ring-1 ring-inset ring-lx-accent' : ''}`}
                  >
                    <td className="px-3 py-2.5 font-semibold text-lx-ink">
                      <div>{r.article}</div>
                      <span
                        className={`chip-nowrap mt-1 inline-block rounded px-1.5 py-0.5 text-[11.5px] font-bold ${
                          r.status === '신설'
                            ? 'bg-lx-positive-bg text-lx-positive-ink'
                            : r.status === '삭제'
                              ? 'bg-lx-danger-bg text-lx-danger-ink'
                              : 'bg-lx-warn-bg text-lx-warn-ink'
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="border-l border-lx-border px-3 py-2.5 leading-relaxed whitespace-pre-wrap text-lx-ink-2">
                      {r.status === '신설' ? r.before : diff.beforeNodes}
                    </td>
                    <td className="border-l border-lx-border bg-lx-rail/40 px-3 py-2.5 leading-relaxed whitespace-pre-wrap text-lx-ink">
                      {r.status === '삭제' ? r.after : diff.afterNodes}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        /* Unified GitHub-PR Style View */
        <div className="space-y-2.5">
          {filtered.length === 0 && (
            <div className="rounded-xl border border-dashed border-lx-border-strong px-4 py-8 text-center text-[12px] text-lx-muted">
              선택한 구분에 해당하는 조항이 없습니다.
            </div>
          )}
          {filtered.map((r, idx) => {
            const focused = idx === activeIdx;
            return (
              <div
                key={idx}
                ref={(el) => {
                  rowRefs.current[idx] = el;
                }}
                onClick={() => setActiveIdx(idx)}
                className={`overflow-hidden rounded-xl border bg-lx-surface ${
                  focused ? 'border-lx-accent' : 'border-lx-border'
                }`}
              >
                <div className="flex items-center justify-between border-b border-lx-border bg-lx-rail px-3 py-2">
                  <span className="text-[12.5px] font-bold text-lx-ink">{r.article}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[11.5px] font-bold ${
                      r.status === '신설'
                        ? 'bg-lx-positive-bg text-lx-positive-ink'
                        : r.status === '삭제'
                          ? 'bg-lx-danger-bg text-lx-danger-ink'
                          : 'bg-lx-warn-bg text-lx-warn-ink'
                    }`}
                  >
                    {r.status}
                  </span>
                </div>
                {r.before && r.status !== '신설' && (
                  <div className="bg-lx-danger-bg/45 px-3 py-2 font-mono text-[12px] leading-relaxed whitespace-pre-wrap text-lx-danger-ink">
                    − {r.before}
                  </div>
                )}
                {r.after && r.status !== '삭제' && (
                  <div className="bg-lx-positive-bg/45 px-3 py-2 font-mono text-[12px] leading-relaxed whitespace-pre-wrap text-lx-positive-ink">
                    + {r.after}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
