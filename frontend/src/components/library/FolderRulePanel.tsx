import React from 'react';
import { GitBranch, X } from 'lucide-react';
import type { LibraryFolder } from '../../types';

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
  return (
    <div className="rounded-lg border border-[#eceae4] bg-[#f7f6f3] p-3.5 text-[12px]">
      <div className="flex items-center justify-between">
        <div className="font-bold text-[#191919]">
          &ldquo;{selectedFolder.name}&rdquo; 재귀적 로직 및 규칙 설정
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-[#787774] hover:bg-[#efeee9]"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="mt-2.5 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        <label className="flex items-center gap-2 rounded-md border border-[#eceae4] bg-white px-2.5 py-2 font-medium text-[#37352f]">
          <input
            type="checkbox"
            checked={ruleDraft.recursive_include}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, recursive_include: e.target.checked }))
            }
          />
          <span>기본으로 하위 폴더 재귀 포함</span>
        </label>

        <label className="flex items-center gap-2 rounded-md border border-[#eceae4] bg-white px-2.5 py-2 font-medium text-[#37352f]">
          <input
            type="checkbox"
            checked={ruleDraft.inherit_rules}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, inherit_rules: e.target.checked }))
            }
          />
          <span>상위 폴더 규칙 자동 상속</span>
        </label>

        <label className="flex items-center justify-between gap-2 rounded-md border border-[#eceae4] bg-white px-2.5 py-1.5 font-medium text-[#37352f]">
          <span>최대 재귀 깊이</span>
          <select
            value={ruleDraft.max_depth}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, max_depth: Number(e.target.value) || 0 }))
            }
            className="rounded border border-[#dcdad3] bg-[#fbfbf9] px-2 py-0.5 text-[11.5px]"
          >
            <option value={0}>무제한</option>
            <option value={1}>1단계 (직속만)</option>
            <option value={2}>2단계</option>
            <option value={3}>3단계</option>
            <option value={5}>5단계</option>
          </select>
        </label>

        <label className="block space-y-1 text-[11px] font-semibold text-[#52514e]">
          <span>기본 분류(카테고리)</span>
          <input
            type="text"
            value={ruleDraft.default_category}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, default_category: e.target.value }))
            }
            placeholder="예: 행정 규정, 제자훈련"
            className="w-full rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12px] font-normal text-[#191919] outline-none focus:border-[#2f3437]"
          />
        </label>

        <label className="block space-y-1 text-[11px] font-semibold text-[#52514e]">
          <span>기본 중요도 (0~100)</span>
          <input
            type="number"
            min={0}
            max={100}
            value={ruleDraft.default_priority}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, default_priority: e.target.value }))
            }
            placeholder="비우면 유지"
            className="w-full rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12px] font-normal text-[#191919] outline-none focus:border-[#2f3437]"
          />
        </label>

        <label className="block space-y-1 text-[11px] font-semibold text-[#52514e]">
          <span>필수 고정 규칙</span>
          <select
            value={ruleDraft.auto_pin}
            onChange={(e) =>
              setRuleDraft((p) => ({
                ...p,
                auto_pin: e.target.value as 'none' | 'true' | 'false',
              }))
            }
            className="w-full rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12px] font-normal text-[#191919]"
          >
            <option value="none">기존 상태 유지</option>
            <option value="true">필수 고정 (ON)</option>
            <option value="false">필수 고정 해제 (OFF)</option>
          </select>
        </label>

        <label className="block space-y-1 text-[11px] font-semibold text-[#52514e] sm:col-span-2 lg:col-span-3">
          <span>제외 폴더·파일 패턴 (쉼표 구분)</span>
          <input
            type="text"
            value={ruleDraft.exclude_patterns}
            onChange={(e) =>
              setRuleDraft((p) => ({ ...p, exclude_patterns: e.target.value }))
            }
            placeholder="예: 백업, 임시, 초안, .git"
            className="w-full rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12px] font-normal text-[#191919] outline-none focus:border-[#2f3437]"
          />
        </label>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={savingRules}
          onClick={onSaveRules}
          className="rounded-md bg-[#2f3437] px-3 py-1.5 text-[11.5px] font-semibold text-white hover:bg-[#191919] disabled:opacity-45"
        >
          {savingRules ? '저장 중...' : '폴더 설정 저장'}
        </button>
        <button
          type="button"
          disabled={savingRules}
          onClick={onApplyRulesRecursive}
          className="inline-flex items-center gap-1 rounded-md border border-[#2f3437] bg-white px-3 py-1.5 text-[11.5px] font-semibold text-[#191919] hover:bg-[#efeee9] disabled:opacity-45"
        >
          <GitBranch className="h-3.5 w-3.5" />
          <span>하위 폴더·자료에 일괄 재귀 적용</span>
        </button>
      </div>
    </div>
  );
};
