import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookCheck,
  Eye,
  FileDiff,
  Loader2,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { StdDiffReport, StdManuscriptDraft } from '../types';
import { ConfirmModal } from './ConfirmModal';
import { ClauseDiffWorkbench } from './std/ClauseDiffWorkbench';

const CommaListInput: React.FC<{
  values: string[];
  onCommit: (next: string[]) => void;
  placeholder?: string;
  className?: string;
}> = ({ values, onCommit, placeholder, className }) => {
  const joined = values.join(', ');
  const [raw, setRaw] = useState(joined);
  const [focused, setFocused] = useState(false);

  useEffect(() => {
    if (!focused) setRaw(joined);
  }, [joined, focused]);

  const parse = (s: string) =>
    s
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean);

  return (
    <input
      type="text"
      value={raw}
      onFocus={() => setFocused(true)}
      onChange={(e) => {
        setRaw(e.target.value);
        onCommit(parse(e.target.value));
      }}
      onBlur={() => {
        setFocused(false);
        const parsed = parse(raw);
        onCommit(parsed);
        setRaw(parsed.join(', '));
      }}
      placeholder={placeholder}
      className={className}
    />
  );
};

interface EditorProps {
  boardId?: string;
  versionLabel: string;
  initialManuscript: StdManuscriptDraft;
  lawAudit: Array<{
    source: string;
    status: string;
    note: string;
    severity?: string;
    tier_higher?: string;
    article_ref?: string;
    remediation?: string;
  }>;
  finalizing: boolean;
  onFinalize: (edited: StdManuscriptDraft, version: string) => void;
  onClose: () => void;
}

