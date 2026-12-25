import React, { memo, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  Check,
  ChevronDown,
  ChevronUp,
  CloudDownload,
  Copy,
  Download,
  ExternalLink,
  Eye,
  FileDown,
  FileEdit,
  FileSpreadsheet,
  FileText,
  FileType2,
  Link2,
  Loader2,
  Scale,
  ShieldCheck,
  Sparkles,
  Square,
  Users,
  X,
  Zap,
} from 'lucide-react';
import { api, triggerTicketDownload } from '../api';
import type { AnswerMode, ChatMessage, ChatSession, Citation, FormItem, Notebook } from '../types';
import { MarkdownView } from './MarkdownView';
import {
  LxConfidenceBar,
  LxSkeleton,
  reflowKoreanPdfText,
  renderHighlightedText,
} from './ui/LxPrimitives';

interface Props {
  notebook: Notebook | null;
  activeSession?: ChatSession | null;
  messages: ChatMessage[];
  mode: AnswerMode;
  instantMode: boolean;
  tokenSaverMode?: boolean;
  isOfflineMode?: boolean;
  doubleVerify: boolean;
  selectedDocCount: number;
  totalDocCount: number;
  citationDisplayMode?: 'inline' | 'popup';
  busy: boolean;
  onModeChange: (m: AnswerMode) => void;
  onInstantToggle: (v: boolean) => void;
  onTokenSaverToggle?: (v: boolean) => void;
  onDoubleVerifyToggle: (v: boolean) => void;
  onSend: (query: string) => void;
  onStopStream?: () => void;
  onUpgradeWithAi?: (msgId: string, query: string) => void;
  onOpenAiSettings?: () => void;
  onOpenPackDownload?: () => void;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onOpenAutofill: (form: FormItem) => void;
}

const DEFAULT_PROMPTS = [
  { tag: '임직', query: '장로 후보자 추천 나이와 임직 절차를 정리해줘' },
  { tag: '직분', query: '무임 장로와 권찰의 역할과 임기를 알려줘' },
  { tag: '인사', query: '유급직원의 조건과 복무·휴가 규정을 정리해줘' },
  { tag: '서식', query: '학습세례 신청서 양식과 제출 안내를 찾아줘' },
];

const MODE_LABELS: Record<string, string> = {
  auto: '자동',
  practical: '실무',
  strict: '원문',
  advisory: '제언',
  instant: '즉시 검색',
};

const MOBILE_MODE_OPTS: Array<{ id: AnswerMode; label: string; desc: string }> = [
  { id: 'auto', label: '자동', desc: '질문 성격을 파악해 원문·실무·제언을 스스로 조합합니다.' },
  { id: 'practical', label: '실무', desc: '조항 근거를 바탕으로 절차·요건·기한을 표와 체크리스트로 정리합니다.' },
  { id: 'strict', label: '원문', desc: '규정 원문 조항만 엄격히 인용하며 추측이나 확대 해석을 배제합니다.' },
  { id: 'advisory', label: '제언', desc: '원문 근거에 더해 실무 적용 주의점과 행정 실행안을 함께 제언합니다.' },
];

