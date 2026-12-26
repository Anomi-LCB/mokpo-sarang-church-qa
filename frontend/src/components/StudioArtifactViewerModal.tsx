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
  Network,
  Pause,
  Play,
  Printer,
  ShieldCheck,
  SkipBack,
  SkipForward,
  Square,
  X,
} from 'lucide-react';
import { triggerTicketDownload } from '../api';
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

const TYPE_EXPORTS: Record<StudioArtifactType, Array<'md' | 'docx' | 'xlsx' | 'pptx' | 'svg'>> = {
  briefing: ['md', 'docx', 'pptx'],
  faq: ['md', 'docx', 'xlsx'],
  study_guide: ['md', 'docx', 'xlsx'],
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

  // Audio Overview TTS player state
  const dialogue = useMemo<DialogueTurn[]>(() => {
    const d = artifact.payload?.dialogue;
    return Array.isArray(d) ? (d as DialogueTurn[]) : [];
  }, [artifact.payload]);
  const [playing, setPlaying] = useState(false);
  const [activeTurnIdx, setActiveTurnIdx] = useState(0);
  const [speechRate, setSpeechRate] = useState(1.0);
  const playingRef = useRef(false);
  playingRef.current = playing;

  // Mind Map state
  const [selectedLeaf, setSelectedLeaf] = useState<MindNodeLeaf | null>(null);
  const [mapZoom, setMapZoom] = useState(100);

  // Quiz state
  const [quizAnswers, setQuizAnswers] = useState<Record<string, number>>({});

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [onClose]);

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
      await navigator.clipboard.writeText(artifact.markdown_text || artifact.title);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      /* ignore clipboard denial */
    }
  };

  const handleExport = (fmt: 'md' | 'docx' | 'xlsx' | 'pptx' | 'svg') => {
    const safeTitle = artifact.title.replace(/[\\/:*?"<>|]/g, '_').slice(0, 60);
    void triggerTicketDownload(
      `/api/studio/artifacts/${encodeURIComponent(artifact.id)}/export/${fmt}`,
      `${safeTitle}.${fmt}`
    );
  };

  const p = artifact.payload || {};
  const kind = String(p.kind || artifact.artifact_type);
  const exportsList = TYPE_EXPORTS[artifact.artifact_type] || ['md', 'docx'];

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
      const glossary = Array.isArray(p.glossary)
        ? (p.glossary as Array<{ term: string; definition: string; doc_id: string; doc_title: string; page_start: number }>)
        : [];
      const answeredCount = Object.keys(quizAnswers).length;
      const correctCount = quiz.filter((q) => quizAnswers[q.id] === q.correct_index).length;

      return (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-rail px-4 py-3">
            <span className="text-[13px] font-semibold text-lx-ink">
              자가 채점 퀴즈 ({answeredCount}/{quiz.length} 풀이)
            </span>
            <span className="chip-nowrap rounded-full bg-lx-positive-bg px-3 py-0.5 font-mono text-[12px] font-semibold text-lx-positive-ink tabular-nums-safe">
              정답 {correctCount} / {quiz.length}
            </span>
          </div>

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
                          className={`rounded-lg border px-3 py-2 text-left text-[12px] transition ${cls}`}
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
      return (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {slides.map((sl, si) => (
            <div
              key={si}
              data-paper="a4"
              className="flex min-h-[220px] flex-col justify-between rounded-xl border border-lx-border bg-[#fbfbf9] p-5 shadow-[var(--lx-shadow-xs)]"
            >
              <div>
                <div className="mb-2 h-1 w-10 rounded-full bg-[#134b7a]" />
                <p className="font-mono text-[11.5px] font-semibold tracking-wide text-[#8c6823]">
                  {String(sl.kicker || '')}
                </p>
                <h4 className="mt-1 font-serif text-[18px] font-bold leading-snug text-[#111827]">
                  {String(sl.title || '')}
                </h4>
                <ul className="mt-3 space-y-1.5 text-[12.5px] leading-relaxed text-[#374151]">
                  {(Array.isArray(sl.bullets) ? sl.bullets : []).map((b, bi) => (
                    <li key={bi} className="flex items-start gap-1.5">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#134b7a]" />
                      <span>{String(b)}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="mt-4 flex items-center justify-between border-t border-black/[0.08] pt-2 text-[11.5px] text-[#616873]">
                <span>Slide {String(sl.slide_no || si + 1)}</span>
                <span className="truncate pl-2">{String(sl.citation || sl.subtitle || '')}</span>
              </div>
            </div>
          ))}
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
      const faqs = Array.isArray(p.faqs) ? (p.faqs as Array<Record<string, unknown>>) : [];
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

    // Default: Briefing rich structured view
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
              <span className="chip-nowrap inline-flex items-center gap-1 rounded-full bg-lx-positive-bg px-2 py-0.5 font-mono text-[11.5px] font-semibold text-lx-positive-ink tabular-nums-safe">
                <ShieldCheck className="h-3 w-3" />
                <span>근거 검증 {artifact.grounding_score.toFixed(0)}% ({artifact.verified_citations}건)</span>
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
