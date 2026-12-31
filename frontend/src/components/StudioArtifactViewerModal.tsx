import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpRight,
  BookOpen,
  Check,
  Copy,
  Download,
  Eye,
  Printer,
  ShieldCheck,
  X,
} from 'lucide-react';
import { copyTextSafe, triggerTicketDownload } from '../api';
import { AudioOverviewViewer } from './studio/AudioOverviewViewer';
import { GovernanceBriefViewer } from './studio/GovernanceBriefViewer';
import {
  LectureCueCardViewer,
  LectureSmallGroupViewer,
  LectureWorkbookViewer,
} from './studio/LectureStudioViewers';
import {
  LectureDevotionalViewer,
  LectureGlossaryViewer,
  LectureIllustrationViewer,
  LectureLiturgyViewer,
  LectureQaPrepViewer,
} from './studio/LectureStudioViewers2';
import { MatrixViewer, TimelineViewer } from './studio/MatrixTimelineViewers';
import { MindMapCanvas } from './studio/MindMapCanvas';
import { QuizCardsViewer } from './studio/QuizCardsViewer';
import { SlideDeckViewer } from './studio/SlideDeckViewer';
import type { StudioArtifactDetail, StudioArtifactType } from '../types';

interface Props {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onAskInChat?: (query: string) => void;
  onInsertIllustrationBlock?: (title: string, body: string) => void;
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
  lecture_workbook: '수강생 워크북',
  lecture_smallgroup: '소그룹 나눔지',
  lecture_devotional: '5일 묵상집',
  lecture_illustration: '예화 · 비유집',
  lecture_qa_prep: '예상 Q&A · 반론 대비',
  lecture_glossary: '배경 · 용어 해설',
  lecture_liturgy: '찬양 · 예배 순서지',
  lecture_quiz: '복습 퀴즈카드',
  lecture_timeline: '강의·역사 타임라인',
  lecture_matrix: '개념·본문 비교표',
  lecture_audio: '예습·복습 팟캐스트',
  lecture_mindmap: '강의 구조 마인드맵',
  lecture_slides: '강단 슬라이드',
  lecture_cuecard: '큐카드 · 카드뉴스',
};

type StudioExportFmt = 'md' | 'docx' | 'xlsx' | 'pptx' | 'svg' | 'html' | 'pdf' | 'ics' | 'wav';

