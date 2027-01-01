import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Database,
  Download,
  HardDrive,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Trash2,
  Zap,
} from 'lucide-react';
import { api, triggerTicketDownload } from '../../api';
import { SmartVaultCard } from './SmartVaultCard';
import { SyncBridgeCard } from './SyncBridgeCard';
import type { BackupItem, Notebook } from '../../types';

type StorageAuditData = Awaited<ReturnType<typeof api.getStorageAudit>>;

const fmtMb = (bytes?: number) => `${((bytes || 0) / 1024 / 1024).toFixed(2)} MB`;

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
  const [audit, setAudit] = useState<StorageAuditData | null>(null);
  const [auditErr, setAuditErr] = useState('');
  const [storageBusy, setStorageBusy] = useState(false);
  const [storageMsg, setStorageMsg] = useState('');
  const [storageMsgTone, setStorageMsgTone] = useState<'ok' | 'error'>('ok');

  const loadAudit = useCallback(async () => {
    setAuditErr('');
    try {
      const data = await api.getStorageAudit();
      setAudit(data);
    } catch (err) {
      setAuditErr(err instanceof Error ? err.message : '저장공간 현황을 불러오지 못했습니다.');
    }
  }, []);

  useEffect(() => {
    void loadAudit();
  }, [loadAudit]);

  const handleTogglePolicy = async (
    key: 'compact_markdown_gzip' | 'compact_pdf_streams' | 'compact_images_webp',
    value: boolean
  ) => {
    if (!audit) return;
    setStorageBusy(true);
    setStorageMsg('');
    try {
      const res = await api.updateStoragePolicy({ [key]: value });
      setAudit({ ...audit, policy: res.policy });
      setStorageMsgTone('ok');
      setStorageMsg('저장 정책이 적용되었습니다.');
    } catch (err) {
      setStorageMsgTone('error');
      setStorageMsg(err instanceof Error ? err.message : '정책 저장 실패');
    } finally {
      setStorageBusy(false);
    }
  };

  const handleOptimize = async (compactPdfs: boolean) => {
    setStorageBusy(true);
    setStorageMsg('');
    try {
      const res = await api.optimizeStorage({
        compact_pdfs: compactPdfs,
        compact_db: !compactPdfs,
        clean_exports_days: 7,
      });
      await loadAudit();
      const savedMb = (res.saved_bytes / 1024 / 1024).toFixed(2);
      const beforeMb = (res.before_bytes / 1024 / 1024).toFixed(2);
      const afterMb = (res.after_bytes / 1024 / 1024).toFixed(2);
      const pdfSaved = Number(res.details?.pdf_bytes_saved || 0);
      const pdfCount = Number(res.details?.pdfs_compacted || 0);
      const ftsMigrated = Boolean(res.details?.fts_migrated_contentless);
      setStorageMsgTone('ok');
      if (compactPdfs) {
        setStorageMsg(
          pdfCount > 0
            ? `무손실 PDF 압축 완료: ${pdfCount}건 최적화, ${(pdfSaved / 1024 / 1024).toFixed(2)} MB 절감 (${beforeMb} → ${afterMb} MB)`
            : '모든 PDF가 이미 최적 상태입니다. (0.00 MB 변동)'
        );
      } else {
        setStorageMsg(
          `안전 최적화 완료: ${beforeMb} → ${afterMb} MB (${savedMb} MB 절감${ftsMigrated ? ', Contentless FTS5 전환됨' : ''})`
        );
      }
    } catch (err) {
      setStorageMsgTone('error');
      setStorageMsg(err instanceof Error ? err.message : '최적화 실행 실패');
    } finally {
      setStorageBusy(false);
    }
  };

  const totalBarBase = Math.max(1, audit?.total_bytes || 1);
  const segDocs = Math.max(0, ((audit?.docs_active_bytes || 0) / totalBarBase) * 100);
  const segDb = Math.max(0, ((audit?.db_bytes || 0) / totalBarBase) * 100);
  const segMd = Math.max(0, ((audit?.markdown_bytes || 0) / totalBarBase) * 100);
  const segOther = Math.max(0, 100 - segDocs - segDb - segMd);
  const dbReclaimBytes = (audit?.db_redundant_bytes || 0) + (audit?.db_freelist_bytes || 0);

  return (
    <div className="space-y-5">
      {/* Active Notebook Rules */}
      {activeNotebook && (
        <div className="space-y-2 rounded-xl border border-black/[0.08] p-4">
          <h4 className="text-xs font-semibold text-lx-ink">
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
            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3.5 py-1.5 text-xs font-semibold text-lx-surface"
          >
            <Save className="h-3.5 w-3.5" />
            <span>규칙 저장</span>
          </button>
        </div>
      )}

      {/* Create New Notebook */}
      <div className="space-y-2.5 rounded-xl border border-black/[0.08] p-4">
        <h4 className="text-xs font-semibold text-lx-ink">새 전용 검색기(노트북) 만들기</h4>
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
          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3.5 py-2 text-xs font-semibold text-lx-accent-ink disabled:opacity-45"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>새 노트북 생성</span>
        </button>

        {notebooks.length > 1 && (
          <div className="mt-2 space-y-1.5 border-t border-black/[0.06] pt-2.5">
            {notebooks.map((nb) => (
              <div key={nb.id} className="flex items-center justify-between rounded-lg bg-lx-subtle px-3 py-2 text-xs">
                <span className="min-w-0 truncate font-medium text-lx-ink">
                  {nb.name} ({nb.doc_count}개 문서)
                </span>
                {nb.id !== 'mokpo-sarang-church' && (
                  <button
                    type="button"
                    onClick={() => setDeleteNbTarget(nb)}
                    title="노트북 삭제 (관리자 PIN 필요)"
                    className="shrink-0 rounded p-1 text-lx-muted hover:bg-red-50 hover:text-red-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Storage & Ultra-Compact Datafication Dashboard */}
      <div className="space-y-3 rounded-xl border border-lx-border bg-lx-elevated p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-lx-ink">
            <Database className="h-4 w-4 text-lx-accent" />
            <span>저장공간 · 초경량 데이터화</span>
            {audit && (
              <span
                className={`chip-nowrap inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-semibold border ${
                  audit.fts_contentless
                    ? 'border-lx-positive-ink/25 bg-lx-positive-bg text-lx-positive-ink'
                    : 'border-lx-warn-ink/25 bg-lx-warn-bg text-lx-warn-ink'
                }`}
              >
                <CheckCircle2 className="h-3 w-3" />
                {audit.fts_contentless ? 'Contentless FTS5 활성' : 'FTS5 경량화 가능'}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {audit && (
              <span className="text-[11.5px] font-semibold tabular-nums text-lx-ink">
                총 {fmtMb(audit.total_bytes)}
              </span>
            )}
            <button
              type="button"
              disabled={storageBusy}
              onClick={() => void loadAudit()}
              aria-label="저장공간 현황 새로고침"
              title="저장공간 현황 새로고침"
              className="rounded-md p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-ink disabled:opacity-45"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${storageBusy ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {auditErr && (
          <div className="flex items-center justify-between gap-2 rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-[11.5px] text-lx-danger-ink">
            <span>{auditErr}</span>
            <button
              type="button"
              onClick={() => void loadAudit()}
              className="rounded border border-lx-danger-ink/30 bg-lx-elevated px-2 py-0.5 font-semibold hover:bg-lx-hover"
            >
              다시 시도
            </button>
          </div>
        )}

        {audit && (
          <>
            {/* Proportional Breakdown Bar */}
            <div className="flex h-2 w-full overflow-hidden rounded-full bg-lx-subtle">
              <div className="h-full bg-lx-accent" style={{ width: `${segDocs}%` }} title={`서고 원본 ${fmtMb(audit.docs_active_bytes)}`} />
              <div className="h-full bg-lx-positive-ink" style={{ width: `${segDb}%` }} title={`SQLite DB ${fmtMb(audit.db_bytes)}`} />
              <div className="h-full bg-lx-brass" style={{ width: `${segMd}%` }} title={`Markdown(.md.gz) ${fmtMb(audit.markdown_bytes)}`} />
              <div className="h-full bg-lx-border-strong" style={{ width: `${segOther}%` }} title="백업·표준화·내보내기" />
            </div>

            {/* Compact 2-column Breakdown Grid */}
            <div className="grid grid-cols-2 gap-2 text-[11.5px]">
              <div className="rounded-lg bg-lx-subtle px-3 py-2">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-lx-muted">SQLite DB</span>
                  {dbReclaimBytes > 1024 * 1024 && (
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11.5px] font-semibold text-amber-800">
                      -{fmtMb(dbReclaimBytes)} 가능
                    </span>
                  )}
                </div>
                <p className="mt-0.5 font-semibold tabular-nums text-lx-ink">{fmtMb(audit.db_bytes)}</p>
              </div>
              <div className="rounded-lg bg-lx-subtle px-3 py-2">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-lx-muted">서고 원본</span>
                  <span className="text-[11.5px] text-lx-muted">
                    {audit.docs_active_count}권{audit.docs_pruned_count > 0 ? ` · ${audit.docs_pruned_count}권 .md전용` : ''}
                  </span>
                </div>
                <p className="mt-0.5 font-semibold tabular-nums text-lx-ink">{fmtMb(audit.docs_active_bytes)}</p>
              </div>
              <div className="rounded-lg bg-lx-subtle px-3 py-2">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-lx-muted">Markdown (.md.gz)</span>
                  <span className="text-[11.5px] text-lx-muted">{audit.markdown_gzip_count}건 압축</span>
                </div>
                <p className="mt-0.5 font-semibold tabular-nums text-lx-ink">{fmtMb(audit.markdown_bytes)}</p>
              </div>
              <div className="rounded-lg bg-lx-subtle px-3 py-2">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-lx-muted">자동 백업 · 기타</span>
                  <span className="text-[11.5px] text-lx-muted">표준화·내보내기 포함</span>
                </div>
                <p className="mt-0.5 font-semibold tabular-nums text-lx-ink">
                  {fmtMb(audit.backups_bytes + audit.std_active_bytes + audit.exports_bytes)}
                </p>
              </div>
            </div>

            {((audit.packs_bytes || 0) > 0 || (audit.releases_bytes || 0) > 0) && (
              <p className="text-[11.5px] text-lx-muted">
                참고(자동 삭제 제외): 배포 팩 {fmtMb(audit.packs_bytes)} · 설치본 캐시 {fmtMb(audit.releases_bytes)}
              </p>
            )}

            {/* Policy Toggles */}
            <div className="flex flex-wrap gap-x-4 gap-y-1.5 border-t border-black/[0.06] pt-2.5 text-[11.5px] text-lx-ink-2">
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={audit.policy.compact_markdown_gzip}
                  disabled={storageBusy}
                  onChange={(e) => void handleTogglePolicy('compact_markdown_gzip', e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#0f4c81]"
                />
                <span>Markdown .md.gz 압축</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={audit.policy.compact_pdf_streams}
                  disabled={storageBusy}
                  onChange={(e) => void handleTogglePolicy('compact_pdf_streams', e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#0f4c81]"
                />
                <span>PDF 무손실 스트림 최적화</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={audit.policy.compact_images_webp}
                  disabled={storageBusy}
                  onChange={(e) => void handleTogglePolicy('compact_images_webp', e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#0f4c81]"
                />
                <span>이미지 자동 WebP</span>
              </label>
            </div>

            {/* Action Buttons */}
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={storageBusy || busyAction}
                onClick={() => void handleOptimize(false)}
                className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-45"
              >
                <Zap className="h-3.5 w-3.5" />
                <span>안전 일괄 최적화</span>
              </button>
              <button
                type="button"
                disabled={storageBusy || busyAction}
                onClick={() => void handleOptimize(true)}
                className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-45"
              >
                <HardDrive className="h-3.5 w-3.5" />
                <span>기존 PDF 무손실 압축</span>
              </button>
              {storageMsg && (
                <span className={`text-[11.5px] font-medium ${storageMsgTone === 'error' ? 'text-lx-danger-ink' : 'text-lx-accent'}`}>
                  {storageMsg}
                </span>
              )}
            </div>
          </>
        )}
      </div>

      {/* Automated DB Backups & Restore */}
      <div className="space-y-2.5 rounded-xl border border-black/[0.08] p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-lx-ink">
            <HardDrive className="h-4 w-4 text-lx-accent" />
            <span>DB 자동 백업 · 복구 (최신 12건 자동 보관)</span>
          </div>
          <button
            type="button"
            disabled={busyAction}
            onClick={() => void handleCreateBackup()}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink hover:bg-lx-accent-hover"
          >
            <Plus className="h-3 w-3" />
            <span>지금 백업</span>
          </button>
        </div>

        <div className="max-h-40 space-y-1 overflow-y-auto">
          {backups.length === 0 ? (
            <p className="py-2 text-center text-[11.5px] text-lx-muted">저장된 백업이 없습니다.</p>
          ) : (
            backups.map((bk) => (
              <div
                key={bk.name}
                className="flex items-center justify-between gap-2 rounded-lg bg-lx-subtle px-3 py-2 text-[11.5px]"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-lx-ink">{bk.name}</p>
                  <p className="text-[11.5px] text-lx-muted">
                    {((bk.size_bytes || 0) / 1024 / 1024).toFixed(2)} MB · {String(bk.created_at || '').replace('T', ' ')}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => void triggerTicketDownload(`/api/admin/backups/${encodeURIComponent(bk.name)}/download`, bk.name)}
                    aria-label={`${bk.name} 백업 파일 다운로드`}
                    title="백업 파일 다운로드"
                    className="rounded-md border border-lx-border bg-lx-elevated p-1.5 text-lx-ink-2 hover:bg-lx-hover hover:text-lx-accent"
                  >
                    <Download className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void handleRestoreBackup(bk.name)}
                    title="이 백업으로 복원"
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-warn-bg hover:text-lx-warn-ink disabled:opacity-45"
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

      <SmartVaultCard />
      <SyncBridgeCard />
    </div>
  );
};
