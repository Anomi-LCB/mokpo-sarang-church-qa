import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpRight,
  ChevronDown,
  ChevronRight,
  Maximize2,
  Network,
  Search,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import type { StudioArtifactDetail } from '../../types';

interface MindNodeLeaf {
  id: string;
  label: string;
  relation_tag?: string;
  detail: string;
  sub_items?: string[];
  doc_id: string;
  doc_title: string;
  page_start: number;
  cite_idx: number;
}

interface MindBranch {
  id: string;
  label: string;
  category: string;
  doc_id: string;
  page_count: number;
  children: MindNodeLeaf[];
}

interface Props {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
}

export const MindMapCanvas: React.FC<Props> = ({ artifact, onOpenViewer }) => {
  const root = (artifact.payload?.root || {}) as { label?: string; branches?: MindBranch[] };
  const branches = useMemo<MindBranch[]>(
    () => (Array.isArray(root.branches) ? root.branches : []),
    [root.branches]
  );

  const [layoutMode, setLayoutMode] = useState<'tree' | 'radial'>('tree');
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [searchTerm, setSearchTerm] = useState('');
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [selectedLeaf, setSelectedLeaf] = useState<MindNodeLeaf | null>(null);
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{ active: boolean; x: number; y: number; ox: number; oy: number }>({
    active: false,
    x: 0,
    y: 0,
    ox: 0,
    oy: 0,
  });

  useEffect(() => {
    setSelectedLeaf(null);
    setCollapsed({});
    setPan({ x: 0, y: 0 });
    setZoom(1);
    setSearchTerm('');
  }, [artifact.id]);

  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      setZoom((z) => Math.max(0.55, Math.min(1.75, +(z + (e.deltaY < 0 ? 0.1 : -0.1)).toFixed(2))));
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  const q = searchTerm.trim().toLowerCase();

  const handleResetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('button, [data-mind-node]')) return;
    dragRef.current = { active: true, x: e.clientX, y: e.clientY, ox: pan.x, oy: pan.y };
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return;
    setPan({
      x: dragRef.current.ox + (e.clientX - dragRef.current.x),
      y: dragRef.current.oy + (e.clientY - dragRef.current.y),
    });
  };

  const handlePointerUp = () => {
    dragRef.current.active = false;
  };

  const isLeafMatch = (leaf: MindNodeLeaf) => {
    if (!q) return false;
    return (
      String(leaf.label || '').toLowerCase().includes(q) ||
      String(leaf.detail || '').toLowerCase().includes(q) ||
      String(leaf.relation_tag || '').toLowerCase().includes(q)
    );
  };

  // Compute radial node positions in SVG space (960 x 560)
  const radialNodes = useMemo(() => {
    const cx = 480;
    const cy = 280;
    const bRadius = 175;
    const lRadius = 255;
    const out: Array<{
      branch: MindBranch;
      bx: number;
      by: number;
      leaves: Array<{ leaf: MindNodeLeaf; lx: number; ly: number }>;
    }> = [];
    const totalB = Math.max(1, branches.length);
    branches.forEach((br, bi) => {
      const baseAngle = (bi / totalB) * Math.PI * 2 - Math.PI / 2;
      const bx = cx + Math.cos(baseAngle) * bRadius;
      const by = cy + Math.sin(baseAngle) * bRadius;
      const kids = collapsed[br.id] ? [] : br.children || [];
      const spread = Math.min(0.65, 0.18 * Math.max(1, kids.length));
      const leaves = kids.map((leaf, li) => {
        const offset = kids.length === 1 ? 0 : ((li / (kids.length - 1)) - 0.5) * spread;
        const a = baseAngle + offset;
        return {
          leaf,
          lx: cx + Math.cos(a) * lRadius,
          ly: cy + Math.sin(a) * lRadius,
        };
      });
      out.push({ branch: br, bx, by, leaves });
    });
    return { cx, cy, out };
  }, [branches, collapsed]);

  return (
    <div className="space-y-3">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-lx-border bg-lx-elevated p-0.5">
            <button
              type="button"
              onClick={() => setLayoutMode('tree')}
              className={`lx-focus-ring rounded-md px-2.5 py-1 text-[11.5px] font-semibold ${
                layoutMode === 'tree' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-muted'
              }`}
            >
              트리
            </button>
            <button
              type="button"
              onClick={() => setLayoutMode('radial')}
              className={`lx-focus-ring rounded-md px-2.5 py-1 text-[11.5px] font-semibold ${
                layoutMode === 'radial' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-muted'
              }`}
            >
              방사형
            </button>
          </div>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-lx-muted" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="노드 검색"
              className="lx-focus-ring w-40 rounded-lg border border-lx-border bg-lx-elevated py-1 pl-8 pr-2.5 text-[12px] text-lx-ink placeholder:text-lx-muted"
            />
          </div>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.55, +(z - 0.15).toFixed(2)))}
            aria-label="축소"
            className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-1.5 text-lx-ink hover:bg-lx-hover"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="min-w-[46px] text-center font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(1.75, +(z + 0.15).toFixed(2)))}
            aria-label="확대"
            className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated p-1.5 text-lx-ink hover:bg-lx-hover"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={handleResetView}
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            <Maximize2 className="h-3 w-3" />
            <span>화면 맞춤</span>
          </button>
        </div>
      </div>

      {/* Interactive Pan/Zoom Canvas */}
      <div
        ref={canvasRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        className="relative min-h-[380px] touch-none select-none cursor-grab overflow-hidden rounded-2xl border border-lx-border bg-lx-surface active:cursor-grabbing"
      >
        {branches.length === 0 ? (
          <div className="flex min-h-[380px] items-center justify-center p-6 text-[13px] text-lx-muted">
            표시할 마인드맵 항목이 없습니다.
          </div>
        ) : (
        <div
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
            transformOrigin: 'top left',
          }}
          className="p-5 transition-transform duration-75"
        >
          {layoutMode === 'tree' ? (
            <div className="space-y-4">
              <div className="inline-flex items-center gap-2 rounded-xl bg-lx-accent px-4 py-2.5 text-[13.5px] font-bold text-lx-accent-ink shadow-[var(--lx-shadow-xs)]">
                <Network className="h-4 w-4" />
                <span>{root.label || artifact.title}</span>
                <span className="rounded bg-white/20 px-1.5 py-0.5 font-mono text-[11.5px]">
                  {branches.length}개 축
                </span>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {branches.map((br) => {
                  const isFolded = Boolean(collapsed[br.id]);
                  const kids = br.children || [];
                  return (
                    <div
                      key={br.id}
                      className="rounded-2xl border border-lx-border bg-lx-elevated p-3.5"
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setCollapsed((prev) => ({ ...prev, [br.id]: !prev[br.id] }))
                        }
                        className="lx-focus-ring flex w-full items-center justify-between gap-2 text-left"
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          {isFolded ? (
                            <ChevronRight className="h-4 w-4 shrink-0 text-lx-muted" />
                          ) : (
                            <ChevronDown className="h-4 w-4 shrink-0 text-lx-accent" />
                          )}
                          <span className="truncate text-[13.5px] font-bold text-lx-ink">
                            {br.label}
                          </span>
                        </div>
                        <span className="shrink-0 rounded-md bg-lx-pill px-2 py-0.5 text-[11.5px] font-medium text-lx-muted">
                          {br.category} · {kids.length}
                        </span>
                      </button>

                      {!isFolded && (
                        <div className="mt-2.5 space-y-1.5 border-l border-lx-accent-border/60 pl-3">
                          {kids.map((leaf) => {
                            const matched = isLeafMatch(leaf);
                            const selected = selectedLeaf?.id === leaf.id;
                            return (
                              <button
                                key={leaf.id}
                                type="button"
                                onClick={() => setSelectedLeaf(leaf)}
                                className={`lx-focus-ring flex w-full items-start justify-between gap-2 rounded-xl border px-3 py-2 text-left transition ${
                                  selected
                                    ? 'border-lx-accent bg-lx-accent-soft/80'
                                    : matched
                                      ? 'border-lx-accent-border bg-lx-accent-soft/45'
                                      : 'border-lx-border bg-lx-surface hover:border-lx-border-strong'
                                }`}
                              >
                                <div className="min-w-0">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    {leaf.relation_tag && (
                                      <span className="rounded bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                                        {leaf.relation_tag}
                                      </span>
                                    )}
                                    <span className="text-[12.5px] font-semibold text-lx-ink">
                                      {leaf.label}
                                    </span>
                                  </div>
                                  <p className="mt-0.5 line-clamp-2 text-[11.5px] text-lx-muted">
                                    {leaf.detail}
                                  </p>
                                </div>
                                <span className="shrink-0 font-mono text-[11.5px] text-lx-muted">
                                  p.{leaf.page_start}
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ) : (
            <svg viewBox="0 0 960 560" className="h-[460px] w-full min-w-[720px]">
              {radialNodes.out.map(({ branch, bx, by, leaves }) => (
                <g key={branch.id}>
                  <line
                    x1={radialNodes.cx}
                    y1={radialNodes.cy}
                    x2={bx}
                    y2={by}
                    stroke="var(--lx-accent)"
                    strokeOpacity={0.35}
                    strokeWidth={2}
                  />
                  {leaves.map(({ leaf, lx, ly }) => (
                    <g key={leaf.id}>
                      <line
                        x1={bx}
                        y1={by}
                        x2={lx}
                        y2={ly}
                        stroke="var(--lx-border-strong)"
                        strokeOpacity={0.65}
                        strokeWidth={1.4}
                      />
                      <g
                        data-mind-node="1"
                        role="button"
                        tabIndex={0}
                        aria-label={`${leaf.label || '항목'} 상세 보기`}
                        className="cursor-pointer lx-focus-ring"
                        onClick={() => setSelectedLeaf(leaf)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            setSelectedLeaf(leaf);
                          }
                        }}
                      >
                        <circle
                          cx={lx}
                          cy={ly}
                          r={selectedLeaf?.id === leaf.id ? 9 : 6}
                          fill={isLeafMatch(leaf) || selectedLeaf?.id === leaf.id ? 'var(--lx-accent)' : 'var(--lx-surface-elevated)'}
                          stroke="var(--lx-accent)"
                          strokeWidth={1.8}
                        />
                        <text
                          x={lx + (lx >= radialNodes.cx ? 12 : -12)}
                          y={ly + 4}
                          textAnchor={lx >= radialNodes.cx ? 'start' : 'end'}
                          fill="var(--lx-ink-primary)"
                          fontSize={12}
                          fontWeight={selectedLeaf?.id === leaf.id ? 700 : 500}
                        >
                          {String(leaf.label || '').slice(0, 18)}
                        </text>
                      </g>
                    </g>
                  ))}
                  <g
                    data-mind-node="1"
                    role="button"
                    tabIndex={0}
                    aria-label={`${branch.label || '분기'} 접기 또는 펼치기`}
                    className="cursor-pointer lx-focus-ring"
                    onClick={() =>
                      setCollapsed((prev) => ({ ...prev, [branch.id]: !prev[branch.id] }))
                    }
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        setCollapsed((prev) => ({ ...prev, [branch.id]: !prev[branch.id] }));
                      }
                    }}
                  >
                    <rect
                      x={bx - 68}
                      y={by - 18}
                      width={136}
                      height={36}
                      rx={10}
                      fill="var(--lx-surface-elevated)"
                      stroke="var(--lx-accent)"
                      strokeWidth={1.5}
                    />
                    <text
                      x={bx}
                      y={by + 4}
                      textAnchor="middle"
                      fill="var(--lx-ink-primary)"
                      fontSize={12}
                      fontWeight={700}
                    >
                      {String(branch.label || '').slice(0, 12)}
                    </text>
                  </g>
                </g>
              ))}
              <rect
                x={radialNodes.cx - 90}
                y={radialNodes.cy - 26}
                width={180}
                height={52}
                rx={14}
                fill="var(--lx-accent)"
              />
              <text
                x={radialNodes.cx}
                y={radialNodes.cy + 5}
                textAnchor="middle"
                fill="var(--lx-accent-ink)"
                fontSize={13}
                fontWeight={700}
              >
                {(root.label || artifact.title).slice(0, 14)}
              </text>
            </svg>
          )}
        </div>
        )}
      </div>

      {/* Selected Node Detail Inspector */}
      {selectedLeaf && (
        <div className="rounded-2xl border border-lx-accent-border bg-lx-accent-soft/50 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                {selectedLeaf.relation_tag && (
                  <span className="rounded bg-lx-accent px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent-ink">
                    {selectedLeaf.relation_tag}
                  </span>
                )}
                <h4 className="text-[14.5px] font-bold text-lx-ink">{selectedLeaf.label}</h4>
              </div>
              <p className="mt-1 text-[13px] leading-relaxed text-lx-ink-2">
                {selectedLeaf.detail}
              </p>
              {Array.isArray(selectedLeaf.sub_items) && selectedLeaf.sub_items.length > 0 && (
                <ul className="mt-2 space-y-1 text-[12px] text-lx-ink-2">
                  {selectedLeaf.sub_items.map((sub, si) => (
                    <li key={si}>· {sub}</li>
                  ))}
                </ul>
              )}
            </div>
            {selectedLeaf.doc_id && (
              <button
                type="button"
                onClick={() =>
                  onOpenViewer(selectedLeaf.doc_id, selectedLeaf.page_start || 1, selectedLeaf.label)
                }
                className="lx-focus-ring inline-flex shrink-0 items-center gap-1 rounded-lg bg-lx-ink px-3 py-1.5 text-[12px] font-semibold text-lx-elevated hover:opacity-90"
              >
                <span>원문 보기 (p.{selectedLeaf.page_start})</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
