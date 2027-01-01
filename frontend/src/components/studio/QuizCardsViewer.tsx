import React, { useEffect, useState } from 'react';
import { Check, Download, RotateCw } from 'lucide-react';
import type { StudioArtifactDetail } from '../../types';

export interface QuizItem {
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

interface Props {
  artifact: StudioArtifactDetail;
  renderCitationButton: (docId: string, docTitle: string, pageStart: number, excerpt?: string) => React.ReactNode;
  onExportHtml: () => void;
}

export const QuizCardsViewer: React.FC<Props> = ({ artifact, renderCitationButton, onExportHtml }) => {
  const p = (artifact.payload || {}) as Record<string, unknown>;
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
  const [quizAnswers, setQuizAnswers] = useState<Record<string, number>>({});
  const [quizTab, setQuizTab] = useState<'cards' | 'mc'>(() => (cards.length === 0 && quiz.length > 0 ? 'mc' : 'cards'));
  const [cardViewMode, setCardViewMode] = useState<'focus' | 'grid'>('focus');
  const [activeCardIdx, setActiveCardIdx] = useState(0);
  const [flippedCardIds, setFlippedCardIds] = useState<Record<string, boolean>>({});
  const [cardMarks, setCardMarks] = useState<Record<string, 'ok' | 'retry'>>({});

  useEffect(() => {
    setQuizAnswers({});
    setQuizTab(cards.length === 0 && quiz.length > 0 ? 'mc' : 'cards');
    setCardViewMode('focus');
    setActiveCardIdx(0);
    setFlippedCardIds({});
    setCardMarks({});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [artifact.id]);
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
              if (e.target !== e.currentTarget) return;
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                toggleFlip(c.id);
              }
            }}
            className={`lx-flip-scene lx-focus-ring w-full cursor-pointer rounded-2xl ${tall ? 'h-[360px] max-w-[540px]' : 'h-[310px]'}`}
          >
            <div className={`lx-flip-card ${flipped ? 'is-flipped' : ''}`}>
              {/* Front: News Card Question */}
              <div
                aria-hidden={flipped}
                className="lx-flip-face flex flex-col justify-between rounded-2xl border border-lx-border border-t-[5px] border-t-lx-accent bg-lx-surface p-5 shadow-md"
              >
                <div className="min-h-0 flex-1 overflow-y-auto">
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
              <div
                aria-hidden={!flipped}
                className="lx-flip-face lx-flip-back flex flex-col justify-between rounded-2xl border border-lx-accent-border border-t-[5px] border-t-lx-scripture-rule bg-lx-rail p-5 shadow-md"
              >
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
                    tabIndex={flipped ? 0 : -1}
                    onClick={() => {
                      setCardMarks((prev) => ({ ...prev, [c.id]: 'ok' }));
                      if (cardViewMode === 'focus' && activeCardIdx < cards.length - 1) {
                        setActiveCardIdx((i) => i + 1);
                      }
                    }}
                    className={`lx-focus-ring flex-1 rounded-lg px-2.5 py-1.5 text-[12px] font-bold transition ${
                      mark === 'ok'
                        ? 'bg-lx-positive-ink text-lx-surface'
                        : 'bg-lx-positive-bg text-lx-positive-ink hover:opacity-85'
                    }`}
                  >
                    알고 있었어요
                  </button>
                  <button
                    type="button"
                    tabIndex={flipped ? 0 : -1}
                    onClick={() => {
                      setCardMarks((prev) => ({ ...prev, [c.id]: 'retry' }));
                      if (cardViewMode === 'focus' && activeCardIdx < cards.length - 1) {
                        setActiveCardIdx((i) => i + 1);
                      }
                    }}
                    className={`lx-focus-ring flex-1 rounded-lg px-2.5 py-1.5 text-[12px] font-bold transition ${
                      mark === 'retry'
                        ? 'bg-lx-danger-ink text-lx-surface'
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
                onClick={onExportHtml}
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
};
