import React from 'react';
import { Download, HardDrive, Plus, RotateCcw, Save, Trash2 } from 'lucide-react';
import { triggerTicketDownload } from '../../api';
import type { BackupItem, Notebook } from '../../types';

interface AdminNotebooksTabProps {
  activeNotebook: Notebook | null;
  notebooks: Notebook[];
  backups: BackupItem[];
  busyAction: boolean;
  nbRules: string;
  setNbRules: (v: string) => void;
  newNbName: string;
  setNewNbName: (v: string) => void;
  newNbDesc: string;
  setNewNbDesc: (v: string) => void;
  newNbRules: string;
  setNewNbRules: (v: string) => void;
  handleSaveNotebookRules: () => Promise<void>;
  handleCreateNotebook: () => Promise<void>;
  setDeleteNbTarget: (nb: Notebook) => void;
  handleCreateBackup: () => Promise<void>;
  handleRestoreBackup: (name: string) => void | Promise<void>;
}

export const AdminNotebooksTab: React.FC<AdminNotebooksTabProps> = ({
  activeNotebook,
  notebooks,
  backups,
  busyAction,
  nbRules,
  setNbRules,
  newNbName,
  setNewNbName,
  newNbDesc,
  setNewNbDesc,
  newNbRules,
  setNewNbRules,
  handleSaveNotebookRules,
  handleCreateNotebook,
  setDeleteNbTarget,
  handleCreateBackup,
  handleRestoreBackup,
}) => {
  return (
    <div className="space-y-5">
      {/* Active Notebook Rules */}
      {activeNotebook && (
        <div className="space-y-2 rounded-xl border border-black/[0.08] p-4">
          <h4 className="text-xs font-semibold text-[#191919]">
            현재 노트북({activeNotebook.name}) 전용 답변 규칙
          </h4>
          <textarea
            rows={4}
            value={nbRules}
            onChange={(e) => setNbRules(e.target.value)}
            className="w-full rounded-lg border border-black/[0.12] p-2.5 text-xs leading-relaxed"
          />
          <button
            type="button"
            disabled={busyAction}
            onClick={() => void handleSaveNotebookRules()}
            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-[#191919] px-3.5 py-1.5 text-xs font-semibold text-white"
          >
            <Save className="h-3.5 w-3.5" />
            <span>규칙 저장</span>
          </button>
        </div>
      )}

      {/* Create New Notebook */}
      <div className="space-y-2.5 rounded-xl border border-black/[0.08] p-4">
        <h4 className="text-xs font-semibold text-[#191919]">새 전용 검색기(노트북) 만들기</h4>
        <input
          type="text"
          value={newNbName}
          onChange={(e) => setNewNbName(e.target.value)}
          placeholder="노트북 이름 (예: 당회 회의록 검색기, 설교·교육 자료실)"
          className="w-full rounded-lg border border-black/[0.12] px-3 py-2 text-xs"
        />
        <input
          type="text"
          value={newNbDesc}
          onChange={(e) => setNewNbDesc(e.target.value)}
          placeholder="간단한 설명 (선택)"
          className="w-full rounded-lg border border-black/[0.12] px-3 py-2 text-xs"
        />
        <textarea
          rows={2}
          value={newNbRules}
          onChange={(e) => setNewNbRules(e.target.value)}
          placeholder="전용 답변 지침 (비우면 기본 근거 전용 규칙 적용)"
          className="w-full rounded-lg border border-black/[0.12] p-2.5 text-xs"
        />
        <button
          type="button"
          disabled={busyAction || !newNbName.trim()}
          onClick={() => void handleCreateNotebook()}
          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-[#0f4c81] px-3.5 py-2 text-xs font-semibold text-white disabled:opacity-45"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>새 노트북 생성</span>
        </button>

        {notebooks.length > 1 && (
          <div className="mt-2 space-y-1.5 border-t border-black/[0.06] pt-2.5">
            {notebooks.map((nb) => (
              <div key={nb.id} className="flex items-center justify-between rounded-lg bg-[#f7f6f3] px-3 py-2 text-xs">
                <span className="min-w-0 truncate font-medium text-[#191919]">
                  {nb.name} ({nb.doc_count}개 문서)
                </span>
                {nb.id !== 'mokpo-sarang-church' && (
                  <button
                    type="button"
                    onClick={() => setDeleteNbTarget(nb)}
                    title="노트북 삭제 (관리자 PIN 필요)"
                    className="shrink-0 rounded p-1 text-[#787774] hover:bg-red-50 hover:text-red-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Automated DB Backups & Restore */}
      <div className="space-y-2.5 rounded-xl border border-black/[0.08] p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[#191919]">
            <HardDrive className="h-4 w-4 text-[#0f4c81]" />
            <span>DB 자동 백업 · 복구 (최신 12건 자동 보관)</span>
          </div>
          <button
            type="button"
            disabled={busyAction}
            onClick={() => void handleCreateBackup()}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-[#0f4c81] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#0c3d68]"
          >
            <Plus className="h-3 w-3" />
            <span>지금 백업</span>
          </button>
        </div>

        <div className="max-h-40 space-y-1 overflow-y-auto">
          {backups.length === 0 ? (
            <p className="py-2 text-center text-[11px] text-[#787774]">저장된 백업이 없습니다.</p>
          ) : (
            backups.map((bk) => (
              <div
                key={bk.name}
                className="flex items-center justify-between gap-2 rounded-lg bg-[#f7f6f3] px-3 py-2 text-[11px]"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-[#191919]">{bk.name}</p>
                  <p className="text-[10px] text-[#787774]">
                    {(bk.size_bytes / 1024 / 1024).toFixed(2)} MB · {bk.created_at.replace('T', ' ')}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => void triggerTicketDownload(`/api/admin/backups/${encodeURIComponent(bk.name)}/download`)}
                    title="백업 파일 다운로드"
                    className="rounded-md bg-white p-1.5 text-[#52514e] ring-1 ring-black/[0.08] hover:text-[#0f4c81]"
                  >
                    <Download className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void handleRestoreBackup(bk.name)}
                    title="이 백업으로 복원"
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-white px-2 py-1 text-[10.5px] font-semibold text-[#191919] ring-1 ring-black/[0.08] hover:bg-amber-50 hover:text-amber-800"
                  >
                    <RotateCcw className="h-3 w-3" />
                    <span>복원</span>
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
