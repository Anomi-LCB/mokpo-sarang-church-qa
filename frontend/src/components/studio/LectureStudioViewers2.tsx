import React, { useMemo, useState } from 'react';
import {
  ArrowUpRight,
  BookMarked,
  CalendarHeart,
  Check,
  Copy,
  Download,
  MessageSquareQuote,
  Music,
  Plus,
  Search,
  ShieldQuestion,
} from 'lucide-react';
import { api, triggerTicketDownload } from '../../api';
import type { StudioArtifactDetail } from '../../types';

interface BaseProps {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
}

/* ── 1. 5일 묵상집 (월~금 QT + 일별 카톡 발송 복사) ──────────────────────── */

interface DevotionalDay {
  day_no: number;
  weekday: string;
  arc_label: string;
  theme: string;
  scripture_ref: string;
  focus_quote: string;
  meditation: string;
  reflection_q: string;
  one_line_prayer: string;
  kakao_daily_text: string;
  doc_id?: string;
  page_start?: number;
}

export const LectureDevotionalViewer: React.FC<BaseProps> = ({ artifact, onOpenViewer }) => {
  const p = artifact.payload || {};
  const days = Array.isArray(p.days) ? (p.days as DevotionalDay[]) : [];
  const [selectedDay, setSelectedDay] = useState<number>(0); // 0 = all, 1..5 = single day
  const [copiedDay, setCopiedDay] = useState<number | null>(null);

  const visibleDays = selectedDay === 0 ? days : days.filter((d) => d.day_no === selectedDay);

  const copyDaily = async (d: DevotionalDay) => {
    try {
      await navigator.clipboard.writeText(d.kakao_daily_text);
      setCopiedDay(d.day_no);
      setTimeout(() => setCopiedDay(null), 1800);
    } catch {
      /* ignore */
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex flex-wrap rounded-xl border border-lx-border bg-lx-rail p-0.5 text-[12px]">
          <button
            type="button"
            onClick={() => setSelectedDay(0)}
            className={`lx-focus-ring rounded-lg px-2.5 py-1 font-semibold transition ${
              selectedDay === 0 ? 'bg-lx-surface text-lx-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            전체 5일
          </button>
          {days.map((d) => (
            <button
              key={d.day_no}
              type="button"
              onClick={() => setSelectedDay(d.day_no)}
              className={`lx-focus-ring rounded-lg px-2.5 py-1 font-semibold transition ${
                selectedDay === d.day_no ? 'bg-lx-accent text-lx-accent-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted hover:text-lx-ink'
              }`}
            >
              {d.weekday}
            </button>
          ))}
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
            <span>A4 소책자 PDF</span>
          </button>
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                api.studioArtifactExportUrl(artifact.id, 'docx'),
                `${artifact.title}.docx`
              )
            }
            className="lx-focus-ring rounded-lg border border-lx-border-strong bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            DOCX
          </button>
        </div>
      </div>

      <article
        data-paper="a4"
        className="mx-auto max-w-[820px] space-y-4 rounded-2xl border border-lx-border bg-lx-surface p-6 shadow-[var(--lx-shadow-xs)] sm:p-8"
      >
        <header className="border-b-2 border-lx-accent pb-3.5">
          <div className="flex items-center gap-1.5 font-mono text-[11.5px] font-bold tracking-wider text-lx-accent">
            <CalendarHeart className="h-3.5 w-3.5" />
            <span>5-DAY DEVOTIONAL · 월~금 묵상</span>
          </div>
          <h2 className="mt-1 font-serif text-[20px] font-bold text-lx-ink">
            {String(p.guide_title || artifact.title)}
          </h2>
          {Boolean(p.theme_summary) && (
            <p className="mt-1 text-[12.5px] text-lx-muted">{String(p.theme_summary)}</p>
          )}
        </header>

        <div className="space-y-4">
          {visibleDays.map((d) => (
            <section
              key={d.day_no}
              className="space-y-2.5 rounded-xl border border-lx-border border-l-4 border-l-lx-accent bg-lx-rail/45 p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="rounded-md bg-lx-accent-soft px-2 py-0.5 font-mono text-[11.5px] font-bold text-lx-accent">
                    {d.weekday}요일 · {d.arc_label}
                  </span>
                  <h3 className="mt-1.5 text-[15px] font-bold text-lx-ink">{d.theme}</h3>
                </div>
                <div className="flex items-center gap-1.5">
                  {d.doc_id && (
                    <button
                      type="button"
                      onClick={() => onOpenViewer(d.doc_id!, d.page_start || 1, d.theme)}
                      className="inline-flex items-center gap-0.5 font-mono text-[11.5px] text-lx-accent hover:underline"
                    >
                      <span>p.{d.page_start || 1}</span>
                      <ArrowUpRight className="h-3 w-3" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void copyDaily(d)}
                    className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border-strong bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                  >
                    {copiedDay === d.day_no ? <Check className="h-3 w-3 text-lx-accent" /> : <Copy className="h-3 w-3" />}
                    <span>{copiedDay === d.day_no ? '복사됨' : '카톡 복사'}</span>
                  </button>
                </div>
              </div>

              <blockquote className="rounded-lg bg-lx-surface px-3.5 py-2.5 text-[13px] italic leading-relaxed text-lx-ink">
                “{d.focus_quote}”
                <span className="ml-2 not-italic font-mono text-[11.5px] text-lx-muted">
                  ({d.scripture_ref})
                </span>
              </blockquote>

              <p className="text-[13px] leading-relaxed text-lx-ink-2">{d.meditation}</p>

              <div className="space-y-1.5 rounded-lg border border-lx-border bg-lx-surface px-3.5 py-2.5 text-[12.5px]">
                <p className="text-lx-ink">
                  <strong className="text-lx-accent">묵상 질문:</strong> {d.reflection_q}
                </p>
                <p className="text-lx-ink-2">
                  <strong className="text-lx-ink">한 줄 기도:</strong> {d.one_line_prayer}
                </p>
              </div>
            </section>
          ))}
        </div>
      </article>
    </div>
  );
};

/* ── 2. 예화 · 비유집 (원클릭 강의안 삽입 지원) ───────────────────────────── */

interface IllustrationItem {
  no: number;
  target_block_title: string;
  category: string;
  title: string;
  opening_hook: string;
  story: string;
  bridge_to_message: string;
  caution_note?: string;
  doc_id?: string;
  page_start?: number;
}

export const LectureIllustrationViewer: React.FC<
  BaseProps & { onInsertIllustrationBlock?: (title: string, body: string) => void }
> = ({ artifact, onOpenViewer, onInsertIllustrationBlock }) => {
  const p = artifact.payload || {};
  const items = Array.isArray(p.items) ? (p.items as IllustrationItem[]) : [];
  const [catFilter, setCatFilter] = useState<string>('전체');
  const [copiedNo, setCopiedNo] = useState<number | null>(null);
  const [insertedNo, setInsertedNo] = useState<number | null>(null);

  const cats = useMemo(
    () => ['전체', ...Array.from(new Set(items.map((it) => it.category).filter(Boolean)))],
    [items]
  );
  const filtered = catFilter === '전체' ? items : items.filter((it) => it.category === catFilter);

  const copyItem = async (it: IllustrationItem) => {
    const txt = `[${it.category}] ${it.target_block_title}\n도입: ${it.opening_hook}\n${it.story}\n연결: ${it.bridge_to_message}`;
    try {
      await navigator.clipboard.writeText(txt);
      setCopiedNo(it.no);
      setTimeout(() => setCopiedNo(null), 1600);
    } catch {
      /* ignore */
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {cats.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setCatFilter(c)}
              className={`lx-focus-ring rounded-full border px-3 py-1 text-[11.5px] font-semibold transition ${
                catFilter === c
                  ? 'border-lx-accent bg-lx-accent text-lx-accent-ink'
                  : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:bg-lx-hover'
              }`}
            >
              {c}
            </button>
          ))}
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
            className="lx-focus-ring rounded-lg border border-lx-border-strong bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            DOCX
          </button>
        </div>
      </div>

      <div className="mx-auto max-w-[820px] space-y-3.5">
        {filtered.map((it) => (
          <article
            key={it.no}
            data-paper="a4"
            className="space-y-2.5 rounded-2xl border border-lx-border bg-lx-surface p-5 shadow-[var(--lx-shadow-xs)]"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <span className="inline-flex items-center gap-1 rounded-md bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                  <MessageSquareQuote className="h-3 w-3" />
                  <span>{it.category}</span>
                </span>
                <h3 className="mt-1 text-[15px] font-bold text-lx-ink">{it.target_block_title}</h3>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {it.doc_id && (
                  <button
                    type="button"
                    onClick={() => onOpenViewer(it.doc_id!, it.page_start || 1, it.target_block_title)}
                    className="inline-flex items-center gap-0.5 font-mono text-[11.5px] text-lx-accent hover:underline"
                  >
                    <span>p.{it.page_start || 1}</span>
                    <ArrowUpRight className="h-3 w-3" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void copyItem(it)}
                  className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-rail px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                >
                  {copiedNo === it.no ? <Check className="h-3 w-3 text-lx-accent" /> : <Copy className="h-3 w-3" />}
                  <span>{copiedNo === it.no ? '복사됨' : '복사'}</span>
                </button>
                {onInsertIllustrationBlock && (
                  <button
                    type="button"
                    onClick={() => {
                      onInsertIllustrationBlock(
                        it.title,
                        `${it.opening_hook}\n\n${it.story}\n\n${it.bridge_to_message}`
                      );
                      setInsertedNo(it.no);
                      setTimeout(() => setInsertedNo(null), 1800);
                    }}
                    className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90"
                  >
                    {insertedNo === it.no ? <Check className="h-3 w-3" /> : <Plus className="h-3 w-3" />}
                    <span>{insertedNo === it.no ? '삽입됨' : '강의안에 삽입'}</span>
                  </button>
                )}
              </div>
            </div>

            <div className="rounded-lg border-l-4 border-lx-accent bg-lx-rail px-3.5 py-2 text-[12.5px] text-lx-ink">
              <strong className="text-lx-accent">도입 훅:</strong> {it.opening_hook}
            </div>
            <p className="text-[13px] leading-relaxed text-lx-ink-2">{it.story}</p>
            <div className="rounded-lg bg-lx-accent-soft/45 px-3.5 py-2 text-[12.5px] text-lx-ink">
              <strong className="text-lx-accent">메시지 연결:</strong> {it.bridge_to_message}
            </div>
            {it.caution_note && (
              <p className="text-[11.5px] text-lx-muted">유의: {it.caution_note}</p>
            )}
          </article>
        ))}
      </div>
    </div>
  );
};

/* ── 3. 예상 Q&A · 반론 대비 (30초 / 심화 답변 토글) ──────────────────────── */

interface QaPrepItem {
  no: number;
  difficulty: string;
  category: string;
  question: string;
  why_they_ask: string;
  short_answer_30s: string;
  deep_answer: string;
  evidence_quote?: string;
  doc_id?: string;
  doc_title?: string;
  page_start?: number;
}

export const LectureQaPrepViewer: React.FC<BaseProps> = ({ artifact, onOpenViewer }) => {
  const p = artifact.payload || {};
  const items = Array.isArray(p.items) ? (p.items as QaPrepItem[]) : [];
  const [diffFilter, setDiffFilter] = useState<string>('전체');
  const [depth, setDepth] = useState<'short' | 'deep'>('short');

  const filtered = diffFilter === '전체' ? items : items.filter((it) => it.difficulty === diffFilter);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap gap-1">
            {['전체', '기초', '심화', '반론'].map((df) => (
              <button
                key={df}
                type="button"
                onClick={() => setDiffFilter(df)}
                className={`lx-focus-ring rounded-full border px-2.5 py-1 text-[11.5px] font-semibold transition ${
                  diffFilter === df
                    ? 'border-lx-accent bg-lx-accent text-lx-accent-ink'
                    : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:bg-lx-hover'
                }`}
              >
                {df}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded-xl border border-lx-border bg-lx-rail p-0.5 text-[11.5px]">
            <button
              type="button"
              onClick={() => setDepth('short')}
              className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                depth === 'short' ? 'bg-lx-surface text-lx-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted'
              }`}
            >
              30초 즉답
            </button>
            <button
              type="button"
              onClick={() => setDepth('deep')}
              className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                depth === 'deep' ? 'bg-lx-accent text-lx-accent-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted'
              }`}
            >
              심화 근거
            </button>
          </div>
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
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink hover:opacity-90"
          >
            <Download className="h-3.5 w-3.5" />
            <span>PDF</span>
          </button>
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                api.studioArtifactExportUrl(artifact.id, 'xlsx'),
                `${artifact.title}.xlsx`
              )
            }
            className="lx-focus-ring rounded-lg border border-lx-border-strong bg-lx-surface px-2.5 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            XLSX
          </button>
        </div>
      </div>

      <div className="mx-auto max-w-[820px] space-y-3">
        {filtered.map((it) => (
          <article
            key={it.no}
            data-paper="a4"
            className="space-y-2 rounded-2xl border border-lx-border bg-lx-surface p-5 shadow-[var(--lx-shadow-xs)]"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <span className="inline-flex items-center gap-1 rounded-md bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-bold text-lx-accent">
                  <ShieldQuestion className="h-3 w-3" />
                  <span>{it.difficulty}</span>
                </span>
                <span className="rounded-md bg-lx-rail px-2 py-0.5 text-[11.5px] font-medium text-lx-muted">
                  {it.category}
                </span>
              </div>
              {it.doc_id && (
                <button
                  type="button"
                  onClick={() => onOpenViewer(it.doc_id!, it.page_start || 1, it.question)}
                  className="inline-flex items-center gap-0.5 font-mono text-[11.5px] text-lx-accent hover:underline"
                >
                  <span>{it.doc_title || '원문'} p.{it.page_start || 1}</span>
                  <ArrowUpRight className="h-3 w-3" />
                </button>
              )}
            </div>
            <h3 className="text-[14.5px] font-bold leading-snug text-lx-ink">
              Q{it.no}. {it.question}
            </h3>
            <p className="text-[12px] text-lx-muted">질문 의도: {it.why_they_ask}</p>
            <div className="rounded-xl border-l-4 border-lx-accent bg-lx-rail px-4 py-3 text-[13px] leading-relaxed text-lx-ink">
              <strong className="text-lx-accent">
                {depth === 'short' ? '30초 핵심 답변: ' : '심화 근거 답변: '}
              </strong>
              {depth === 'short' ? it.short_answer_30s : it.deep_answer}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
};

/* ── 4. 배경 · 용어 해설 (검색 + 시대 배경 박스) ──────────────────────────── */

interface GlossaryTerm {
  no: number;
  term: string;
  category: string;
  plain_meaning: string;
  in_this_lecture: string;
  common_pitfall: string;
  related_verse?: string;
  doc_id?: string;
  doc_title?: string;
  page_start?: number;
}

export const LectureGlossaryViewer: React.FC<BaseProps> = ({ artifact, onOpenViewer }) => {
  const p = artifact.payload || {};
  const contexts = Array.isArray(p.historical_context) ? (p.historical_context as string[]) : [];
  const terms = Array.isArray(p.terms) ? (p.terms as GlossaryTerm[]) : [];
  const [q, setQ] = useState('');

  const filtered = terms.filter((t) => {
    const kw = q.trim().toLowerCase();
    if (!kw) return true;
    return `${t.term} ${t.category} ${t.plain_meaning} ${t.in_this_lecture}`.toLowerCase().includes(kw);
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="relative flex-1 min-w-[180px] max-w-[320px]">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-lx-faint" />
          <input
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="용어·개념 검색..."
            className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-surface py-1.5 pl-8 pr-2.5 text-[12px] text-lx-ink placeholder:text-lx-faint"
          />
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
            className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink hover:opacity-90"
          >
            <Download className="h-3.5 w-3.5" />
            <span>PDF</span>
          </button>
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                api.studioArtifactExportUrl(artifact.id, 'xlsx'),
                `${artifact.title}.xlsx`
              )
            }
            className="lx-focus-ring rounded-lg border border-lx-border-strong bg-lx-surface px-2.5 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            XLSX
          </button>
        </div>
      </div>

      <article
        data-paper="a4"
        className="mx-auto max-w-[820px] space-y-4 rounded-2xl border border-lx-border bg-lx-surface p-6 shadow-[var(--lx-shadow-xs)]"
      >
        <header className="border-b-2 border-lx-accent pb-3">
          <div className="flex items-center gap-1.5 font-mono text-[11.5px] font-bold text-lx-accent">
            <BookMarked className="h-3.5 w-3.5" />
            <span>CONTEXT & GLOSSARY</span>
          </div>
          <h2 className="mt-1 font-serif text-[20px] font-bold text-lx-ink">
            {String(p.guide_title || artifact.title)}
          </h2>
        </header>

        {contexts.length > 0 && (
          <section className="rounded-xl border border-lx-accent-border bg-lx-accent-soft/45 p-4">
            <h3 className="text-[12.5px] font-bold text-lx-accent">시대 · 문맥 배경</h3>
            <ul className="mt-1.5 space-y-1 text-[12.5px] text-lx-ink">
              {contexts.map((hc, i) => (
                <li key={i}>· {hc}</li>
              ))}
            </ul>
          </section>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {filtered.map((t) => (
            <section
              key={t.no}
              className="flex flex-col justify-between space-y-2 rounded-xl border border-lx-border bg-lx-rail/45 p-4"
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-[14.5px] font-bold text-lx-ink">{t.term}</h3>
                  <span className="shrink-0 rounded-md bg-lx-surface px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                    {t.category}
                  </span>
                </div>
                <p className="text-[12.5px] font-medium leading-relaxed text-lx-ink">{t.plain_meaning}</p>
                <p className="text-[12px] leading-relaxed text-lx-ink-2">{t.in_this_lecture}</p>
              </div>
              <div className="space-y-1 border-t border-lx-border pt-2 text-[11.5px]">
                <p className="text-lx-muted">
                  <strong className="text-lx-ink">오해 주의:</strong> {t.common_pitfall}
                </p>
                {t.doc_id && (
                  <button
                    type="button"
                    onClick={() => onOpenViewer(t.doc_id!, t.page_start || 1, t.term)}
                    className="inline-flex items-center gap-0.5 font-mono text-[11.5px] text-lx-accent hover:underline"
                  >
                    <span>p.{t.page_start || 1}{t.related_verse ? ` · ${t.related_verse}` : ''}</span>
                    <ArrowUpRight className="h-3 w-3" />
                  </button>
                )}
              </div>
            </section>
          ))}
        </div>
      </article>
    </div>
  );
};

/* ── 5. 찬양 · 예배 순서지 (순서표 + 선곡 + 기도문 복사) ──────────────────── */

export const LectureLiturgyViewer: React.FC<BaseProps> = ({ artifact }) => {
  const p = artifact.payload || {};
  const hymns = Array.isArray(p.hymns)
    ? (p.hymns as Array<{ slot: string; title: string; style: string; reason: string; key_lyric_focus: string }>)
    : [];
  const orders = Array.isArray(p.order_of_service)
    ? (p.order_of_service as Array<{ order: number; item: string; minutes: number; note: string }>)
    : [];
  const responsive = Array.isArray(p.responsive_reading)
    ? (p.responsive_reading as Array<{ leader: string; people: string }>)
    : [];
  const prayer = String(p.opening_prayer || '');
  const benediction = String(p.benediction_call || '');
  const [copiedPrayer, setCopiedPrayer] = useState(false);

  const copyPrayer = async () => {
    try {
      await navigator.clipboard.writeText(prayer);
      setCopiedPrayer(true);
      setTimeout(() => setCopiedPrayer(false), 1800);
    } catch {
      /* ignore */
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-lx-accent">
          <Music className="h-4 w-4" />
          <span>{String(p.worship_arc || '예배 · 집회 통합 순서지')}</span>
        </span>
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
            <span>A4 순서지 PDF</span>
          </button>
          <button
            type="button"
            onClick={() =>
              void triggerTicketDownload(
                api.studioArtifactExportUrl(artifact.id, 'docx'),
                `${artifact.title}.docx`
              )
            }
            className="lx-focus-ring rounded-lg border border-lx-border-strong bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
          >
            DOCX
          </button>
        </div>
      </div>

      <article
        data-paper="a4"
        className="mx-auto max-w-[820px] space-y-5 rounded-2xl border border-lx-border bg-lx-surface p-6 shadow-[var(--lx-shadow-xs)] sm:p-8"
      >
        <header className="border-b-2 border-lx-accent pb-3.5">
          <div className="font-mono text-[11.5px] font-bold tracking-wider text-lx-accent">
            LEXIA · WORSHIP & LITURGY ORDER
          </div>
          <h2 className="mt-1 font-serif text-[20px] font-bold text-lx-ink">
            {String(p.guide_title || artifact.title)}
          </h2>
          {Boolean(p.theme_verse) && (
            <p className="mt-1 text-[12.5px] text-lx-muted">중심 본문: {String(p.theme_verse)}</p>
          )}
        </header>

        {orders.length > 0 && (
          <section>
            <h3 className="mb-2 text-[14px] font-bold text-lx-ink">진행 순서</h3>
            <div className="divide-y divide-lx-border rounded-xl border border-lx-border">
              {orders.map((o) => (
                <div key={o.order} className="flex items-center justify-between gap-3 px-4 py-2.5 text-[13px]">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="font-mono text-[11.5px] font-bold text-lx-accent">{o.order}.</span>
                    <span className="font-semibold text-lx-ink">{o.item}</span>
                    <span className="truncate text-[12px] text-lx-muted">{o.note}</span>
                  </div>
                  <span className="shrink-0 font-mono text-[11.5px] font-semibold text-lx-ink-2">
                    {o.minutes}분
                  </span>
                </div>
              ))}
            </div>
          </section>
        )}

        {hymns.length > 0 && (
          <section>
            <h3 className="mb-2 text-[14px] font-bold text-lx-ink">본문 맞춤 찬양 선곡</h3>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {hymns.map((h, i) => (
                <div key={i} className="rounded-xl border border-lx-border bg-lx-rail/45 p-3.5">
                  <div className="flex items-center justify-between gap-2 text-[11.5px]">
                    <span className="font-bold text-lx-accent">{h.slot}</span>
                    <span className="rounded bg-lx-surface px-1.5 py-0.5 text-lx-muted">{h.style}</span>
                  </div>
                  <div className="mt-1 text-[14px] font-bold text-lx-ink">{h.title}</div>
                  <p className="mt-1 text-[12px] text-lx-ink-2">{h.reason}</p>
                  <p className="mt-1 text-[11.5px] text-lx-muted">강조: {h.key_lyric_focus}</p>
                </div>
              ))}
            </div>
          </section>
        )}

        {prayer && (
          <section className="rounded-xl border border-lx-border bg-lx-rail p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13px] font-bold text-lx-ink">대표기도 초안</h3>
              <button
                type="button"
                onClick={() => void copyPrayer()}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border-strong bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                {copiedPrayer ? <Check className="h-3 w-3 text-lx-accent" /> : <Copy className="h-3 w-3" />}
                <span>{copiedPrayer ? '복사됨' : '복사'}</span>
              </button>
            </div>
            <p className="mt-2 text-[13px] leading-relaxed text-lx-ink-2">{prayer}</p>
          </section>
        )}

        {responsive.length > 0 && (
          <section className="space-y-2">
            <h3 className="text-[13.5px] font-bold text-lx-ink">함께 고백하는 교독</h3>
            <div className="space-y-2 rounded-xl border border-lx-border bg-lx-rail/40 p-4 text-[12.5px]">
              {responsive.map((r, i) => (
                <div key={i} className="space-y-0.5">
                  <p className="text-lx-ink-2">
                    <strong className="text-lx-ink">인도자:</strong> {r.leader}
                  </p>
                  <p className="font-semibold text-lx-accent">회중: {r.people}</p>
                </div>
              ))}
            </div>
          </section>
        )}

        {benediction && (
          <section className="rounded-xl border-l-4 border-lx-accent bg-lx-accent-soft/40 px-4 py-3 text-[13px] font-medium text-lx-ink">
            <strong className="text-lx-accent">파송 권면: </strong>
            {benediction}
          </section>
        )}
      </article>
    </div>
  );
};
