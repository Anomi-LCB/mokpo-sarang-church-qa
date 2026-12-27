import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpRight,
  BookOpen,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Eye,
  Headphones,
  Image as ImageIcon,
  Maximize2,
  Minimize2,
  Network,
  Pause,
  Play,
  Printer,
  RefreshCw,
  RotateCw,
  ShieldCheck,
  SkipBack,
  SkipForward,
  Square,
  X,
} from 'lucide-react';
import { api, triggerTicketDownload } from '../api';
import { AuthImg } from './ui/AuthImg';
import type { StudioArtifactDetail, StudioArtifactType } from '../types';

interface Props {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onAskInChat: (query: string) => void;
  onClose: () => void;
}

const TYPE_LABEL: Record<StudioArtifactType, string> = {
  briefing: '핵심 브리핑',
  faq: '실무 FAQ',
  study_guide: '학습 가이드 · 퀴즈',
  timeline: '절차 · 기한 타임라인',
  matrix: '핵심 비교표',
  audio_overview: '오디오 브리핑',
  mindmap: '인터랙티브 마인드맵',
  visual_deck: '슬라이드 · 인포그래픽',
  governance_brief: '당회·제직회 보고서',
};

const TYPE_EXPORTS: Record<StudioArtifactType, Array<'md' | 'docx' | 'xlsx' | 'pptx' | 'svg' | 'html'>> = {
  briefing: ['md', 'docx', 'pptx'],
  faq: ['md', 'docx', 'xlsx'],
  study_guide: ['html', 'md', 'docx', 'xlsx'],
  timeline: ['md', 'docx', 'xlsx'],
  matrix: ['xlsx', 'docx', 'md'],
  audio_overview: ['md', 'docx'],
  mindmap: ['svg', 'md'],
  visual_deck: ['pptx', 'docx', 'md'],
  governance_brief: ['docx', 'pptx', 'md'],
};

interface DialogueTurn {
  turn: number;
  speaker: string;
  voice_role: string;
  text: string;
  doc_id: string;
  doc_title: string;
  page_start: number;
  cite_idx: number;
}

interface MindNodeLeaf {
  id: string;
  label: string;
  detail: string;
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

interface QuizItem {
  id: string;
  prompt: string;
  context: string;
  options: string[];
  correct_index: number;
  answer: string;
  explanation: string;
  doc_id: string;
  doc_title: string;
  page_start: number;
}

export const StudioArtifactViewerModal: React.FC<Props> = ({
  artifact,
  onOpenViewer,
  onAskInChat,
  onClose,
}) => {
  const [copied, setCopied] = useState(false);
  const [liveArtifact, setLiveArtifact] = useState<StudioArtifactDetail>(artifact);

  // Audio Overview TTS player state
  const dialogue = useMemo<DialogueTurn[]>(() => {
    const d = liveArtifact.payload?.dialogue;
    return Array.isArray(d) ? (d as DialogueTurn[]) : [];
  }, [liveArtifact.payload]);
  const [playing, setPlaying] = useState(false);
  const [activeTurnIdx, setActiveTurnIdx] = useState(0);
  const [speechRate, setSpeechRate] = useState(1.0);
  const playingRef = useRef(false);
  playingRef.current = playing;

  // Mind Map state
  const [selectedLeaf, setSelectedLeaf] = useState<MindNodeLeaf | null>(null);
  const [mapZoom, setMapZoom] = useState(100);

  // Quiz state (3D flip news cards + multiple-choice mode)
  const [quizAnswers, setQuizAnswers] = useState<Record<string, number>>({});
  const [quizTab, setQuizTab] = useState<'cards' | 'mc'>('cards');
  const [cardViewMode, setCardViewMode] = useState<'focus' | 'grid'>('focus');
  const [activeCardIdx, setActiveCardIdx] = useState(0);
  const [flippedCardIds, setFlippedCardIds] = useState<Record<string, boolean>>({});
  const [cardMarks, setCardMarks] = useState<Record<string, 'ok' | 'retry'>>({});

  // Briefing A/B/C variant tab
  const [briefingVariantKey, setBriefingVariantKey] = useState(
    String(artifact.payload?.default_variant || 'A')
  );

  // Slide Deck viewer state (focus vs grid + speaker notes + live theme override + fullscreen)
  const [slideViewMode, setSlideViewMode] = useState<'focus' | 'grid'>('focus');
  const [activeSlideIdx, setActiveSlideIdx] = useState(0);
  const [showSpeakerNotes, setShowSpeakerNotes] = useState(true);
  const [overrideThemeId, setOverrideThemeId] = useState<string>('');
  const [isSlideFullscreen, setIsSlideFullscreen] = useState(false);
  const [regenSlideNo, setRegenSlideNo] = useState<number | null>(null);
  const [slideArtError, setSlideArtError] = useState<string>('');

  // Progressive FAQ open/closed state
  const [openFaqIds, setOpenFaqIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setLiveArtifact(artifact);
    setBriefingVariantKey(String(artifact.payload?.default_variant || 'A'));
    setActiveCardIdx(0);
    setFlippedCardIds({});
    setCardMarks({});
    setQuizAnswers({});
    setOpenFaqIds({});
    setActiveSlideIdx(0);
    setOverrideThemeId('');
    setIsSlideFullscreen(false);
    setRegenSlideNo(null);
    setSlideArtError('');
    setSelectedLeaf(null);
  }, [artifact]);

  useEffect(() => {
    const slidesLen = Array.isArray(liveArtifact.payload?.slides)
      ? liveArtifact.payload.slides.length
      : 0;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (isSlideFullscreen) {
          setIsSlideFullscreen(false);
          return;
        }
        onClose();
        return;
      }
      if (liveArtifact.artifact_type === 'visual_deck' && slidesLen > 0) {
        const tag = (e.target as HTMLElement | null)?.tagName || '';
        const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
        if (e.key === 'ArrowRight') setActiveSlideIdx((i) => Math.min(slidesLen - 1, i + 1));
        if (e.key === 'ArrowLeft') setActiveSlideIdx((i) => Math.max(0, i - 1));
        if (!typing && (e.key === 'f' || e.key === 'F')) {
          setSlideViewMode('focus');
          setIsSlideFullscreen((v) => !v);
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [onClose, isSlideFullscreen, liveArtifact.artifact_type, liveArtifact.payload]);

  const stopSpeech = () => {
    playingRef.current = false;
    setPlaying(false);
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  };

  const speakTurn = (idx: number) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    if (idx < 0 || idx >= dialogue.length) {
      stopSpeech();
      return;
    }
    const turn = dialogue[idx];
    window.speechSynthesis.cancel();
    setActiveTurnIdx(idx);
    setPlaying(true);
    playingRef.current = true;

    const utt = new SpeechSynthesisUtterance(turn.text);
    utt.lang = 'ko-KR';
    utt.rate = speechRate;
    utt.pitch = turn.voice_role === 'host_a' ? 1.04 : 0.92;
    const voices = window.speechSynthesis.getVoices().filter((v) => v.lang.toLowerCase().startsWith('ko'));
    if (voices.length >= 2) {
      utt.voice = turn.voice_role === 'host_a' ? voices[0] : voices[1];
    } else if (voices.length === 1) {
      utt.voice = voices[0];
    }
    utt.onend = () => {
      if (!playingRef.current) return;
      if (idx + 1 < dialogue.length) {
        speakTurn(idx + 1);
      } else {
        setPlaying(false);
        playingRef.current = false;
      }
    };
    utt.onerror = () => {
      setPlaying(false);
      playingRef.current = false;
    };
    window.speechSynthesis.speak(utt);
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(liveArtifact.markdown_text || liveArtifact.title);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      /* ignore clipboard denial */
    }
  };