const TYPE_EXPORTS: Record<StudioArtifactType, StudioExportFmt[]> = {
  briefing: ['md', 'docx', 'pptx'],
  faq: ['md', 'docx', 'xlsx'],
  study_guide: ['html', 'md', 'docx', 'xlsx'],
  timeline: ['ics', 'md', 'docx', 'xlsx'],
  matrix: ['xlsx', 'docx', 'md'],
  audio_overview: ['wav', 'md', 'docx'],
  mindmap: ['svg', 'md'],
  visual_deck: ['pptx', 'pdf', 'html', 'docx', 'md'],
  governance_brief: ['pdf', 'docx', 'pptx', 'md'],
  lecture_workbook: ['pdf', 'docx', 'md'],
  lecture_smallgroup: ['pdf', 'docx', 'md'],
  lecture_devotional: ['pdf', 'docx', 'md'],
  lecture_illustration: ['pdf', 'docx', 'md'],
  lecture_qa_prep: ['pdf', 'docx', 'xlsx', 'md'],
  lecture_glossary: ['pdf', 'docx', 'xlsx', 'md'],
  lecture_liturgy: ['pdf', 'docx', 'md'],
  lecture_quiz: ['html', 'docx', 'xlsx', 'md'],
  lecture_timeline: ['ics', 'docx', 'xlsx', 'md'],
  lecture_matrix: ['xlsx', 'docx', 'md'],
  lecture_audio: ['wav', 'docx', 'md'],
  lecture_mindmap: ['svg', 'md'],
  lecture_slides: ['pptx', 'pdf', 'html', 'docx', 'md'],
  lecture_cuecard: ['pdf', 'html', 'md'],
};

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
  onInsertIllustrationBlock,
  onClose,
}) => {
  const [copied, setCopied] = useState(false);
  const [liveArtifact, setLiveArtifact] = useState<StudioArtifactDetail>(artifact);

  // Briefing A/B/C variant tab
  const [briefingVariantKey, setBriefingVariantKey] = useState(
    String(artifact.payload?.default_variant || 'A')
  );

  // Slide fullscreen flag mirrored from SlideDeckViewer so Escape exits fullscreen first
  const [isSlideFullscreen, setIsSlideFullscreen] = useState(false);

  // Progressive FAQ open/closed state
  const [openFaqIds, setOpenFaqIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setLiveArtifact(artifact);
    setBriefingVariantKey(String(artifact.payload?.default_variant || 'A'));
    setOpenFaqIds({});
    setIsSlideFullscreen(false);
  }, [artifact]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isSlideFullscreen) {
        if (document.querySelector('[data-modal="page-viewer"]')) return;
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [onClose, isSlideFullscreen]);

  const handleCopy = async () => {
    const ok = await copyTextSafe(liveArtifact.markdown_text || liveArtifact.title);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } else if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('lexia:notice', { detail: '클립보드 복사에 실패했습니다.' }));
    }
  };

  const handleExport = (fmt: StudioExportFmt) => {
    const safeTitle = liveArtifact.title.replace(/[\\/:*?"<>|]/g, '_').slice(0, 60);
    void triggerTicketDownload(
      `/api/studio/artifacts/${encodeURIComponent(liveArtifact.id)}/export/${fmt}`,
      `${safeTitle}.${fmt}`
    );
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
    if (kind === 'lecture_workbook') {
      return <LectureWorkbookViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'lecture_smallgroup') {
      return <LectureSmallGroupViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'lecture_cuecard') {
      return <LectureCueCardViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'lecture_devotional') {
      return <LectureDevotionalViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'lecture_illustration') {
      return (
        <LectureIllustrationViewer
          artifact={liveArtifact}
          onOpenViewer={onOpenViewer}
          onInsertIllustrationBlock={onInsertIllustrationBlock}
        />
      );
    }

    if (kind === 'lecture_qa_prep') {
      return <LectureQaPrepViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'lecture_glossary') {
      return <LectureGlossaryViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'lecture_liturgy') {
      return <LectureLiturgyViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'audio_overview') {
      return (
        <AudioOverviewViewer
          artifact={liveArtifact}
          onArtifactUpdate={setLiveArtifact}
          onOpenViewer={onOpenViewer}
          onDownloadWav={() => handleExport('wav')}
        />
      );
    }

    if (kind === 'mindmap') {
      return <MindMapCanvas artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'study_guide') {
      return (
        <QuizCardsViewer
          artifact={liveArtifact}
          renderCitationButton={renderCitationButton}
          onExportHtml={() => handleExport('html')}
        />
      );
    }

    if (kind === 'matrix') {
      return <MatrixViewer artifact={liveArtifact} onOpenViewer={onOpenViewer} />;
    }

    if (kind === 'visual_deck') {
      return (
        <SlideDeckViewer
          liveArtifact={liveArtifact}
          setLiveArtifact={setLiveArtifact}
          onOpenViewer={onOpenViewer}
          onFullscreenChange={setIsSlideFullscreen}
        />
      );
    }

    if (kind === 'timeline') {
      return (
        <TimelineViewer
          artifact={liveArtifact}
          onOpenViewer={onOpenViewer}
          onDownloadIcs={() => handleExport('ics')}
        />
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
      return (
        <GovernanceBriefViewer
          artifact={liveArtifact}
          onOpenViewer={onOpenViewer}
          onDownloadPdf={() => handleExport('pdf')}
        />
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
      data-modal="studio-artifact"
      className="fixed inset-0 z-[65] flex items-center justify-center bg-black/45 p-2.5 backdrop-blur-[2px] sm:p-5"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={artifact.title}
        className="modal-enter flex h-[min(90dvh,860px)] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          data-no-print="true"
          className="flex shrink-0 flex-wrap items-start justify-between gap-3 border-b border-lx-border bg-lx-rail px-5 py-3.5"
        >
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
        <div
          data-no-print="true"
          className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-lx-border bg-lx-rail px-5 py-3"
        >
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
          {onAskInChat && (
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
          )}
        </div>
      </div>
    </div>
  );
};
