import React, { useState } from 'react';
import {
  ArrowUpRight,
  BookmarkCheck,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Eye,
  EyeOff,
  LayoutGrid,
  Lock,
  Square,
  Users,
} from 'lucide-react';
import { api, triggerTicketDownload } from '../../api';
import type { StudioArtifactDetail } from '../../types';

interface BaseViewerProps {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
}

/* ── 1. 수강생 워크북 (Cloze + Word Bank + Answer Key Toggle) ─────────────── */

interface WorkbookClozeItem {
  no: number;
  prompt_with_blank: string;
  answer: string;
  hint?: string;
  doc_id?: string;
  doc_title?: string;
  page_start?: number;
}

interface WorkbookSection {
  no: number;
  heading: string;
  block_type_label?: string;
  summary: string;
  cloze_items: WorkbookClozeItem[];
  note_prompt: string;
  doc_id?: string;
  doc_title?: string;
  page_start?: number;
}

export const LectureWorkbookViewer: React.FC<BaseViewerProps> = ({ artifact, onOpenViewer }) => {
  const p = artifact.payload || {};
  const [showAnswers, setShowAnswers] = useState(false);
  const [revealedNos, setRevealedNos] = useState<Record<number, boolean>>({});
  const [checkedChallenges, setCheckedChallenges] = useState<Record<number, boolean>>({});

  const wordBank = Array.isArray(p.word_bank) ? (p.word_bank as string[]) : [];
  const sections = Array.isArray(p.sections) ? (p.sections as WorkbookSection[]) : [];
  const challenges = Array.isArray(p.weekly_challenge) ? (p.weekly_challenge as string[]) : [];
  const answerKey = Array.isArray(p.answer_key)
    ? (p.answer_key as Array<{ no: number; answer: string; section: string }>)
    : [];
  const highlightsBox = Array.isArray(p.highlights_box)
    ? (p.highlights_box as Array<{ text: string; page_no: number; note?: string }>)
    : [];

  const toggleReveal = (no: number) => {
    setRevealedNos((prev) => ({ ...prev, [no]: !prev[no] }));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-xl border border-lx-border bg-lx-rail p-0.5 text-[12px]">
          <button
            type="button"
            onClick={() => setShowAnswers(false)}
            className={`lx-focus-ring rounded-lg px-3 py-1 font-semibold transition ${
              !showAnswers ? 'bg-lx-surface text-lx-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            수강생용 (빈칸)
          </button>
          <button
            type="button"
            onClick={() => setShowAnswers(true)}
            className={`lx-focus-ring rounded-lg px-3 py-1 font-semibold transition ${
              showAnswers ? 'bg-lx-accent text-lx-accent-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            강사용 (정답 표시)
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                `${api.studioArtifactExportUrl(artifact.id, 'pdf')}${showAnswers ? '?answers=1' : ''}`,
                `${artifact.title}${showAnswers ? '_정답지' : ''}.pdf`
              )
            }
            className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink hover:opacity-90"
          >
            <Download className="h-3.5 w-3.5" />
            <span>{showAnswers ? '정답지 PDF' : '워크북 A4 PDF'}</span>
          </button>
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                api.studioArtifactExportUrl(artifact.id, 'docx'),
                `${artifact.title}.docx`
              )
            }
            className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-lx-border-strong bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            <span>DOCX</span>
          </button>
        </div>
      </div>

      <article
        data-paper="a4"
        className="mx-auto max-w-[820px] space-y-6 rounded-2xl border border-lx-border bg-lx-surface p-6 shadow-[var(--lx-shadow-xs)] sm:p-8"
      >
        <header className="border-b-2 border-lx-accent pb-4">
          <div className="font-mono text-[11.5px] font-bold tracking-wider text-lx-accent">
            LEXIA · LECTURE WORKBOOK
          </div>
          <h2 className="mt-1 font-serif text-[21px] font-bold text-lx-ink">
            {String(p.workbook_title || artifact.title)}
          </h2>
          <p className="mt-1 text-[12.5px] text-lx-muted">
            {String(p.subtitle || '')}
            {p.scripture_banner ? ` · ${String(p.scripture_banner)}` : ''}
            {p.audience_label ? ` · ${String(p.audience_label)}` : ''}
          </p>
        </header>

        {wordBank.length > 0 && (
          <div className="rounded-xl border border-lx-accent-border bg-lx-accent-soft/50 px-4 py-3">
            <div className="text-[11.5px] font-bold text-lx-accent">핵심 단어 은행</div>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {wordBank.map((w, i) => (
                <span
                  key={`${w}_${i}`}
                  className="rounded-md border border-lx-border bg-lx-surface px-2.5 py-0.5 text-[12.5px] font-medium text-lx-ink"
                >
                  {w}
                </span>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-5">
          {sections.map((sec) => (
            <section key={sec.no} className="space-y-2.5">
              <div className="flex items-baseline justify-between gap-2 border-b border-lx-border pb-1.5">
                <h3 className="text-[15px] font-bold text-lx-ink">
                  {sec.no}. {sec.heading}
                </h3>
                {sec.doc_id && (
                  <button
                    type="button"
                    onClick={() => onOpenViewer(sec.doc_id!, sec.page_start || 1, sec.heading)}
                    className="inline-flex shrink-0 items-center gap-0.5 font-mono text-[11.5px] text-lx-accent hover:underline"
                  >
                    <span>p.{sec.page_start || 1}</span>
                    <ArrowUpRight className="h-3 w-3" />
                  </button>
                )}
              </div>
              <p className="text-[13px] leading-relaxed text-lx-ink-2">{sec.summary}</p>
              {sec.cloze_items.map((ci) => {
                const visible = showAnswers || Boolean(revealedNos[ci.no]);
                return (
                  <div
                    key={ci.no}
                    className="rounded-xl border-l-4 border-lx-accent bg-lx-rail px-3.5 py-2.5 text-[13px] leading-relaxed text-lx-ink"
                  >
                    <p>{ci.prompt_with_blank}</p>
                    <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[12px]">
                      <button
                        type="button"
                        onClick={() => toggleReveal(ci.no)}
                        className="inline-flex items-center gap-1 font-semibold text-lx-accent hover:underline"
                      >
                        {visible ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                        <span>{visible ? `정답: ${ci.answer}` : ci.hint || '정답 보기'}</span>
                      </button>
                    </div>
                  </div>
                );
              })}
              <div className="rounded-xl border border-dashed border-lx-border-strong bg-lx-rail/40 px-3.5 py-3 text-[12px] text-lx-faint">
                메모란: {sec.note_prompt}
              </div>
            </section>
          ))}
        </div>

        {highlightsBox.length > 0 && (
          <section className="rounded-xl border border-lx-border bg-lx-rail/70 p-4">
            <h3 className="text-[12.5px] font-bold text-lx-ink">강사 형광펜 핵심 발췌</h3>
            <ul className="mt-2 space-y-1.5 text-[12.5px] text-lx-ink-2">
              {highlightsBox.map((h, i) => (
                <li key={i} className="leading-relaxed">
                  “{h.text}” <span className="font-mono text-[11.5px] text-lx-muted">(p.{h.page_no})</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {challenges.length > 0 && (
          <section className="space-y-2 border-t border-lx-border pt-4">
            <h3 className="text-[14px] font-bold text-lx-ink">한 주간 적용 과제</h3>
            <ul className="space-y-1.5">
              {challenges.map((ch, idx) => {
                const done = Boolean(checkedChallenges[idx]);
                return (
                  <li key={idx}>
                    <button
                      type="button"
                      onClick={() => setCheckedChallenges((prev) => ({ ...prev, [idx]: !prev[idx] }))}
                      className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-[13px] transition hover:bg-lx-hover"
                    >
                      <span
                        className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                          done ? 'border-lx-accent bg-lx-accent text-lx-accent-ink' : 'border-lx-border-strong'
                        }`}
                      >
                        {done && <Check className="h-3 w-3" strokeWidth={2.8} />}
                      </span>
                      <span className={done ? 'text-lx-muted line-through' : 'text-lx-ink'}>{ch}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {showAnswers && answerKey.length > 0 && (
          <section className="rounded-xl border border-lx-accent-border bg-lx-accent-soft/40 p-4">
            <h3 className="text-[12.5px] font-bold text-lx-accent">강사용 정답지</h3>
            <div className="mt-2 flex flex-wrap gap-2 text-[12.5px] text-lx-ink">
              {answerKey.map((a) => (
                <span key={a.no} className="rounded bg-lx-surface px-2 py-0.5 font-medium">
                  ({a.no}) <strong>{a.answer}</strong>
                </span>
              ))}
            </div>
          </section>
        )}
      </article>
    </div>
  );
};

/* ── 2. 소그룹 나눔지 (5-Stage Cell/Small-Group Leader Guide) ─────────────── */

interface GroupQuestion {
  q: string;
  leader_tip: string;
  sample_answer?: string;
  evidence_ref?: string;
}

interface GroupStage {
  no: number;
  key: string;
  title: string;
  time_min: number;
  goal: string;
  questions: GroupQuestion[];
}

export const LectureSmallGroupViewer: React.FC<BaseViewerProps> = ({ artifact }) => {
  const p = artifact.payload || {};
  const [leaderMode, setLeaderMode] = useState(true);
  const stages = Array.isArray(p.stages) ? (p.stages as GroupStage[]) : [];
  const stems = Array.isArray(p.sentence_stems) ? (p.sentence_stems as string[]) : [];
  const checklist = Array.isArray(p.leader_checklist) ? (p.leader_checklist as string[]) : [];
  const totalMin = Number(p.duration_minutes || stages.reduce((acc, s) => acc + (s.time_min || 10), 0) || 60);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-xl border border-lx-border bg-lx-rail p-0.5 text-[12px]">
          <button
            type="button"
            onClick={() => setLeaderMode(false)}
            className={`lx-focus-ring rounded-lg px-3 py-1 font-semibold transition ${
              !leaderMode ? 'bg-lx-surface text-lx-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            나눔원용
          </button>
          <button
            type="button"
            onClick={() => setLeaderMode(true)}
            className={`lx-focus-ring rounded-lg px-3 py-1 font-semibold transition ${
              leaderMode ? 'bg-lx-accent text-lx-accent-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            리더 가이드 (팁 포함)
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                api.studioArtifactExportUrl(artifact.id, 'pdf'),
                `${artifact.title}.pdf`
              )
            }
            className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink hover:opacity-90"
          >
            <Download className="h-3.5 w-3.5" />
            <span>A4 PDF</span>
          </button>
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                api.studioArtifactExportUrl(artifact.id, 'docx'),
                `${artifact.title}.docx`
              )
            }
            className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-lx-border-strong bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            <span>DOCX</span>
          </button>
        </div>
      </div>

      <article
        data-paper="a4"
        className="mx-auto max-w-[820px] space-y-5 rounded-2xl border border-lx-border bg-lx-surface p-6 shadow-[var(--lx-shadow-xs)] sm:p-8"
      >
        <header className="border-b-2 border-lx-accent pb-4">
          <div className="flex items-center gap-1.5 font-mono text-[11.5px] font-bold tracking-wider text-lx-accent">
            <Users className="h-3.5 w-3.5" />
            <span>SMALL GROUP GUIDE · {totalMin}분</span>
          </div>
          <h2 className="mt-1 font-serif text-[21px] font-bold text-lx-ink">
            {String(p.guide_title || artifact.title)}
          </h2>
          {Boolean(p.theme_verse) && (
            <p className="mt-1 text-[12.5px] text-lx-muted">본문/근거: {String(p.theme_verse)}</p>
          )}
          {/* Time allocation visual bar */}
          <div className="mt-3 flex h-2.5 w-full overflow-hidden rounded-full bg-lx-rail">
            {stages.map((st, idx) => {
              const pct = Math.max(8, Math.round(((st.time_min || 10) / Math.max(1, totalMin)) * 100));
              const opacityCls = ['opacity-40', 'opacity-60', 'opacity-80', 'opacity-100', 'opacity-50'][idx % 5];
              return (
                <div
                  key={st.key}
                  style={{ width: `${pct}%` }}
                  title={`${st.title} (${st.time_min}분)`}
                  className={`h-full bg-lx-accent ${opacityCls} border-r border-lx-surface last:border-r-0`}
                />
              );
            })}
          </div>
        </header>

        <div className="space-y-4">
          {stages.map((st) => (
            <section key={st.key} className="rounded-xl border border-lx-border bg-lx-rail/45 p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[14.5px] font-bold text-lx-ink">
                  {st.no}. {st.title}
                </h3>
                <span className="rounded-full bg-lx-accent-soft px-2.5 py-0.5 font-mono text-[11.5px] font-semibold text-lx-accent">
                  {st.time_min}분
                </span>
              </div>
              <p className="mt-1 text-[12px] text-lx-muted">{st.goal}</p>
              <div className="mt-3 space-y-2.5">
                {st.questions.map((q, qi) => (
                  <div key={qi} className="rounded-lg border border-lx-border bg-lx-surface p-3">
                    <p className="text-[13px] font-semibold leading-relaxed text-lx-ink">
                      Q. {q.q}
                    </p>
                    {leaderMode && (q.leader_tip || q.sample_answer) && (
                      <div className="mt-2 space-y-1 border-t border-lx-border pt-2 text-[12px] text-lx-ink-2">
                        {q.leader_tip && (
                          <p>
                            <strong className="text-lx-accent">리더 팁:</strong> {q.leader_tip}
                          </p>
                        )}
                        {q.sample_answer && (
                          <p>
                            <strong className="text-lx-ink">예시 응답:</strong> {q.sample_answer}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>

        {stems.length > 0 && (
          <section className="rounded-xl border-l-4 border-lx-accent bg-lx-rail p-4">
            <h3 className="text-[12.5px] font-bold text-lx-accent">나눔 시작 문장 도우미</h3>
            <ul className="mt-1.5 space-y-1 text-[12.5px] text-lx-ink-2">
              {stems.map((s, i) => (
                <li key={i}>“{s}”</li>
              ))}
            </ul>
          </section>
        )}

        {leaderMode && checklist.length > 0 && (
          <section className="border-t border-lx-border pt-3">
            <h3 className="text-[12.5px] font-bold text-lx-ink">리더 사전 체크</h3>
            <ul className="mt-1.5 space-y-1 text-[12px] text-lx-muted">
              {checklist.map((c, i) => (
                <li key={i}>· {c}</li>
              ))}
            </ul>
          </section>
        )}
      </article>
    </div>
  );
};

/* ── 3. 큐카드 · 카드뉴스 (Dual Signature View) ────────────────────────────── */

interface CueSegment {
  order: number;
  block_type_label: string;
  title: string;
  minutes: number;
  time_range: string;
  key_line: string;
  transition_line: string;
  scripture?: string;
  cut_if_short?: boolean;
  doc_id?: string;
  page_start?: number;
}

interface SocialCardItem {
  card_no: number;
  kind: string;
  kicker: string;
  headline: string;
  body: string;
  footer: string;
  palette_id: string;
}

const SOCIAL_PALETTES: Record<string, { bg: string; fg: string; accent: string; label: string }> = {
  ivory_ink: { bg: '#f7f5f0', fg: '#181a1f', accent: '#163b5c', label: '아이보리' },
  navy_gold: { bg: '#0e223d', fg: '#f8f6f0', accent: '#d4a853', label: '네이비' },
  sage_linen: { bg: '#eef1ec', fg: '#1d2a24', accent: '#355c4b', label: '세이지' },
  burgundy_cream: { bg: '#2b191c', fg: '#f6efe4', accent: '#d9a97c', label: '버건디' },
};

export const LectureCueCardViewer: React.FC<BaseViewerProps> = ({ artifact, onOpenViewer }) => {
  const p = artifact.payload || {};
  const cc = (p.cue_card && typeof p.cue_card === 'object' ? p.cue_card : {}) as {
    total_minutes?: number;
    opening_hook?: string;
    closing_call?: string;
    segments?: CueSegment[];
    owner_private_hints?: Array<{ title: string; text: string }>;
  };
  const segments = Array.isArray(cc.segments) ? cc.segments : [];
  const privHints = Array.isArray(cc.owner_private_hints) ? cc.owner_private_hints : [];
  const socialCards = Array.isArray(p.social_cards) ? (p.social_cards as SocialCardItem[]) : [];
  const kakaoNotice = String(p.kakao_notice || '');

  const [tab, setTab] = useState<'cue' | 'social'>('cue');
  const [ratio, setRatio] = useState<'4/5' | '1/1'>('4/5');
  const [cardView, setCardView] = useState<'focus' | 'grid'>('focus');
  const [activeCard, setActiveCard] = useState(0);
  const [paletteOverride, setPaletteOverride] = useState<string>('');
  const [copiedKakao, setCopiedKakao] = useState(false);

  const handleCopyKakao = async () => {
    try {
      await navigator.clipboard.writeText(kakaoNotice);
      setCopiedKakao(true);
      setTimeout(() => setCopiedKakao(false), 1800);
    } catch {
      /* ignore */
    }
  };

  const renderCard = (card: SocialCardItem) => {
    const palKey = paletteOverride || card.palette_id || 'ivory_ink';
    const pal = SOCIAL_PALETTES[palKey] || SOCIAL_PALETTES.ivory_ink;
    return (
      <div
        key={card.card_no}
        style={{
          backgroundColor: pal.bg,
          color: pal.fg,
          aspectRatio: ratio === '4/5' ? '4 / 5' : '1 / 1',
        }}
        className="flex w-full flex-col justify-between rounded-2xl border border-black/10 p-6 shadow-md"
      >
        <div
          style={{ color: pal.accent }}
          className="text-[11.5px] font-bold tracking-widest uppercase"
        >
          {card.kicker}
        </div>
        <div className="my-auto py-4">
          <h4 className="font-serif text-[22px] font-bold leading-snug break-keep">
            {card.headline}
          </h4>
          <p className="mt-3 text-[13.5px] leading-relaxed opacity-90 break-keep">
            {card.body}
          </p>
        </div>
        <div
          style={{ borderColor: `${pal.fg}28` }}
          className="flex items-center justify-between border-t pt-3 text-[11.5px] opacity-70"
        >
          <span className="truncate">{card.footer}</span>
          <span className="font-mono">
            {card.card_no} / {socialCards.length}
          </span>
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-xl border border-lx-border bg-lx-rail p-0.5 text-[12px]">
          <button
            type="button"
            onClick={() => setTab('cue')}
            className={`lx-focus-ring inline-flex items-center gap-1.5 rounded-lg px-3 py-1 font-semibold transition ${
              tab === 'cue' ? 'bg-lx-surface text-lx-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            <BookmarkCheck className="h-3.5 w-3.5" />
            <span>강단 리허설 큐카드 (A5)</span>
          </button>
          <button
            type="button"
            onClick={() => setTab('social')}
            className={`lx-focus-ring inline-flex items-center gap-1.5 rounded-lg px-3 py-1 font-semibold transition ${
              tab === 'social' ? 'bg-lx-accent text-lx-accent-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            <Square className="h-3.5 w-3.5" />
            <span>카드뉴스 · 주보 ({socialCards.length}장)</span>
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          {tab === 'cue' ? (
            <button
              type="button"
              onClick={() =>
                void triggerTicketDownload(
                  api.studioArtifactExportUrl(artifact.id, 'pdf'),
                  `${artifact.title}_큐카드.pdf`
                )
              }
              className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink hover:opacity-90"
            >
              <Download className="h-3.5 w-3.5" />
              <span>A5 인쇄 PDF</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() =>
                void triggerTicketDownload(
                  api.studioArtifactExportUrl(artifact.id, 'html'),
                  `${artifact.title}_카드뉴스.html`
                )
              }
              className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink hover:opacity-90"
            >
              <Download className="h-3.5 w-3.5" />
              <span>카드뉴스 HTML</span>
            </button>
          )}
        </div>
      </div>

      {tab === 'cue' ? (
        <article
          data-paper="a4"
          className="mx-auto max-w-[640px] space-y-4 rounded-2xl border border-lx-border bg-lx-surface p-6 shadow-[var(--lx-shadow-xs)]"
        >
          <div className="border-b-2 border-lx-accent pb-3">
            <div className="font-mono text-[11.5px] font-bold text-lx-accent">
              PODIUM CUE CARD · 총 {cc.total_minutes || 50}분
            </div>
            <h3 className="mt-1 font-serif text-[18px] font-bold text-lx-ink">{artifact.title}</h3>
          </div>

          {cc.opening_hook && (
            <div className="rounded-xl border-l-4 border-lx-accent bg-lx-rail px-3.5 py-2.5 text-[12.5px] text-lx-ink">
              <strong className="text-lx-accent">도입: </strong>
              {cc.opening_hook}
            </div>
          )}

          <div className="divide-y divide-lx-border">
            {segments.map((seg) => (
              <div key={seg.order} className="flex gap-3 py-3">
                <div className="w-[82px] shrink-0 font-mono text-[11.5px] font-bold text-lx-accent">
                  {seg.time_range}
                  <div className="mt-0.5 text-[11.5px] font-normal text-lx-muted">{seg.minutes}분</div>
                </div>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[13.5px] font-bold text-lx-ink">{seg.title}</span>
                    {seg.cut_if_short && (
                      <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11.5px] font-semibold text-amber-700">
                        축약 가능
                      </span>
                    )}
                    {seg.doc_id && (
                      <button
                        type="button"
                        onClick={() => onOpenViewer(seg.doc_id!, seg.page_start || 1, seg.title)}
                        className="ml-auto inline-flex items-center gap-0.5 font-mono text-[11.5px] text-lx-accent hover:underline"
                      >
                        <span>p.{seg.page_start || 1}</span>
                        <ArrowUpRight className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                  <p className="text-[12.5px] leading-relaxed text-lx-ink-2">{seg.key_line}</p>
                  <p className="text-[11.5px] text-lx-muted">전환 → {seg.transition_line}</p>
                </div>
              </div>
            ))}
          </div>

          {cc.closing_call && (
            <div className="rounded-xl border-l-4 border-lx-accent bg-lx-rail px-3.5 py-2.5 text-[12.5px] text-lx-ink">
              <strong className="text-lx-accent">마무리: </strong>
              {cc.closing_call}
            </div>
          )}

          {privHints.length > 0 && (
            <div className="rounded-xl border border-dashed border-amber-600/50 bg-amber-500/10 p-3.5 text-[12px] text-lx-ink">
              <div className="flex items-center gap-1.5 font-bold text-amber-800">
                <Lock className="h-3.5 w-3.5" />
                <span>강사 전용 메모 (비공개 · 카드뉴스 미포함)</span>
              </div>
              <ul className="mt-1.5 space-y-1 text-lx-ink-2">
                {privHints.map((h, i) => (
                  <li key={i}>
                    <strong>{h.title}:</strong> {h.text}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </article>
      ) : (
        <div className="space-y-4">
          {/* Social Controls */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {Object.entries(SOCIAL_PALETTES).map(([pid, pal]) => {
                const active = paletteOverride === pid;
                return (
                  <button
                    key={pid}
                    type="button"
                    onClick={() => setPaletteOverride(active ? '' : pid)}
                    className={`lx-focus-ring inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11.5px] font-medium transition ${
                      active ? 'border-lx-accent bg-lx-accent-soft text-lx-accent' : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:bg-lx-hover'
                    }`}
                  >
                    <span
                      style={{ backgroundColor: pal.bg, borderColor: pal.accent }}
                      className="h-3 w-3 rounded-full border"
                    />
                    <span>{pal.label}</span>
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setRatio((r) => (r === '4/5' ? '1/1' : '4/5'))}
                className="lx-focus-ring rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1 font-mono text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                {ratio === '4/5' ? '4:5' : '1:1'}
              </button>
              <button
                type="button"
                onClick={() => setCardView((v) => (v === 'focus' ? 'grid' : 'focus'))}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                <LayoutGrid className="h-3.5 w-3.5" />
                <span>{cardView === 'focus' ? '전체' : '1장'}</span>
              </button>
            </div>
          </div>

          {cardView === 'focus' && socialCards.length > 0 ? (
            <div className="mx-auto max-w-[380px] space-y-3">
              {renderCard(socialCards[Math.min(activeCard, socialCards.length - 1)])}
              <div className="flex items-center justify-between">
                <button
                  type="button"
                  disabled={activeCard <= 0}
                  onClick={() => setActiveCard((i) => Math.max(0, i - 1))}
                  className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink disabled:opacity-40"
                >
                  <ChevronLeft className="h-4 w-4" /> 이전
                </button>
                <span className="font-mono text-[12px] text-lx-muted">
                  {activeCard + 1} / {socialCards.length}
                </span>
                <button
                  type="button"
                  disabled={activeCard >= socialCards.length - 1}
                  onClick={() => setActiveCard((i) => Math.min(socialCards.length - 1, i + 1))}
                  className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink disabled:opacity-40"
                >
                  다음 <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {socialCards.map((c) => renderCard(c))}
            </div>
          )}

          {kakaoNotice && (
            <section className="rounded-2xl border border-lx-border bg-lx-rail p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12.5px] font-bold text-lx-ink">주보 · 카톡 안내문 (즉시 복사)</span>
                <button
                  type="button"
                  onClick={() => void handleCopyKakao()}
                  className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border-strong bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                >
                  {copiedKakao ? <Check className="h-3.5 w-3.5 text-lx-accent" /> : <Copy className="h-3.5 w-3.5" />}
                  <span>{copiedKakao ? '복사됨' : '복사'}</span>
                </button>
              </div>
              <pre className="mt-2 whitespace-pre-wrap font-sans text-[12.5px] leading-relaxed text-lx-ink-2">
                {kakaoNotice}
              </pre>
            </section>
          )}
        </div>
      )}
    </div>
  );
};
