import React, { useEffect } from 'react';
import { X } from 'lucide-react';
import type { CollabGroup, StdConfig } from '../../types';
import { DEFAULT_CATEGORY_NAMES, DEFAULT_WORK_TYPE_NAMES } from './stdHelpers';

interface StdCreateBoardModalProps {
  stdConfig: StdConfig | null;
  isAdmin: boolean;
  leaderGroups: CollabGroup[];
  busy: boolean;
  newTitle: string;
  setNewTitle: (v: string) => void;
  newCat: string;
  setNewCat: (v: string) => void;
  newWorkType: string;
  setNewWorkType: (v: string) => void;
  newDeadline: string;
  setNewDeadline: (v: string) => void;
  newQuorumTarget: number;
  setNewQuorumTarget: (v: number) => void;
  newGroupId: string;
  setNewGroupId: (v: string) => void;
  newDesc: string;
  setNewDesc: (v: string) => void;
  newVoteVis: 'named' | 'anonymous';
  setNewVoteVis: (v: 'named' | 'anonymous') => void;
  newAllowChange: boolean;
  setNewAllowChange: (v: boolean) => void;
  newSubAnon: boolean;
  setNewSubAnon: (v: boolean) => void;
  newAutoRoute: boolean;
  setNewAutoRoute: (v: boolean) => void;
  onSubmit: (e: React.FormEvent) => void;
  onOpenConfig: () => void;
  onClose: () => void;
}

