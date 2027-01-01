import React, { useEffect, useState } from 'react';
import {
  BookOpen,
  Check,
  Image as ImageIcon,
  Maximize2,
  Minimize2,
  RefreshCw,
  X,
} from 'lucide-react';
import { api } from '../../api';
import { AuthImg } from '../ui/AuthImg';
import { ConfirmModal } from '../ConfirmModal';
import { SlideInlineEditorBar } from './SlideInlineEditorBar';
import type { StudioArtifactDetail } from '../../types';

interface Props {
  liveArtifact: StudioArtifactDetail;
  setLiveArtifact: React.Dispatch<React.SetStateAction<StudioArtifactDetail>>;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onFullscreenChange?: (open: boolean) => void;
}

export const SlideDeckViewer: React.FC<Props> = ({
  liveArtifact,
  setLiveArtifact,
  onOpenViewer,
  onFullscreenChange,
}) => {
  const [slideViewMode, setSlideViewMode] = useState<'focus' | 'grid'>('focus');
  const [activeSlideIdx, setActiveSlideIdx] = useState(0);
  const [showSpeakerNotes, setShowSpeakerNotes] = useState(true);
  const [overrideThemeId, setOverrideThemeId] = useState<string>('');
  const [isSlideFullscreen, setIsSlideFullscreen] = useState(false);
  const [regenSlideNo, setRegenSlideNo] = useState<number | null>(null);
  const [slideArtError, setSlideArtError] = useState<string>('');
  const [slideEditing, setSlideEditing] = useState(false);
  const [slideDirty, setSlideDirty] = useState(false);
  const [slideSaving, setSlideSaving] = useState(false);
  const [slideSavedMsg, setSlideSavedMsg] = useState<string | null>(null);
  const [confirmDeleteSlideIdx, setConfirmDeleteSlideIdx] = useState<number | null>(null);
  const p = (liveArtifact.payload || {}) as Record<string, unknown>;

  useEffect(() => {
    setOverrideThemeId('');
    setSlideDirty(false);
    setActiveSlideIdx(0);
    setSlideEditing(false);
    setSlideArtError('');
    setConfirmDeleteSlideIdx(null);
  }, [liveArtifact.id]);

  useEffect(() => {
    onFullscreenChange?.(isSlideFullscreen);
  }, [isSlideFullscreen, onFullscreenChange]);

  useEffect(() => {
    const slidesLen = Array.isArray(liveArtifact.payload?.slides)
      ? liveArtifact.payload.slides.length
      : 0;
    const onKey = (e: KeyboardEvent) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'Escape' && isSlideFullscreen) {
        e.stopPropagation();
        setIsSlideFullscreen(false);
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName || '';
      const typing =
        tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || Boolean(target?.isContentEditable);
      if (slidesLen > 0 && !typing && confirmDeleteSlideIdx === null) {
        if (e.key === 'ArrowRight') setActiveSlideIdx((i) => Math.min(slidesLen - 1, i + 1));
        if (e.key === 'ArrowLeft') setActiveSlideIdx((i) => Math.max(0, i - 1));
        if (e.key === 'f' || e.key === 'F') {
          setSlideViewMode('focus');
          setIsSlideFullscreen((v) => !v);
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isSlideFullscreen, liveArtifact.payload, confirmDeleteSlideIdx]);

  const handleSaveSlides = async (
    nextSlides?: Array<Record<string, unknown>>,
    nextThemeId?: string
  ) => {
    const rawSlides =
      nextSlides ||
      (Array.isArray(liveArtifact.payload?.slides)
        ? (liveArtifact.payload.slides as Array<Record<string, unknown>>)
        : []);
    const slidesToSave = rawSlides.map((s, idx) => ({
      ...s,
      slide_no: idx + 1,
      ...(Array.isArray(s.bullets)
        ? { bullets: (s.bullets as unknown[]).map((b) => String(b ?? '').trim()).filter(Boolean) }
        : {}),
    }));
    const effTheme = nextThemeId || overrideThemeId || undefined;
    setSlideSaving(true);
    setSlideArtError('');
    try {
      const res = await api.patchStudioPayload(liveArtifact.id, {
        theme_id: effTheme,
        slides: slidesToSave,
      });
      if (res.artifact) {
        setLiveArtifact(res.artifact);
        setSlideDirty(false);
        setSlideSavedMsg('저장됨');
        window.setTimeout(() => setSlideSavedMsg(null), 2000);
      }
    } catch (err) {
      setSlideArtError(err instanceof Error ? err.message : '슬라이드 저장 실패');
    } finally {
      setSlideSaving(false);
    }
  };

  const handleRegenSlideImage = async (slideNo: number, prompt?: string) => {
    setRegenSlideNo(slideNo);
    setSlideArtError('');
    try {
      const res = await api.regenerateStudioSlideImage(liveArtifact.id, {
        slide_no: slideNo,
        prompt,
        use_ai: true,
      });
      if (res.artifact) {
        if (slideDirty) {
          const remoteSlides = Array.isArray(res.artifact.payload?.slides)
            ? (res.artifact.payload.slides as Array<Record<string, unknown>>)
            : [];
          const hit = remoteSlides.find((rs) => Number(rs.slide_no) === slideNo);
          const mergedUrl = hit?.illustration_url;
          if (mergedUrl) {
            setLiveArtifact((prev) => {
              const curSlides = Array.isArray(prev.payload?.slides)
                ? (prev.payload.slides as Array<Record<string, unknown>>)
                : [];
              return {
                ...prev,
                payload: {
                  ...(prev.payload || {}),
                  slides: curSlides.map((cs, i) =>
                    Number(cs.slide_no || i + 1) === slideNo
                      ? { ...cs, illustration_url: mergedUrl }
                      : cs
                  ),
                },
              };
            });
          }
        } else {
          setLiveArtifact(res.artifact);
        }
      }
    } catch (err) {
      setSlideArtError(
        err instanceof Error && err.message
          ? err.message
          : '이미지 재생성에 실패했습니다. 잠시 후 다시 시도해 주세요.'
      );
    } finally {
      setRegenSlideNo(null);
    }
  };

  const slides = Array.isArray(p.slides) ? (p.slides as Array<Record<string, unknown>>) : [];
      const DECK_THEMES: Record<string, Record<string, string>> = {
        keynote_ivory: {
          id: 'keynote_ivory', label: '에디토리얼 아이보리',
          bg: '#F7F5F0', cover_bg: '#F4F2EC', cover_ink: '#14171F', cover_sub: '#535B68',
          breather_bg: '#1B2A3D', breather_ink: '#F6F3EC', breather_sub: '#CBD5E1', card_bg: '#FFFFFF', card_border: '#DDD9CF',
          rule: '#D2CDC2', ink: '#14171F', muted: '#5C6470', accent: '#163B5C', accent_ink: '#FFFFFF',
          accent_soft: '#E3EAF1', kicker: '#8A6A32', bar_muted: '#D8D4CA', takeaway_bg: '#EEECE5',
        },
        executive_navy: {
          id: 'executive_navy', label: '컨설팅 네이비',
          bg: '#FFFFFF', cover_bg: '#0E223D', cover_ink: '#FFFFFF', cover_sub: '#C8D6E8',
          breather_bg: '#0E223D', breather_ink: '#FFFFFF', breather_sub: '#C8D6E8', card_bg: '#F4F7FA', card_border: '#D1DCE9',
          rule: '#CBD6E2', ink: '#0F1E33', muted: '#52627A', accent: '#1858A8', accent_ink: '#FFFFFF',
          accent_soft: '#E4EEF9', kicker: '#A98223', bar_muted: '#D4DEE8', takeaway_bg: '#EDF3FA',
        },
        dark_keynote: {
          id: 'dark_keynote', label: '프리젠테이션 다크',
          bg: '#0B0E14', cover_bg: '#090D14', cover_ink: '#F4F1EA', cover_sub: '#A9B5C7',
          breather_bg: '#151D2B', breather_ink: '#F4F1EA', breather_sub: '#B6C2D4', card_bg: '#141B27', card_border: '#263245',
          rule: '#283448', ink: '#F4F1EA', muted: '#9AA6B8', accent: '#6AB4F5', accent_ink: '#0B1220',
          accent_soft: '#192C42', kicker: '#DFB977', bar_muted: '#232E40', takeaway_bg: '#141E2D',
        },
        kinfolk_sage: {
          id: 'kinfolk_sage', label: '킨포크 세이지',
          bg: '#F3F1EA', cover_bg: '#E9E6DC', cover_ink: '#1B2420', cover_sub: '#4E5C55',
          breather_bg: '#23352D', breather_ink: '#F4F2EC', breather_sub: '#CBD8D1', card_bg: '#FAF9F5', card_border: '#D4D1C5',
          rule: '#C8C5B8', ink: '#1B2420', muted: '#56635C', accent: '#355C4B', accent_ink: '#FFFFFF',
          accent_soft: '#DFE8E2', kicker: '#9A5739', bar_muted: '#D1CFC4', takeaway_bg: '#E7E4D9',
        },
        swiss_vermilion: {
          id: 'swiss_vermilion', label: '스위스 모던',
          bg: '#FAFAFA', cover_bg: '#101114', cover_ink: '#FAFAFA', cover_sub: '#C4C7CE',
          breather_bg: '#C83E2B', breather_ink: '#FFFFFF', breather_sub: '#FBE5E2', card_bg: '#FFFFFF', card_border: '#DFDDD8',
          rule: '#D0CECA', ink: '#101114', muted: '#5B606B', accent: '#C83E2B', accent_ink: '#FFFFFF',
          accent_soft: '#F9E6E3', kicker: '#C83E2B', bar_muted: '#E1DFDB', takeaway_bg: '#F2F1EE',
        },
        sanctuary_parchment: {
          id: 'sanctuary_parchment', label: '클래식 양피지',
          bg: '#F2ECE1', cover_bg: '#2B191C', cover_ink: '#F7F1E5', cover_sub: '#D9C7BC',
          breather_bg: '#2B191C', breather_ink: '#F7F1E5', breather_sub: '#D9C7BC', card_bg: '#FAF6EE', card_border: '#D6CBB8',
          rule: '#C9BBA4', ink: '#201914', muted: '#61554B', accent: '#6B2737', accent_ink: '#FFFFFF',
          accent_soft: '#EDE0E3', kicker: '#9A742E', bar_muted: '#D8CDBA', takeaway_bg: '#E8E0D2',
        },
      };
      const baseThemeId = String(p.theme_id || p.selected_format || 'keynote_ivory');
      const activeThemeId = overrideThemeId && DECK_THEMES[overrideThemeId] ? overrideThemeId : baseThemeId;
      const pal =
        (overrideThemeId && DECK_THEMES[overrideThemeId]) ||
        (p.theme_palette && typeof p.theme_palette === 'object'
          ? { ...DECK_THEMES.keynote_ivory, ...(p.theme_palette as Record<string, string>) }
          : DECK_THEMES[activeThemeId] || DECK_THEMES.keynote_ivory);
      const qReport = (p.quality_report && typeof p.quality_report === 'object')
        ? (p.quality_report as { overall_score?: number; grade?: string })
        : null;
      const archetypeLabel = String(p.archetype_label || '');
      const toolkitBadges =
        p.visual_toolkit && typeof p.visual_toolkit === 'object' && Array.isArray((p.visual_toolkit as { badges?: string[] }).badges)
          ? ((p.visual_toolkit as { badges?: string[] }).badges || [])
          : [];

      const renderSlideCard = (sl: Record<string, unknown>, si: number, mode: 'stage' | 'grid' | 'thumb') => {
        const layout = String(sl.layout || (si === 0 ? 'cover' : 'asymmetric_split'));
        const isCover = layout === 'cover';
        const isDarkSlide = layout === 'section_breather' || layout === 'closing_thesis';
        const slideBg = isCover ? pal.cover_bg : isDarkSlide ? pal.breather_bg : pal.bg;
        const slideInk = isCover ? pal.cover_ink : isDarkSlide ? pal.breather_ink : pal.ink;
        const slideSub = isCover ? pal.cover_sub : isDarkSlide ? (pal.breather_sub || pal.cover_sub) : pal.muted;
        const accentInk = pal.accent_ink || '#FFFFFF';
        const ruleCol = isCover || isDarkSlide ? (pal.id === 'keynote_ivory' || pal.id === 'kinfolk_sage' ? pal.rule : 'rgba(255,255,255,0.22)') : (pal.rule || pal.card_border);

        const large = mode === 'stage';
        const thumb = mode === 'thumb';

        if (thumb) {
          return (
            <div
              data-paper="a4"
              style={{ backgroundColor: slideBg, color: slideInk, borderColor: pal.card_border }}
              className="flex aspect-[16/9] w-full flex-col justify-between overflow-hidden rounded-lg border p-2 text-left"
            >
              <div className="truncate font-serif text-[11.5px] font-bold leading-tight">
                {String(sl.title || '')}
              </div>
              <div className="flex items-center justify-between font-mono text-[11.5px] opacity-70">
                <span>{String(si + 1).padStart(2, '0')}</span>
                <span className="truncate pl-1">{layout.split('_')[0]}</span>
              </div>
            </div>
          );
        }

        const bullets = Array.isArray(sl.bullets) ? sl.bullets : [];
        const rawRows = Array.isArray(sl.rows) ? (sl.rows as Array<Record<string, unknown>>) : [];
        const rows = rawRows.map((r) => ({
          label: String(r.label || r.heading || ''),
          detail: String(r.detail || r.desc || ''),
          values: Array.isArray(r.values) ? r.values.map((v) => String(v)) : undefined,
        }));
        const rawSteps = Array.isArray(sl.steps) ? (sl.steps as Array<Record<string, unknown>>) : [];
        const steps = rawSteps.map((st, idx) => ({
          num: String(st.num || `0${idx + 1}`),
          heading: String(st.heading || st.label || st.title || `단계 ${idx + 1}`),
          detail: String(st.detail || st.desc || ''),
        }));
        const bars = Array.isArray(sl.bars) ? (sl.bars as Array<{ label?: string; pct?: number; display?: string; highlight?: boolean }>) : [];
        const tHeaders = Array.isArray(sl.table_headers) ? (sl.table_headers as string[]) : [];
        const tRows = Array.isArray(sl.table_rows) ? (sl.table_rows as Array<string[]>) : [];
        const noteSents = String(sl.speaker_notes || '')
          .split(/(?<=[.?!다요])\s+/)
          .map((x) => x.trim())
          .filter((x) => x.length >= 6);
        // On-the-fly normalization for already-saved AI-variant decks
        let effHeaders = tHeaders;
        let effRows = tRows;
        if (effRows.length === 0 && rows.length > 0) {
          if (rows.some((r) => r.values && r.values.length > 0)) {
            const maxVals = Math.max(...rows.map((r) => r.values?.length || 0));
            effHeaders = effHeaders.length > 0 ? effHeaders : ['구분', ...Array.from({ length: maxVals }, (_, i) => `유형 ${i + 1}`)];
            effRows = rows.map((r) => [r.label, ...(r.values || [])]);
          } else {
            effHeaders = effHeaders.length > 0 ? effHeaders : ['항목', '핵심 내용'];
            effRows = rows.map((r) => [r.label, r.detail]);
          }
        }
        const kpis = Array.isArray(sl.kpis) ? (sl.kpis as Array<{ value?: string; label?: string }>) : [];
        let leftBullets = Array.isArray(sl.left_bullets) ? sl.left_bullets.map((x) => String(x)).filter(Boolean) : [];
        let rightBullets = Array.isArray(sl.right_bullets) ? sl.right_bullets.map((x) => String(x)).filter(Boolean) : [];
        if (leftBullets.length === 0 && rightBullets.length === 0) {
          const pool =
            rows.length > 0
              ? rows.map((r) => (r.detail ? `${r.label}: ${r.detail}` : r.label)).filter(Boolean)
              : bullets.length > 0
                ? bullets.map((b) => String(b)).filter(Boolean)
                : noteSents;
          if (pool.length > 0) {
            const mid = Math.max(1, Math.ceil(pool.length / 2));
            leftBullets = pool.slice(0, mid);
            rightBullets = pool.slice(mid).length > 0 ? pool.slice(mid) : pool.slice(0, 1);
          }
        }

        return (
          <div
            key={si}
            data-paper="a4"
            style={{ backgroundColor: slideBg, borderColor: pal.card_border, color: slideInk }}
            className={`flex w-full flex-col justify-between overflow-hidden rounded-xl border shadow-sm ${
              large ? 'min-h-[260px] p-4 sm:aspect-[16/9] sm:p-7 lg:p-10' : 'aspect-[16/9] p-4 sm:p-5'
            }`}
          >
            {/* Cover — Editorial Monolith (zero floating bars/pills!) */}
            {isCover ? (
              <>
                <div>
                  <div style={{ color: pal.kicker }} className={`font-semibold tracking-[0.06em] ${large ? 'text-[13px]' : 'text-[11.5px]'}`}>
                    {String(sl.index_tag || archetypeLabel)}
                  </div>
                  <div style={{ backgroundColor: ruleCol }} className="mt-3 h-px w-full" />
                </div>
                <div className="my-auto py-4">
                  <h4 style={{ color: slideInk }} className={`font-serif font-bold leading-[1.18] tracking-[-0.02em] ${large ? 'text-[22px] sm:text-[34px] lg:text-[42px]' : 'text-[20px]'}`}>
                    {String(sl.title || '')}
                  </h4>
                  {Boolean(sl.subtitle) && (
                    <p style={{ color: slideSub }} className={`mt-4 max-w-2xl leading-relaxed ${large ? 'text-[16px]' : 'text-[12px]'}`}>
                      {String(sl.subtitle)}
                    </p>
                  )}
                </div>
                <div style={{ borderColor: ruleCol, color: slideSub }} className="flex items-center justify-between border-t pt-3 text-[11.5px]">
                  <span className="truncate">{String(sl.colophon || pal.label)}</span>
                  <span className="shrink-0 font-mono tabular-nums-safe">01 / {String(slides.length).padStart(2, '0')}</span>
                </div>
              </>
            ) : layout === 'section_breather' ? (
              <>
                <div />
                <div className="my-auto">
                  <div style={{ color: pal.kicker }} className={`font-serif font-bold leading-none ${large ? 'text-[44px] sm:text-[76px]' : 'text-[36px]'}`}>
                    {String(sl.index_tag || '02')}
                  </div>
                  <div style={{ backgroundColor: pal.kicker }} className="my-4 h-[1.5px] w-24" />
                  <h4 style={{ color: slideInk }} className={`font-serif font-bold leading-snug ${large ? 'text-[30px]' : 'text-[17px]'}`}>
                    {String(sl.title || '')}
                  </h4>
                  {Boolean(sl.subtitle) && (
                    <p style={{ color: slideSub }} className={`mt-2 ${large ? 'text-[15px]' : 'text-[12px]'}`}>{String(sl.subtitle)}</p>
                  )}
                </div>
                <div style={{ color: slideSub }} className="text-right font-mono text-[11.5px] tabular-nums-safe">
                  {String(si + 1).padStart(2, '0')} / {String(slides.length).padStart(2, '0')}
                </div>
              </>
            ) : layout === 'closing_thesis' ? (
              <>
                <div style={{ color: pal.kicker }} className={`font-semibold tracking-[0.06em] ${large ? 'text-[12.5px]' : 'text-[11.5px]'}`}>
                  {String(sl.index_tag || '마무리')}
                </div>
                <div className="my-auto space-y-5">
                  <h4 style={{ color: slideInk }} className={`max-w-3xl font-serif font-bold leading-[1.24] ${large ? 'text-[30px] sm:text-[36px]' : 'text-[18px]'}`}>
                    {String(sl.title || '')}
                  </h4>
                  <div style={{ backgroundColor: pal.kicker }} className="h-[1.5px] w-full opacity-75" />
                  <div className="space-y-2.5">
                    {bullets.slice(0, 3).map((bt, bi) => (
                      <div key={bi} className={`flex items-baseline gap-3 ${large ? 'text-[15px]' : 'text-[11.5px]'}`}>
                        <span style={{ color: pal.kicker }} className="font-mono font-bold">0{bi + 1}</span>
                        <span style={{ color: slideInk }} className="line-clamp-1">{String(bt)}</span>
                      </div>
                    ))}
                  </div>
                </div>
                <div style={{ color: slideSub }} className="flex items-center justify-between text-[11.5px]">
                  <span className="truncate">{String(sl.colophon || pal.label)}</span>
                  <span className="font-mono tabular-nums-safe">{String(si + 1).padStart(2, '0')} / {String(slides.length).padStart(2, '0')}</span>
                </div>
              </>
            ) : (
              /* Clean Typographic Content Canvas — ZERO floating bars above title! */
              <>
                <div className="shrink-0">
                  <div style={{ color: pal.muted }} className={`font-semibold ${large ? 'text-[12px]' : 'text-[11.5px]'}`}>
                    {String(sl.index_tag || '')}
                  </div>
                  <h4 style={{ color: pal.ink }} className={`mt-1 font-serif font-bold leading-[1.22] tracking-[-0.015em] ${large ? 'text-[24px] sm:text-[27px]' : 'text-[15px]'}`}>
                    {String(sl.title || '')}
                  </h4>
                  <div style={{ backgroundColor: ruleCol }} className={`${large ? 'mt-3' : 'mt-2'} h-px w-full`} />
                </div>

                <div className="my-auto min-h-0 flex-1 overflow-hidden py-4">
                  {layout === 'hero_metric' ? (
                    <div className="grid h-full grid-cols-12 items-center gap-6">
                      <div className="col-span-5 pr-4">
                        <div style={{ color: pal.accent }} className={`font-serif font-bold leading-none tracking-[-0.03em] ${large ? 'text-[56px] sm:text-[68px]' : 'text-[28px]'}`}>
                          {String(sl.metric_value || '')}
                        </div>
                        <div style={{ color: pal.muted }} className={`mt-3 font-semibold ${large ? 'text-[14px]' : 'text-[11.5px]'}`}>
                          {String(sl.metric_label || '')}
                        </div>
                      </div>
                      <div style={{ borderColor: ruleCol }} className="col-span-7 space-y-3 border-l pl-6">
                        {bullets.slice(0, 3).map((bt, bi) => (
                          <p key={bi} style={{ color: pal.ink }} className={`leading-relaxed ${large ? 'text-[16px]' : 'text-[11.5px] line-clamp-2'}`}>
                            {String(bt)}
                          </p>
                        ))}
                      </div>
                    </div>
                  ) : layout === 'pull_quote' ? (
                    <div className="flex h-full flex-col items-center justify-center px-6 text-center">
                      <span style={{ color: pal.kicker }} className={`font-serif leading-none ${large ? 'text-[58px]' : 'text-[26px]'}`}>“</span>
                      <blockquote style={{ color: pal.ink }} className={`mt-1 max-w-2xl font-serif leading-[1.45] ${large ? 'text-[24px] sm:text-[26px]' : 'text-[14px] line-clamp-3'}`}>
                        {String(sl.quote || '')}
                      </blockquote>
                      <div style={{ backgroundColor: pal.accent }} className="my-4 h-[1.5px] w-20" />
                      <div style={{ color: pal.muted }} className={`font-semibold ${large ? 'text-[13px]' : 'text-[11.5px]'}`}>
                        {String(sl.attribution || sl.citation || '')}
                      </div>
                    </div>
                  ) : layout === 'visual_bar_chart' ? (
                    <div className="flex h-full flex-col justify-center space-y-3">
                      {bars.slice(0, 5).map((br, bi) => (
                        <div key={bi} className="grid grid-cols-12 items-center gap-3">
                          <span style={{ color: pal.ink }} className={`col-span-4 truncate ${br.highlight ? 'font-bold' : 'font-medium'} ${large ? 'text-[13.5px]' : 'text-[11.5px]'}`}>
                            {String(br.label || '')}
                          </span>
                          <div style={{ backgroundColor: pal.bar_muted || pal.card_border }} className={`col-span-6 overflow-hidden ${large ? 'h-5' : 'h-3'}`}>
                            <div
                              style={{
                                width: `${Math.max(8, Math.min(100, Number(br.pct || 20)))}%`,
                                backgroundColor: br.highlight ? pal.accent : pal.muted,
                              }}
                              className="h-full transition-all"
                            />
                          </div>
                          <span style={{ color: br.highlight ? pal.accent : pal.muted }} className={`col-span-2 text-right font-mono font-bold tabular-nums-safe ${large ? 'text-[13px]' : 'text-[11.5px]'}`}>
                            {String(br.display || '')}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : layout === 'comparison_matrix' ? (
                    <div className="flex h-full items-center overflow-hidden">
                      <table className={`w-full border-collapse ${large ? 'text-[13px]' : 'text-[11.5px]'}`}>
                        <thead>
                          <tr style={{ backgroundColor: pal.accent, color: accentInk }}>
                            {effHeaders.slice(0, 4).map((h, hi) => (
                              <th key={hi} className={`${large ? 'px-3 py-2' : 'px-2 py-1'} text-left font-semibold`}>
                                {String(h)}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {effRows.slice(0, 4).map((rv, ri) => (
                            <tr key={ri} style={{ backgroundColor: ri % 2 === 1 ? pal.card_bg : 'transparent', borderColor: ruleCol }} className="border-b">
                              {rv.slice(0, 4).map((val, ci) => (
                                <td key={ci} style={{ color: pal.ink }} className={`${large ? 'px-3 py-2.5' : 'px-2 py-1'} ${ci === 0 ? 'font-semibold' : ''}`}>
                                  <span className="line-clamp-1">{String(val)}</span>
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : layout === 'process_rail' ? (
                    <div className="flex h-full flex-col justify-center">
                      <div className={`grid gap-4 ${steps.length >= 4 ? 'grid-cols-4' : 'grid-cols-3'}`}>
                        {steps.slice(0, 4).map((st, sti) => (
                          <div key={sti} className="space-y-1.5">
                            <div style={{ color: pal.accent }} className={`font-serif font-bold leading-none ${large ? 'text-[38px]' : 'text-[20px]'}`}>
                              {String(st.num || `0${sti + 1}`)}
                            </div>
                            <div className="flex items-center">
                              <span style={{ backgroundColor: pal.accent }} className="h-2.5 w-2.5 shrink-0 rounded-full" />
                              <span style={{ backgroundColor: pal.accent }} className="h-px flex-1 opacity-55" />
                            </div>
                            <div style={{ color: pal.ink }} className={`font-bold leading-snug ${large ? 'text-[14.5px]' : 'text-[12px]'}`}>
                              {String(st.heading || '')}
                            </div>
                            {Boolean(st.detail) && (
                              <p
                                style={{ color: pal.muted }}
                                className={large ? 'text-[12.5px] leading-relaxed line-clamp-3' : 'text-[11.5px] leading-snug line-clamp-2'}
                              >
                                {String(st.detail)}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : layout === 'contrast_duet' || layout === 'two_column' ? (
                    <div className="grid h-full grid-cols-2 items-center gap-6">
                      {[
                        { t: String(sl.left_title || '원칙 기준'), items: leftBullets },
                        { t: String(sl.right_title || '현장 점검'), items: rightBullets },
                      ].map((col, ci) => (
                        <div key={ci} style={{ borderColor: ruleCol }} className={ci === 1 ? 'border-l pl-6' : ''}>
                          <div style={{ color: ci === 1 ? pal.accent : pal.ink }} className={`font-bold ${large ? 'text-[16px]' : 'text-[12px]'}`}>
                            {col.t}
                          </div>
                          <div style={{ backgroundColor: ci === 1 ? pal.accent : ruleCol }} className="mt-2 h-[1.5px] w-16" />
                          <ul className="mt-3 space-y-2">
                            {col.items.slice(0, 3).map((bt, bi) => (
                              <li key={bi} style={{ color: pal.ink }} className={`leading-relaxed ${large ? 'text-[14px]' : 'text-[11.5px] line-clamp-2'}`}>
                                — {String(bt)}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ))}
                    </div>
                  ) : layout === 'kpi_grid' && kpis.length > 0 ? (
                    <div className="grid h-full grid-cols-2 items-center gap-5 sm:grid-cols-4">
                      {kpis.slice(0, 4).map((kp, ki) => (
                        <div key={ki} style={{ borderColor: ruleCol }} className={ki > 0 ? 'border-l pl-4' : ''}>
                          <div style={{ color: pal.accent }} className={`font-serif font-bold ${large ? 'text-[30px]' : 'text-[18px]'}`}>
                            {String(kp.value || '')}
                          </div>
                          <div style={{ color: pal.muted }} className="mt-1 text-[11.5px] font-medium">
                            {String(kp.label || '')}
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : layout === 'image_spotlight' ? (
                    (() => {
                      const imgUrl = String(sl.image_url || '');
                      const slideNoNum = Number(sl.slide_no || si + 1);
                      const isRegen = regenSlideNo === slideNoNum;
                      return (
                        <div className="grid h-full grid-cols-12 items-center gap-5">
                          <div className="col-span-7 flex h-full flex-col justify-center">
                            <div
                              style={{ borderColor: ruleCol, backgroundColor: pal.card_bg }}
                              className="relative aspect-[16/9] w-full overflow-hidden rounded-lg border"
                            >
                              {imgUrl ? (
                                <AuthImg
                                  src={imgUrl}
                                  alt={String(sl.title || '슬라이드 비주얼')}
                                  className="h-full w-full object-cover"
                                />
                              ) : (
                                <div className="flex h-full w-full items-center justify-center gap-2 text-[12px]" style={{ color: pal.muted }}>
                                  <ImageIcon className="h-4 w-4" />
                                  <span>에디토리얼 비주얼 준비 중</span>
                                </div>
                              )}
                              {large && (
                                <button
                                  type="button"
                                  disabled={isRegen}
                                  onClick={() => void handleRegenSlideImage(slideNoNum, String(sl.image_prompt || ''))}
                                  title="AI 이미지 새로 생성 (Gemini Nano Banana)"
                                  style={{ backgroundColor: 'rgba(15, 23, 42, 0.72)', color: '#FFFFFF' }}
                                  className="lx-focus-ring absolute right-2.5 bottom-2.5 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11.5px] font-semibold backdrop-blur-sm transition hover:opacity-95 disabled:opacity-55"
                                >
                                  <RefreshCw className={`h-3 w-3 ${isRegen ? 'animate-spin' : ''}`} />
                                  <span>{isRegen ? '생성 중…' : 'AI 이미지 새로고침'}</span>
                                </button>
                              )}
                            </div>
                            {Boolean(sl.image_caption) && (
                              <p style={{ color: pal.muted }} className="mt-1.5 truncate text-[11.5px]">
                                {String(sl.image_caption)}
                                {String(sl.image_engine || '').startsWith('gemini:') ? ' · AI 생성' : ''}
                              </p>
                            )}
                          </div>
                          <div className="col-span-5 space-y-3">
                            <p style={{ color: pal.ink }} className={`font-serif font-bold leading-[1.42] ${large ? 'text-[17px]' : 'text-[12px] line-clamp-2'}`}>
                              {String(sl.lead || bullets[0] || '')}
                            </p>
                            <div style={{ backgroundColor: pal.accent }} className="h-[1.5px] w-16" />
                            <ul className="space-y-2">
                              {bullets.slice(0, 3).map((bt, bi) => (
                                <li
                                  key={bi}
                                  style={{ color: pal.ink, borderColor: ruleCol }}
                                  className={`border-b pb-2 last:border-b-0 ${large ? 'text-[13px] leading-relaxed' : 'text-[11.5px] leading-snug line-clamp-1'}`}
                                >
                                  — {String(bt)}
                                </li>
                              ))}
                            </ul>
                          </div>
                        </div>
                      );
                    })()
                  ) : layout === 'donut_composition' ? (
                    (() => {
                      const segs = Array.isArray(sl.segments)
                        ? (sl.segments as Array<{ label?: string; value?: number; pct?: number; display?: string }>)
                        : [];
                      const segColors = [pal.accent, pal.kicker, pal.muted, pal.bar_muted || pal.card_border, pal.rule];
                      const r = 40;
                      const circ = 2 * Math.PI * r;
                      let acc = 0;
                      return (
                        <div className="grid h-full grid-cols-12 items-center gap-6">
                          <div className="col-span-5 flex items-center justify-center">
                            <svg viewBox="0 0 120 120" className={large ? 'h-[120px] w-[120px] sm:h-[230px] sm:w-[230px]' : 'h-[120px] w-[120px]'}>
                              <circle cx="60" cy="60" r={r} fill="none" stroke={pal.bar_muted || pal.rule} strokeWidth="16" />
                              {segs.slice(0, 5).map((sg, idxS) => {
                                const pct = Math.max(4, Math.min(100, Number(sg.pct || 20)));
                                const dash = (pct / 100) * circ;
                                const offset = -acc;
                                acc += dash;
                                return (
                                  <circle
                                    key={idxS}
                                    cx="60"
                                    cy="60"
                                    r={r}
                                    fill="none"
                                    stroke={segColors[idxS % segColors.length]}
                                    strokeWidth="16"
                                    strokeDasharray={`${dash} ${circ}`}
                                    strokeDashoffset={offset}
                                    transform="rotate(-90 60 60)"
                                  />
                                );
                              })}
                              <text x="60" y="57" textAnchor="middle" fill={pal.ink} fontSize={large ? '15' : '16'} fontWeight="700" fontFamily="serif">
                                {String(sl.center_value || '')}
                              </text>
                              <text x="60" y="71" textAnchor="middle" fill={pal.muted} fontSize="11.5">
                                {String(sl.center_label || '').slice(0, 8)}
                              </text>
                            </svg>
                          </div>
                          <div style={{ borderColor: ruleCol }} className="col-span-7 space-y-2.5 border-l pl-6">
                            {segs.slice(0, 4).map((sg, idxS) => (
                              <div key={idxS} className="flex items-center justify-between gap-2">
                                <div className="flex min-w-0 items-center gap-2">
                                  <span
                                    style={{ backgroundColor: segColors[idxS % segColors.length] }}
                                    className="h-2.5 w-2.5 shrink-0 rounded-sm"
                                  />
                                  <span style={{ color: pal.ink }} className={`truncate ${idxS === 0 ? 'font-bold' : 'font-medium'} ${large ? 'text-[14px]' : 'text-[11.5px]'}`}>
                                    {String(sg.label || '')}
                                  </span>
                                </div>
                                <span style={{ color: idxS === 0 ? pal.accent : pal.muted }} className={`shrink-0 font-mono font-bold tabular-nums-safe ${large ? 'text-[13.5px]' : 'text-[11.5px]'}`}>
                                  {Number(sg.pct || 0)}%
                                </span>
                              </div>
                            ))}
                            {Boolean(sl.takeaway) && (
                              <p style={{ color: pal.accent, borderColor: ruleCol }} className={`border-t pt-2.5 font-semibold ${large ? 'text-[13px]' : 'text-[11.5px] line-clamp-1'}`}>
                                {String(sl.takeaway)}
                              </p>
                            )}
                          </div>
                        </div>
                      );
                    })()
                  ) : layout === 'stat_trio' ? (
                    (() => {
                      const items = Array.isArray(sl.items)
                        ? (sl.items as Array<{ value?: string; label?: string; pct?: number; source?: string }>)
                        : [];
                      const rr = 22;
                      const cc = 2 * Math.PI * rr;
                      return (
                        <div className="grid h-full grid-cols-3 items-center gap-5">
                          {items.slice(0, 3).map((it, ii) => {
                            const pct = Math.max(15, Math.min(100, Number(it.pct || 75)));
                            const col = ii === 0 ? pal.accent : ii === 1 ? pal.kicker : pal.muted;
                            return (
                              <div key={ii} style={{ borderColor: ruleCol }} className={ii > 0 ? 'border-l pl-5' : 'pl-1'}>
                                <svg viewBox="0 0 56 56" className={large ? 'h-14 w-14' : 'h-9 w-9'}>
                                  <circle cx="28" cy="28" r={rr} fill="none" stroke={pal.bar_muted || ruleCol} strokeWidth="5" />
                                  <circle
                                    cx="28"
                                    cy="28"
                                    r={rr}
                                    fill="none"
                                    stroke={col}
                                    strokeWidth="5"
                                    strokeDasharray={`${(pct / 100) * cc} ${cc}`}
                                    strokeLinecap="round"
                                    transform="rotate(-90 28 28)"
                                  />
                                  <text x="28" y="32" textAnchor="middle" fill={col} fontSize="11.5" fontWeight="700">
                                    {pct}%
                                  </text>
                                </svg>
                                <div style={{ color: ii === 0 ? pal.accent : pal.ink }} className={`mt-3 font-serif font-bold leading-none ${large ? 'text-[36px] sm:text-[42px]' : 'text-[20px]'}`}>
                                  {String(it.value || '')}
                                </div>
                                <div style={{ backgroundColor: col }} className="my-2.5 h-[1.5px] w-14" />
                                <div style={{ color: pal.ink }} className={`font-semibold leading-snug ${large ? 'text-[14px]' : 'text-[11.5px] line-clamp-1'}`}>
                                  {String(it.label || '')}
                                </div>
                                {Boolean(it.source) && (
                                  <div style={{ color: pal.muted }} className="mt-1 font-mono text-[11.5px]">
                                    {String(it.source)}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      );
                    })()
                  ) : layout === 'hierarchy_tree' ? (
                    (() => {
                      const branches = Array.isArray(sl.branches)
                        ? (sl.branches as Array<{ title?: string; sub?: string; badge?: string }>)
                        : [];
                      const nBr = Math.max(1, Math.min(4, branches.length));
                      const bw = 540 / nBr;
                      return (
                        <div className="flex h-full items-center justify-center">
                          <svg viewBox="0 0 600 220" className="h-full w-full max-w-[780px]">
                            <rect x="195" y="14" width="210" height="58" rx="10" fill={pal.accent} />
                            <text x="300" y="39" textAnchor="middle" fill={accentInk} fontSize="14" fontWeight="700">
                              {String(sl.root || '핵심 체계').slice(0, 14)}
                            </text>
                            <text x="300" y="58" textAnchor="middle" fill={accentInk} opacity="0.82" fontSize="11.5">
                              {String(sl.root_sub || '').slice(0, 18)}
                            </text>
                            <line x1="300" y1="72" x2="300" y2="104" stroke={pal.accent} strokeWidth="2" />
                            {nBr > 1 && (
                              <line
                                x1={30 + bw / 2}
                                y1="104"
                                x2={30 + (nBr - 1) * bw + bw / 2}
                                y2="104"
                                stroke={pal.accent}
                                strokeWidth="2"
                              />
                            )}
                            {branches.slice(0, nBr).map((br, bi) => {
                              const cx = 30 + bi * bw + bw / 2;
                              const cw = Math.max(96, bw - 16);
                              return (
                                <g key={bi}>
                                  <line x1={cx} y1="104" x2={cx} y2="128" stroke={pal.accent} strokeWidth="2" />
                                  <rect x={cx - cw / 2} y="128" width={cw} height="76" rx="8" fill={pal.card_bg} stroke={ruleCol} strokeWidth="1.2" />
                                  <rect x={cx - cw / 2} y="128" width={cw} height="4" rx="2" fill={bi === 0 ? pal.kicker : pal.accent} />
                                  <text x={cx} y="156" textAnchor="middle" fill={pal.ink} fontSize="12.5" fontWeight="700">
                                    {String(br.title || '').slice(0, 11)}
                                  </text>
                                  <text x={cx} y="176" textAnchor="middle" fill={pal.muted} fontSize="11.5">
                                    {String(br.sub || '').slice(0, 12)}
                                  </text>
                                  {Boolean(br.badge) && (
                                    <text x={cx} y="194" textAnchor="middle" fill={pal.accent} fontSize="11.5" fontWeight="600">
                                      {String(br.badge)}
                                    </text>
                                  )}
                                </g>
                              );
                            })}
                          </svg>
                        </div>
                      );
                    })()
                  ) : layout === 'quadrant_matrix' ? (
                    (() => {
                      const quads = Array.isArray(sl.quadrants)
                        ? (sl.quadrants as Array<{ pos?: string; title?: string; items?: string[]; focus?: boolean }>)
                        : [];
                      return (
                        <div className="flex h-full flex-col justify-center gap-1.5">
                          <div style={{ color: pal.muted }} className="text-[11.5px] font-semibold">
                            {String(sl.y_axis || '↑ 규범 중요도')}
                          </div>
                          <div className="relative grid flex-1 grid-cols-2 grid-rows-2 gap-0 overflow-hidden rounded-lg border" style={{ borderColor: ruleCol }}>
                            {quads.slice(0, 4).map((q, qi) => (
                              <div
                                key={qi}
                                style={{
                                  backgroundColor: q.focus ? pal.accent_soft : 'transparent',
                                  borderColor: ruleCol,
                                }}
                                className={`flex flex-col justify-center px-4 py-2.5 ${qi % 2 === 0 ? 'border-r' : ''} ${qi < 2 ? 'border-b' : ''}`}
                              >
                                <div style={{ color: q.focus ? pal.accent : pal.ink }} className={`font-bold ${large ? 'text-[14.5px]' : 'text-[12px]'}`}>
                                  {String(q.title || '')}
                                </div>
                                {(q.items || []).slice(0, 2).map((itQ, idxQ) => (
                                  <div key={idxQ} style={{ color: pal.ink }} className={`mt-1 line-clamp-1 ${large ? 'text-[12.5px]' : 'text-[11.5px]'}`}>
                                    — {String(itQ)}
                                  </div>
                                ))}
                              </div>
                            ))}
                          </div>
                          <div style={{ color: pal.muted }} className="text-right text-[11.5px] font-semibold">
                            {String(sl.x_axis || '절차 복잡도 →')}
                          </div>
                        </div>
                      );
                    })()
                  ) : layout === 'decision_flow' ? (
                    <div className="flex h-full flex-col items-center justify-center gap-2">
                      <svg viewBox="0 0 640 190" className="h-full w-full max-w-[780px]">
                        <rect x="14" y="64" width="142" height="62" rx="10" fill={pal.card_bg} stroke={pal.accent} strokeWidth="2" />
                        <text x="85" y="99" textAnchor="middle" fill={pal.ink} fontSize="13" fontWeight="700">
                          {String(sl.start || '안건 접수').slice(0, 12)}
                        </text>
                        <line x1="156" y1="95" x2="205" y2="95" stroke={pal.accent} strokeWidth="2.2" />
                        <polygon points="285,32 365,95 285,158 205,95" fill={pal.accent} />
                        <text x="285" y="99" textAnchor="middle" fill={accentInk} fontSize="12.5" fontWeight="700">
                          {String(sl.gate || '요건 충족?').slice(0, 11)}
                        </text>
                        <line x1="365" y1="95" x2="405" y2="95" stroke={pal.accent} strokeWidth="2.2" />
                        <line x1="405" y1="48" x2="405" y2="142" stroke={pal.accent} strokeWidth="2" />
                        <line x1="405" y1="48" x2="452" y2="48" stroke={pal.accent} strokeWidth="2.2" />
                        <line x1="405" y1="142" x2="452" y2="142" stroke={pal.kicker} strokeWidth="2.2" />
                        <text x="428" y="38" textAnchor="middle" fill={pal.accent} fontSize="11.5" fontWeight="700">
                          {String(sl.yes_label || '충족')}
                        </text>
                        <text x="428" y="160" textAnchor="middle" fill={pal.kicker} fontSize="11.5" fontWeight="700">
                          {String(sl.no_label || '보완')}
                        </text>
                        <rect x="452" y="18" width="174" height="60" rx="10" fill={pal.accent_soft} stroke={pal.accent} strokeWidth="1.6" />
                        <text x="539" y="53" textAnchor="middle" fill={pal.accent} fontSize="12.5" fontWeight="700">
                          {String(sl.yes_outcome || '승인 · 시행').slice(0, 14)}
                        </text>
                        <rect x="452" y="112" width="174" height="60" rx="10" fill={pal.card_bg} stroke={pal.kicker} strokeWidth="1.6" />
                        <text x="539" y="147" textAnchor="middle" fill={pal.ink} fontSize="12.5" fontWeight="600">
                          {String(sl.no_outcome || '재검토').slice(0, 14)}
                        </text>
                      </svg>
                      {Boolean(sl.detail) && large && (
                        <p style={{ color: pal.muted }} className="line-clamp-1 text-[12.5px]">
                          {String(sl.detail)}
                        </p>
                      )}
                    </div>
                  ) : (
                    /* asymmetric_split — razor hairline rows, ZERO boxed cards! */
                    <div className="grid h-full grid-cols-12 items-center gap-6">
                      <div className="col-span-4 pr-3">
                        <p style={{ color: pal.muted }} className={`font-serif leading-[1.6] ${large ? 'text-[17px]' : 'text-[12px] line-clamp-3'}`}>
                          {String(sl.lead || bullets[0] || noteSents[0] || '')}
                        </p>
                      </div>
                      <div style={{ borderColor: ruleCol }} className="col-span-8 divide-y border-l pl-6">
                        {(rows.length > 0
                          ? rows.slice(0, 3)
                          : (bullets.length > 0 ? bullets : noteSents)
                              .slice(0, 3)
                              .map((bt, bi) => ({ label: `핵심 ${bi + 1}`, detail: String(bt) }))
                        ).map((row, ri) => (
                          <div key={ri} style={{ borderColor: ruleCol }} className={ri === 0 ? 'pb-3' : 'py-3'}>
                            <div style={{ color: pal.accent }} className={`font-bold ${large ? 'text-[14px]' : 'text-[11.5px]'}`}>
                              {String(row.label || '')}
                            </div>
                            <p style={{ color: pal.ink }} className={`mt-1 leading-relaxed ${large ? 'text-[13.5px]' : 'text-[11.5px] line-clamp-1'}`}>
                              {String(row.detail || '')}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* Archival Colophon Footer */}
                <div style={{ borderColor: ruleCol, color: pal.muted }} className="flex shrink-0 items-center justify-between border-t pt-2.5 text-[11.5px]">
                  <span className="truncate pr-2">{String(sl.citation || pal.label)}</span>
                  <span className="shrink-0 font-mono tabular-nums-safe">
                    {String(si + 1).padStart(2, '0')} / {String(slides.length).padStart(2, '0')}
                  </span>
                </div>
              </>
            )}
          </div>
        );
      };

      const safeIdx = Math.min(activeSlideIdx, Math.max(0, slides.length - 1));
      const curSlide = slides[safeIdx];

      return (
        <div className="space-y-4">
          {/* Top Control Bar: Archetype, Quality Score, 6-Theme Live Switcher, View Mode */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-4 py-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[12.5px] font-bold text-lx-ink">{pal.label}</span>
              {archetypeLabel && (
                <span className="rounded-md bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                  {archetypeLabel}
                </span>
              )}
              {typeof qReport?.overall_score === 'number' && (
                <span className="rounded-full bg-lx-positive-bg px-2.5 py-0.5 font-mono text-[11.5px] font-semibold text-lx-positive-ink tabular-nums-safe">
                  품질 {qReport.overall_score.toFixed(1)}점 ({qReport.grade || 'S'})
                </span>
              )}
              {toolkitBadges.length > 0 && (
                <span className="hidden items-center gap-1 md:inline-flex">
                  {toolkitBadges.slice(0, 5).map((bd) => (
                    <span
                      key={bd}
                      className="rounded-md border border-lx-border bg-lx-elevated px-1.5 py-0.5 text-[11.5px] font-medium text-lx-ink-2"
                    >
                      {bd}
                    </span>
                  ))}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-1" title="실시간 테마 미리보기 전환">
                {Object.values(DECK_THEMES).map((tm) => {
                  const active = pal.id === tm.id;
                  return (
                    <button
                      key={tm.id}
                      type="button"
                      title={tm.label}
                      aria-label={`${tm.label} 테마 미리보기`}
                      onClick={() => {
                        setOverrideThemeId(tm.id);
                        setSlideDirty(true);
                      }}
                      style={{ backgroundColor: tm.cover_bg, borderColor: active ? 'var(--lx-accent)' : 'rgba(128,128,128,0.35)' }}
                      className={`h-5 w-5 rounded-full border-2 transition ${active ? 'scale-110 ring-2 ring-lx-accent/30' : 'opacity-80 hover:opacity-100'}`}
                    />
                  );
                })}
              </div>
              <div className="inline-flex rounded-lg border border-lx-border bg-lx-elevated p-0.5">
                <button
                  type="button"
                  onClick={() => setSlideViewMode('focus')}
                  className={`lx-focus-ring rounded-md px-2.5 py-1 text-[11.5px] font-semibold ${
                    slideViewMode === 'focus' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-muted'
                  }`}
                >
                  발표 보기
                </button>
                <button
                  type="button"
                  onClick={() => setSlideViewMode('grid')}
                  className={`lx-focus-ring rounded-md px-2.5 py-1 text-[11.5px] font-semibold ${
                    slideViewMode === 'grid' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-muted'
                  }`}
                >
                  전체 그리드
                </button>
              </div>
              {slideViewMode === 'focus' && (
                <button
                  type="button"
                  onClick={() => setShowSpeakerNotes((v) => !v)}
                  className={`lx-focus-ring rounded-lg border px-2.5 py-1 text-[11.5px] font-semibold transition ${
                    showSpeakerNotes
                      ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                      : 'border-lx-border bg-lx-elevated text-lx-muted'
                  }`}
                >
                  노트
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setSlideViewMode('focus');
                  setIsSlideFullscreen((v) => !v);
                }}
                title="전체화면 발표 모드 (단축키 F)"
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink transition hover:bg-lx-hover"
              >
                {isSlideFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
                <span>전체화면</span>
              </button>
            </div>
          </div>
          {slideArtError && (
            <div className="rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-[12px] text-lx-danger-ink">
              {slideArtError}
            </div>
          )}

          {isSlideFullscreen && curSlide && (
            <div
              role="dialog"
              aria-modal="true"
              aria-label="슬라이드 전체화면 발표"
              className="fixed inset-0 z-[95] flex flex-col items-center justify-center bg-black/95 p-4 sm:p-8"
              onClick={() => setIsSlideFullscreen(false)}
            >
              <div className="w-full max-w-[1280px]" onClick={(e) => e.stopPropagation()}>
                {renderSlideCard(curSlide, safeIdx, 'stage')}
              </div>
              <div
                className="mt-4 flex items-center gap-3 rounded-full border border-white/15 bg-black/70 px-4 py-2 text-[12px] text-white"
                onClick={(e) => e.stopPropagation()}
              >
                <button
                  type="button"
                  disabled={safeIdx <= 0}
                  onClick={() => setActiveSlideIdx((i) => Math.max(0, i - 1))}
                  className="lx-focus-ring rounded px-2 py-0.5 hover:bg-white/15 disabled:opacity-40"
                >
                  ← 이전
                </button>
                <span className="font-mono tabular-nums-safe">
                  {safeIdx + 1} / {slides.length}
                </span>
                <button
                  type="button"
                  disabled={safeIdx >= slides.length - 1}
                  onClick={() => setActiveSlideIdx((i) => Math.min(slides.length - 1, i + 1))}
                  className="lx-focus-ring rounded px-2 py-0.5 hover:bg-white/15 disabled:opacity-40"
                >
                  다음 →
                </button>
                <button
                  type="button"
                  onClick={() => setIsSlideFullscreen(false)}
                  className="lx-focus-ring inline-flex items-center gap-1 rounded-full bg-white/15 px-3 py-0.5 font-semibold hover:bg-white/25"
                >
                  <Minimize2 className="h-3 w-3" />
                  닫기 (Esc)
                </button>
              </div>
            </div>
          )}

          {slideViewMode === 'focus' && curSlide ? (
            <div className="space-y-3">
              <SlideInlineEditorBar
                editing={slideEditing}
                onToggleEdit={() => setSlideEditing((v) => !v)}
                slideIndex={safeIdx}
                slideCount={slides.length}
                slide={curSlide}
                saving={slideSaving}
                dirty={slideDirty}
                savedMsg={slideSavedMsg}
                onUpdateSlide={(patch) => {
                  const next = slides.map((s, i) => (i === safeIdx ? { ...s, ...patch } : s));
                  setLiveArtifact((prev) => ({
                    ...prev,
                    payload: { ...(prev.payload || {}), slides: next },
                  }));
                  setSlideDirty(true);
                }}
                onMoveSlide={(dir) => {
                  const target = safeIdx + dir;
                  if (target < 0 || target >= slides.length) return;
                  const next = [...slides];
                  const [moved] = next.splice(safeIdx, 1);
                  next.splice(target, 0, moved);
                  const renumbered = next.map((s, idx) => ({ ...s, slide_no: idx + 1 }));
                  setLiveArtifact((prev) => ({
                    ...prev,
                    payload: { ...(prev.payload || {}), slides: renumbered },
                  }));
                  setActiveSlideIdx(target);
                  setSlideDirty(true);
                }}
                onDuplicateSlide={() => {
                  const clone = { ...curSlide, title: `${String(curSlide.title || '')} (사본)` };
                  const next = [...slides];
                  next.splice(safeIdx + 1, 0, clone);
                  const renumbered = next.map((s, idx) => ({ ...s, slide_no: idx + 1 }));
                  setLiveArtifact((prev) => ({
                    ...prev,
                    payload: { ...(prev.payload || {}), slides: renumbered },
                  }));
                  setActiveSlideIdx(safeIdx + 1);
                  setSlideDirty(true);
                }}
                onAddSlide={() => {
                  const blank: Record<string, unknown> = {
                    slide_no: slides.length + 1,
                    layout: 'asymmetric_split',
                    index_tag: `${String(slides.length + 1).padStart(2, '0')} 추가`,
                    title: '새 슬라이드 제목',
                    lead: '핵심 메시지를 한 문장으로 정리하세요.',
                    bullets: ['핵심 요점 1', '핵심 요점 2'],
                    speaker_notes: '',
                  };
                  const next = [...slides];
                  next.splice(safeIdx + 1, 0, blank);
                  const renumbered = next.map((s, idx) => ({ ...s, slide_no: idx + 1 }));
                  setLiveArtifact((prev) => ({
                    ...prev,
                    payload: { ...(prev.payload || {}), slides: renumbered },
                  }));
                  setActiveSlideIdx(safeIdx + 1);
                  setSlideEditing(true);
                  setSlideDirty(true);
                }}
                onDeleteSlide={() => {
                  if (slides.length <= 1) return;
                  setConfirmDeleteSlideIdx(safeIdx);
                }}
                onSave={() => void handleSaveSlides()}
              />
              {renderSlideCard(curSlide, safeIdx, 'stage')}

              {/* Interactive Filmstrip Thumbnails */}
              <div className="flex gap-2 overflow-x-auto pb-1">
                {slides.map((sl, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setActiveSlideIdx(i)}
                    className={`lx-focus-ring w-[124px] shrink-0 rounded-lg transition ${
                      i === safeIdx ? 'ring-2 ring-lx-accent ring-offset-2 ring-offset-lx-elevated' : 'opacity-70 hover:opacity-100'
                    }`}
                    aria-label={`슬라이드 ${i + 1}`}
                  >
                    {renderSlideCard(sl, i, 'thumb')}
                  </button>
                ))}
              </div>

              {showSpeakerNotes && Boolean(curSlide.speaker_notes) && (
                <div className="rounded-xl border border-lx-border bg-lx-rail px-4 py-3">
                  <div className="flex items-center justify-between text-[11.5px] font-semibold text-lx-muted">
                    <span>발표자 노트 (키보드 ← / → 이동)</span>
                    <span className="font-mono tabular-nums-safe">
                      {safeIdx + 1} / {slides.length}
                    </span>
                  </div>
                  <p className="mt-1 text-[12.5px] leading-relaxed text-lx-ink-2">
                    {String(curSlide.speaker_notes)}
                  </p>
                </div>
              )}
            </div>
          ) : slides.length === 0 ? (
            <div className="rounded-2xl border border-lx-border bg-lx-surface px-4 py-12 text-center text-[13px] text-lx-muted">
              표시할 슬라이드가 없습니다.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {slides.map((sl, si) => (
                <button
                  key={si}
                  type="button"
                  onClick={() => {
                    setActiveSlideIdx(si);
                    setSlideViewMode('focus');
                  }}
                  aria-label={`슬라이드 ${si + 1} 확대 보기`}
                  className="lx-focus-ring rounded-xl text-left transition hover:ring-2 hover:ring-lx-accent/40"
                >
                  {renderSlideCard(sl, si, 'grid')}
                </button>
              ))}
            </div>
          )}

          <ConfirmModal
            open={confirmDeleteSlideIdx !== null}
            title="슬라이드 삭제"
            description={
              confirmDeleteSlideIdx !== null
                ? `${confirmDeleteSlideIdx + 1}번 슬라이드를 삭제하시겠습니까? (저장 전까지는 다시 불러오기로 복구할 수 있습니다.)`
                : ''
            }
            confirmLabel="삭제"
            tone="danger"
            onCancel={() => setConfirmDeleteSlideIdx(null)}
            onConfirm={() => {
              if (confirmDeleteSlideIdx === null || slides.length <= 1) {
                setConfirmDeleteSlideIdx(null);
                return;
              }
              const idxToDrop = confirmDeleteSlideIdx;
              const next = slides
                .filter((_, i) => i !== idxToDrop)
                .map((s, idx) => ({ ...s, slide_no: idx + 1 }));
              setLiveArtifact((prev) => ({
                ...prev,
                payload: { ...(prev.payload || {}), slides: next },
              }));
              setActiveSlideIdx(Math.max(0, Math.min(idxToDrop, next.length - 1)));
              setSlideDirty(true);
              setConfirmDeleteSlideIdx(null);
            }}
          />
        </div>
      );
};
