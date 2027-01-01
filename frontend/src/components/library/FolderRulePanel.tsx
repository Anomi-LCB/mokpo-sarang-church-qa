import React, { useState } from 'react';
import { GitBranch, X } from 'lucide-react';
import type { LibraryFolder } from '../../types';
import { ConfirmModal } from '../ConfirmModal';

export interface FolderRuleDraft {
  recursive_include: boolean;
  inherit_rules: boolean;
  default_category: string;
  default_priority: string;
  auto_pin: 'none' | 'true' | 'false';
  exclude_patterns: string;
  max_depth: number;
}

interface FolderRulePanelProps {
  selectedFolder: LibraryFolder;
  ruleDraft: FolderRuleDraft;
  setRuleDraft: React.Dispatch<React.SetStateAction<FolderRuleDraft>>;
  savingRules: boolean;
  onSaveRules: () => void;
  onApplyRulesRecursive: () => void;
  onClose: () => void;
}

export const FolderRulePanel: React.FC<FolderRulePanelProps> = ({
  selectedFolder,
  ruleDraft,
  setRuleDraft,
  savingRules,
  onSaveRules,
  onApplyRulesRecursive,
  onClose,
}) => {
  const [confirmRecursiveOpen, setConfirmRecursiveOpen] = useState(false);

  const handleSaveWithClamp = () => {
    const rawPrio = ruleDraft.default_priority.trim();
    if (rawPrio !== '') {
      const n = Math.max(0, Math.min(100, Number(rawPrio) || 0));
      setRuleDraft((p) => ({ ...p, default_priority: String(n) }));
    }
    onSaveRules();
  };

  return (
    <div className="rounded-lg border border-lx-border bg-lx-subtle p-3.5 text-[12px]">
      <div className="flex items-center justify-between">
        <div className="font-bold text-lx-ink">
          &ldquo;{selectedFolder.name}&rdquo; 재귀적 로직 및 규칙 설정
        </div>
        <button
          type="button"
          disabled={savingRules}
          onClick={onClose}
          aria-label="규칙 패널 닫기"
          className="rounded p-1 text-lx-muted hover:bg-lx-hover disabled:opacity-40"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="mt-2.5 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        <label className="flex items-center gap-2 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-2 font-medium text-lx-ink-2">
          <input
            type="checkbox"
            disabled={savingRules}
            checked={ruleDraft.recursive_include}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, recursive_include: e.target.checked }))
            }
          />
          <span>기본으로 하위 폴더 재귀 포함</span>
        </label>

        <label className="flex items-center gap-2 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-2 font-medium text-lx-ink-2">
          <input
            type="checkbox"
            disabled={savingRules}
            checked={ruleDraft.inherit_rules}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, inherit_rules: e.target.checked }))
            }
          />
          <span>상위 폴더 규칙 자동 상속</span>
        </label>

        <label className="flex items-center justify-between gap-2 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1.5 font-medium text-lx-ink-2">
          <span>최대 재귀 깊이</span>
          <select
            disabled={savingRules}
            value={ruleDraft.max_depth}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, max_depth: Number(e.target.value) || 0 }))
            }
            className="rounded border border-lx-border bg-lx-surface px-2 py-0.5 text-[11.5px] text-lx-ink"
          >
            <option value={0}>무제한</option>
            <option value={1}>1단계 (직속만)</option>
            <option value={2}>2단계</option>
            <option value={3}>3단계</option>
            <option value={5}>5단계</option>
          </select>
        </label>

        <label className="block space-y-1 text-[11.5px] font-semibold text-lx-ink-2">
          <span>기본 분류(카테고리)</span>
          <input
            type="text"
            disabled={savingRules}
            value={ruleDraft.default_category}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, default_category: e.target.value }))
            }
            placeholder="예: 행정 규정, 제자훈련"
            className="w-full rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] font-normal text-lx-ink lx-focus-ring focus:border-lx-ink"
          />
        </label>

        <label className="block space-y-1 text-[11.5px] font-semibold text-lx-ink-2">
          <span>기본 중요도 (0~100)</span>
          <input
            type="number"
            min={0}
            max={100}
            disabled={savingRules}
            value={ruleDraft.default_priority}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, default_priority: e.target.value }))
            }
            onBlur={() => {
              const raw = ruleDraft.default_priority.trim();
              if (raw !== '') {
                const clamped = Math.max(0, Math.min(100, Number(raw) || 0));
                setRuleDraft((p) => ({ ...p, default_priority: String(clamped) }));
              }
            }}
            placeholder="비우면 유지"
            className="w-full rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] font-normal text-lx-ink lx-focus-ring focus:border-lx-ink"
          />
        </label>

        <label className="block space-y-1 text-[11.5px] font-semibold text-lx-ink-2">
          <span>필수 고정 규칙</span>
          <select
            disabled={savingRules}
            value={ruleDraft.auto_pin}
            onChange={(e) =>
              setRuleDraft((p) => ({
                ...p,
                auto_pin: e.target.value as 'none' | 'true' | 'false',
              }))
            }
            className="w-full rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] font-normal text-lx-ink"
          >
            <option value="none">기존 상태 유지</option>
            <option value="true">필수 고정 (ON)</option>
            <option value="false">필수 고정 해제 (OFF)</option>
          </select>
        </label>

        <label className="block space-y-1 text-[11.5px] font-semibold text-lx-ink-2 sm:col-span-2 lg:col-span-3">
          <span>제외 폴더·파일 패턴 (쉼표 구분)</span>
          <input
            type="text"
            disabled={savingRules}
            value={ruleDraft.exclude_patterns}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, exclude_patterns: e.target.value }))
            }
            placeholder="예: 백업, 임시, 초안, .git"
            className="w-full rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-[12px] font-normal text-lx-ink lx-focus-ring focus:border-lx-ink"
          />
        </label>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={savingRules}
          onClick={handleSaveWithClamp}
          className="rounded-md bg-lx-ink px-3 py-1.5 text-[11.5px] font-semibold text-lx-surface hover:opacity-90 disabled:opacity-45"
        >
          {savingRules ? '저장 중...' : '폴더 설정 저장'}
        </button>
        <button
          type="button"
          disabled={savingRules}
          onClick={() => setConfirmRecursiveOpen(true)}
          className="inline-flex items-center gap-1 rounded-md border border-lx-ink bg-lx-elevated px-3 py-1.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-45"
        >
          <GitBranch className="h-3.5 w-3.5" />
          <span>하위 폴더·자료에 일괄 재귀 적용</span>
        </button>
      </div>

      <ConfirmModal
        open={confirmRecursiveOpen}
        title="하위 폴더·자료 일괄 재귀 적용"
        description={`'${selectedFolder.name}'의 분류·중요도·고정 규칙을 모든 하위 폴더와 자료에 덮어씌우시겠습니까?`}
        confirmLabel="일괄 적용"
        tone="warning"
        busy={savingRules}
        onCancel={() => setConfirmRecursiveOpen(false)}
        onConfirm={() => {
          setConfirmRecursiveOpen(false);
          onApplyRulesRecursive();
        }}
      />
    </div>
  );
};