export const StdManuscriptEditorModal: React.FC<EditorProps> = ({
  boardId,
  versionLabel,
  initialManuscript,
  lawAudit,
  finalizing,
  onFinalize,
  onClose,
}) => {
  const [ver, setVer] = useState(versionLabel);
  const [draft, setDraft] = useState<StdManuscriptDraft>(() => JSON.parse(JSON.stringify(initialManuscript)));
  const [liveAudit, setLiveAudit] = useState(lawAudit);
  const [activeTab, setActiveTab] = useState<'chapters' | 'forms' | 'audit'>('chapters');
  const [isDirty, setIsDirty] = useState(false);
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false);
  const [showLivePreview, setShowLivePreview] = useState(false);
  const [previewHtml, setPreviewHtml] = useState('');
  const [previewBusy, setPreviewBusy] = useState(false);
  const [auditErr, setAuditErr] = useState('');
  const [confirmDeleteArt, setConfirmDeleteArt] = useState<{ cIdx: number; aIdx: number; label: string } | null>(null);
  const [confirmDeleteForm, setConfirmDeleteForm] = useState<{ fIdx: number; title: string } | null>(null);

  useEffect(() => {
    setLiveAudit(lawAudit);
  }, [lawAudit]);

  useEffect(() => {
    if (!showLivePreview || !boardId) return;
    const timer = window.setTimeout(() => {
      setPreviewBusy(true);
      setAuditErr('');
      api
        .stdPreviewManuscript(boardId, {
          version_label: ver,
          manuscript: draft,
          law_audit: liveAudit as Array<Record<string, unknown>>,
        })
        .then((res) => setPreviewHtml(res.html || ''))
        .catch((err) => {
          setAuditErr(err instanceof Error ? err.message : '미리보기 생성에 실패했습니다.');
        })
        .finally(() => setPreviewBusy(false));
    }, 420);
    return () => window.clearTimeout(timer);
  }, [showLivePreview, boardId, draft, ver, liveAudit]);

  const handleRevalidateAudit = async () => {
    if (!boardId) return;
    setPreviewBusy(true);
    setAuditErr('');
    try {
      const res = await api.stdPreviewManuscript(boardId, {
        version_label: ver,
        manuscript: draft,
        law_audit: liveAudit as Array<Record<string, unknown>>,
        revalidate: true,
      });
      if (Array.isArray(res.law_audit)) {
        setLiveAudit(res.law_audit as typeof liveAudit);
      }
      if (res.html) setPreviewHtml(res.html);
    } catch (err) {
      setAuditErr(err instanceof Error ? err.message : '법규 위계 재검증에 실패했습니다.');
    } finally {
      setPreviewBusy(false);
    }
  };

  const requestClose = () => {
    if (finalizing) return;
    if (isDirty) setConfirmDiscardOpen(true);
    else onClose();
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (confirmDeleteArt) setConfirmDeleteArt(null);
        else if (confirmDeleteForm) setConfirmDeleteForm(null);
        else if (confirmDiscardOpen) setConfirmDiscardOpen(false);
        else if (!finalizing) {
          if (isDirty) setConfirmDiscardOpen(true);
          else onClose();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [confirmDeleteArt, confirmDeleteForm, confirmDiscardOpen, finalizing, isDirty, onClose]);

  const updateChapter = (cIdx: number, patch: Partial<StdManuscriptDraft['chapters'][number]>) => {
    setIsDirty(true);
    setDraft((prev) => ({
      ...prev,
      chapters: prev.chapters.map((ch, i) => (i === cIdx ? { ...ch, ...patch } : ch)),
    }));
  };

  const updateArticle = (
    cIdx: number,
    aIdx: number,
    patch: Partial<StdManuscriptDraft['chapters'][number]['articles'][number]>
  ) => {
    setIsDirty(true);
    setDraft((prev) => ({
      ...prev,
      chapters: prev.chapters.map((ch, i) =>
        i === cIdx
          ? { ...ch, articles: ch.articles.map((art, j) => (j === aIdx ? { ...art, ...patch } : art)) }
          : ch
      ),
    }));
  };

  const addArticle = (cIdx: number) => {
    setIsDirty(true);
    setDraft((prev) => ({
      ...prev,
      chapters: prev.chapters.map((ch, i) =>
        i === cIdx
          ? {
              ...ch,
              articles: [
                ...ch.articles,
                {
                  number: `제${ch.articles.length + 1}조`,
                  title: '새 조항',
                  body: '',
                  points: [],
                  practical_tip: '',
                },
              ],
            }
          : ch
      ),
    }));
  };

  const removeArticle = (cIdx: number, aIdx: number) => {
    setIsDirty(true);
    setDraft((prev) => ({
      ...prev,
      chapters: prev.chapters.map((ch, i) =>
        i === cIdx ? { ...ch, articles: ch.articles.filter((_, j) => j !== aIdx) } : ch
      ),
    }));
  };

  const updateForm = (fIdx: number, patch: Partial<NonNullable<StdManuscriptDraft['standard_forms']>[number]>) => {
    setIsDirty(true);
    setDraft((prev) => ({
      ...prev,
      standard_forms: (prev.standard_forms || []).map((fm, i) => (i === fIdx ? { ...fm, ...patch } : fm)),
    }));
  };

  const conflictCnt = liveAudit.filter((a) => a.status.includes('충돌')).length;
  const warnCnt = liveAudit.filter((a) => a.status.includes('권고') || a.status.includes('보완')).length;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-3 backdrop-blur-xs sm:p-5"
      onClick={requestClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="출판 전 원고 초안 검토 · 직접 편집"
        data-modal="std-manuscript-editor"
        className={`flex h-[min(90dvh,840px)] w-full flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-surface shadow-2xl ${showLivePreview ? 'max-w-[96vw]' : 'max-w-5xl'}`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-lx-ink">
              출판 전 원고 초안 검토 · 직접 편집 {isDirty ? '· 수정됨' : ''}
            </h3>
            <p className="mt-0.5 text-[11.5px] text-lx-muted">
              장·조항 본문과 표준 서식 항목을 최종 확인·수정한 뒤 PDF · Word · 한글(HWPX) 3종으로 한 번에 조판합니다.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {boardId && (
              <button
                type="button"
                onClick={() => setShowLivePreview((v) => !v)}
                className={`lx-focus-ring inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition ${
                  showLivePreview
                    ? 'border-lx-accent bg-lx-accent-soft text-lx-accent'
                    : 'border-lx-border bg-lx-elevated text-lx-ink hover:bg-lx-hover'
                }`}
              >
                <Eye className="h-3.5 w-3.5" />
                <span>{showLivePreview ? '미리보기 닫기' : 'A4 미리보기'}</span>
              </button>
            )}
            <button
              type="button"
              disabled={finalizing}
              onClick={requestClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover disabled:opacity-40"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Title + Sub-tabs */}
        <div className="space-y-2.5 border-b border-lx-border bg-lx-subtle px-5 py-3">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-12">
            <input
              type="text"
              value={draft.title}
              onChange={(e) => {
                setIsDirty(true);
                setDraft({ ...draft, title: e.target.value });
              }}
              placeholder="규정집 공식 제목"
              className="rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-semibold text-lx-ink sm:col-span-6"
            />
            <input
              type="text"
              value={draft.subtitle || ''}
              onChange={(e) => {
                setIsDirty(true);
                setDraft({ ...draft, subtitle: e.target.value });
              }}
              placeholder="부제목"
              className="rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs text-lx-ink-2 sm:col-span-4"
            />
            <input
              type="text"
              value={ver}
              onChange={(e) => {
                setIsDirty(true);
                setVer(e.target.value);
              }}
              placeholder="판본 (예: v1.0)"
              className="rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-semibold text-lx-accent sm:col-span-2"
            />
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setActiveTab('chapters')}
              className={`chip-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold ${
                activeTab === 'chapters' ? 'bg-lx-ink text-lx-surface' : 'bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover'
              }`}
            >
              본문 장 · 조항 ({draft.chapters.length}개 장)
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('forms')}
              className={`chip-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold ${
                activeTab === 'forms' ? 'bg-lx-ink text-lx-surface' : 'bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover'
              }`}
            >
              표준 서식 ({(draft.standard_forms || []).length}종)
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('audit')}
              className={`chip-nowrap inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold ${
                activeTab === 'audit' ? 'bg-lx-accent text-lx-accent-ink' : 'bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover'
              }`}
            >
              <span>법규 위계 감사 ({liveAudit.length}건)</span>
              {conflictCnt > 0 && (
                <span className="rounded bg-red-600 px-1.5 py-0.5 text-[11.5px] font-semibold text-white">충돌 {conflictCnt}</span>
              )}
              {conflictCnt === 0 && warnCnt > 0 && (
                <span className="rounded bg-amber-500 px-1.5 py-0.5 text-[11.5px] font-semibold text-white">권고 {warnCnt}</span>
              )}
            </button>
          </div>
        </div>

        {/* Scrollable Body + Side-by-Side A4 Live Preview (available on ALL tabs) */}
        <div className={`min-h-0 flex-1 overflow-hidden ${showLivePreview ? 'grid grid-cols-1 lg:grid-cols-2' : 'flex flex-col'}`}>
        <div className="min-h-0 flex-1 overflow-y-auto p-5 space-y-4">
          {auditErr && (
            <div className="rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-xs text-lx-danger-ink">
              {auditErr}
            </div>
          )}
          {activeTab === 'chapters' && (
            <>
              <div className="rounded-xl border border-lx-border bg-lx-surface p-3.5 space-y-1.5">
                <label className="text-[11.5px] font-semibold text-lx-ink-2">표지 요약문</label>
                <textarea
                  rows={2}
                  value={draft.executive_summary || ''}
                  onChange={(e) => {
                    setIsDirty(true);
                    setDraft({ ...draft, executive_summary: e.target.value });
                  }}
                  className="w-full rounded-lg border border-lx-border bg-lx-elevated p-2.5 text-xs leading-relaxed text-lx-ink"
                />
              </div>

              {draft.chapters.map((ch, cIdx) => (
                <div key={cIdx} className="rounded-xl border border-lx-border bg-lx-elevated p-4 space-y-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={ch.title}
                      onChange={(e) => updateChapter(cIdx, { title: e.target.value })}
                      className="min-w-0 flex-1 rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-xs font-bold text-lx-ink"
                    />
                    <button
                      type="button"
                      onClick={() => addArticle(cIdx)}
                      className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-accent-soft"
                    >
                      <Plus className="h-3 w-3" />
                      <span>조항 추가</span>
                    </button>
                  </div>

                  <div className="space-y-2.5">
                    {ch.articles.map((art, aIdx) => (
                      <div key={aIdx} className="rounded-lg border border-lx-border bg-lx-surface p-3 space-y-2">
                        <div className="flex items-center gap-2">
                          <input
                            type="text"
                            value={art.number}
                            onChange={(e) => updateArticle(cIdx, aIdx, { number: e.target.value })}
                            className="w-20 rounded-md border border-lx-border bg-lx-elevated px-2 py-1 text-xs font-bold text-lx-accent"
                          />
                          <input
                            type="text"
                            value={art.title}
                            onChange={(e) => updateArticle(cIdx, aIdx, { title: e.target.value })}
                            className="min-w-0 flex-1 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-xs font-semibold text-lx-ink"
                          />
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteArt({ cIdx, aIdx, label: `${art.number} ${art.title}` })}
                            title="조항 삭제"
                            aria-label={`${art.number} 조항 삭제`}
                            className="rounded p-1 text-lx-faint hover:bg-lx-danger-bg hover:text-lx-danger-ink"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                        <textarea
                          rows={2}
                          value={art.body}
                          onChange={(e) => updateArticle(cIdx, aIdx, { body: e.target.value })}
                          placeholder="조항 본문"
                          className="w-full rounded-md border border-lx-border bg-lx-elevated p-2 text-xs leading-relaxed text-lx-ink"
                        />
                        <input
                          type="text"
                          value={art.practical_tip || ''}
                          onChange={(e) => updateArticle(cIdx, aIdx, { practical_tip: e.target.value })}
                          placeholder="실무 가이드 한 줄 메모 (선택)"
                          className="w-full rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] text-lx-ink-2"
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </>
          )}

          {activeTab === 'forms' && (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs text-lx-ink-2">
                  편찬 완료 후 오른쪽 [서식·표 보관함]에 1클릭 등록하여 전 교역자가 바로 작성·출력할 수 있습니다.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setIsDirty(true);
                    setDraft((prev) => ({
                      ...prev,
                      standard_forms: [
                        ...(prev.standard_forms || []),
                        {
                          title: '새 표준 행정 서식',
                          purpose: '교회 공식 행정 제출용',
                          fields: ['작성일', '소속 부서', '성명 / 직분', '연락처', '상세 내용 및 사유'],
                        },
                      ],
                    }));
                  }}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-ink px-3 py-1.5 text-xs font-semibold text-lx-surface"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>서식 추가</span>
                </button>
              </div>
              {(draft.standard_forms || []).map((fm, fIdx) => (
                <div key={fIdx} className="rounded-xl border border-lx-border bg-lx-surface p-4 space-y-2.5">
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      value={fm.title}
                      onChange={(e) => updateForm(fIdx, { title: e.target.value })}
                      className="min-w-0 flex-1 rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-semibold text-lx-ink"
                    />
                    <button
                      type="button"
                      aria-label={`${fm.title} 서식 삭제`}
                      onClick={() => setConfirmDeleteForm({ fIdx, title: fm.title })}
                      className="rounded p-1.5 text-lx-faint hover:bg-lx-danger-bg hover:text-lx-danger-ink"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <input
                    type="text"
                    value={fm.purpose || ''}
                    onChange={(e) => updateForm(fIdx, { purpose: e.target.value })}
                    placeholder="서식 용도"
                    className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs text-lx-ink"
                  />
                  <div>
                    <label className="mb-1 block text-[11.5px] font-medium text-lx-muted">
                      기입 항목 (쉼표로 구분)
                    </label>
                    <CommaListInput
                      values={fm.fields || []}
                      onCommit={(nextFields) => updateForm(fIdx, { fields: nextFields })}
                      placeholder="성명, 소속, 사유, 날짜..."
                      className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs text-lx-ink"
                    />
                  </div>
                </div>
              ))}
            </div>
          )}

          {activeTab === 'audit' && (
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
                <span className="text-[11.5px] font-semibold text-lx-muted">
                  4등급 규범 위계 자동 감사 (헌법 &gt; 정관 &gt; 시행세칙 &gt; 내규·초안)
                </span>
                {boardId && (
                  <button
                    type="button"
                    disabled={previewBusy}
                    onClick={() => void handleRevalidateAudit()}
                    className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-accent-border bg-lx-accent-soft px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent disabled:opacity-50"
                  >
                    <RefreshCw className={`h-3 w-3 ${previewBusy ? 'animate-pulse' : ''}`} />
                    <span>재검증</span>
                  </button>
                )}
              </div>
              {liveAudit.length === 0 ? (
                <div className="rounded-xl border border-dashed border-lx-border-strong p-8 text-center text-xs text-lx-faint">
                  상위 법규 대조 결과가 없습니다. 위 재검증 버튼을 눌러 감사를 실행할 수 있습니다.
                </div>
              ) : (
                liveAudit.map((la, i) => {
                  const isConflict = la.status.includes('충돌') || la.severity === 'critical';
                  const isWarn = la.status.includes('권고') || la.status.includes('보완') || la.severity === 'warning';
                  return (
                    <div
                      key={i}
                      className={`rounded-xl border p-3.5 space-y-1 ${
                        isConflict
                          ? 'border-lx-danger-ink/30 bg-lx-danger-bg/60'
                          : isWarn
                            ? 'border-lx-warn-ink/30 bg-lx-warn-bg/60'
                            : 'border-lx-positive-ink/25 bg-lx-positive-bg/45'
                      }`}
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        {isConflict ? (
                          <ShieldAlert className="h-4 w-4 text-lx-danger-ink" />
                        ) : isWarn ? (
                          <AlertTriangle className="h-4 w-4 text-lx-warn-ink" />
                        ) : (
                          <ShieldCheck className="h-4 w-4 text-lx-positive-ink" />
                        )}
                        <span
                          className={`chip-nowrap rounded border px-2 py-0.5 text-[11.5px] font-bold ${
                            isConflict
                              ? 'border-lx-danger-ink/25 bg-lx-danger-bg text-lx-danger-ink'
                              : isWarn
                                ? 'border-lx-warn-ink/25 bg-lx-warn-bg text-lx-warn-ink'
                                : 'border-lx-positive-ink/25 bg-lx-positive-bg text-lx-positive-ink'
                          }`}
                        >
                          {la.status}
                        </span>
                        {la.tier_higher && (
                          <span className="rounded bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-medium text-lx-ink-2">
                            {la.tier_higher}
                          </span>
                        )}
                        <strong className="text-xs text-lx-ink">{la.source}</strong>
                      </div>
                      <p className="text-xs leading-relaxed text-lx-ink-2">{la.note}</p>
                      {la.remediation && (
                        <p className="text-[11.5px] font-semibold text-lx-accent">
                          조치 권고: {la.remediation}
                        </p>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}
        </div>
        {showLivePreview && (
          <div className="flex min-h-[280px] flex-col overflow-hidden border-t border-lx-border bg-white lg:border-t-0 lg:border-l">
            <div className="flex shrink-0 items-center justify-between border-b border-lx-border bg-lx-rail px-3 py-1.5 text-[11.5px] font-semibold text-lx-ink">
              <span>실시간 A4 조판 미리보기</span>
              {previewBusy && <span className="text-lx-muted">갱신 중…</span>}
            </div>
            <iframe
              title="A4 미리보기"
              sandbox="allow-same-origin"
              srcDoc={previewHtml || '<p style="padding:24px;font-family:sans-serif;color:#64748b;">미리보기를 불러오는 중…</p>'}
              className="min-h-0 flex-1 w-full border-0 bg-white"
            />
          </div>
        )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-lx-border bg-lx-surface px-5 py-3">
          <span className="text-[11.5px] text-lx-muted">
            최종 조판 시 PDF · Word(.docx) · 한글(.hwpx) 3종이 동시 생성됩니다.
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={finalizing}
              onClick={requestClose}
              className="chip-nowrap rounded-lg px-3.5 py-2 text-xs font-medium text-lx-muted hover:bg-lx-hover disabled:opacity-40"
            >
              취소
            </button>
            <button
              type="button"
              disabled={finalizing}
              onClick={async () => {
                try {
                  await onFinalize(draft, ver);
                  setIsDirty(false);
                } catch (err) {
                  setAuditErr(err instanceof Error ? err.message : '최종 조판에 실패했습니다.');
                }
              }}
              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-2 text-xs font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-50"
            >
              {finalizing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BookCheck className="h-3.5 w-3.5" />}
              <span>{finalizing ? '조판 중...' : '편집본으로 PDF · Word · HWPX 최종 조판'}</span>
            </button>
          </div>
        </div>
      </div>
      <ConfirmModal
        open={Boolean(confirmDeleteArt)}
        title="조항 삭제"
        description={`'${confirmDeleteArt?.label || ''}' 조항을 삭제하시겠습니까?`}
        confirmLabel="삭제"
        tone="danger"
        onConfirm={() => {
          if (confirmDeleteArt) removeArticle(confirmDeleteArt.cIdx, confirmDeleteArt.aIdx);
          setConfirmDeleteArt(null);
        }}
        onCancel={() => setConfirmDeleteArt(null)}
      />
      <ConfirmModal
        open={Boolean(confirmDeleteForm)}
        title="표준 서식 삭제"
        description={`'${confirmDeleteForm?.title || ''}' 서식을 삭제하시겠습니까?`}
        confirmLabel="삭제"
        tone="danger"
        onConfirm={() => {
          if (confirmDeleteForm) {
            setIsDirty(true);
            setDraft((prev) => ({
              ...prev,
              standard_forms: (prev.standard_forms || []).filter((_, i) => i !== confirmDeleteForm.fIdx),
            }));
          }
          setConfirmDeleteForm(null);
        }}
        onCancel={() => setConfirmDeleteForm(null)}
      />
      <ConfirmModal
        open={confirmDiscardOpen}
        title="저장하지 않은 수정 내용이 있습니다"
        description="원고 편집 창을 닫으면 수정 중인 내용이 사라집니다. 닫으시겠습니까?"
        confirmLabel="저장 안 하고 닫기"
        tone="warning"
        onConfirm={() => {
          setConfirmDiscardOpen(false);
          onClose();
        }}
        onCancel={() => setConfirmDiscardOpen(false)}
      />
    </div>
  );
};

interface DiffModalProps {
  title: string;
  diffReport: StdDiffReport;
  onClose: () => void;
}

export const StdDiffModal: React.FC<DiffModalProps> = ({ title, diffReport, onClose }) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-3 backdrop-blur-xs sm:p-5"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`신·구조문 대조표 ${title}`}
        data-modal="std-diff"
        className="flex h-[min(86dvh,780px)] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <FileDiff className="h-4 w-4 shrink-0 text-lx-accent" />
              <h3 className="truncate text-sm font-semibold text-lx-ink">
                신·구조문 대조표 · {title}
              </h3>
            </div>
            <p className="mt-0.5 font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
              {diffReport.prev_version || '이전 판본'} → {diffReport.curr_version || '현재 판본'} · 신설 {diffReport.added_count || 0}건 · 개정 {diffReport.modified_count || 0}건 · 삭제 {diffReport.removed_count || 0}건 · 현행 유지 {diffReport.unchanged_count || 0}건
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => window.print()}
              className="chip-nowrap rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink transition hover:bg-lx-hover"
            >
              인쇄
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="settings-scroll flex-1 overflow-y-auto p-5">
          <ClauseDiffWorkbench diffReport={diffReport} />
        </div>

        <div className="flex justify-end border-t border-lx-border bg-lx-rail px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="chip-nowrap rounded-lg bg-lx-ink px-4 py-1.5 text-xs font-semibold text-lx-surface"
          >
            닫기
          </button>
        </div>
      </div>
    </div>
  );
};