export const StdCreateBoardModal: React.FC<StdCreateBoardModalProps> = ({
  stdConfig,
  isAdmin,
  leaderGroups,
  busy,
  newTitle,
  setNewTitle,
  newCat,
  setNewCat,
  newWorkType,
  setNewWorkType,
  newDeadline,
  setNewDeadline,
  newQuorumTarget,
  setNewQuorumTarget,
  newGroupId,
  setNewGroupId,
  newDesc,
  setNewDesc,
  newVoteVis,
  setNewVoteVis,
  newAllowChange,
  setNewAllowChange,
  newSubAnon,
  setNewSubAnon,
  newAutoRoute,
  setNewAutoRoute,
  onSubmit,
  onOpenConfig,
  onClose,
}) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="modal-enter max-h-[92dvh] w-full max-w-lg overflow-y-auto rounded-xl border border-lx-border bg-lx-elevated p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-black/[0.07] pb-3">
          <h3 className="text-sm font-semibold text-lx-ink">새 행정 표준화 모집 게시글 개설</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="rounded-lg p-1 text-lx-muted hover:bg-black/[0.05]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={onSubmit} className="mt-4 space-y-3.5">
          <div>
            <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">모집 게시글 제목</label>
            <input
              type="text"
              required
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="예: 2026 재정·지출결의서 행정 표준화"
              className="w-full rounded-lg border border-black/[0.1] px-3 py-2 text-xs lx-focus-ring focus:border-lx-ink"
            />
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between gap-2">
              <label className="text-[11.5px] font-semibold text-lx-ink-2">교회 부서 · 행정 분류</label>
              <button
                type="button"
                onClick={onOpenConfig}
                className="text-[11.5px] font-medium text-lx-accent hover:underline"
              >
                분류·결재선 편집
              </button>
            </div>
            <div className="mb-1.5 flex flex-wrap gap-1">
              {(stdConfig?.categories.map((c) => c.name) || DEFAULT_CATEGORY_NAMES).map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setNewCat(c)}
                  className={`chip-nowrap rounded-md px-2 py-1 text-[11.5px] font-medium ${
                    newCat === c ? 'bg-lx-ink text-lx-surface' : 'bg-lx-subtle text-lx-ink-2'
                  }`}
                >
                  {c}
                </button>
              ))}
            </div>
            <input
              type="text"
              value={newCat}
              onChange={(e) => setNewCat(e.target.value)}
              className="w-full rounded-lg border border-black/[0.1] px-3 py-1.5 text-xs"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">작업 형태</label>
              <select
                value={newWorkType}
                onChange={(e) => setNewWorkType(e.target.value)}
                className="w-full rounded-lg border border-black/[0.1] bg-white px-2.5 py-2 text-xs"
              >
                {(stdConfig?.work_types || DEFAULT_WORK_TYPE_NAMES).map((w) => (
                  <option key={w} value={w}>{w}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">수집·투표 마감일 (선택)</label>
              <input
                type="date"
                value={newDeadline}
                onChange={(e) => setNewDeadline(e.target.value)}
                className="w-full rounded-lg border border-black/[0.1] px-2.5 py-2 text-xs"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">목표 투표 정족수 인원 (선택 · 0이면 표시 안 함)</label>
            <input
              type="number"
              min={0}
              max={500}
              value={newQuorumTarget}
              onChange={(e) => setNewQuorumTarget(Math.max(0, Number(e.target.value) || 0))}
              placeholder="예: 10 (교역자 10명 이상 참여 목표)"
              className="w-full rounded-lg border border-black/[0.1] px-3 py-1.5 text-xs"
            />
          </div>

          {/* Group Visibility Scope */}
          {(isAdmin || leaderGroups.length > 0) && (
            <div>
              <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">참여 범위 (공개 / 전용 그룹)</label>
              <select
                value={newGroupId}
                onChange={(e) => setNewGroupId(e.target.value)}
                className="w-full rounded-lg border border-black/[0.1] bg-white px-2.5 py-2 text-xs"
              >
                {isAdmin && <option value="">전체 교역자 공용 (모두 참여)</option>}
                {leaderGroups.map((g) => (
                  <option key={g.id} value={g.id}>
                    그룹 전용: {g.name} ({g.member_count}명)
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">수집 안내 및 목표</label>
            <textarea
              rows={2}
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="각 부서에서 사용 중인 신청서·보고서 파일과 개선 의견을 올려 주세요."
              className="w-full rounded-lg border border-black/[0.1] p-2.5 text-xs"
            />
          </div>

          {/* Voting & Routing Policies */}
          <div className="space-y-2 rounded-xl border border-black/[0.08] bg-lx-surface p-3">
            <p className="text-[11.5px] font-semibold text-lx-ink">투표 · 참여 · AI 자동배치 정책</p>
            <div className="grid grid-cols-2 gap-2">
              <select
                value={newVoteVis}
                onChange={(e) => setNewVoteVis(e.target.value as 'named' | 'anonymous')}
                className="rounded-lg border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="named">투표 실명 공개</option>
                <option value="anonymous">투표 완전 익명</option>
              </select>
              <select
                value={newAllowChange ? '1' : '0'}
                onChange={(e) => setNewAllowChange(e.target.value === '1')}
                className="rounded-lg border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="1">마감 전 재투표 허용</option>
                <option value="0">1회 확정 변경 불가</option>
              </select>
            </div>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-lx-ink-2">
              <input type="checkbox" checked={newSubAnon} onChange={(e) => setNewSubAnon(e.target.checked)} className="accent-[#18181b]" />
              <span>제출자 익명 표시 (관리자 외 팀원에게 &apos;익명 교역자&apos;로 표시)</span>
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-lx-ink-2">
              <input type="checkbox" checked={newAutoRoute} onChange={(e) => setNewAutoRoute(e.target.checked)} className="accent-[#0f4c81]" />
              <span>AI 고신뢰도(85%↑) 타 분류 자동 이동·복사 허용 (언제든 되돌리기 가능)</span>
            </label>
          </div>

          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={onClose} className="rounded-lg px-3.5 py-2 text-xs font-medium text-lx-muted">
              취소
            </button>
            <button
              type="submit"
              disabled={!newTitle.trim() || busy}
              className="chip-nowrap rounded-lg bg-lx-ink px-4 py-2 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-45"
            >
              모집 게시글 개설
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