const ChatComposer = memo<{
  mode: AnswerMode;
  busy: boolean;
  instantMode: boolean;
  tokenSaverMode: boolean;
  doubleVerify: boolean;
  selectedDocCount: number;
  onModeChange: (m: AnswerMode) => void;
  onInstantToggle: (v: boolean) => void;
  onTokenSaverToggle?: (v: boolean) => void;
  onDoubleVerifyToggle: (v: boolean) => void;
  onSend: (query: string) => void;
  onStopStream?: () => void;
}>(({ mode, busy, instantMode, tokenSaverMode, doubleVerify, selectedDocCount, onModeChange, onInstantToggle, onTokenSaverToggle, onDoubleVerifyToggle, onSend, onStopStream }) => {
  const [input, setInput] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(148, Math.max(44, el.scrollHeight))}px`;
  }, [input]);

  const submit = (e?: React.FormEvent) => {
    e?.preventDefault();
    const q = input.trim();
    if (!q || busy) return;
    setInput('');
    onSend(q);
  };

  return (
    <div className="lx-bottom-fade pointer-events-none px-3.5 pt-7 pb-3 sm:px-6 sm:pb-4">
      <div className="pointer-events-auto mx-auto max-w-[700px]">
        <form onSubmit={submit}>
          <div className="overflow-hidden rounded-2xl border border-lx-border-strong bg-lx-elevated shadow-[var(--lx-shadow-composer)] transition focus-within:border-lx-accent-border focus-within:shadow-[0_0_0_3px_var(--lx-accent-ring),var(--lx-shadow-composer)]">
            <textarea
              ref={textareaRef}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                  e.preventDefault();
                  submit();
                }
              }}
              placeholder={
                selectedDocCount === 0
                  ? '검색 자료를 먼저 선택하세요'
                  : instantMode || tokenSaverMode
                    ? '0원 즉시 원문 검색 (필요 시 결과에서 1클릭 AI 정리)...'
                    : '법규·행정 규정 또는 문서에 대해 질문하세요...'
              }
              disabled={selectedDocCount === 0}
              className="min-h-[44px] max-h-36 w-full resize-none bg-transparent px-4 pt-3 pb-2 text-[16px] leading-[1.6] text-lx-ink placeholder:text-lx-faint outline-none disabled:opacity-45 lg:text-[14.5px]"
            />

            {/* Integrated Bottom Utility Rail */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-lx-border px-2.5 py-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {/* Unified 4-Mode Switcher (moved cleanly from crowded top header) */}
                <div className="hidden items-center rounded-lg border border-lx-border bg-lx-rail p-0.5 sm:inline-flex">
                  {MOBILE_MODE_OPTS.map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      title={opt.desc}
                      onClick={() => onModeChange(opt.id)}
                      className={`chip-nowrap rounded-[6px] px-2 py-0.5 text-[11px] transition ${
                        mode === opt.id && !instantMode
                          ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)]'
                          : 'font-medium text-lx-muted hover:text-lx-ink'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={() => {
                    if (tokenSaverMode && onTokenSaverToggle) {
                      onTokenSaverToggle(false);
                    } else {
                      onInstantToggle(!instantMode);
                    }
                  }}
                  title="토큰 0원으로 0.04초 만에 원문 조항을 먼저 찾고, 필요할 때만 [AI로 정리하기]를 누를 수 있습니다"
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition ${
                    instantMode || tokenSaverMode
                      ? 'bg-lx-positive-bg text-lx-positive-ink ring-1 ring-emerald-500/25'
                      : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                  }`}
                >
                  <Zap className="h-3 w-3" />
                  <span>{tokenSaverMode ? '토큰 절약' : '즉시 원문'}</span>
                </button>

                {!instantMode && !tokenSaverMode && (
                  <button
                    type="button"
                    onClick={() => onDoubleVerifyToggle(!doubleVerify)}
                    title="답변 생성 후 AI가 원본 조항·숫자·쪽수를 1:1 재대조합니다"
                    className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition ${
                      doubleVerify
                        ? 'bg-lx-positive-bg text-lx-positive-ink ring-1 ring-emerald-500/25'
                        : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                    }`}
                  >
                    <ShieldCheck className="h-3 w-3" />
                    <span>이중 재대조</span>
                  </button>
                )}
              </div>

              <div className="flex items-center gap-2">
                <span className="hidden font-mono text-[10.5px] text-lx-faint md:inline">
                  Enter ↵
                </span>
                {busy && onStopStream ? (
                  <button
                    type="button"
                    onClick={onStopStream}
                    aria-label="응답 중지"
                    title="응답 생성 중지"
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] bg-red-600 text-white transition hover:bg-red-700 active:scale-95"
                  >
                    <Square className="h-3.5 w-3.5 fill-current" />
                  </button>
                ) : (
                  <button
                    type="submit"
                    disabled={!input.trim() || busy || selectedDocCount === 0}
                    aria-label="질문 전송"
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] bg-lx-accent text-lx-accent-ink transition hover:opacity-90 active:scale-95 disabled:bg-lx-pill disabled:text-lx-faint"
                  >
                    {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" strokeWidth={2.2} />}
                  </button>
                )}
              </div>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
});
ChatComposer.displayName = 'ChatComposer';

