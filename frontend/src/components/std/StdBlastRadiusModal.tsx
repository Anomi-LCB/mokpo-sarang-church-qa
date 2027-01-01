import React, { useEffect, useState } from 'react';
import { AlertTriangle, FileText, FolderKanban, GraduationCap, Loader2, Radar, ShieldAlert, X } from 'lucide-react';
import { api } from '../../api';
import type { BlastRadiusReport } from '../../types';
import { CodexBlastRadius } from '../ui/CodexGraphics';
import { LxSkeleton } from '../ui/LxPrimitives';

interface Props {
  open: boolean;
  boardId: string;
  boardTitle: string;
  onCreateFollowupFlag?: (summaryText: string) => Promise<void> | void;
  onClose: () => void;
}

export const StdBlastRadiusModal: React.FC<Props> = ({
  open,
  boardId,
  boardTitle,
  onCreateFollowupFlag,
  onClose,
}) => {
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<BlastRadiusReport | null>(null);
  const [error, setError] = useState('');
  const [flagBusy, setFlagBusy] = useState(false);
  const [flagDone, setFlagDone] = useState(false);

  useEffect(() => {
    if (!open || !boardId) return;
    let active = true;
    setLoading(true);
    setReport(null);
    setError('');
    setFlagDone(false);
    api
      .stdBlastRadius({ board_id: boardId })
      .then((res) => {
        if (active) setReport(res);
      })
      .catch((e) => {
        if (active) {
          setError(e instanceof Error ? e.message : '법규 파급도 분석을 불러오지 못했습니다.');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, boardId]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !flagBusy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, flagBusy, onClose]);

  if (!open) return null;

  const totalImpacts =
    (report?.confirmed_refs.length || 0) +
    (report?.semantic_suspects.length || 0) +
    (report?.impacted_forms.length || 0) +
    (report?.impacted_boards.length || 0) +
    (report?.impacted_lectures.length || 0);

  const handleFlag = async () => {
    if (!report || !onCreateFollowupFlag || flagBusy) return;
    setFlagBusy(true);
    try {
      const summary = [
        `[법규 파급도 플래그] ${boardTitle}`,
        `- 확정 참조: ${report.confirmed_refs.length}건, 의미 추정: ${report.semantic_suspects.length}건`,
        `- 영향 서식 ${report.impacted_forms.length}건, 표준화 과제 ${report.impacted_boards.length}건, 강의안 ${report.impacted_lectures.length}건`,
        report.deontic_warnings.length > 0
          ? `- 규범 충돌 경고: ${report.deontic_warnings.map((w) => w.message).join(' / ')}`
          : '',
      ]
        .filter(Boolean)
        .join('\n');
      await onCreateFollowupFlag(summary);
      setFlagDone(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : '수정 플래그 생성에 실패했습니다.');
    } finally {
      setFlagBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={() => !flagBusy && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`법규 파급도 레이더: ${boardTitle}`}
        data-modal="blast-radius"
        className="modal-enter flex h-[min(86dvh,740px)] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            <CodexBlastRadius className="h-8 w-8 shrink-0 text-lx-accent" />
            <div className="min-w-0">
              <h3 className="truncate text-sm font-bold text-lx-ink">
                법규 파급도 레이더 · {boardTitle}
              </h3>
              <p className="truncate text-[11.5px] text-lx-muted">
                개정안이 영향을 미치는 연관 조문 · 서식 · 다른 표준화 과제 · 강의안을 2단계로 탐지합니다
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={flagBusy}
            onClick={onClose}
            aria-label="닫기"
            className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="settings-scroll flex-1 space-y-4 overflow-y-auto p-5">
          {loading ? (
            <div className="space-y-3 py-6 text-xs text-lx-muted">
              <LxSkeleton lines={4} />
              <div className="text-center">역참조 그래프 · 규범 5-튜플 분석 중...</div>
            </div>
          ) : error ? (
            <div className="rounded-xl border border-lx-border bg-lx-warn-bg p-4 text-xs text-lx-warn-ink">
              {error}
            </div>
          ) : report ? (
            <>
              {/* 5-Tuple Deontic Linter Warnings */}
              {report.deontic_warnings.length > 0 && (
                <section className="space-y-2 rounded-xl border border-lx-border bg-lx-warn-bg p-3.5">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-lx-warn-ink">
                    <ShieldAlert className="h-4 w-4" />
                    <span>5-튜플 규범 논리 검증 경고 ({report.deontic_warnings.length}건)</span>
                  </div>
                  <ul className="space-y-1.5 text-xs text-lx-ink">
                    {report.deontic_warnings.map((w, idx) => {
                      const rec = w as unknown as Record<string, string>;
                      const label = rec.clause_label || rec.clause || '';
                      return (
                        <li key={idx} className="rounded-lg bg-lx-elevated/80 px-3 py-2">
                          {label && <span className="mr-1.5 font-mono font-semibold text-lx-accent">[{label}]</span>}
                          <span>{w.message}</span>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}

              {/* Tier 1: Confirmed References */}
              <section className="space-y-2 rounded-xl border border-lx-border bg-lx-surface p-4">
                <div className="flex items-center justify-between">
                  <h4 className="flex items-center gap-1.5 text-xs font-bold text-lx-ink">
                    <Radar className="h-3.5 w-3.5 text-lx-accent" />
                    <span>1단계 · 확정 역참조 조문 ({report.confirmed_refs.length}건)</span>
                  </h4>
                </div>
                {report.confirmed_refs.length === 0 ? (
                  <p className="text-xs text-lx-muted">직접 역참조되는 외부 조문이 감지되지 않았습니다.</p>
                ) : (
                  <div className="divide-y divide-lx-border">
                    {report.confirmed_refs.map((ref, idx) => {
                      const rec = ref as unknown as Record<string, string | number>;
                      const clauseLabel = String(rec.heading || rec.ref_target || rec.clause || '');
                      const snippetText = String(rec.excerpt || rec.snippet || '');
                      return (
                        <div key={idx} className="py-2 text-xs">
                          <div className="flex items-center justify-between gap-2 font-semibold text-lx-ink">
                            <span>{ref.doc_title} {clauseLabel ? `· ${clauseLabel}` : ''}</span>
                            {ref.page && <span className="font-mono text-[11.5px] text-lx-accent">p.{ref.page}</span>}
                          </div>
                          {snippetText && <p className="mt-1 text-[11.5px] text-lx-muted">{snippetText}</p>}
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* Tier 2: Semantic Suspects */}
              <section className="space-y-2 rounded-xl border border-lx-border bg-lx-surface p-4">
                <h4 className="flex items-center gap-1.5 text-xs font-bold text-lx-ink">
                  <AlertTriangle className="h-3.5 w-3.5 text-lx-warn-ink" />
                  <span>2단계 · 의미 연관 추정 문서 ({report.semantic_suspects.length}건)</span>
                </h4>
                {report.semantic_suspects.length === 0 ? (
                  <p className="text-xs text-lx-muted">의미적으로 충돌 가능성이 있는 연관 조문이 없습니다.</p>
                ) : (
                  <div className="divide-y divide-lx-border">
                    {report.semantic_suspects.map((s, idx) => {
                      const rec = s as unknown as Record<string, string | number>;
                      const snippetText = String(rec.excerpt || rec.snippet || '');
                      return (
                        <div key={idx} className="py-2 text-xs">
                          <div className="flex items-center justify-between gap-2 font-semibold text-lx-ink-2">
                            <span>{s.doc_title}</span>
                            {s.page && <span className="font-mono text-[11.5px] text-lx-muted">p.{s.page}</span>}
                          </div>
                          {snippetText && <p className="mt-1 text-[11.5px] text-lx-muted">{snippetText}</p>}
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* Linked Forms, Boards & Lectures */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-lx-border bg-lx-rail p-3">
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-lx-ink">
                    <FileText className="h-3.5 w-3.5 text-lx-accent" />
                    <span>영향 서식 ({report.impacted_forms.length})</span>
                  </div>
                  {report.impacted_forms.length === 0 ? (
                    <p className="text-[11.5px] text-lx-muted">없음</p>
                  ) : (
                    <ul className="space-y-1 text-[11.5px] text-lx-ink-2">
                      {report.impacted_forms.map((f) => (
                        <li key={f.id} className="truncate">· {f.title}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="rounded-xl border border-lx-border bg-lx-rail p-3">
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-lx-ink">
                    <FolderKanban className="h-3.5 w-3.5 text-lx-accent" />
                    <span>영향 표준화 과제 ({report.impacted_boards.length})</span>
                  </div>
                  {report.impacted_boards.length === 0 ? (
                    <p className="text-[11.5px] text-lx-muted">없음</p>
                  ) : (
                    <ul className="space-y-1 text-[11.5px] text-lx-ink-2">
                      {report.impacted_boards.map((b) => (
                        <li key={b.id} className="truncate">
                          · {b.masked ? '비공개 그룹 과제' : b.title}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="rounded-xl border border-lx-border bg-lx-rail p-3">
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-lx-ink">
                    <GraduationCap className="h-3.5 w-3.5 text-lx-accent" />
                    <span>영향 강의안 ({report.impacted_lectures.length})</span>
                  </div>
                  {report.impacted_lectures.length === 0 ? (
                    <p className="text-[11.5px] text-lx-muted">없음</p>
                  ) : (
                    <ul className="space-y-1 text-[11.5px] text-lx-ink-2">
                      {report.impacted_lectures.map((l) => (
                        <li key={l.id} className="truncate">· {l.title}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-lx-border bg-lx-rail px-5 py-3">
          <span className="text-[11.5px] text-lx-muted">
            총 파급 항목 {totalImpacts}건 · 비공개 그룹은 권한에 따라 자동 마스킹됩니다
          </span>
          <div className="flex items-center gap-2">
            {onCreateFollowupFlag && report && totalImpacts > 0 && (
              <button
                type="button"
                disabled={flagBusy || flagDone}
                onClick={() => void handleFlag()}
                className="chip-nowrap rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-50"
              >
                {flagDone ? '수정 플래그 생성됨' : flagBusy ? '생성 중...' : '영향 과제/강의 수정 플래그 생성'}
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="chip-nowrap rounded-lg border border-lx-border bg-lx-elevated px-4 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover"
            >
              닫기
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
