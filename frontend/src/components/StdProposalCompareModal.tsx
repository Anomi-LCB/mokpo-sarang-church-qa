import React, { useEffect, useMemo, useState } from 'react';
import { Columns2, X } from 'lucide-react';
import type { StdProposal } from '../types';
import { diffLinesLcs } from '../utils/lcsDiff';

interface Props {
  proposal: StdProposal;
  onClose: () => void;
}

export const StdProposalCompareModal: React.FC<Props> = ({ proposal, onClose }) => {
  const opts = useMemo(() => proposal.options || [], [proposal.options]);
  const defaultRight = opts.find((o) => o.is_ai_improved)?.id || opts[1]?.id || opts[0]?.id || '';
  const defaultLeft = opts.find((o) => o.id !== defaultRight)?.id || opts[0]?.id || '';

  const [leftId, setLeftId] = useState(defaultLeft);
  const [rightId, setRightId] = useState(defaultRight);

  useEffect(() => {
    setLeftId((cur) => (opts.some((o) => o.id === cur) ? cur : defaultLeft));
    setRightId((cur) => (opts.some((o) => o.id === cur) ? cur : defaultRight));
  }, [opts, defaultLeft, defaultRight]);

  const leftOpt = useMemo(() => opts.find((o) => o.id === leftId) || opts[0], [opts, leftId]);
  const rightOpt = useMemo(() => opts.find((o) => o.id === rightId) || opts[1] || opts[0], [opts, rightId]);

  // P0-12: LCS line-level diff preserving moved clauses, repeated lines & numeric edits
  const compared = useMemo(
    () => diffLinesLcs(leftOpt?.content_md || '', rightOpt?.content_md || ''),
    [leftOpt, rightOpt]
  );

  const leftChangedCount = compared.left.filter((l) => l.kind === 'changed').length;
  const rightChangedCount = compared.right.filter((l) => l.kind === 'changed').length;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`후보안 비교: ${proposal.cluster_title}`}
        data-modal="std-compare"
        className="modal-enter flex h-[min(86dvh,760px)] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <Columns2 className="h-4 w-4 shrink-0 text-lx-accent" />
              <h3 className="truncate text-sm font-semibold text-lx-ink">
                후보안 나란히 비교 · {proposal.cluster_title}
              </h3>
            </div>
            <p className="mt-0.5 text-[11.5px] text-lx-muted">
              LCS 알고리즘으로 순서·중복·수치 변경까지 정밀 대조합니다. (왼쪽 차이 {leftChangedCount}줄 · 오른쪽 차이 {rightChangedCount}줄)
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Selectors */}
        <div className="grid grid-cols-1 gap-2 border-b border-lx-border bg-lx-subtle px-5 py-2.5 sm:grid-cols-2">
          <div className="flex items-center gap-2">
            <span className="chip-nowrap rounded bg-lx-warn-bg px-2 py-0.5 text-[11.5px] font-semibold text-lx-warn-ink">
              기준 안
            </span>
            <select
              aria-label="기준 후보안 선택"
              value={leftId}
              onChange={(e) => setLeftId(e.target.value)}
              className="min-w-0 flex-1 rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs font-semibold text-lx-ink"
            >
              {opts.map((o) => (
                <option key={o.id} value={o.id}>
                  [{o.label}] {o.title} ({o.vote_count}표)
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-2">
            <span className="chip-nowrap inline-flex items-center gap-1 rounded bg-lx-positive-bg px-2 py-0.5 text-[11.5px] font-semibold text-lx-positive-ink">
              <span>비교 안</span>
            </span>
            <select
              aria-label="비교 후보안 선택"
              value={rightId}
              onChange={(e) => setRightId(e.target.value)}
              className="min-w-0 flex-1 rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs font-semibold text-lx-ink"
            >
              {opts.map((o) => (
                <option key={o.id} value={o.id}>
                  [{o.label}] {o.title} ({o.vote_count}표)
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Side-by-Side Diff Columns */}
        {opts.length < 2 ? (
          <div className="flex flex-1 items-center justify-center p-10 text-center text-xs text-lx-muted">
            비교할 후보안이 2개 이상 필요합니다.
          </div>
        ) : (
        <div className="grid flex-1 grid-cols-1 divide-y divide-lx-border overflow-y-auto sm:grid-cols-2 sm:divide-x sm:divide-y-0">
          <div className="min-w-0 space-y-1.5 p-4">
            <p className="mb-2 text-xs font-semibold text-lx-ink">
              [{leftOpt?.label}] {leftOpt?.title}
            </p>
            {compared.left.length === 0 ? (
              <p className="text-xs text-lx-muted">내용 없음</p>
            ) : (
              compared.left.map((ln, i) => (
                <div
                  key={i}
                  className={`rounded px-2.5 py-1 text-xs leading-relaxed whitespace-pre-wrap ${
                    ln.kind === 'changed'
                      ? 'border-l-2 border-amber-500 bg-lx-warn-bg text-lx-ink'
                      : 'text-lx-ink-2'
                  }`}
                >
                  {ln.text || ' '}
                </div>
              ))
            )}
          </div>

          <div className="min-w-0 space-y-1.5 p-4">
            <p className="mb-2 text-xs font-semibold text-lx-accent">
              [{rightOpt?.label}] {rightOpt?.title}
            </p>
            {compared.right.length === 0 ? (
              <p className="text-xs text-lx-muted">내용 없음</p>
            ) : (
              compared.right.map((ln, i) => (
                <div
                  key={i}
                  className={`rounded px-2.5 py-1 text-xs leading-relaxed whitespace-pre-wrap ${
                    ln.kind === 'changed'
                      ? 'border-l-2 border-emerald-600 bg-lx-positive-bg text-lx-ink'
                      : 'text-lx-ink-2'
                  }`}
                >
                  {ln.text || ' '}
                </div>
              ))
            )}
          </div>
        </div>
        )}

        <div className="flex items-center justify-between gap-2 border-t border-lx-border bg-lx-rail px-5 py-3">
          <div className="flex flex-wrap items-center gap-3 text-[11.5px] text-lx-muted">
            <span className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-2.5 rounded-xs bg-amber-300" />
              기준 안 삭제·변경 문장
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-2.5 rounded-xs bg-emerald-400" />
              비교 안 보완·추가 문장
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="chip-nowrap rounded-lg bg-lx-ink px-4 py-1.5 text-xs font-semibold text-lx-surface hover:opacity-90"
          >
            닫기
          </button>
        </div>
      </div>
    </div>
  );
};
