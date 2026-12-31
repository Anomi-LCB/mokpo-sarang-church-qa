import React, { useEffect, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  FileText,
  Loader2,
  Plus,
  X,
} from 'lucide-react';
import { api } from '../api';
import type {
  StudioArtifactType,
  StudioCustomizeMeta,
  StudioGenerateOptions,
} from '../types';
import { LxSkeleton } from './ui/LxPrimitives';

interface SlideThemePreviewPalette {
  bg: string;
  cover_bg: string;
  cover_ink: string;
  cover_sub: string;
  rule: string;
  ink: string;
  accent: string;
  kicker: string;
  bar_muted: string;
  structureTag: string;
  signature: 'editorial' | 'consulting' | 'dark' | 'kinfolk' | 'swiss' | 'parchment';
}

const SLIDE_THEME_PREVIEW_PALETTES: Record<string, SlideThemePreviewPalette> = {
  keynote_ivory: {
    bg: '#F7F5F0',
    cover_bg: '#F4F2EC',
    cover_ink: '#14171F',
    cover_sub: '#535B68',
    rule: '#D2CDC2',
    ink: '#14171F',
    accent: '#163B5C',
    kicker: '#8A6A32',
    bar_muted: '#D8D4CA',
    structureTag: '잡지 · 비대칭 분할형',
    signature: 'editorial',
  },
  executive_navy: {
    bg: '#FFFFFF',
    cover_bg: '#0E223D',
    cover_ink: '#FFFFFF',
    cover_sub: '#C8D6E8',
    rule: '#CBD6E2',
    ink: '#0F1E33',
    accent: '#1858A8',
    kicker: '#A98223',
    bar_muted: '#D4DEE8',
    structureTag: '결재 · 표·차트 보고형',
    signature: 'consulting',
  },
  dark_keynote: {
    bg: '#0B0E14',
    cover_bg: '#090D14',
    cover_ink: '#F4F1EA',
    cover_sub: '#A9B5C7',
    rule: '#283448',
    ink: '#F4F1EA',
    accent: '#6AB4F5',
    kicker: '#DFB977',
    bar_muted: '#232E40',
    structureTag: '강단 · 빅넘버 무대형',
    signature: 'dark',
  },
  kinfolk_sage: {
    bg: '#F3F1EA',
    cover_bg: '#E9E6DC',
    cover_ink: '#1B2420',
    cover_sub: '#4E5C55',
    rule: '#C8C5B8',
    ink: '#1B2420',
    accent: '#355C4B',
    kicker: '#9A5739',
    bar_muted: '#D1CFC4',
    structureTag: '매거진 · 포토·여백형',
    signature: 'kinfolk',
  },
  swiss_vermilion: {
    bg: '#FAFAFA',
    cover_bg: '#101114',
    cover_ink: '#FAFAFA',
    cover_sub: '#C4C7CE',
    rule: '#D0CECA',
    ink: '#101114',
    accent: '#C83E2B',
    kicker: '#C83E2B',
    bar_muted: '#E1DFDB',
    structureTag: '그리드 · 4분면·스텝형',
    signature: 'swiss',
  },
  sanctuary_parchment: {
    bg: '#F2ECE1',
    cover_bg: '#2B191C',
    cover_ink: '#F7F1E5',
    cover_sub: '#D9C7BC',
    rule: '#C9BBA4',
    ink: '#201914',
    accent: '#6B2737',
    kicker: '#9A742E',
    bar_muted: '#D8CDBA',
    structureTag: '서책 · 중앙 인용형',
    signature: 'parchment',
  },
};