export const ChatPanel: React.FC<Props> = memo(({
  notebook,
  activeSession = null,
  messages,
  mode,
  instantMode,
  tokenSaverMode = false,
  isOfflineMode = false,
  doubleVerify,
  selectedDocCount,
  totalDocCount,
  citationDisplayMode = 'inline',
  busy,
  onModeChange,
  onInstantToggle,
  onTokenSaverToggle,
  onDoubleVerifyToggle,
  onSend,
  onStopStream,
  onUpgradeWithAi,
  onOpenAiSettings,
  onOpenPackDownload,
  onOpenViewer,
  onOpenAutofill,
}) => {
  const [openCites, setOpenCites] = useState<Record<string, boolean>>({});
  const [popupCitesMsg, setPopupCitesMsg] = useState<ChatMessage | null>(null);
  const [copiedId, setCopiedId] = useState<string>('');
  const [exportingId, setExportingId] = useState<string>('');
  const copyTimerRef = useRef<number | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!popupCitesMsg) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPopupCitesMsg(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [popupCitesMsg]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (distanceFromBottom < 110) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages]);

  const handleCitationButtonClick = (msg: ChatMessage) => {
    if (citationDisplayMode === 'popup') {
      setPopupCitesMsg(msg);
    } else {
      setOpenCites((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }));
    }
  };

  const copyMessage = (msgId: string, content: string) => {
    navigator.clipboard?.writeText(content).catch(() => {});
    setCopiedId(msgId);
    if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    copyTimerRef.current = window.setTimeout(() => setCopiedId(''), 1800);
  };

  const handleExportReport = async (msg: ChatMessage, msgIdx: number) => {
    if (exportingId) return;
    setExportingId(msg.id);
    let question = '법규·행정 검토 질의';
    for (let i = msgIdx - 1; i >= 0; i--) {
      if (messages[i].role === 'user') {
        question = messages[i].content;
        break;
      }
    }
    try {
      const res = await api.exportReportDocx({
        notebook_name: notebook?.name || 'LEXIA (렉시아)',
        question,
        answer: msg.content,
        mode: msg.mode,
        citations: msg.citations,
        verification: msg.verification,
      });
      await triggerTicketDownload(res.download_url, res.filename);
    } catch {
      // ignore
    } finally {
      setExportingId('');
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col bg-lx-surface">
      {/* Mobile-only compact 4-mode bar */}
      <div className="flex items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-3 py-1.5 sm:hidden">
        <div className="inline-flex rounded-lg bg-lx-pill p-0.5">
          {MOBILE_MODE_OPTS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              title={opt.desc}
              onClick={() => onModeChange(opt.id)}
              className={`chip-nowrap rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
                mode === opt.id && !instantMode ? 'bg-lx-elevated text-lx-ink shadow-[var(--lx-shadow-xs)]' : 'text-lx-muted'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
        <span className="chip-nowrap font-mono text-[11px] font-medium text-lx-muted tabular-nums-safe">
          {selectedDocCount}/{totalDocCount}
        </span>
      </div>

      {/* Group Collaborative Chat Banner */}
      {activeSession && (Boolean(activeSession.group_id) || Boolean(activeSession.is_shared)) && (
        <div className="flex items-center justify-between gap-2 border-b border-[#0f4c81]/15 bg-[#0f4c81]/[0.04] px-4 py-1.5 text-[11.5px] text-[#0f4c81]">
          <div className="flex min-w-0 items-center gap-1.5">
            <Users className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate font-semibold">
              {activeSession.group_id
                ? `${activeSession.group_name || '그룹'} 공동 대화`
                : '전체 팀 공유 대화'}
            </span>
            <span className="hidden truncate text-[#52525b] sm:inline">
              · 참여자 누구나 이어서 질문할 수 있으며 실시간으로 동기화됩니다
            </span>
          </div>
        </div>
      )}

      {/* Serene Editorial Canvas */}
      <div ref={scrollRef} className="lx-paper-grain flex-1 overflow-y-auto px-4 py-6 sm:px-8">
        <div className="mx-auto w-full max-w-[700px] space-y-6">
          {messages.length === 0 ? (
            <div className="my-auto py-12">
              <div className="mb-9 space-y-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-[10.5px] font-semibold tracking-[0.12em] text-lx-accent">
                    LEXIA · INTELLIGENT ARCHIVE
                  </span>
                  {totalDocCount > 0 && (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-lx-positive-bg px-2 py-0.5 font-mono text-[10.5px] font-medium text-lx-positive-ink tabular-nums-safe">
                      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
                      활성 {selectedDocCount}/{totalDocCount}권 색인됨
                    </span>
                  )}
                </div>
                <h2 className="font-serif text-[26px] font-bold leading-[1.32] tracking-[-0.028em] text-lx-ink sm:text-[30px]">
                  {notebook?.name || '무엇을 근거와 함께 살펴볼까요?'}
                </h2>
                <p className="max-w-[560px] text-[13.5px] leading-[1.68] text-lx-muted">
                  {notebook?.description || '문서와 책에서 지혜를 길어 올리는 지능형 작업실 · 원문 조항과 쪽수를 대조해 답합니다.'}
                </p>
              </div>

              {totalDocCount === 0 && !isOfflineMode && onOpenPackDownload && (
                <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#0f4c81]/25 bg-[#0f4c81]/[0.04] p-4">
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-semibold text-[#0f4c81]">
                      빈 라이브러리로 시작되었습니다 — 필요한 PDF만 코드로 내려받으세요
                    </p>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-[#52525b]">
                      전용 코드(<code className="rounded bg-white px-1 text-[#18181b]">a1-</code> ~{' '}
                      <code className="rounded bg-white px-1 text-[#18181b]">a4-</code> 등)를 입력하면 서버에서 원하는 교회 PDF만 안전하게 설치할 수 있습니다.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={onOpenPackDownload}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-xl bg-[#0f4c81] px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-[#0c3d68]"
                  >
                    <CloudDownload className="h-3.5 w-3.5" />
                    <span>서버에서 PDF 코드로 내려받기</span>
                  </button>
                </div>
              )}

              {/* Editorial Hairline Starter Ledger */}
              <div className="divide-y divide-lx-border border-y border-lx-border">
                {DEFAULT_PROMPTS.map((item, idx) => (
                  <button
                    key={item.query}
                    type="button"
                    disabled={busy || selectedDocCount === 0}
                    onClick={() => onSend(item.query)}
                    className="group flex w-full items-start justify-between gap-3 py-3.5 text-left transition hover:bg-lx-hover disabled:opacity-40 sm:px-2.5"
                  >
                    <div className="flex min-w-0 items-start gap-3">
                      <span className="chip-nowrap mt-0.5 flex items-center gap-1.5 font-mono text-[11px] font-semibold text-lx-muted group-hover:text-lx-accent">
                        <span className="text-lx-faint">0{idx + 1}</span>
                        <span>{item.tag}</span>
                      </span>
                      <span className="line-clamp-2 text-[13.5px] leading-snug font-medium text-lx-ink-2 group-hover:text-lx-ink">
                        {item.query}
                      </span>
                    </div>
                    <ArrowUpRight className="h-4 w-4 shrink-0 text-lx-faint transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-lx-accent" />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, msgIdx) => (
              <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                {msg.role === 'user' ? (
                  <div className="flex max-w-[88%] flex-col items-end gap-1 sm:max-w-[78%]">
                    {Boolean(msg.author_label) && (Boolean(activeSession?.group_id) || Boolean(activeSession?.is_shared)) && (
                      <span className="px-1 text-[10.5px] font-medium text-lx-muted">{msg.author_label}</span>
                    )}
                    <div
                      data-bubble="user"
                      className="rounded-2xl rounded-br-sm border border-lx-border bg-lx-rail px-4 py-2.5 text-[14.5px] font-medium leading-[1.6] text-lx-ink shadow-[var(--lx-shadow-xs)]"
                    >
                      {msg.content}
                    </div>
                  </div>
                ) : (
                  <div className="group w-full min-w-0 space-y-3">
                    {/* Clean borderless editorial reading block */}
                    <div className="border-b border-lx-border pb-5">
                      {msg.statusText && msg.streaming && (
                        <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-[#f7f7f5] px-3 py-1 text-xs font-medium text-[#3f3f46] ring-1 ring-black/[0.06]">
                          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[#0f4c81]" />
                          <span>{msg.statusText}</span>
                        </div>
                      )}

                      {msg.hasEvidence === false && !msg.streaming && (
                        <div className="mb-2.5 inline-flex items-center gap-1.5 rounded-md bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 ring-1 ring-amber-200/70">
                          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                          <span>선택된 자료에서 근거 미발견</span>
                        </div>
                      )}

                      {msg.content ? (
                        msg.provider === 'local-instant' && msg.citations.length > 0 ? (
                          (() => {
                            let prevQuery = '';
                            for (let i = msgIdx - 1; i >= 0; i--) {
                              if (messages[i].role === 'user') {
                                prevQuery = messages[i].content;
                                break;
                              }
                            }
                            return (
                              <div className="space-y-3">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-2">
                                    <span className="font-serif text-[17px] font-bold tracking-tight text-lx-ink">
                                      즉시 원문 검색
                                    </span>
                                    <span className="chip-nowrap rounded-full bg-lx-accent-soft px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums-safe text-lx-accent">
                                      {msg.citations.length}건
                                    </span>
                                  </div>
                                  <span className="chip-nowrap font-mono text-[11px] text-lx-muted tabular-nums-safe">
                                    Kiwi 형태소
                                    {typeof msg.engineMeta?.elapsed_ms === 'number'
                                      ? ` · ${Math.round(msg.engineMeta.elapsed_ms)}ms`
                                      : ''}
                                  </span>
                                </div>

                                <div className="divide-y divide-lx-border border-y border-lx-border">
                                  {msg.citations.map((c: Citation, idx: number) => {
                                    const cleanExcerpt = reflowKoreanPdfText(c.excerpt || '');
                                    return (
                                      <article
                                        key={`inst-${c.chunk_id}-${idx}`}
                                        className="group/card py-3.5 transition hover:bg-lx-hover sm:px-2"
                                      >
                                        <div className="flex items-start justify-between gap-3">
                                          <div className="min-w-0 flex-1">
                                            <div className="flex flex-wrap items-center gap-1.5">
                                              <span className="font-mono text-[11px] font-semibold text-lx-faint tabular-nums-safe">
                                                0{idx + 1}
                                              </span>
                                              <span className="text-[13.5px] font-semibold text-lx-ink">
                                                {c.doc_title}
                                              </span>
                                              {c.via_xref && (
                                                <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-lx-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-lx-accent">
                                                  <Link2 className="h-3 w-3" />
                                                  <span>{c.via_xref}</span>
                                                </span>
                                              )}
                                            </div>
                                            {(c.section_path || c.heading) && (
                                              <p className="mt-0.5 truncate text-[12px] font-medium text-lx-muted">
                                                {[c.section_path, c.heading].filter(Boolean).join(' · ')}
                                              </p>
                                            )}
                                          </div>
                                          <button
                                            type="button"
                                            onClick={() => onOpenViewer(c.doc_id, c.page_start, c.excerpt)}
                                            className="chip-nowrap inline-flex shrink-0 items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-1 font-mono text-[11px] font-semibold text-lx-accent transition hover:border-lx-accent-border hover:bg-lx-accent-soft"
                                          >
                                            <Eye className="h-3 w-3" />
                                            <span>p.{c.page_start}</span>
                                          </button>
                                        </div>
                                        <p className="mt-2 whitespace-pre-line text-[13.5px] leading-[1.72] text-lx-ink-2">
                                          {renderHighlightedText(cleanExcerpt, prevQuery)}
                                        </p>
                                      </article>
                                    );
                                  })}
                                </div>
                              </div>
                            );
                          })()
                        ) : (
                          <MarkdownView content={msg.content} />
                        )
                      ) : (
                        msg.streaming && (
                          <div className="space-y-2.5">
                            {msg.citations.length > 0 ? (
                              <div className="border-y border-lx-border py-2.5">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-1.5 text-[12px] font-semibold text-lx-ink">
                                    <BookOpen className="h-3.5 w-3.5 text-lx-accent" />
                                    <span>
                                      원문 근거 {msg.citations.length}건 즉시 확보
                                      {typeof msg.engineMeta?.elapsed_ms === 'number'
                                        ? ` (${Math.round(msg.engineMeta.elapsed_ms)}ms)`
                                        : ''}
                                    </span>
                                  </div>
                                  <span className="chip-nowrap text-[11px] text-lx-muted">
                                    AI 정밀 요약 생성 중...
                                  </span>
                                </div>
                                <div className="mt-2 divide-y divide-lx-border">
                                  {msg.citations.slice(0, 3).map((c, idx) => (
                                    <div
                                      key={`spec-${c.chunk_id}-${idx}`}
                                      className="flex items-center justify-between gap-2 py-2"
                                    >
                                      <div className="min-w-0 flex-1">
                                        <div className="flex items-center gap-1.5">
                                          <span className="truncate text-[12px] font-semibold text-lx-ink">
                                            {c.doc_title}
                                          </span>
                                          {c.via_xref && (
                                            <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-lx-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-lx-accent">
                                              <Link2 className="h-2.5 w-2.5" />
                                              <span>{c.via_xref}</span>
                                            </span>
                                          )}
                                        </div>
                                        {(c.section_path || c.heading) && (
                                          <p className="truncate text-[11px] text-lx-muted">
                                            {[c.section_path, c.heading].filter(Boolean).join(' · ')}
                                          </p>
                                        )}
                                      </div>
                                      <button
                                        type="button"
                                        onClick={() => onOpenViewer(c.doc_id, c.page_start, c.excerpt)}
                                        className="chip-nowrap inline-flex shrink-0 items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 font-mono text-[11px] font-medium text-lx-accent hover:bg-lx-hover"
                                      >
                                        <Eye className="h-3 w-3" />
                                        <span>p.{c.page_start}</span>
                                      </button>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            ) : (
                              <div className="space-y-2 py-1" aria-label="근거 자료 검색 중">
                                <LxSkeleton className="h-3.5 w-2/3" />
                                <LxSkeleton className="h-3.5 w-5/6" />
                                <LxSkeleton className="h-3.5 w-1/2" />
                              </div>
                            )}
                          </div>
                        )
                      )}

                      {/* Legal Hierarchy Notice when evidence spans Constitution / Bylaws / Rules */}
                      {!msg.streaming &&
                        msg.verification?.hierarchy_notes &&
                        msg.verification.hierarchy_notes.length > 0 && (
                          <div className="mt-3 flex items-start gap-2 rounded-lg border border-[#0f4c81]/15 bg-[#0f4c81]/[0.04] px-3 py-2 text-[11.5px] leading-relaxed text-[#3f3f46]">
                            <Scale className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#0f4c81]" />
                            <div className="min-w-0 flex-1 space-y-0.5">
                              {msg.verification.hierarchy_notes.map((note, ni) => (
                                <p key={ni}>{note}</p>
                              ))}
                            </div>
                          </div>
                        )}

                      {/* Quiet Metadata & Hover Actions Strip */}
                      {!msg.streaming && msg.content && (
                        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 pt-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {!isOfflineMode &&
                              msg.hasEvidence !== false &&
                              msg.provider === 'local-pc-engine' &&
                              onOpenAiSettings ? (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={onOpenAiSettings}
                                  className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-[#0f4c81] px-2.5 py-1 text-[11.5px] font-semibold text-white transition hover:bg-[#0c3d68] disabled:opacity-45"
                                >
                                  <Sparkles className="h-3.5 w-3.5 shrink-0" />
                                  <span>무료 AI 연결하기</span>
                                </button>
                              ) : (
                                !isOfflineMode &&
                                onUpgradeWithAi &&
                                msg.hasEvidence !== false &&
                                (msg.mode === 'instant' ||
                                  msg.provider === 'local-instant' ||
                                  msg.provider === 'local-offline-fallback') && (
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => {
                                      let prevQuery = '';
                                      for (let i = msgIdx - 1; i >= 0; i--) {
                                        if (messages[i].role === 'user') {
                                          prevQuery = messages[i].content;
                                          break;
                                        }
                                      }
                                      if (prevQuery) onUpgradeWithAi(msg.id, prevQuery);
                                    }}
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-[#0f4c81] px-2.5 py-1 text-[11.5px] font-semibold text-white transition hover:bg-[#0c3d68] disabled:opacity-45"
                                  >
                                    <Sparkles className="h-3.5 w-3.5 shrink-0" />
                                    <span>AI로 깔끔하게 정리</span>
                                  </button>
                                )
                              )}

                            {msg.citations.length > 0 && (
                              <button
                                type="button"
                                onClick={() => handleCitationButtonClick(msg)}
                                className="chip-nowrap inline-flex items-center gap-1.5 rounded-md bg-[#f7f7f5] px-2.5 py-1 text-[11.5px] font-semibold text-[#18181b] ring-1 ring-black/[0.07] transition hover:bg-[#ededeb]"
                              >
                                <BookOpen className="h-3.5 w-3.5 text-[#0f4c81]" />
                                <span>근거 원문 {msg.citations.length}건</span>
                                {citationDisplayMode === 'popup' ? (
                                  <ExternalLink className="h-3 w-3 text-[#71717a]" />
                                ) : openCites[msg.id] ? (
                                  <ChevronUp className="h-3.5 w-3.5 text-[#71717a]" />
                                ) : (
                                  <ChevronDown className="h-3.5 w-3.5 text-[#71717a]" />
                                )}
                              </button>
                            )}

                            {msg.verification && msg.verification.status !== 'no_evidence' && (
                              <span
                                title={
                                  msg.verification.unverified_numbers && msg.verification.unverified_numbers.length > 0
                                    ? `${msg.verification.summary} (미확인 수치: ${msg.verification.unverified_numbers.join(', ')})`
                                    : msg.verification.summary
                                }
                                className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium ${
                                  msg.verification.status === 'verified'
                                    ? 'bg-emerald-50/90 text-emerald-800 ring-1 ring-emerald-200/70'
                                    : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200/70'
                                }`}
                              >
                                {msg.verification.status === 'verified' ? (
                                  <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
                                ) : (
                                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                                )}
                                <span>
                                  {msg.verification.cache_hit
                                    ? '즉시 캐시 검증'
                                    : msg.verification.status === 'verified'
                                      ? msg.verification.double_verified
                                        ? '이중 검증됨'
                                        : '근거 검증됨'
                                      : '원문 확인 권장'}
                                </span>
                              </span>
                            )}

                            {typeof msg.verification?.quality_score === 'number' && (
                              <span
                                title="54항목 전문가 문체·근거·구조 자동 채점 결과"
                                className="tabular-nums-safe chip-nowrap font-mono text-[11px] text-lx-muted"
                              >
                                품질 {msg.verification.quality_score.toFixed(1)}
                              </span>
                            )}

                            <LxConfidenceBar confidence={msg.engineMeta?.confidence} />

                            <span className="chip-nowrap text-[11px] text-lx-muted">
                              {msg.provider === 'local-pc-engine'
                                ? 'PC 로컬 엔진 · 0원'
                                : MODE_LABELS[msg.mode] || msg.mode}
                            </span>
                          </div>

                          <div
                            className={`flex items-center gap-1 transition-opacity ${
                              msgIdx === messages.length - 1 ? 'opacity-65 hover:opacity-100' : 'mac-hover-reveal'
                            }`}
                          >
                            {msg.hasEvidence !== false && (
                              <button
                                type="button"
                                disabled={exportingId === msg.id}
                                onClick={() => void handleExportReport(msg, msgIdx)}
                                title="당회·제직회 보고용 Word(.docx) 문서로 내보내기"
                                className="chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-[#71717a] transition hover:bg-black/[0.05] hover:text-[#18181b] disabled:opacity-50"
                              >
                                {exportingId === msg.id ? (
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                ) : (
                                  <FileDown className="h-3.5 w-3.5" />
                                )}
                                <span>보고서 DOCX</span>
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => copyMessage(msg.id, msg.content)}
                              title="답변 복사"
                              className="chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-[#71717a] transition hover:bg-black/[0.05] hover:text-[#18181b]"
                            >
                              {copiedId === msg.id ? (
                                <>
                                  <Check className="h-3.5 w-3.5 text-emerald-700" />
                                  <span className="text-emerald-700">복사됨</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="h-3.5 w-3.5" />
                                  <span>복사</span>
                                </>
                              )}
                            </button>
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Collapsible Citations (Inline mode — clean hairline list, no box-in-box) */}
                    {citationDisplayMode === 'inline' && openCites[msg.id] && msg.citations.length > 0 && (
                      (() => {
                        let prevQ = '';
                        for (let i = msgIdx - 1; i >= 0; i--) {
                          if (messages[i].role === 'user') {
                            prevQ = messages[i].content;
                            break;
                          }
                        }
                        return (
                          <div className="divide-y divide-lx-border border-y border-lx-border bg-lx-rail/45 px-3 py-1">
                            {msg.citations.map((c: Citation, idx: number) => (
                              <div key={`${c.chunk_id}-${idx}`} className="py-3">
                                <div className="flex items-center justify-between gap-2">
                                  <div className="min-w-0 flex-1">
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      <span className="text-[12.5px] font-semibold text-lx-ink">{c.doc_title}</span>
                                      {c.via_xref && (
                                        <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-lx-accent-soft px-1.5 py-0.5 text-[11px] font-semibold text-lx-accent">
                                          <Link2 className="h-3 w-3" />
                                          <span>{c.via_xref}</span>
                                        </span>
                                      )}
                                    </div>
                                    {(c.section_path || c.heading) && (
                                      <p className="truncate text-[11.5px] text-lx-muted">
                                        {[c.section_path, c.heading].filter(Boolean).join(' · ')}
                                      </p>
                                    )}
                                  </div>
                                  <button
                                    type="button"
                                    onClick={() => onOpenViewer(c.doc_id, c.page_start, c.excerpt)}
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-1 font-mono text-[11px] font-semibold text-lx-accent transition hover:border-lx-accent-border hover:bg-lx-accent-soft"
                                  >
                                    <Eye className="h-3 w-3" />
                                    <span>p.{c.page_start}</span>
                                  </button>
                                </div>
                                <p className="mt-1.5 whitespace-pre-line text-[12.5px] leading-[1.68] text-lx-ink-2">
                                  {renderHighlightedText(reflowKoreanPdfText(c.excerpt || ''), prevQ)}
                                </p>
                              </div>
                            ))}
                          </div>
                        );
                      })()
                    )}

                    {/* Contextual Follow-up Chips under the latest completed answer */}
                    {!msg.streaming &&
                      !busy &&
                      msgIdx === messages.length - 1 &&
                      msg.hasEvidence !== false &&
                      msg.citations.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5 pt-1">
                          <span className="mr-1 text-[11px] font-medium text-lx-faint">이어서 묻기</span>
                          {[
                            `관련 예외 사항이나 제한 조건도 정리해줘`,
                            `절차와 필요 서식·제출 기한을 표로 정리해줘`,
                            `관련 상위 규정(헌법·정관)과 비교해줘`,
                          ].map((q) => (
                            <button
                              key={q}
                              type="button"
                              onClick={() => onSend(q)}
                              className="chip-nowrap inline-flex items-center gap-1 rounded-full border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11px] font-medium text-lx-ink-2 transition hover:border-lx-accent-border hover:bg-lx-accent-soft hover:text-lx-accent"
                            >
                              <span>{q}</span>
                              <ArrowUpRight className="h-3 w-3 text-lx-faint" />
                            </button>
                          ))}
                        </div>
                      )}

                    {/* Inline Related Forms */}
                    {msg.forms.length > 0 && (
                      <div className="space-y-2 rounded-xl border border-black/[0.07] bg-[#fafaf9] p-3">
                        <div className="flex items-center gap-1.5 text-xs font-semibold text-[#18181b]">
                          <FileText className="h-3.5 w-3.5 shrink-0 text-[#0f4c81]" />
                          <span>관련 서식 · 표</span>
                        </div>
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          {msg.forms.map((f) => (
                            <div key={f.id} className="rounded-lg border border-black/[0.06] bg-white p-2.5">
                              <p className="truncate text-xs font-semibold text-[#18181b]">{f.title}</p>
                              <p className="mt-0.5 truncate text-[11px] text-[#8a8a8e]">
                                {f.doc_title} · p.{f.page_start}
                              </p>
                              <div className="mt-2 flex flex-wrap items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => void triggerTicketDownload(`/api/forms/${f.id}/download/pdf`, `${f.title}.pdf`)}
                                  className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-[#f7f7f5] px-2 py-1 text-[11px] font-medium text-[#18181b] hover:bg-[#ededeb]"
                                >
                                  <Download className="h-3 w-3" />
                                  <span>PDF</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => onOpenAutofill(f)}
                                  className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-[#18181b] px-2 py-1 text-[11px] font-medium text-white hover:bg-[#27272a]"
                                >
                                  <FileEdit className="h-3 w-3" />
                                  <span>서식 작성</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void triggerTicketDownload(`/api/forms/${f.id}/download/docx`, `${f.title}.docx`)}
                                  className="chip-nowrap inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] font-medium text-[#71717a] hover:bg-black/[0.05] hover:text-[#18181b]"
                                >
                                  <FileText className="h-3 w-3" />
                                  <span>DOCX</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void triggerTicketDownload(`/api/forms/${f.id}/download/hwpx`, `${f.title}.hwpx`)}
                                  className="chip-nowrap inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] font-medium text-[#71717a] hover:bg-black/[0.05] hover:text-[#18181b]"
                                >
                                  <FileType2 className="h-3 w-3" />
                                  <span>HWPX</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void triggerTicketDownload(`/api/forms/${f.id}/download/xlsx`, `${f.title}.xlsx`)}
                                  className="chip-nowrap inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] font-medium text-[#71717a] hover:bg-black/[0.05] hover:text-[#18181b]"
                                >
                                  <FileSpreadsheet className="h-3 w-3" />
                                  <span>XLSX</span>
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Isolated Editorial Composer (typing never re-renders chat messages!) */}
      <ChatComposer
        mode={mode}
        busy={busy}
        instantMode={instantMode}
        tokenSaverMode={tokenSaverMode}
        doubleVerify={doubleVerify}
        selectedDocCount={selectedDocCount}
        onModeChange={onModeChange}
        onInstantToggle={onInstantToggle}
        onTokenSaverToggle={onTokenSaverToggle}
        onDoubleVerifyToggle={onDoubleVerifyToggle}
        onSend={onSend}
        onStopStream={onStopStream}
      />

      {/* Evidence Citations Popup Modal (when '팝업창으로 보기' is selected in Settings) */}
      {popupCitesMsg && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
          onClick={() => setPopupCitesMsg(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="근거 원문 보기"
            data-modal="citations-popup"
            className="modal-enter flex h-[min(84dvh,680px)] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-black/[0.09] bg-white shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex shrink-0 items-center justify-between gap-2 border-b border-black/[0.08] bg-[#fafaf9] px-5 py-3.5">
              <div className="flex min-w-0 items-center gap-2">
                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#0f4c81]/10 text-[#0f4c81]">
                  <BookOpen className="h-3.5 w-3.5" />
                </div>
                <div className="min-w-0">
                  <h3 className="truncate text-sm font-semibold text-[#18181b]">
                    근거 원문 보기 ({popupCitesMsg.citations.length}건)
                  </h3>
                  <p className="truncate text-[11px] text-[#71717a]">
                    쪽수 버튼을 누르면 해당 원문 페이지가 하이라이트와 함께 열립니다
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setPopupCitesMsg(null)}
                aria-label="닫기"
                className="rounded-lg p-1.5 text-[#71717a] hover:bg-black/[0.06] hover:text-[#18181b]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="settings-scroll flex-1 space-y-2.5 overflow-y-auto p-5">
              {popupCitesMsg.citations.map((c: Citation, idx: number) => (
                <div
                  key={`pop-${c.chunk_id}-${idx}`}
                  className="rounded-xl border border-black/[0.07] bg-[#fafaf9] p-3.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="chip-nowrap rounded bg-[#0f4c81]/10 px-1.5 py-0.5 text-[10px] font-bold text-[#0f4c81]">
                          근거 {idx + 1}
                        </span>
                        <span className="text-xs font-semibold text-[#18181b]">{c.doc_title}</span>
                        {c.via_xref && (
                          <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-[#0f4c81]/10 px-1.5 py-0.5 text-[10px] font-semibold text-[#0f4c81]">
                            <Link2 className="h-2.5 w-2.5" />
                            <span>{c.via_xref}</span>
                          </span>
                        )}
                      </div>
                      {(c.section_path || c.heading) && (
                        <p className="mt-0.5 truncate text-[11px] text-[#71717a]">
                          {[c.section_path, c.heading].filter(Boolean).join(' · ')}
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setPopupCitesMsg(null);
                        onOpenViewer(c.doc_id, c.page_start, c.excerpt);
                      }}
                      className="chip-nowrap inline-flex shrink-0 items-center gap-1 rounded-md bg-white px-2.5 py-1 text-[11px] font-semibold text-[#0f4c81] ring-1 ring-black/[0.08] transition hover:bg-[#ededeb]"
                    >
                      <Eye className="h-3 w-3" />
                      <span>p.{c.page_start}</span>
                    </button>
                  </div>
                  <p className="mt-2.5 whitespace-pre-line rounded-lg border border-black/[0.05] bg-white p-3 text-xs leading-relaxed text-[#27272a]">
                    {c.excerpt}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
});
ChatPanel.displayName = 'ChatPanel';