  const handleExport = (fmt: 'md' | 'docx' | 'xlsx' | 'pptx' | 'svg' | 'html') => {
    const safeTitle = liveArtifact.title.replace(/[\\/:*?"<>|]/g, '_').slice(0, 60);
    void triggerTicketDownload(
      `/api/studio/artifacts/${encodeURIComponent(liveArtifact.id)}/export/${fmt}`,
      `${safeTitle}.${fmt}`
    );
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
      if (res.artifact) setLiveArtifact(res.artifact);
    } catch {
      setSlideArtError('이미지 재생성에 실패했습니다. 잠시 후 다시 시도해 주세요.');
    } finally {
      setRegenSlideNo(null);
    }
  };

  const p = liveArtifact.payload || {};
  const kind = String(p.kind || liveArtifact.artifact_type);
  const exportsList = TYPE_EXPORTS[liveArtifact.artifact_type] || ['md', 'docx'];

  const renderCitationButton = (docId: string, docTitle: string, pageStart: number, excerpt?: string) => (
    <button
      type="button"
      onClick={() => onOpenViewer(docId, pageStart, excerpt)}
      className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 font-mono text-[11.5px] font-medium text-lx-accent transition hover:border-lx-accent-border hover:bg-lx-accent-soft lx-focus-ring"
    >
      <Eye className="h-3 w-3 shrink-0" />
      <span className="max-w-[160px] truncate">{docTitle}</span>
      <span>p.{pageStart}</span>
    </button>
  );

  const renderBody = () => {
    if (kind === 'audio_overview') {
      const canTts = typeof window !== 'undefined' && 'speechSynthesis' in window;
      return (
        <div className="space-y-4">
          <div className="rounded-xl border border-lx-border bg-lx-rail p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-lx-accent text-lx-accent-ink">
                  <Headphones className="h-5 w-5" />
                </div>
                <div>
                  <p className="text-[13px] font-semibold text-lx-ink">2인 한국어 원문 동기화 오디오 브리핑</p>
                  <p className="text-[11.5px] text-lx-muted">
                    {canTts
                      ? `대사 ${dialogue.length}턴 · 약 ${Number(p.estimated_minutes || 2)}분 · 클릭한 대사부터 즉시 재생`
                      : '브라우저가 음성 합성을 지원하지 않아 대본·원문 연동 모드로 표시됩니다.'}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {[0.85, 1.0, 1.2, 1.4].map((rt) => (
                  <button
                    key={rt}
                    type="button"
                    onClick={() => setSpeechRate(rt)}
                    className={`chip-nowrap rounded-md px-2 py-1 font-mono text-[11.5px] font-semibold transition ${
                      speechRate === rt
                        ? 'bg-lx-ink text-lx-surface'
                        : 'border border-lx-border bg-lx-elevated text-lx-muted hover:text-lx-ink'
                    }`}
                  >
                    {rt}×
                  </button>
                ))}
              </div>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={!canTts || activeTurnIdx <= 0}
                onClick={() => speakTurn(Math.max(0, activeTurnIdx - 1))}
                aria-label="이전 대사"
                className="rounded-lg border border-lx-border bg-lx-elevated p-2 text-lx-ink transition hover:bg-lx-hover disabled:opacity-40"
              >
                <SkipBack className="h-4 w-4" />
              </button>
              <button
                type="button"
                disabled={!canTts || dialogue.length === 0}
                onClick={() => (playing ? stopSpeech() : speakTurn(activeTurnIdx))}
                className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-2 text-[12px] font-semibold text-lx-accent-ink transition hover:opacity-90 disabled:opacity-40"
              >
                {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                <span>{playing ? '일시정지' : '바로 재생'}</span>
              </button>
              <button
                type="button"
                disabled={!canTts || activeTurnIdx >= dialogue.length - 1}
                onClick={() => speakTurn(Math.min(dialogue.length - 1, activeTurnIdx + 1))}
                aria-label="다음 대사"
                className="rounded-lg border border-lx-border bg-lx-elevated p-2 text-lx-ink transition hover:bg-lx-hover disabled:opacity-40"
              >
                <SkipForward className="h-4 w-4" />
              </button>
              {playing && (
                <button
                  type="button"
                  onClick={stopSpeech}
                  aria-label="정지"
                  className="rounded-lg border border-lx-border bg-lx-elevated p-2 text-lx-danger-ink transition hover:bg-lx-danger-bg"
                >
                  <Square className="h-4 w-4 fill-current" />
                </button>
              )}
              <span className="ml-auto font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
                {activeTurnIdx + 1} / {dialogue.length}
              </span>
            </div>
          </div>

          <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface">
            {dialogue.map((t, idx) => {
              const isAct = idx === activeTurnIdx;
              const isHostA = t.voice_role === 'host_a';
              return (
                <div
                  key={t.turn}
                  className={`flex flex-col gap-2 px-4 py-3.5 transition ${
                    isAct ? 'border-l-2 border-l-lx-accent bg-lx-accent-soft/50' : 'hover:bg-lx-hover'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => speakTurn(idx)}
                      className="inline-flex items-center gap-2 text-left"
                    >
                      <span
                        className={`chip-nowrap rounded-md px-2 py-0.5 text-[11.5px] font-semibold ${
                          isHostA
                            ? 'bg-lx-accent-soft text-lx-accent'
                            : 'bg-lx-scripture-bg text-lx-scripture-ink'
                        }`}
                      >
                        {t.speaker}
                      </span>
                      <span className="font-mono text-[11.5px] text-lx-muted">#{t.turn}</span>
                    </button>
                    {t.doc_id && renderCitationButton(t.doc_id, t.doc_title, t.page_start, t.text)}
                  </div>
                  <p className="text-[13.5px] leading-[1.72] text-lx-ink-2">{t.text}</p>
                </div>
              );
            })}
          </div>
        </div>
      );
    }

    if (kind === 'mindmap') {
      const root = (p.root as { label?: string; branches?: MindBranch[] }) || { label: artifact.title, branches: [] };
      const branches = root.branches || [];
      const totalLeaves = branches.reduce((acc, b) => acc + Math.max(1, (b.children || []).length), 0);
      const width = 1040;
      const height = Math.max(380, totalLeaves * 52 + 80);
      const rootX = 28;
      const rootY = height / 2;
      let curY = 44;

      return (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-3.5 py-2">
            <div className="flex items-center gap-2 text-[12px] font-medium text-lx-ink-2">
              <Network className="h-4 w-4 text-lx-accent" />
              <span>노드를 클릭하면 조항 요약 · 원문 이동 · 후속 질문 버튼이 열립니다.</span>
            </div>
            <div className="flex items-center gap-1">
              {[75, 100, 125].map((z) => (
                <button
                  key={z}
                  type="button"
                  onClick={() => setMapZoom(z)}
                  className={`rounded-md px-2 py-0.5 font-mono text-[11.5px] font-semibold ${
                    mapZoom === z ? 'bg-lx-ink text-lx-surface' : 'bg-lx-elevated text-lx-muted'
                  }`}
                >
                  {z}%
                </button>
              ))}
            </div>
          </div>

          <div className="overflow-auto rounded-xl border border-lx-border bg-lx-surface p-3">
            <svg
              viewBox={`0 0 ${width} ${height}`}
              style={{ width: `${mapZoom}%`, minWidth: '720px' }}
              className="h-auto"
              role="img"
              aria-label="LEXIA 인터랙티브 마인드맵"
            >
              <rect x={rootX} y={rootY - 24} width={196} height={48} rx={10} fill="var(--lx-accent)" />
              <text
                x={rootX + 98}
                y={rootY + 5}
                textAnchor="middle"
                fontSize="13"
                fontWeight="700"
                fill="var(--lx-accent-ink)"
              >
                {String(root.label || 'LEXIA').slice(0, 16)}
              </text>

              {branches.map((br) => {
                const kids = br.children || [];
                const span = Math.max(1, kids.length) * 48;
                const brY = curY + span / 2;
                const brX = 290;
                const startY = curY;
                curY += span + 10;
                return (
                  <g key={br.id}>
                    <path
                      d={`M ${rootX + 196} ${rootY} C ${rootX + 245} ${rootY}, ${brX - 45} ${brY}, ${brX} ${brY}`}
                      fill="none"
                      stroke="var(--lx-scripture-rule)"
                      strokeOpacity="0.55"
                      strokeWidth="1.8"
                    />
                    <rect
                      x={brX}
                      y={brY - 19}
                      width={235}
                      height={38}
                      rx={8}
                      fill="var(--lx-rail)"
                      stroke="var(--lx-accent-border)"
                      strokeWidth="1.2"
                    />
                    <text x={brX + 12} y={brY + 5} fontSize="12" fontWeight="700" fill="var(--lx-ink-primary)">
                      {br.label.slice(0, 18)}
                    </text>

                    {kids.map((kid, ki) => {
                      const ky = startY + ki * 48 + 20;
                      const kx = 595;
                      const isSel = selectedLeaf?.id === kid.id;
                      return (
                        <g
                          key={kid.id}
                          className="cursor-pointer"
                          onClick={() => setSelectedLeaf(kid)}
                        >
                          <path
                            d={`M ${brX + 235} ${brY} C ${brX + 275} ${brY}, ${kx - 35} ${ky}, ${kx} ${ky}`}
                            fill="none"
                            stroke="var(--lx-accent)"
                            strokeOpacity={isSel ? '0.9' : '0.32'}
                            strokeWidth={isSel ? '2' : '1.4'}
                          />
                          <rect
                            x={kx}
                            y={ky - 16}
                            width={415}
                            height={32}
                            rx={7}
                            fill={isSel ? 'var(--lx-accent-soft)' : 'var(--lx-surface-elevated)'}
                            stroke={isSel ? 'var(--lx-accent)' : 'var(--lx-border-strong)'}
                            strokeWidth={isSel ? '1.6' : '1'}
                          />
                          <text x={kx + 12} y={ky + 4} fontSize="11.5" fontWeight={isSel ? '700' : '500'} fill="var(--lx-ink-primary)">
                            {`${kid.label.slice(0, 26)} (p.${kid.page_start})`}
                          </text>
                        </g>
                      );
                    })}
                  </g>
                );
              })}
            </svg>
          </div>

          {selectedLeaf && (
            <div className="lx-tray-enter rounded-xl border border-lx-accent-border bg-lx-rail p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <p className="text-[13px] font-semibold text-lx-ink">{selectedLeaf.label}</p>
                  <p className="mt-1 text-[12.5px] leading-relaxed text-lx-ink-2">{selectedLeaf.detail}</p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {renderCitationButton(selectedLeaf.doc_id, selectedLeaf.doc_title, selectedLeaf.page_start, selectedLeaf.detail)}
                  <button
                    type="button"
                    onClick={() => {
                      onAskInChat(`${selectedLeaf.doc_title} ${selectedLeaf.label} 규정을 실무 절차 중심으로 자세히 설명해줘`);
                      onClose();
                    }}
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90"
                  >
                    <span>Q&A 질문</span>
                    <ArrowUpRight className="h-3 w-3" />
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      );
    }

    if (kind === 'study_guide') {
      const quiz = Array.isArray(p.quiz) ? (p.quiz as QuizItem[]) : [];
      const cards = Array.isArray(p.cards)
        ? (p.cards as Array<{
            id: string;
            card_no?: number;
            category_tag?: string;
            headline?: string;
            question: string;
            hint?: string;
            answer: string;
            explanation: string;
            key_quote?: string;
            doc_id: string;
            doc_title: string;
            page_start: number;
          }>)
        : [];
      const glossary = Array.isArray(p.glossary)
        ? (p.glossary as Array<{ term: string; definition: string; doc_id: string; doc_title: string; page_start: number }>)
        : [];
      const answeredCount = Object.keys(quizAnswers).length;
      const correctCount = quiz.filter((q) => quizAnswers[q.id] === q.correct_index).length;
      const okCardCount = Object.values(cardMarks).filter((v) => v === 'ok').length;
      const toggleFlip = (id: string) =>
        setFlippedCardIds((prev) => ({ ...prev, [id]: !prev[id] }));

      const renderFlipCard = (c: (typeof cards)[number], idx: number, tall: boolean) => {
        const flipped = Boolean(flippedCardIds[c.id]);
        const mark = cardMarks[c.id];
        return (
          <div
            key={c.id}
            role="button"
            tabIndex={0}
            aria-label={`퀴즈 카드 ${idx + 1} 뒤집기`}
            onClick={() => toggleFlip(c.id)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                toggleFlip(c.id);
              }
            }}
            className={`lx-flip-scene lx-focus-ring w-full cursor-pointer rounded-2xl ${tall ? 'h-[360px] max-w-[540px]' : 'h-[310px]'}`}
          >
            <div className={`lx-flip-card ${flipped ? 'is-flipped' : ''}`}>
              {/* Front: News Card Question */}
              <div className="lx-flip-face flex flex-col justify-between rounded-2xl border border-lx-border border-t-[5px] border-t-lx-accent bg-lx-surface p-5 shadow-md">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-full bg-lx-accent-soft px-2.5 py-0.5 text-[11.5px] font-bold text-lx-accent">
                      {c.category_tag || '핵심 점검'}
                    </span>
                    <span className="font-mono text-[11.5px] font-bold text-lx-muted">
                      CARD {String(idx + 1).padStart(2, '0')} / {String(cards.length).padStart(2, '0')}
                    </span>
                  </div>
                  {c.headline && (
                    <p className="mt-3 text-[12px] font-semibold text-lx-scripture-ink">{c.headline}</p>
                  )}
                  <h4 className="mt-1.5 font-serif text-[18px] font-bold leading-snug text-lx-ink">
                    {c.question}
                  </h4>
                  {c.hint && (
                    <p className="mt-3 rounded-xl bg-lx-rail px-3 py-2 text-[12px] leading-relaxed text-lx-muted">
                      힌트: {c.hint}
                    </p>
                  )}
                </div>
                <div className="flex items-center justify-between border-t border-lx-border pt-3 text-[11.5px] font-semibold text-lx-muted">
                  <span className="truncate pr-2">{c.doc_title}</span>
                  <span className="inline-flex shrink-0 items-center gap-1 text-lx-accent">
                    <RotateCw className="h-3.5 w-3.5" />
                    클릭하여 정답 확인
                  </span>
                </div>
              </div>

              {/* Back: Answer + Grounded Explanation */}
              <div className="lx-flip-face lx-flip-back flex flex-col justify-between rounded-2xl border border-lx-accent-border border-t-[5px] border-t-lx-scripture-rule bg-lx-rail p-5 shadow-md">
                <div className="min-h-0 overflow-y-auto">
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-full bg-lx-positive-bg px-2.5 py-0.5 text-[11.5px] font-bold text-lx-positive-ink">
                      정답 · 해설
                    </span>
                    <span
                      onClick={(e) => e.stopPropagation()}
                    >
                      {renderCitationButton(c.doc_id, c.doc_title, c.page_start, c.key_quote)}
                    </span>
                  </div>
                  <div className="mt-3 rounded-xl bg-lx-accent-soft px-3.5 py-2.5 text-[16px] font-bold leading-snug text-lx-accent">
                    {c.answer}
                  </div>
                  <p className="mt-3 text-[12.5px] leading-relaxed text-lx-ink-2">
                    {c.explanation}
                  </p>
                </div>
                <div
                  className="mt-3 flex items-center gap-2 border-t border-lx-border pt-3"
                  onClick={(e) => e.stopPropagation()}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setCardMarks((prev) => ({ ...prev, [c.id]: 'ok' }));
                      if (cardViewMode === 'focus' && activeCardIdx < cards.length - 1) {
                        setActiveCardIdx((i) => i + 1);
                      }
                    }}
                    className={`lx-focus-ring flex-1 rounded-lg px-2.5 py-1.5 text-[12px] font-bold transition ${
                      mark === 'ok'
                        ? 'bg-lx-positive-ink text-white'
                        : 'bg-lx-positive-bg text-lx-positive-ink hover:opacity-85'
                    }`}
                  >
                    알고 있었어요
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setCardMarks((prev) => ({ ...prev, [c.id]: 'retry' }));
                      if (cardViewMode === 'focus' && activeCardIdx < cards.length - 1) {
                        setActiveCardIdx((i) => i + 1);
                      }
                    }}
                    className={`lx-focus-ring flex-1 rounded-lg px-2.5 py-1.5 text-[12px] font-bold transition ${
                      mark === 'retry'
                        ? 'bg-lx-danger-ink text-white'
                        : 'bg-lx-danger-bg text-lx-danger-ink hover:opacity-85'
                    }`}
                  >
                    다시 복습
                  </button>
                </div>
              </div>
            </div>
          </div>
        );
      };

      return (
        <div className="space-y-5">
          {/* Mode Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-4 py-2.5">
            <div className="inline-flex rounded-lg bg-lx-elevated p-0.5">
              <button
                type="button"
                onClick={() => setQuizTab('cards')}
                className={`lx-focus-ring rounded-md px-3 py-1 text-[12px] font-semibold transition ${
                  quizTab === 'cards' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-muted hover:text-lx-ink'
                }`}
              >
                3D 뉴스카드 ({cards.length || quiz.length})
              </button>
              <button
                type="button"
                onClick={() => setQuizTab('mc')}
                className={`lx-focus-ring rounded-md px-3 py-1 text-[12px] font-semibold transition ${
                  quizTab === 'mc' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-muted hover:text-lx-ink'
                }`}
              >
                객관식 채점 ({answeredCount}/{quiz.length})
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {quizTab === 'cards' && cards.length > 0 && (
                <>
                  <span className="rounded-full bg-lx-positive-bg px-2.5 py-0.5 font-mono text-[11.5px] font-semibold text-lx-positive-ink">
                    숙지 {okCardCount}/{cards.length}
                  </span>
                  <div className="inline-flex rounded-lg border border-lx-border bg-lx-elevated p-0.5">
                    <button
                      type="button"
                      onClick={() => setCardViewMode('focus')}
                      className={`lx-focus-ring rounded px-2 py-0.5 text-[11.5px] font-semibold ${
                        cardViewMode === 'focus' ? 'bg-lx-accent-soft text-lx-accent' : 'text-lx-muted'
                      }`}
                    >
                      1장 집중
                    </button>
                    <button
                      type="button"
                      onClick={() => setCardViewMode('grid')}
                      className={`lx-focus-ring rounded px-2 py-0.5 text-[11.5px] font-semibold ${
                        cardViewMode === 'grid' ? 'bg-lx-accent-soft text-lx-accent' : 'text-lx-muted'
                      }`}
                    >
                      전체 보기
                    </button>
                  </div>
                </>
              )}
              {quizTab === 'mc' && (
                <span className="chip-nowrap rounded-full bg-lx-positive-bg px-3 py-0.5 font-mono text-[12px] font-semibold text-lx-positive-ink tabular-nums-safe">
                  정답 {correctCount} / {quiz.length}
                </span>
              )}
              <button
                type="button"
                onClick={() => handleExport('html')}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90"
              >
                <Download className="h-3 w-3" />
                <span>HTML 저장</span>
              </button>
            </div>
          </div>

          {quizTab === 'cards' && cards.length > 0 ? (
            cardViewMode === 'focus' ? (
              <div className="flex flex-col items-center gap-4 py-2">
                {renderFlipCard(cards[Math.min(activeCardIdx, cards.length - 1)], Math.min(activeCardIdx, cards.length - 1), true)}
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={activeCardIdx <= 0}
                    onClick={() => setActiveCardIdx((i) => Math.max(0, i - 1))}
                    className="lx-focus-ring rounded-full border border-lx-border bg-lx-surface px-4 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-40"
                  >
                    ← 이전 카드
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const c = cards[Math.min(activeCardIdx, cards.length - 1)];
                      if (c) toggleFlip(c.id);
                    }}
                    className="lx-focus-ring inline-flex items-center gap-1 rounded-full bg-lx-ink px-4 py-1.5 text-[12px] font-semibold text-lx-elevated hover:opacity-90"
                  >
                    <RotateCw className="h-3.5 w-3.5" />
                    카드 뒤집기
                  </button>
                  <button
                    type="button"
                    disabled={activeCardIdx >= cards.length - 1}
                    onClick={() => setActiveCardIdx((i) => Math.min(cards.length - 1, i + 1))}
                    className="lx-focus-ring rounded-full border border-lx-border bg-lx-surface px-4 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-40"
                  >
                    다음 카드 →
                  </button>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {cards.map((c, idx) => renderFlipCard(c, idx, false))}
              </div>
            )
          ) : (
            <div className="space-y-3">
              {quiz.map((q, qi) => {
                const picked = quizAnswers[q.id];
                const isDone = picked !== undefined;
                const isRight = picked === q.correct_index;
                return (
                  <div key={q.id} className="rounded-xl border border-lx-border bg-lx-surface p-4">
                    <p className="text-[13px] font-semibold text-lx-ink">
                      Q{qi + 1}. {q.prompt}
                    </p>
                    <p className="mt-1.5 rounded-lg bg-lx-rail px-3 py-2 text-[12.5px] leading-relaxed text-lx-ink-2">
                      {q.context}
                    </p>
                    <div className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {q.options.map((opt, oi) => {
                        const active = picked === oi;
                        const isCorrectOpt = oi === q.correct_index;
                        let cls = 'border-lx-border bg-lx-elevated text-lx-ink-2 hover:border-lx-accent-border';
                        if (isDone && isCorrectOpt) cls = 'border-lx-positive-ink bg-lx-positive-bg text-lx-positive-ink font-semibold';
                        else if (active && !isCorrectOpt) cls = 'border-lx-danger-ink bg-lx-danger-bg text-lx-danger-ink';
                        return (
                          <button
                            key={oi}
                            type="button"
                            onClick={() => setQuizAnswers((prev) => ({ ...prev, [q.id]: oi }))}
                            className={`lx-focus-ring rounded-lg border px-3 py-2 text-left text-[12px] transition ${cls}`}
                          >
                            {oi + 1}) {opt}
                          </button>
                        );
                      })}
                    </div>
                    {isDone && (
                      <div className="mt-3 flex flex-wrap items-start justify-between gap-2 border-t border-lx-border pt-2.5 text-[12px]">
                        <span className={isRight ? 'font-semibold text-lx-positive-ink' : 'font-semibold text-lx-danger-ink'}>
                          {isRight ? '정답입니다.' : `오답입니다. 정답: ${q.answer}`}
                        </span>
                        {renderCitationButton(q.doc_id, q.doc_title, q.page_start, q.explanation)}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {glossary.length > 0 && (
            <div className="space-y-2">
              <h4 className="font-serif text-[16px] font-bold text-lx-ink">핵심 용어 사전</h4>
              <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface">
                {glossary.map((g, gi) => (
                  <div key={gi} className="flex flex-wrap items-start justify-between gap-2 px-4 py-3">
                    <div className="min-w-0 flex-1">
                      <span className="text-[13px] font-semibold text-lx-ink">{g.term}</span>
                      <p className="mt-0.5 text-[12.5px] leading-relaxed text-lx-ink-2">{g.definition}</p>
                    </div>
                    {renderCitationButton(g.doc_id, g.doc_title, g.page_start)}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      );
    }

    if (kind === 'matrix') {
      const cols = Array.isArray(p.columns) ? (p.columns as string[]) : [];
      const rows = Array.isArray(p.rows) ? (p.rows as Array<Record<string, unknown>>) : [];
      return (
        <div className="overflow-x-auto rounded-xl border border-lx-border bg-lx-surface">
          <table className="w-full border-collapse text-[12px]">
            <thead>
              <tr className="bg-lx-rail text-left text-lx-ink">
                {cols.map((c) => (
                  <th key={c} className="border-b border-lx-border px-3 py-2.5 font-semibold">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-lx-border">
              {rows.map((r, ri) => (
                <tr key={ri} className="align-top hover:bg-lx-hover">
                  <td className="px-3 py-2.5 font-semibold text-lx-ink">
                    {String(r.doc_title || '')}
                    <div className="text-[11.5px] font-normal text-lx-muted">{String(r.category || '')}</div>
                  </td>
                  <td className="px-3 py-2.5 text-lx-ink-2">{String(r.clause || '')}</td>
                  <td className="px-3 py-2.5 font-medium text-lx-accent">{String(r.criteria || '')}</td>
                  <td className="px-3 py-2.5 text-lx-ink-2">{String(r.authority || '')}</td>
                  <td className="max-w-[280px] px-3 py-2.5 leading-relaxed text-lx-ink-2">{String(r.summary || '')}</td>
                  <td className="px-3 py-2.5">
                    {renderCitationButton(String(r.doc_id || ''), '', Number(r.page_start || 1), String(r.summary || ''))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    if (kind === 'visual_deck') {
      const slides = Array.isArray(p.slides) ? (p.slides as Array<Record<string, unknown>>) : [];
      const DECK_THEMES: Record<string, Record<string, string>> = {
        keynote_ivory: {
          id: 'keynote_ivory', label: '에디토리얼 아이보리',
          bg: '#F7F5F0', cover_bg: '#F4F2EC', cover_ink: '#14171F', cover_sub: '#535B68',
          breather_bg: '#1B2A3D', breather_ink: '#F6F3EC', card_bg: '#FFFFFF', card_border: '#DDD9CF',
          rule: '#D2CDC2', ink: '#14171F', muted: '#5C6470', accent: '#163B5C',
          accent_soft: '#E3EAF1', kicker: '#8A6A32', bar_muted: '#D8D4CA', takeaway_bg: '#EEECE5',
        },
        executive_navy: {
          id: 'executive_navy', label: '컨설팅 네이비',
          bg: '#FFFFFF', cover_bg: '#0E223D', cover_ink: '#FFFFFF', cover_sub: '#C8D6E8',
          breather_bg: '#0E223D', breather_ink: '#FFFFFF', card_bg: '#F4F7FA', card_border: '#D1DCE9',
          rule: '#CBD6E2', ink: '#0F1E33', muted: '#52627A', accent: '#1858A8',
          accent_soft: '#E4EEF9', kicker: '#A98223', bar_muted: '#D4DEE8', takeaway_bg: '#EDF3FA',
        },
        dark_keynote: {
          id: 'dark_keynote', label: '프리젠테이션 다크',
          bg: '#0B0E14', cover_bg: '#090D14', cover_ink: '#F4F1EA', cover_sub: '#A9B5C7',
          breather_bg: '#151D2B', breather_ink: '#F4F1EA', card_bg: '#141B27', card_border: '#263245',
          rule: '#283448', ink: '#F4F1EA', muted: '#9AA6B8', accent: '#6AB4F5',
          accent_soft: '#192C42', kicker: '#DFB977', bar_muted: '#232E40', takeaway_bg: '#141E2D',
        },
        kinfolk_sage: {
          id: 'kinfolk_sage', label: '킨포크 세이지',
          bg: '#F3F1EA', cover_bg: '#E9E6DC', cover_ink: '#1B2420', cover_sub: '#4E5C55',
          breather_bg: '#23352D', breather_ink: '#F4F2EC', card_bg: '#FAF9F5', card_border: '#D4D1C5',
          rule: '#C8C5B8', ink: '#1B2420', muted: '#56635C', accent: '#355C4B',
          accent_soft: '#DFE8E2', kicker: '#9A5739', bar_muted: '#D1CFC4', takeaway_bg: '#E7E4D9',
        },
        swiss_vermilion: {
          id: 'swiss_vermilion', label: '스위스 모던',
          bg: '#FAFAFA', cover_bg: '#101114', cover_ink: '#FAFAFA', cover_sub: '#C4C7CE',
          breather_bg: '#C83E2B', breather_ink: '#FFFFFF', card_bg: '#FFFFFF', card_border: '#DFDDD8',
          rule: '#D0CECA', ink: '#101114', muted: '#5B606B', accent: '#C83E2B',
          accent_soft: '#F9E6E3', kicker: '#C83E2B', bar_muted: '#E1DFDB', takeaway_bg: '#F2F1EE',
        },
        sanctuary_parchment: {
          id: 'sanctuary_parchment', label: '클래식 양피지',
          bg: '#F2ECE1', cover_bg: '#2B191C', cover_ink: '#F7F1E5', cover_sub: '#D9C7BC',
          breather_bg: '#2B191C', breather_ink: '#F7F1E5', card_bg: '#FAF6EE', card_border: '#D6CBB8',
          rule: '#C9BBA4', ink: '#201914', muted: '#61554B', accent: '#6B2737',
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
        const slideSub = isCover ? pal.cover_sub : isDarkSlide ? pal.cover_sub : pal.muted;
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
            className={`flex aspect-[16/9] w-full flex-col justify-between overflow-hidden rounded-xl border shadow-sm ${
              large ? 'p-7 sm:p-10' : 'p-4 sm:p-5'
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
                  <h4 style={{ color: slideInk }} className={`font-serif font-bold leading-[1.18] tracking-[-0.02em] ${large ? 'text-[34px] sm:text-[42px]' : 'text-[20px]'}`}>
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
                  <div style={{ color: pal.kicker }} className={`font-serif font-bold leading-none ${large ? 'text-[76px]' : 'text-[36px]'}`}>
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
                          <tr style={{ backgroundColor: pal.accent, color: '#FFFFFF' }}>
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
                            <svg viewBox="0 0 120 120" className={large ? 'h-[230px] w-[230px]' : 'h-[120px] w-[120px]'}>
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
                            <text x="300" y="39" textAnchor="middle" fill="#FFFFFF" fontSize="14" fontWeight="700">
                              {String(sl.root || '핵심 체계').slice(0, 14)}
                            </text>
                            <text x="300" y="58" textAnchor="middle" fill="rgba(255,255,255,0.82)" fontSize="11.5">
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
                        <text x="285" y="99" textAnchor="middle" fill="#FFFFFF" fontSize="12.5" fontWeight="700">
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
                      onClick={() => setOverrideThemeId(tm.id)}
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
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {slides.map((sl, si) => renderSlideCard(sl, si, 'grid'))}
            </div>
          )}
        </div>
      );
    }

    if (kind === 'timeline') {
      const steps = Array.isArray(p.steps) ? (p.steps as Array<Record<string, unknown>>) : [];
      return (
        <div className="space-y-3 border-l-2 border-lx-accent-border pl-4">
          {steps.map((st, si) => (
            <div key={si} className="rounded-xl border border-lx-border bg-lx-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-[11.5px] font-bold text-lx-accent">{String(st.phase || '')}</span>
                  <span className="text-[13.5px] font-semibold text-lx-ink">{String(st.heading || '')}</span>
                </div>
                {renderCitationButton(String(st.doc_id || ''), String(st.doc_title || ''), Number(st.page_start || 1))}
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {(Array.isArray(st.timing_badges) ? st.timing_badges : []).map((tb, ti) => (
                  <span key={ti} className="rounded-md bg-lx-scripture-bg px-2 py-0.5 font-mono text-[11.5px] font-semibold text-lx-scripture-ink">
                    {String(tb)}
                  </span>
                ))}
              </div>
              <p className="mt-2 text-[13px] leading-relaxed text-lx-ink-2">{String(st.detail || '')}</p>
            </div>
          ))}
        </div>
      );
    }

    if (kind === 'faq') {
      const stages = Array.isArray(p.stages)
        ? (p.stages as Array<{ stage_no: number; title: string; summary?: string; items: Array<Record<string, unknown>> }>)
        : [];
      const faqs = Array.isArray(p.faqs) ? (p.faqs as Array<Record<string, unknown>>) : [];
      if (stages.length > 0) {
        let runningQ = 0;
        return (
          <div className="space-y-5">
            {stages.map((st) => (
              <div key={st.stage_no} className="space-y-2">
                <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-lx-border pb-1.5">
                  <h4 className="font-serif text-[15.5px] font-bold text-lx-ink">{st.title}</h4>
                  {st.summary && <span className="text-[12px] text-lx-muted">{st.summary}</span>}
                </div>
                <div className="space-y-2">
                  {st.items.map((fq, fi) => {
                    runningQ += 1;
                    const qid = String(fq.id || `${st.stage_no}_${fi}`);
                    const isOpen = openFaqIds[qid] !== false;
                    return (
                      <div key={qid} className="overflow-hidden rounded-xl border border-lx-border bg-lx-surface">
                        <button
                          type="button"
                          onClick={() => setOpenFaqIds((prev) => ({ ...prev, [qid]: !isOpen }))}
                          className="lx-focus-ring flex w-full items-start justify-between gap-2 px-4 py-3 text-left transition hover:bg-lx-hover"
                        >
                          <div className="min-w-0 flex-1">
                            <span className="text-[13.5px] font-semibold text-lx-ink">
                              Q{runningQ}. {String(fq.question || '')}
                            </span>
                          </div>
                          <span className="shrink-0 font-mono text-[11.5px] text-lx-muted">
                            {isOpen ? '접기' : '보기'}
                          </span>
                        </button>
                        {isOpen && (
                          <div className="space-y-2 border-t border-lx-border bg-lx-elevated/60 px-4 py-3">
                            {Boolean(fq.easy_summary) && (
                              <div className="rounded-lg bg-lx-accent-soft/70 px-3 py-1.5 text-[12px] font-semibold text-lx-accent">
                                한 줄 요약 · {String(fq.easy_summary)}
                              </div>
                            )}
                            <p className="text-[13px] leading-[1.72] text-lx-ink-2">{String(fq.answer || '')}</p>
                            {Boolean(fq.pitfall_note) && (
                              <div className="rounded-lg border border-lx-warn-ink/30 bg-lx-warn-bg px-3 py-1.5 text-[11.5px] font-medium text-lx-warn-ink">
                                실무 주의 · {String(fq.pitfall_note)}
                              </div>
                            )}
                            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                              {fq.follow_up_hint ? (
                                <span className="text-[11.5px] text-lx-muted">
                                  다음 질문: {String(fq.follow_up_hint)}
                                </span>
                              ) : (
                                <span />
                              )}
                              {renderCitationButton(String(fq.doc_id || ''), String(fq.doc_title || ''), Number(fq.page_start || 1))}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        );
      }
      return (
        <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface">
          {faqs.map((fq, fi) => (
            <div key={String(fq.id || fi)} className="space-y-2 p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <span className="rounded bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                    {String(fq.persona || '실무')}
                  </span>
                  <h4 className="mt-1.5 text-[13.5px] font-semibold text-lx-ink">
                    Q{fi + 1}. {String(fq.question || '')}
                  </h4>
                </div>
                {renderCitationButton(String(fq.doc_id || ''), String(fq.doc_title || ''), Number(fq.page_start || 1))}
              </div>
              <p className="text-[13px] leading-[1.72] text-lx-ink-2">{String(fq.answer || '')}</p>
            </div>
          ))}
        </div>
      );
    }

    if (kind === 'governance_brief') {
      const basis = Array.isArray(p.basis_clauses) ? (p.basis_clauses as Array<Record<string, unknown>>) : [];
      const checklist = Array.isArray(p.risk_checklist) ? (p.risk_checklist as string[]) : [];
      const quorums = Array.isArray(p.quorum_and_limits) ? (p.quorum_and_limits as string[]) : [];
      const bodies = Array.isArray(p.decision_bodies) ? (p.decision_bodies as string[]) : [];
      return (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-lx-border bg-lx-rail p-3.5">
              <p className="text-[11.5px] font-semibold text-lx-muted">심의 · 의결 기관</p>
              <p className="mt-1 text-[13.5px] font-bold text-lx-ink">{bodies.join(' · ')}</p>
            </div>
            <div className="rounded-xl border border-lx-border bg-lx-rail p-3.5">
              <p className="text-[11.5px] font-semibold text-lx-muted">핵심 정족수 · 기한 기준</p>
              <p className="mt-1 font-mono text-[12.5px] font-semibold text-lx-accent">
                {quorums.join(' · ') || '원문 조항 참조'}
              </p>
            </div>
          </div>

          <div className="space-y-2">
            <h4 className="font-serif text-[16px] font-bold text-lx-ink">상위 법규 근거 (위계순)</h4>
            <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface">
              {basis.map((bc, bi) => (
                <div key={bi} className="space-y-1.5 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold text-lx-ink">
                      [{String(bc.category || '')}] {String(bc.heading || '')}
                    </span>
                    {renderCitationButton(String(bc.doc_id || ''), String(bc.doc_title || ''), Number(bc.page_start || 1))}
                  </div>
                  <p className="text-[12.5px] leading-relaxed text-lx-ink-2">{String(bc.excerpt || '')}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-lx-border bg-lx-scripture-bg p-4">
            <h4 className="text-[13px] font-bold text-lx-scripture-ink">사전 점검 체크리스트</h4>
            <ul className="mt-2 space-y-1.5 text-[12.5px] text-lx-ink-2">
              {checklist.map((ck, ci) => (
                <li key={ci} className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-lx-scripture-rule" />
                  <span>{ck}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      );
    }

    // Default: Briefing A / B / C selector view
    const variants = Array.isArray(p.variants)
      ? (p.variants as Array<{
          key: string;
          label: string;
          setting_tag?: string;
          audience?: string;
          headline?: string;
          opening?: string;
          sections?: Array<{
            heading: string;
            bullets: string[];
            citations?: Array<{ doc_id: string; doc_title: string; page_start: number }>;
          }>;
          closing_action?: string;
          one_liner?: string;
        }>)
      : [];
    if (variants.length > 0) {
      const activeVar = variants.find((v) => v.key === briefingVariantKey) || variants[0];
      return (
        <div className="space-y-5">
          {/* A / B / C Option Switcher */}
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            {variants.map((v) => {
              const active = v.key === activeVar.key;
              return (
                <button
                  key={v.key}
                  type="button"
                  onClick={() => setBriefingVariantKey(v.key)}
                  className={`lx-focus-ring flex flex-col items-start rounded-2xl border p-3.5 text-left transition ${
                    active
                      ? 'border-lx-accent bg-lx-accent-soft/80 shadow-[var(--lx-shadow-xs)]'
                      : 'border-lx-border bg-lx-surface hover:border-lx-border-strong hover:bg-lx-hover'
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-2">
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-lx-ink font-mono text-[12px] font-bold text-lx-elevated">
                      {v.key}
                    </span>
                    {v.setting_tag && (
                      <span className="truncate rounded bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-medium text-lx-ink-2">
                        {v.setting_tag}
                      </span>
                    )}
                  </div>
                  <span className="mt-2 text-[13px] font-bold text-lx-ink">{v.label}</span>
                  {v.audience && (
                    <span className="mt-0.5 text-[11.5px] text-lx-muted">{v.audience}</span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Active Briefing Document Card */}
          <div
            data-paper="a4"
            className="space-y-5 rounded-2xl border border-lx-border bg-lx-surface p-5 shadow-[var(--lx-shadow-xs)] sm:p-6"
          >
            <div className="border-b border-lx-border pb-4">
              <div className="flex flex-wrap items-center gap-2 text-[11.5px] font-semibold text-lx-accent">
                <span>{activeVar.key}안 · {activeVar.label}</span>
                {activeVar.audience && <span className="text-lx-muted">· 대상: {activeVar.audience}</span>}
              </div>
              <h4 className="mt-1.5 font-serif text-[20px] font-bold leading-snug text-lx-ink">
                {activeVar.headline || artifact.title}
              </h4>
              {activeVar.opening && (
                <p className="mt-2 text-[13px] leading-[1.7] text-lx-ink-2">{activeVar.opening}</p>
              )}
            </div>

            {(activeVar.sections || []).map((sec, si) => (
              <div key={si} className="space-y-2">
                <h5 className="text-[13.5px] font-bold text-lx-ink">{sec.heading}</h5>
                <ul className="space-y-1.5 pl-1 text-[13px] leading-relaxed text-lx-ink-2">
                  {(sec.bullets || []).map((b, bi) => (
                    <li key={bi} className="flex items-start gap-2">
                      <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-lx-accent" />
                      <span>{b}</span>
                    </li>
                  ))}
                </ul>
                {sec.citations && sec.citations.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {sec.citations.map((c, ci) => (
                      <span key={ci}>{renderCitationButton(c.doc_id, c.doc_title, c.page_start)}</span>
                    ))}
                  </div>
                )}
              </div>
            ))}

            {activeVar.closing_action && (
              <div className="rounded-xl border-l-4 border-l-lx-accent bg-lx-rail px-4 py-3 text-[13px] font-semibold text-lx-ink">
                핵심 요청 · {activeVar.closing_action}
              </div>
            )}
          </div>
        </div>
      );
    }

    const sections = Array.isArray(p.sections) ? (p.sections as Array<{ tier: string; doc_count: number; items: Array<Record<string, unknown>> }>) : [];
    const metrics = Array.isArray(p.key_metrics) ? (p.key_metrics as string[]) : [];
    return (
      <div className="space-y-5">
        <div className="rounded-xl border-l-2 border-l-lx-accent bg-lx-rail p-4">
          <p className="text-[13.5px] leading-[1.7] text-lx-ink">{String(p.executive_summary || '')}</p>
          {metrics.length > 0 && (
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {metrics.map((m, mi) => (
                <span key={mi} className="rounded-md bg-lx-scripture-bg px-2 py-0.5 font-mono text-[11.5px] font-semibold text-lx-scripture-ink">
                  {m}
                </span>
              ))}
            </div>
          )}
        </div>

        {sections.map((sec) => (
          <div key={sec.tier} className="space-y-2">
            <h4 className="font-serif text-[16px] font-bold text-lx-ink">
              {sec.tier} <span className="font-mono text-[12px] font-normal text-lx-muted">({sec.doc_count}권)</span>
            </h4>
            <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface">
              {sec.items.map((it, ii) => (
                <div key={ii} className="space-y-1.5 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold text-lx-ink">{String(it.heading || '')}</span>
                    {renderCitationButton(String(it.doc_id || ''), String(it.doc_title || ''), Number(it.page_start || 1))}
                  </div>
                  <p className="text-[13px] leading-relaxed text-lx-ink-2">{String(it.summary || '')}</p>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    );
  };

  return (
    <div
      className="fixed inset-0 z-[65] flex items-center justify-center bg-black/45 p-2.5 backdrop-blur-[2px] sm:p-5"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={artifact.title}
        data-modal="studio-artifact"
        className="modal-enter flex h-[min(90dvh,860px)] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex shrink-0 flex-wrap items-start justify-between gap-3 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="chip-nowrap rounded-md bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                {TYPE_LABEL[artifact.artifact_type] || artifact.artifact_type}
              </span>
              {Boolean(p.format_label) && (
                <span className="chip-nowrap rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 text-[11.5px] font-medium text-lx-ink-2">
                  {String(p.format_label)}
                  {p.length ? ` · ${String(p.length)}` : ''}
                </span>
              )}
              <span className="chip-nowrap inline-flex items-center gap-1 rounded-full bg-lx-positive-bg px-2 py-0.5 font-mono text-[11.5px] font-semibold text-lx-positive-ink tabular-nums-safe">
                <ShieldCheck className="h-3 w-3" />
                <span>근거 검증 {artifact.grounding_score.toFixed(0)}% ({artifact.verified_citations}건)</span>
              </span>
              <span className="chip-nowrap rounded-md bg-lx-pill px-2 py-0.5 text-[11.5px] font-medium text-lx-ink-2">
                {String(artifact.mode || '').startsWith('ai:') ? 'AI 심층' : '오프라인 정밀'}
              </span>
              <span className="font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
                {Math.round(artifact.generation_ms)}ms
              </span>
            </div>
            <h3 className="mt-1 truncate font-serif text-[18px] font-bold text-lx-ink">
              {artifact.title}
            </h3>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => void handleCopy()}
              className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[11.5px] font-medium text-lx-ink transition hover:bg-lx-hover"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-lx-positive-ink" /> : <Copy className="h-3.5 w-3.5" />}
              <span>{copied ? '복사됨' : '복사'}</span>
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              className="chip-nowrap hidden items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[11.5px] font-medium text-lx-ink transition hover:bg-lx-hover sm:inline-flex"
            >
              <Printer className="h-3.5 w-3.5" />
              <span>인쇄</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="settings-scroll min-h-0 flex-1 overflow-y-auto px-5 py-5">
          {renderBody()}
        </div>

        {/* Footer Export Rail */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-lx-border bg-lx-rail px-5 py-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[11.5px] font-medium text-lx-muted">내보내기</span>
            {exportsList.map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => handleExport(fmt)}
                className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 font-mono text-[11.5px] font-semibold uppercase text-lx-ink transition hover:border-lx-accent-border hover:bg-lx-accent-soft hover:text-lx-accent"
              >
                <Download className="h-3 w-3" />
                <span>{fmt}</span>
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => {
              onAskInChat(`"${artifact.title}" 내용을 바탕으로 실무 적용 시 주의할 예외 조항과 절차를 정리해줘`);
              onClose();
            }}
            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink transition hover:opacity-90"
          >
            <BookOpen className="h-3.5 w-3.5" />
            <span>Q&A로 심화 질문</span>
          </button>
        </div>
      </div>
    </div>
  );
};