const SlideThemePreview: React.FC<{ themeId: string }> = ({ themeId }) => {
  const p = SLIDE_THEME_PREVIEW_PALETTES[themeId] ?? SLIDE_THEME_PREVIEW_PALETTES.keynote_ivory;

  return (
    <div
      className="relative aspect-[16/9] w-full overflow-hidden rounded-xl border"
      style={{ borderColor: p.rule, backgroundColor: p.bg }}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 160 90"
        className="block h-full w-full"
        preserveAspectRatio="xMidYMid slice"
      >
        {/* 1. 클래식 양피지 — 서책 · 중앙 정렬 인용 + 좌우 2단 주석 */}
        {p.signature === 'parchment' && (
          <>
            <rect x="0" y="0" width="160" height="90" fill={p.cover_bg} />
            <rect x="6" y="6" width="148" height="78" fill="none" stroke={p.kicker} strokeOpacity="0.65" strokeWidth="0.9" />
            <rect x="9.5" y="9.5" width="141" height="71" fill="none" stroke={p.kicker} strokeOpacity="0.3" strokeWidth="0.5" />
            {/* Centered monograph ornament + quote */}
            <line x1="62" y1="19" x2="98" y2="19" stroke={p.kicker} strokeWidth="0.8" />
            <circle cx="80" cy="19" r="1.8" fill={p.kicker} />
            <text x="80" y="34" textAnchor="middle" fill={p.kicker} fontSize="13" fontFamily="serif">“</text>
            <rect x="34" y="36" width="92" height="4.2" rx="1" fill={p.cover_ink} />
            <rect x="46" y="43" width="68" height="4.2" rx="1" fill={p.cover_ink} fillOpacity="0.88" />
            <rect x="64" y="51" width="32" height="2" rx="1" fill={p.kicker} />
            {/* Two classical commentary columns */}
            <line x1="20" y1="58" x2="140" y2="58" stroke={p.cover_sub} strokeOpacity="0.28" strokeWidth="0.5" />
            <rect x="22" y="63" width="52" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.72" />
            <rect x="22" y="68" width="44" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.5" />
            <rect x="22" y="73" width="38" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.35" />
            <line x1="80" y1="62" x2="80" y2="76" stroke={p.kicker} strokeOpacity="0.38" strokeWidth="0.6" />
            <rect x="86" y="63" width="52" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.72" />
            <rect x="86" y="68" width="46" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.5" />
            <rect x="86" y="73" width="32" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.35" />
          </>
        )}

        {/* 2. 에디토리얼 아이보리 — 잡지 · 좌 헤드라인 / 우 01·02·03 번호 분할 */}
        {p.signature === 'editorial' && (
          <>
            <rect x="0" y="0" width="160" height="90" fill={p.bg} />
            <line x1="11" y1="12" x2="149" y2="12" stroke={p.ink} strokeWidth="0.8" />
            <rect x="11" y="7" width="22" height="2.4" rx="1" fill={p.kicker} />
            <rect x="135" y="7" width="14" height="2.2" rx="1" fill={p.rule} />
            {/* Left headline pillar (42%) */}
            <rect x="11" y="23" width="50" height="5.4" rx="1.2" fill={p.ink} />
            <rect x="11" y="31" width="42" height="5.4" rx="1.2" fill={p.ink} />
            <rect x="11" y="39" width="30" height="5.4" rx="1.2" fill={p.accent} />
            <rect x="11" y="51" width="48" height="2.2" rx="1" fill={p.cover_sub} fillOpacity="0.65" />
            <rect x="11" y="56" width="40" height="2.2" rx="1" fill={p.cover_sub} fillOpacity="0.5" />
            <rect x="11" y="67" width="24" height="10" rx="2" fill={p.bar_muted} fillOpacity="0.65" />
            <rect x="15" y="70.5" width="14" height="2.8" rx="0.8" fill={p.accent} />
            {/* Vertical editorial rule */}
            <line x1="69" y1="19" x2="69" y2="79" stroke={p.rule} strokeWidth="0.8" />
            {/* Right numbered rows 01 / 02 / 03 */}
            {[24, 43, 62].map((y, idx) => (
              <g key={y}>
                <text x="77" y={y + 6} fill={p.kicker} fontSize="7.5" fontWeight="700" fontFamily="monospace">
                  0{idx + 1}
                </text>
                <rect x="92" y={y} width="46" height="3.2" rx="0.9" fill={p.ink} />
                <rect x="92" y={y + 6} width="54" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.55" />
                <rect x="92" y={y + 10.5} width="38" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.35" />
                {idx < 2 && <line x1="77" y1={y + 15.5} x2="149" y2={y + 15.5} stroke={p.rule} strokeWidth="0.6" />}
              </g>
            ))}
          </>
        )}

        {/* 3. 프리젠테이션 다크 — 강단 · 풀스크린 중앙 빅넘버 + 하단 3 KPI */}
        {p.signature === 'dark' && (
          <>
            <rect x="0" y="0" width="160" height="90" fill={p.cover_bg} />
            <circle cx="80" cy="36" r="36" fill={p.accent} fillOpacity="0.14" />
            <circle cx="132" cy="18" r="20" fill={p.kicker} fillOpacity="0.08" />
            {/* Centered Big Hero Metric */}
            <rect x="64" y="13" width="32" height="2.2" rx="1" fill={p.kicker} />
            <text x="80" y="45" textAnchor="middle" fill={p.cover_ink} fontSize="29" fontWeight="800" fontFamily="sans-serif">
              92
            </text>
            <rect x="44" y="51" width="72" height="3" rx="1" fill={p.accent} fillOpacity="0.88" />
            <rect x="56" y="57" width="48" height="2" rx="1" fill={p.cover_sub} fillOpacity="0.55" />
            {/* Bottom 3 clean stage KPI bars */}
            <line x1="16" y1="66" x2="144" y2="66" stroke={p.rule} strokeWidth="0.7" />
            {[16, 62, 108].map((x, idx) => (
              <g key={x}>
                <rect x={x} y="71" width={idx === 1 ? 26 : 20} height="4.2" rx="1" fill={idx === 0 ? p.accent : p.cover_ink} />
                <rect x={x} y="78" width="34" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.5" />
              </g>
            ))}
          </>
        )}

        {/* 4. 컨설팅 네이비 — 결재 · 상단 네이비 헤더 + 좌 표 + 우 차트/도넛 + 결론 바 */}
        {p.signature === 'consulting' && (
          <>
            <rect x="0" y="0" width="160" height="90" fill={p.bg} />
            <rect x="0" y="0" width="160" height="17" fill={p.cover_bg} />
            <rect x="0" y="0" width="4" height="90" fill={p.kicker} />
            <rect x="11" y="5" width="58" height="3.2" rx="1" fill={p.cover_ink} />
            <rect x="11" y="10.5" width="36" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.8" />
            <rect x="128" y="6" width="22" height="5" rx="1.5" fill={p.accent} />
            {/* Left: compact 3-row consulting matrix */}
            <rect x="11" y="23" width="76" height="8" fill={p.accent} fillOpacity="0.14" />
            <line x1="11" y1="23" x2="87" y2="23" stroke={p.accent} strokeWidth="1" />
            {[31, 43, 55, 67].map((y, idx) => (
              <g key={y}>
                <line x1="11" y1={y} x2="87" y2={y} stroke={p.rule} strokeWidth="0.6" />
                {idx < 3 && (
                  <>
                    <rect x="14" y={y + 4} width="22" height="2.4" rx="0.7" fill={p.ink} fillOpacity="0.75" />
                    <rect x="42" y={y + 4} width="16" height="2.4" rx="0.7" fill={p.accent} fillOpacity="0.75" />
                    <rect x="65" y={y + 4} width="16" height="2.4" rx="0.7" fill={p.bar_muted} />
                  </>
                )}
              </g>
            ))}
            {/* Right: donut + mini bar chart */}
            <circle cx="122" cy="37" r="11" fill="none" stroke={p.bar_muted} strokeWidth="4.2" />
            <circle
              cx="122"
              cy="37"
              r="11"
              fill="none"
              stroke={p.accent}
              strokeWidth="4.2"
              strokeDasharray="44 69"
              transform="rotate(-90 122 37)"
            />
            <rect x="96" y="54" width="52" height="3.2" rx="1" fill={p.bar_muted} />
            <rect x="96" y="54" width="39" height="3.2" rx="1" fill={p.accent} />
            <rect x="96" y="61" width="52" height="3.2" rx="1" fill={p.bar_muted} />
            <rect x="96" y="61" width="26" height="3.2" rx="1" fill={p.kicker} />
            {/* Bottom takeaway strip */}
            <rect x="11" y="73" width="139" height="10" rx="1.8" fill={p.cover_bg} />
            <rect x="17" y="77" width="84" height="2.4" rx="0.8" fill={p.cover_ink} fillOpacity="0.88" />
          </>
        )}

        {/* 5. 킨포크 세이지 — 매거진 · 좌 풀하이트 포토 프레임 + 우 여백 스토리 */}
        {p.signature === 'kinfolk' && (
          <>
            <rect x="0" y="0" width="160" height="90" fill={p.bg} />
            <rect x="6" y="6" width="148" height="78" fill="none" stroke={p.rule} strokeWidth="0.6" />
            {/* Left full-height editorial photo frame */}
            <rect x="13" y="13" width="66" height="64" rx="2.5" fill={p.accent} fillOpacity="0.22" />
            <circle cx="31" cy="31" r="8" fill={p.kicker} fillOpacity="0.45" />
            <path d="M13 65 L35 44 L51 58 L64 49 L79 65 L79 77 L13 77 Z" fill={p.accent} fillOpacity="0.58" />
            <path d="M13 71 L45 55 L79 71 L79 77 L13 77 Z" fill={p.accent} fillOpacity="0.85" />
            {/* Right serene story column with ample whitespace */}
            <rect x="91" y="21" width="18" height="2.2" rx="1" fill={p.kicker} />
            <rect x="91" y="29" width="46" height="4.8" rx="1.2" fill={p.ink} />
            <rect x="91" y="36.5" width="34" height="4.8" rx="1.2" fill={p.ink} fillOpacity="0.85" />
            <line x1="91" y1="47" x2="114" y2="47" stroke={p.kicker} strokeWidth="0.9" />
            <rect x="91" y="53" width="50" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.6" />
            <rect x="91" y="58.5" width="44" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.45" />
            <rect x="91" y="64" width="36" height="2" rx="0.8" fill={p.cover_sub} fillOpacity="0.32" />
          </>
        )}

        {/* 6. 스위스 모던 — 그리드 · 버밀리온 블록 + 2×2 4분면 매트릭스 */}
        {p.signature === 'swiss' && (
          <>
            <rect x="0" y="0" width="160" height="90" fill={p.bg} />
            {/* Bold Swiss top left accent block */}
            <rect x="0" y="0" width="44" height="90" fill={p.cover_bg} />
            <rect x="9" y="10" width="18" height="6" fill={p.accent} />
            <rect x="9" y="24" width="26" height="4.2" fill={p.cover_ink} />
            <rect x="9" y="31" width="20" height="4.2" fill={p.cover_ink} fillOpacity="0.85" />
            <rect x="9" y="66" width="24" height="2" fill={p.cover_sub} fillOpacity="0.6" />
            <rect x="9" y="71" width="16" height="2" fill={p.accent} />
            {/* Sharp 2×2 Quadrant Matrix */}
            <line x1="102" y1="10" x2="102" y2="80" stroke={p.ink} strokeWidth="0.85" />
            <line x1="53" y1="45" x2="151" y2="45" stroke={p.ink} strokeWidth="0.85" />
            {[
              { x: 56, y: 13, focus: true, lbl: '01' },
              { x: 106, y: 13, focus: false, lbl: '02' },
              { x: 56, y: 49, focus: false, lbl: '03' },
              { x: 106, y: 49, focus: false, lbl: '04' },
            ].map((q) => (
              <g key={q.lbl}>
                {q.focus && <rect x={q.x - 1} y={q.y - 1} width="43" height="29" fill={p.accent} fillOpacity="0.12" />}
                <text x={q.x + 2} y={q.y + 8} fill={q.focus ? p.accent : p.ink} fontSize="7" fontWeight="800" fontFamily="monospace">
                  {q.lbl}
                </text>
                <rect x={q.x + 2} y={q.y + 13} width="32" height="2.4" fill={p.ink} fillOpacity="0.8" />
                <rect x={q.x + 2} y={q.y + 19} width="24" height="2" fill={p.ink} fillOpacity="0.4" />
              </g>
            ))}
          </>
        )}
      </svg>
    </div>
  );
};

