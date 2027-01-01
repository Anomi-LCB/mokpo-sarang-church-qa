import React, { useEffect, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  RefreshCw,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../../api';

export interface ExplorerSubmissionItem {
  id: string;
  title: string;
  file_name?: string;
  file_type?: string;
  char_len?: number;
  ai_summary?: string;
  ai_cluster_key?: string;
  author_label?: string;
  created_at?: string;
  extracted_text_preview?: string;
}

interface Props {
  boardId: string;
  refreshTick: number;
  canManage: boolean;
  optimizationBadge?: string;
  onInspect: (subId: string) => void;
  onAnalyzeSelected: (ids: string[]) => void;
  onDeleteSelected: (ids: string[]) => void;
}

export const SubmissionExplorerPane: React.FC<Props> = ({
  boardId,
  refreshTick,
  canManage,
  optimizationBadge,
  onInspect,
  onAnalyzeSelected,
  onDeleteSelected,
}) => {
  const [queryInput, setQueryInput] = useState('');
  const [debouncedQ, setDebouncedQ] = useState('');
  const [cluster, setCluster] = useState('all');
  const [sort, setSort] = useState<'newest' | 'oldest' | 'title' | 'size'>('newest');
  const [page, setPage] = useState(1);
  const [pageSize] = useState(50);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [items, setItems] = useState<ExplorerSubmissionItem[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [clusters, setClusters] = useState<Array<{ key: string; count: number }>>([]);
  const [showAllClusters, setShowAllClusters] = useState(false);
  const [retryTick, setRetryTick] = useState(0);
  const [engine, setEngine] = useState<'fts5' | 'like' | 'index'>('index');
  const [selected, setSelected] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setQueryInput('');
    setDebouncedQ('');
    setCluster('all');
    setPage(1);
    setSelected({});
    setShowAllClusters(false);
  }, [boardId]);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQ(queryInput.trim());
      setPage(1);
    }, 280);
    return () => window.clearTimeout(t);
  }, [queryInput]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError('');
    api
      .stdSearchSubmissions(boardId, {
        q: debouncedQ || undefined,
        cluster,
        page,
        page_size: pageSize,
        sort,
      })
      .then((res) => {
        if (!alive) return;
        setItems((res.items || []) as unknown as ExplorerSubmissionItem[]);
        setTotal(res.total || 0);
        setTotalPages(Math.max(1, res.total_pages || 1));
        setClusters(res.clusters || []);
        setEngine(res.search_engine || 'index');
      })
      .catch((err) => {
        if (alive) setError(err instanceof Error ? err.message : '검색 실패');
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [boardId, debouncedQ, cluster, page, pageSize, sort, refreshTick, retryTick]);

  const unfilteredTotal = clusters.reduce((acc, cl) => acc + (cl.count || 0), 0) || total;

  const selectedIds = Object.keys(selected).filter((id) => selected[id]);
  const allVisibleSelected = items.length > 0 && items.every((it) => selected[it.id]);

  const toggleAllVisible = () => {
    if (allVisibleSelected) {
      const next = { ...selected };
      items.forEach((it) => delete next[it.id]);
      setSelected(next);
    } else {
      const next = { ...selected };
      items.forEach((it) => {
        next[it.id] = true;
      });
      setSelected(next);
    }
  };

  return (
    <div className="space-y-3 rounded-2xl border border-lx-border bg-lx-surface p-4">
      {/* Header & FTS5 Search Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-56">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-lx-muted" />
            <input
              type="text"
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              placeholder="FTS5 전문 검색"
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-elevated py-1.5 pl-8 pr-7 text-[12px] text-lx-ink placeholder:text-lx-muted"
            />
            {queryInput && (
              <button
                type="button"
                aria-label="검색어 지우기"
                onClick={() => {
                  setQueryInput('');
                  setDebouncedQ('');
                  setPage(1);
                }}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          <select
            value={sort}
            onChange={(e) => {
              setSort(e.target.value as 'newest' | 'oldest' | 'title' | 'size');
              setPage(1);
            }}
            aria-label="정렬 기준"
            className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] text-lx-ink"
          >
            <option value="newest">최신순</option>
            <option value="oldest">오래된순</option>
            <option value="title">제목순</option>
            <option value="size">용량순</option>
          </select>
          <span className="rounded-md bg-lx-pill px-2 py-0.5 font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
            {total.toLocaleString()}건 · {engine.toUpperCase()}
          </span>
          {optimizationBadge && (
            <span className="rounded-md bg-lx-positive-bg px-2 py-0.5 text-[11.5px] font-semibold text-lx-positive-ink">
              {optimizationBadge}
            </span>
          )}
        </div>

        {canManage && selectedIds.length > 0 && (
          <div className="flex items-center gap-1.5">
            <span className="text-[11.5px] font-semibold text-lx-accent">{selectedIds.length}건 선택</span>
            <button
              type="button"
              onClick={() => onAnalyzeSelected(selectedIds)}
              className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-accent-border bg-lx-accent-soft px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent hover:opacity-90"
            >
              <RefreshCw className="h-3 w-3" />
              <span>AI 재분석</span>
            </button>
            <button
              type="button"
              onClick={() => onDeleteSelected(selectedIds)}
              className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-2.5 py-1 text-[11.5px] font-semibold text-lx-danger-ink hover:opacity-90"
            >
              <Trash2 className="h-3 w-3" />
              <span>삭제</span>
            </button>
          </div>
        )}
      </div>

      {/* Cluster Filter Pills */}
      {clusters.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              setCluster('all');
              setPage(1);
            }}
            className={`lx-focus-ring rounded-full px-2.5 py-0.5 text-[11.5px] font-semibold transition ${
              cluster === 'all'
                ? 'bg-lx-ink text-lx-elevated'
                : 'bg-lx-pill text-lx-ink-2 hover:bg-lx-hover'
            }`}
          >
            전체 ({unfilteredTotal})
          </button>
          {(showAllClusters ? clusters : clusters.slice(0, 12)).map((cl) => (
            <button
              key={cl.key}
              type="button"
              onClick={() => {
                setCluster(cl.key);
                setPage(1);
              }}
              className={`lx-focus-ring rounded-full px-2.5 py-0.5 text-[11.5px] font-medium transition ${
                cluster === cl.key
                  ? 'bg-lx-accent text-lx-accent-ink'
                  : 'bg-lx-pill text-lx-ink-2 hover:bg-lx-hover'
              }`}
            >
              {cl.key} ({cl.count})
            </button>
          ))}
          {clusters.length > 12 && (
            <button
              type="button"
              onClick={() => setShowAllClusters((v) => !v)}
              className="lx-focus-ring rounded-full border border-lx-border bg-lx-elevated px-2.5 py-0.5 text-[11.5px] font-medium text-lx-muted hover:text-lx-ink"
            >
              {showAllClusters ? '접기' : `+${clusters.length - 12}개 더보기`}
            </button>
          )}
        </div>
      )}

      {error && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-[12px] text-lx-danger-ink">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetryTick((t) => t + 1)}
            className="lx-focus-ring rounded border border-lx-danger-ink/30 bg-lx-elevated px-2 py-0.5 text-[11.5px] font-semibold text-lx-danger-ink hover:bg-lx-hover"
          >
            다시 시도
          </button>
        </div>
      )}

      {/* Results Table */}
      <div className="overflow-x-auto rounded-xl border border-lx-border">
        <table className="w-full min-w-[600px] border-collapse text-left text-[12px]">
          <thead>
            <tr className="border-b border-lx-border bg-lx-rail text-lx-ink">
              {canManage && (
                <th className="w-9 px-3 py-2">
                  <input
                    type="checkbox"
                    checked={allVisibleSelected}
                    onChange={toggleAllVisible}
                    aria-label="전체 선택"
                  />
                </th>
              )}
              <th className="px-3 py-2 font-bold">제목 · 파일</th>
              <th className="w-36 px-3 py-2 font-bold">분류 축</th>
              <th className="w-24 px-3 py-2 font-bold">분량</th>
              <th className="w-28 px-3 py-2 font-bold">등록</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-lx-border">
            {loading ? (
              <tr>
                <td colSpan={canManage ? 5 : 4} className="px-4 py-8 text-center text-lx-muted">
                  <Loader2 className="mr-1.5 inline h-4 w-4 animate-pulse" />
                  <span>검색 중…</span>
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={canManage ? 5 : 4} className="px-4 py-8 text-center text-lx-muted">
                  조건에 맞는 자료가 없습니다.
                </td>
              </tr>
            ) : (
              items.map((it) => (
                <tr key={it.id} className="hover:bg-lx-hover/50">
                  {canManage && (
                    <td className="px-3 py-2.5 align-top">
                      <input
                        type="checkbox"
                        checked={Boolean(selected[it.id])}
                        onChange={(e) =>
                          setSelected((prev) => ({ ...prev, [it.id]: e.target.checked }))
                        }
                        aria-label={`${it.title} 선택`}
                      />
                    </td>
                  )}
                  <td className="px-3 py-2.5 align-top">
                    <button
                      type="button"
                      onClick={() => onInspect(it.id)}
                      className="lx-focus-ring flex items-start gap-1.5 text-left font-semibold text-lx-ink hover:text-lx-accent"
                    >
                      <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-lx-muted" />
                      <span>{it.title}</span>
                    </button>
                    {it.ai_summary && (
                      <p className="mt-0.5 line-clamp-1 pl-5 text-[11.5px] text-lx-muted">
                        {it.ai_summary}
                      </p>
                    )}
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    <span className="inline-block rounded bg-lx-pill px-2 py-0.5 text-[11.5px] text-lx-ink-2">
                      {it.ai_cluster_key || '미분류'}
                    </span>
                  </td>
                  <td className="px-3 py-2.5 align-top font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
                    {(it.char_len || 0).toLocaleString()}자
                  </td>
                  <td className="px-3 py-2.5 align-top font-mono text-[11.5px] text-lx-muted">
                    {String(it.created_at || '').slice(0, 10)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      <div className="flex items-center justify-between gap-2 text-[12px]">
        <span className="font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
          {page} / {totalPages} 페이지 (총 {total.toLocaleString()}건)
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            <span>이전</span>
          </button>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-40"
          >
            <span>다음</span>
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
