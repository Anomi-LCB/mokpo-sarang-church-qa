import React, { useEffect, useState } from 'react';
import { ArrowRightLeft, BookOpen, Loader2, X } from 'lucide-react';
import { api } from '../../api';
import type { DocumentItem, LecturePlan, StdBoard, StdPublication } from '../../types';
import { LxSkeleton } from '../ui/LxPrimitives';

interface Props {
  open: boolean;
  notebookId: string;
  onTranspiled: (plan: LecturePlan) => void;
  onClose: () => void;
}

export const PolicyTranspilerModal: React.FC<Props> = ({
  open,
  notebookId,
  onTranspiled,
  onClose,
}) => {
  const [sourceKind, setSourceKind] = useState<'pub' | 'doc'>('pub');
  const [publications, setPublications] = useState<Array<StdPublication & { board_title?: string }>>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedPubId, setSelectedPubId] = useState('');
  const [selectedDocId, setSelectedDocId] = useState('');
  const [targetAudience, setTargetAudience] = useState<'officer_training' | 'congregation' | 'new_staff'>('officer_training');
  const [durationMinutes, setDurationMinutes] = useState(40);
  const [loadingList, setLoadingList] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoadingList(true);
    setError('');
    Promise.all([
      api.stdListBoards().catch(() => [] as StdBoard[]),
      api.listDocuments(notebookId).catch(() => [] as DocumentItem[]),
    ])
      .then(async ([boards, docList]) => {
        if (!active) return;
        setDocs(docList);
        if (docList.length > 0 && !selectedDocId) setSelectedDocId(docList[0].id);
        const pubAcc: Array<StdPublication & { board_title?: string }> = [];
        for (const b of boards.slice(0, 12)) {
          try {
            const det = await api.stdGetBoard(b.id);
            for (const p of det.publications || []) {
              pubAcc.push({ ...p, board_title: b.title });
            }
          } catch {
            // ignore
          }
        }
        if (!active) return;
        setPublications(pubAcc);
        if (pubAcc.length > 0) {
          setSelectedPubId(pubAcc[0].id);
          setSourceKind('pub');
        } else {
          setSourceKind('doc');
        }
      })
      .finally(() => {
        if (active) setLoadingList(false);
      });
    return () => {
      active = false;
    };
  }, [open, notebookId]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onClose]);

  if (!open) return null;

  const handleTranspile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.lectureTranspileFromPolicy({
        pub_id: sourceKind === 'pub' ? selectedPubId : undefined,
        doc_id: sourceKind === 'doc' ? selectedDocId : undefined,
        target_audience: targetAudience,
        duration_minutes: durationMinutes,
      });
      onTranspiled(res.plan);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : '행정규정 → 강단·교재 자동 변환에 실패했습니다.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={() => {
        if (!busy) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="행정규정 → 강단·교재 자동 변환기"
        data-modal="policy-transpiler"
        className="modal-enter w-full max-w-lg overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="flex items-center gap-2">
            <ArrowRightLeft className="h-4 w-4 text-lx-accent" />
            <div>
              <h3 className="text-sm font-bold text-lx-ink">행정규정 → 강단·교재 자동 번역기</h3>
              <p className="text-[11.5px] text-lx-muted">
                확정 규정집·정관을 직분자 교육 강의안 · 빈칸 학습지 · 공지 카드키트로 즉시 변환합니다
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="닫기"
            className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleTranspile} className="space-y-4 p-5">
          {loadingList ? (
            <div className="space-y-2 py-4 text-center text-xs text-lx-muted">
              <LxSkeleton lines={3} />
              <div>변환 가능한 규정집·문서 목록 불러오는 중...</div>
            </div>
          ) : (
            <>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setSourceKind('pub')}
                  disabled={publications.length === 0}
                  className={`flex-1 rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                    sourceKind === 'pub'
                      ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                      : 'border-lx-border bg-lx-rail text-lx-muted'
                  } disabled:opacity-40`}
                >
                  표준화실 편찬본 ({publications.length})
                </button>
                <button
                  type="button"
                  onClick={() => setSourceKind('doc')}
                  className={`flex-1 rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                    sourceKind === 'doc'
                      ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                      : 'border-lx-border bg-lx-rail text-lx-muted'
                  }`}
                >
                  서고 규정·헌법 문서 ({docs.length})
                </button>
              </div>

              {sourceKind === 'pub' ? (
                <label className="block text-xs font-semibold text-lx-ink">
                  원본 규정집 판본 선택
                  <select
                    value={selectedPubId}
                    onChange={(e) => setSelectedPubId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-2 text-xs text-lx-ink"
                  >
                    {publications.map((p) => (
                      <option key={p.id} value={p.id}>
                        [{p.version_label}] {p.board_title ? `${p.board_title} — ` : ''}{p.title}
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                <label className="block text-xs font-semibold text-lx-ink">
                  원본 서고 문서 선택
                  <select
                    value={selectedDocId}
                    onChange={(e) => setSelectedDocId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-2 text-xs text-lx-ink"
                  >
                    {docs.map((d) => (
                      <option key={d.id} value={d.id}>
                        [{d.category}] {d.title} ({d.page_count}쪽)
                      </option>
                    ))}
                  </select>
                </label>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="block text-xs font-semibold text-lx-ink">
                  수강 대상
                  <select
                    value={targetAudience}
                    onChange={(e) =>
                      setTargetAudience(e.target.value as 'officer_training' | 'congregation' | 'new_staff')
                    }
                    className="mt-1 w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-2 text-xs text-lx-ink"
                  >
                    <option value="officer_training">제직·임직자 훈련용</option>
                    <option value="congregation">전교인·공동의회 안내용</option>
                    <option value="new_staff">신규 교역자·직원 온보딩</option>
                  </select>
                </label>
                <label className="block text-xs font-semibold text-lx-ink">
                  강의 시간 (분)
                  <input
                    type="number"
                    min={10}
                    max={180}
                    value={durationMinutes}
                    onChange={(e) => setDurationMinutes(Math.max(10, Number(e.target.value) || 40))}
                    className="mt-1 w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-2 text-xs text-lx-ink"
                  />
                </label>
              </div>
            </>
          )}

          {error && (
            <div className="rounded-lg border border-lx-border bg-lx-danger-bg px-3 py-2 text-xs text-lx-danger-ink">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 border-t border-lx-border pt-3">
            <button
              type="button"
              disabled={busy}
              onClick={onClose}
              className="rounded-lg border border-lx-border bg-lx-surface px-3.5 py-1.5 text-xs font-medium text-lx-muted hover:text-lx-ink"
            >
              취소
            </button>
            <button
              type="submit"
              disabled={busy || loadingList || (sourceKind === 'pub' ? !selectedPubId : !selectedDocId)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-1.5 text-xs font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-45"
            >
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BookOpen className="h-3.5 w-3.5" />}
              <span>{busy ? '강의안·교재 생성 중...' : '1클릭 강의안·교재 생성'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