interface StudioCustomizeModalProps {
  open: boolean;
  notebookId: string;
  planId?: string;
  artifactType: StudioArtifactType;
  artifactLabel: string;
  Icon: React.ElementType;
  initialDocIds: string[];
  initialTopic: string;
  busy: boolean;
  error?: string;
  onClose: () => void;
  onGenerate: (docIds: string[], options: StudioGenerateOptions) => void | Promise<void>;
}

export const StudioCustomizeModal: React.FC<StudioCustomizeModalProps> = ({
  open,
  notebookId,
  planId,
  artifactType,
  artifactLabel,
  Icon,
  initialDocIds,
  initialTopic,
  busy,
  error = '',
  onClose,
  onGenerate,
}) => {
  const [meta, setMeta] = useState<StudioCustomizeMeta | null>(null);
  const [loading, setLoading] = useState(false);
  const [metaError, setMetaError] = useState('');
  const [metaReloadTick, setMetaReloadTick] = useState(0);
  const [formatId, setFormatId] = useState('');
  const [tone, setTone] = useState('정중한 공식체');
  const [length, setLength] = useState('기본값');
  const [focusPrompt, setFocusPrompt] = useState(initialTopic);
  const [selectedIds, setSelectedIds] = useState<string[]>(initialDocIds);
  const [showSources, setShowSources] = useState(false);
  const [useAi, setUseAi] = useState(true);

  useEffect(() => {
    if (!open) return;
    setFocusPrompt(initialTopic);
    setSelectedIds(initialDocIds);
    setShowSources(false);
    setLoading(true);
    setMetaError('');
    const req = planId
      ? api.lectureStudioCustomizeMeta(planId, artifactType)
      : api.getStudioCustomizeMeta(notebookId, artifactType, initialDocIds);
    req
      .then((res) => {
        setMeta(res);
        if (res.formats.length > 0) setFormatId(res.formats[0].id);
        if (res.tones.length > 0) setTone(res.tones[0]);
        if (res.lengths.length > 0) setLength(res.lengths.includes('기본값') ? '기본값' : res.lengths[0]);
        const pre = res.sources.filter((s) => s.selected).map((s) => s.id);
        if (pre.length > 0) setSelectedIds(pre);
        setUseAi(Boolean(res.ai_status?.configured));
      })
      .catch((err) => {
        setMeta(null);
        setMetaError(err instanceof Error ? err.message : '맞춤설정을 불러오지 못했습니다.');
      })
      .finally(() => setLoading(false));
  }, [open, notebookId, planId, artifactType, metaReloadTick]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onClose]);

  if (!open) return null;

  const toggleSource = (docId: string) => {
    setSelectedIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const appendSuggested = (topicChip: string) => {
    setFocusPrompt((prev) => {
      const trimmed = prev.trim();
      if (!trimmed) return topicChip;
      if (trimmed.includes(topicChip)) return trimmed;
      return `${trimmed}, ${topicChip}`;
    });
  };

  const aiStatus = meta?.ai_status;
  const estPct = useAi && aiStatus?.configured ? aiStatus.usage_pct : 8;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-3 backdrop-blur-[2px] sm:p-5"
      onClick={() => {
        if (!busy) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`${artifactLabel} 맞춤설정`}
        data-modal="studio-customize"
        onClick={(e) => e.stopPropagation()}
        className="modal-enter flex max-h-[90dvh] w-full max-w-[720px] flex-col overflow-hidden rounded-3xl border border-lx-border-strong bg-lx-elevated text-lx-ink shadow-2xl"
      >
        {/* Top Bar — NotebookLM inspired calm header */}
        <div className="flex shrink-0 items-center justify-between gap-3 px-6 pt-5 pb-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-lx-accent-soft text-lx-accent">
              <Icon className="h-[18px] w-[18px]" strokeWidth={1.85} />
            </span>
            <h2 className="truncate text-[17px] font-bold tracking-[-0.02em] text-lx-ink">
              {artifactLabel} 맞춤설정
            </h2>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="닫기"
            className="lx-focus-ring flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-lx-border bg-lx-surface text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-45"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-5 pt-2">
          {loading ? (
            <div className="space-y-4 py-4">
              <LxSkeleton className="h-24 w-full rounded-2xl" />
              <LxSkeleton className="h-10 w-72 rounded-full" />
              <LxSkeleton className="h-28 w-full rounded-2xl" />
            </div>
          ) : !meta ? (
            <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-lx-border bg-lx-surface px-5 py-10 text-center">
              <p className="text-[13px] font-semibold text-lx-danger-ink">
                {metaError || '설정 정보를 불러오지 못했습니다. 오프라인이거나 서버 연결이 끊어졌을 수 있습니다.'}
              </p>
              <button
                type="button"
                onClick={() => setMetaReloadTick((t) => t + 1)}
                className="lx-focus-ring rounded-lg border border-lx-border-strong bg-lx-elevated px-3.5 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                다시 불러오기
              </button>
            </div>
          ) : (
            <div className="space-y-5">
              {/* Format / Art-Direction Picker (3-card or 6-theme grid) */}
              <div>
                <div className="mb-2.5 flex items-center justify-between">
                  <span className="text-[12px] font-semibold text-lx-ink-2">스타일</span>
                  {meta.formats.length > 3 && (
                    <span className="font-mono text-[11.5px] text-lx-muted">{meta.formats.length}종</span>
                  )}
                </div>
                <div className={`grid gap-2.5 ${meta.formats.length > 3 ? 'grid-cols-2 sm:grid-cols-3' : 'grid-cols-1 sm:grid-cols-3'}`}>
                  {meta.formats.map((fmt) => {
                    const active = formatId === fmt.id;
                    if (artifactType === 'visual_deck' || artifactType === 'lecture_slides') {
                      return (
                        <button
                          key={fmt.id}
                          type="button"
                          title={fmt.desc}
                          aria-pressed={active}
                          onClick={() => setFormatId(fmt.id)}
                          className={`lx-focus-ring group flex h-full flex-col rounded-2xl border p-2 text-left transition ${
                            active
                              ? 'border-lx-accent bg-lx-accent-soft/80 text-lx-ink shadow-[var(--lx-shadow-xs)]'
                              : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:border-lx-border-strong hover:bg-lx-hover'
                          }`}
                        >
                          <SlideThemePreview themeId={fmt.id} />
                          <div className="mt-2 flex items-start justify-between gap-2 px-1 pb-0.5">
                            <div className="min-w-0">
                              <div className="flex min-w-0 items-center gap-1.5">
                                <span className="truncate text-[12.5px] font-bold text-lx-ink">
                                  {fmt.label}
                                </span>
                                {fmt.badge && (
                                  <span className="shrink-0 rounded-md bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-semibold leading-none text-lx-ink-2">
                                    {fmt.badge}
                                  </span>
                                )}
                              </div>
                              <p className="mt-0.5 truncate text-[11.5px] font-medium text-lx-muted">
                                {SLIDE_THEME_PREVIEW_PALETTES[fmt.id]?.structureTag || '편집형 레이아웃'}
                              </p>
                            </div>
                            <span
                              className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border transition ${
                                active
                                  ? 'border-lx-accent bg-lx-accent text-lx-accent-ink'
                                  : 'border-lx-border-strong bg-lx-elevated'
                              }`}
                            >
                              {active && <Check className="h-2.5 w-2.5" strokeWidth={2.75} />}
                            </span>
                          </div>
                        </button>
                      );
                    }
                    return (
                      <button
                        key={fmt.id}
                        type="button"
                        onClick={() => setFormatId(fmt.id)}
                        className={`lx-focus-ring flex h-full flex-col rounded-2xl border p-3.5 text-left transition ${
                          active
                            ? 'border-lx-accent bg-lx-accent-soft/80 text-lx-ink shadow-[var(--lx-shadow-xs)]'
                            : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:border-lx-border-strong hover:bg-lx-hover'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-[13px] font-bold text-lx-ink">{fmt.label}</span>
                            {fmt.badge && (
                              <span className="rounded-md bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                                {fmt.badge}
                              </span>
                            )}
                          </div>
                          <span
                            className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border transition ${
                              active
                                ? 'border-lx-accent bg-lx-accent text-lx-accent-ink'
                                : 'border-lx-border-strong bg-lx-elevated'
                            }`}
                          >
                            {active && <Check className="h-3 w-3" strokeWidth={2.5} />}
                          </span>
                        </div>
                        <p className="mt-2 text-[11.5px] leading-relaxed text-lx-muted">
                          {fmt.desc}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* 2. Pill Select Row (Tone / Length / Sources) */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1.5 block text-[12px] font-semibold text-lx-ink-2">
                    어조
                  </label>
                  <select
                    value={tone}
                    onChange={(e) => setTone(e.target.value)}
                    aria-label="어조 선택"
                    className="lx-focus-ring w-full cursor-pointer rounded-full border border-lx-border-strong bg-lx-surface px-3.5 py-2 text-[12.5px] font-medium text-lx-ink transition hover:border-lx-accent-border"
                  >
                    {meta.tones.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1.5 block text-[12px] font-semibold text-lx-ink-2">
                    길이
                  </label>
                  <select
                    value={length}
                    onChange={(e) => setLength(e.target.value)}
                    aria-label="길이 선택"
                    className="lx-focus-ring w-full cursor-pointer rounded-full border border-lx-border-strong bg-lx-surface px-3.5 py-2 text-[12.5px] font-medium text-lx-ink transition hover:border-lx-accent-border"
                  >
                    {meta.lengths.map((ln) => (
                      <option key={ln} value={ln}>
                        {ln}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <span className="mb-1.5 block text-[12px] font-semibold text-lx-ink-2">
                    소스
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowSources((v) => !v)}
                    aria-expanded={showSources}
                    className="lx-focus-ring flex w-full items-center justify-between rounded-full border border-lx-border-strong bg-lx-surface px-3.5 py-2 text-[12.5px] font-medium text-lx-ink transition hover:border-lx-accent-border"
                  >
                    <span>소스 {selectedIds.length}개</span>
                    {showSources ? (
                      <ChevronDown className="h-4 w-4 text-lx-muted" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-lx-muted" />
                    )}
                  </button>
                </div>
              </div>

              {/* Expandable Inline Source Picker */}
              {showSources && (
                <div className="max-h-44 overflow-y-auto rounded-2xl border border-lx-border bg-lx-rail/70 p-2.5">
                  <div className="mb-1.5 flex items-center justify-between px-1.5">
                    <span className="text-[11.5px] font-semibold text-lx-muted">
                      분석할 문서 선택 ({selectedIds.length}/{meta.sources.length})
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedIds(
                          selectedIds.length === meta.sources.length
                            ? []
                            : meta.sources.map((s) => s.id)
                        )
                      }
                      className="lx-focus-ring rounded px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-hover"
                    >
                      {selectedIds.length === meta.sources.length ? '전체 해제' : '전체 선택'}
                    </button>
                  </div>
                  <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
                    {meta.sources.map((src) => {
                      const checked = selectedIds.includes(src.id);
                      return (
                        <button
                          key={src.id}
                          type="button"
                          onClick={() => toggleSource(src.id)}
                          className={`lx-focus-ring flex items-center gap-2 rounded-xl border px-2.5 py-1.5 text-left text-[12px] transition ${
                            checked
                              ? 'border-lx-accent-border bg-lx-elevated text-lx-ink'
                              : 'border-transparent text-lx-muted hover:bg-lx-hover'
                          }`}
                        >
                          <FileText className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                          <span className="min-w-0 flex-1 truncate">{src.title}</span>
                          {checked && <Check className="h-3.5 w-3.5 shrink-0 text-lx-accent" />}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 3. Focus Prompt + Suggested Chips */}
              <div>
                <label className="mb-2 block text-[12.5px] font-semibold text-lx-ink">
                  {meta.prompt_label}
                </label>
                <textarea
                  rows={3}
                  value={focusPrompt}
                  onChange={(e) => setFocusPrompt(e.target.value)}
                  placeholder={meta.prompt_placeholder}
                  className="lx-focus-ring w-full resize-none rounded-2xl border border-lx-border-strong bg-lx-surface px-4 py-3 text-[13px] leading-relaxed text-lx-ink placeholder:text-lx-faint transition focus:border-lx-accent"
                />
                {meta.suggested_topics.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {meta.suggested_topics.map((chip) => (
                      <button
                        key={chip}
                        type="button"
                        onClick={() => appendSuggested(chip)}
                        className="lx-focus-ring inline-flex items-center gap-1 rounded-full border border-lx-border bg-lx-rail px-3 py-1 text-[11.5px] font-medium text-lx-ink-2 transition hover:border-lx-accent-border hover:bg-lx-accent-soft hover:text-lx-accent"
                      >
                        <Plus className="h-3 w-3" />
                        <span>{chip}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {error && (
          <div className="shrink-0 border-t border-lx-danger-ink/25 bg-lx-danger-bg px-6 py-2 text-[12px] font-medium text-lx-danger-ink">
            {error}
          </div>
        )}

        {/* Bottom Action Bar — AI Usage Meter & Generate Trigger */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-lx-border bg-lx-rail/70 px-6 py-3.5">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <label
              title={
                aiStatus?.configured
                  ? '연결된 AI 엔진으로 심층 생성합니다 (실패 시 오프라인 정밀 엔진 자동 폴백)'
                  : 'AI 미연결 — 무료 오프라인 정밀 엔진으로 생성됩니다 (설정에서 AI 연결 가능)'
              }
              className={`inline-flex shrink-0 items-center gap-1.5 text-[12px] font-semibold text-lx-ink-2 ${
                aiStatus?.configured ? 'cursor-pointer' : 'cursor-not-allowed opacity-70'
              }`}
            >
              <input
                type="checkbox"
                checked={useAi && Boolean(aiStatus?.configured)}
                disabled={!aiStatus?.configured}
                onChange={(e) => setUseAi(e.target.checked)}
                className="accent-[var(--lx-accent)]"
              />
              <Cpu className="h-3.5 w-3.5 text-lx-accent" />
              <span>{useAi && aiStatus?.configured ? 'AI 심층' : '오프라인'}</span>
            </label>

            <div className="hidden min-w-0 flex-1 flex-col gap-1 sm:flex">
              <div className="h-1.5 w-full max-w-[190px] overflow-hidden rounded-full bg-lx-border">
                <div
                  className="h-full rounded-full bg-lx-accent transition-all duration-300"
                  style={{ width: `${estPct}%` }}
                />
              </div>
              <span className="truncate text-[11.5px] text-lx-muted">
                {useAi && aiStatus?.configured
                  ? `${aiStatus.provider_label} · 예상 약 ${(aiStatus.estimated_tokens / 1000).toFixed(1)}k 토큰`
                  : '무료 오프라인 정밀 추출 · 원문 100% 검증'}
              </span>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={onClose}
              className="lx-focus-ring rounded-full px-4 py-2 text-[12.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-45"
            >
              취소
            </button>
            <button
              type="button"
              disabled={busy || loading || !meta || (!planId && selectedIds.length === 0)}
              title={
                loading || !meta
                  ? '설정을 불러오는 중입니다'
                  : !planId && selectedIds.length === 0
                    ? '최소 1권 이상의 소스를 선택해 주세요'
                    : undefined
              }
              onClick={() =>
                void onGenerate(selectedIds, {
                  format_id: formatId || undefined,
                  tone,
                  length,
                  focus_prompt: focusPrompt.trim() || undefined,
                  use_ai: useAi && Boolean(aiStatus?.configured),
                })
              }
              className="lx-focus-ring inline-flex items-center gap-1.5 rounded-full bg-lx-ink px-5 py-2 text-[12.5px] font-bold text-lx-elevated transition hover:opacity-90 disabled:opacity-45"
            >
              {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>{busy ? '생성 중…' : '지금 생성'}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
