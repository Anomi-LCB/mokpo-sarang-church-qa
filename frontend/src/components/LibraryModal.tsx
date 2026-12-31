import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Cloud,
  CloudDownload,
  CloudUpload,
  FileText,
  KeyRound,
  Library,
  Loader2,
  Lock,
  RefreshCw,
  RotateCcw,
  Server,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { ShelfState } from '../libraryStore';
import type { DocumentItem, PdfPackCatalogResponse, PdfPackItem } from '../types';
import { ConfirmModal } from './ConfirmModal';
import { LxEmptyState, LxSkeleton } from './ui/LxPrimitives';

const AdminPinConfirmModal = lazy(() =>
  import('./AdminPinConfirmModal').then((m) => ({ default: m.AdminPinConfirmModal }))
);
const LibraryFolderManager = lazy(() =>
  import('./LibraryFolderManager').then((m) => ({ default: m.LibraryFolderManager }))
);
const UpdateDocumentModal = lazy(() =>
  import('./UpdateDocumentModal').then((m) => ({ default: m.UpdateDocumentModal }))
);

export type LibraryModalTab = 'library' | 'download' | 'publish';

interface Props {
  notebookId: string;
  documents: DocumentItem[];
  shelf: ShelfState;
  shelfDocIds: Set<string>;
  isAdmin: boolean;
  initialTab?: LibraryModalTab;
  autoRunPending?: boolean;
  onToggleUserPin: (docId: string) => void;
  onToggleShelfLoad: (docId: string) => void;
  onBatchLoadToShelf: (docIds: string[], replaceLoaded?: boolean) => void;
  onOpenViewer: (docId: string, pageNo: number) => void;
  onRefresh: () => void;
  onClose: () => void;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '-';
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const LibraryModal: React.FC<Props> = ({
  notebookId,
  documents,
  shelf,
  shelfDocIds,
  isAdmin,
  initialTab = 'library',
  autoRunPending = false,
  onToggleUserPin,
  onToggleShelfLoad,
  onBatchLoadToShelf,
  onOpenViewer,
  onRefresh,
  onClose,
}) => {
  const [activeTab, setActiveTab] = useState<LibraryModalTab>(
    initialTab === 'publish' && !isAdmin ? 'download' : initialTab
  );

  // --- Tab 1: Edit/Delete Modals ---
  const [updateTarget, setUpdateTarget] = useState<DocumentItem | null>(null);
  const [deleteBatch, setDeleteBatch] = useState<{
    docs: DocumentItem[];
    onDeleted?: () => void;
  } | null>(null);

  // --- Tab 2: Remote Code-Locked PDF Pack Download State ---
  const [catalogData, setCatalogData] = useState<PdfPackCatalogResponse | null>(null);
  const [catalogUrlInput, setCatalogUrlInput] = useState('');
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState('');
  const [selectedPackIds, setSelectedPackIds] = useState<Record<string, boolean>>({});
  const [packCodes, setPackCodes] = useState<Record<string, string>>({});
  const [packJob, setPackJob] = useState<{
    running: boolean;
    progress: number;
    message: string;
    error: string;
    results: Array<{
      pack_id: string;
      title: string;
      status: 'ok' | 'wrong_code' | 'error';
      error?: string;
      result?: { page_count?: number; form_count?: number };
    }>;
  }>({ running: false, progress: 0, message: '', error: '', results: [] });
  const [savingServerUrl, setSavingServerUrl] = useState(false);
  const [serverUrlNotice, setServerUrlNotice] = useState('');
  const autoRanRef = useRef(false);

  // --- Tab 3: Admin Publish New PDF Pack State ---
  const publishFileRef = useRef<HTMLInputElement>(null);
  const [pubSourceMode, setPubSourceMode] = useState<'file' | 'existing'>('file');
  const [pubFile, setPubFile] = useState<File | null>(null);
  const [pubDocId, setPubDocId] = useState('');
  const [pubPackId, setPubPackId] = useState('');
  const [pubCode, setPubCode] = useState('');
  const [pubTitle, setPubTitle] = useState('');
  const [pubCategory, setPubCategory] = useState('행정·실무 규정');
  const [pubDescription, setPubDescription] = useState('');
  const [pubSyncGithub, setPubSyncGithub] = useState(true);
  const [pubBusy, setPubBusy] = useState(false);
  const [pubMsg, setPubMsg] = useState('');
  const [pubErr, setPubErr] = useState('');
  const [deletingHostedId, setDeletingHostedId] = useState('');

  const runPackDownload = useCallback(
    async (items: Array<{ pack_id: string; code: string }>, catalogUrlOverride = '') => {
      if (!items.length) return;
      setPackJob({
        running: true,
        progress: 4,
        message: `선택한 ${items.length}개 PDF 코드 확인 및 다운로드 시작...`,
        error: '',
        results: [],
      });
      try {
        const { job_id } = await api.downloadPdfPacks({
          notebook_id: notebookId,
          catalog_url: catalogUrlOverride || catalogUrlInput.trim(),
          items,
        });
        while (true) {
          await new Promise((r) => setTimeout(r, 650));
          const st = await api.getJob(job_id);
          const results = st.results || [];
          setPackJob({
            running: st.status === 'running',
            progress: st.progress,
            message: st.message,
            error: st.error || '',
            results,
          });
          if (st.status === 'done' || st.status === 'error' || st.status === 'cancelled' || st.status === 'interrupted') {
            if (results.some((r) => r.status === 'ok')) {
              onRefresh();
            }
            // Refresh catalog to update '설치됨' badges
            try {
              const refreshed = await api.getRemotePdfPacks(notebookId, catalogUrlOverride || catalogUrlInput.trim());
              setCatalogData(refreshed);
            } catch {
              // ignore
            }
            break;
          }
        }
      } catch (e) {
        setPackJob({
          running: false,
          progress: 0,
          message: '',
          error: e instanceof Error ? e.message : 'PDF 팩 다운로드 요청에 실패했습니다.',
          results: [],
        });
      }
    },
    [catalogUrlInput, notebookId, onRefresh]
  );

  const loadRemoteCatalog = useCallback(
    async (overrideUrl = '', triggerAutoPending = false) => {
      setCatalogLoading(true);
      setCatalogError('');
      try {
        const res = await api.getRemotePdfPacks(notebookId, overrideUrl);
        setCatalogData(res);
        setCatalogUrlInput(res.catalog_url || res.default_catalog_url || '');
        if (!res.ok && res.error) {
          setCatalogError(res.error);
        }

        // Suggest next pack ID (a5, a6, ...) for admin publish form
        const existingNums = [...(res.packs || []), ...(res.hosted_packs || [])]
          .map((p) => {
            const m = /^a(\d+)$/i.exec(p.pack_id || '');
            return m ? parseInt(m[1], 10) : 0;
          })
          .filter((n) => n > 0);
        const nextNum = existingNums.length > 0 ? Math.max(...existingNums) + 1 : 5;
        setPubPackId((prev) => prev || `a${nextNum}`);
        setPubCode((prev) => prev || `a${nextNum}-church-`);

        const pending = res.pending_installer_request;
        if (pending && pending.items && pending.items.length > 0) {
          const nextSel: Record<string, boolean> = {};
          const nextCodes: Record<string, string> = {};
          for (const it of pending.items) {
            nextSel[it.pack_id] = true;
            nextCodes[it.pack_id] = it.code;
          }
          setSelectedPackIds((prev) => ({ ...prev, ...nextSel }));
          setPackCodes((prev) => ({ ...prev, ...nextCodes }));
          if (triggerAutoPending && !autoRanRef.current && res.ok && isAdmin) {
            autoRanRef.current = true;
            void runPackDownload(pending.items, pending.catalog_url || res.catalog_url);
          }
        }
      } catch (e) {
        setCatalogError(e instanceof Error ? e.message : '서버 자료 목록을 불러오지 못했습니다.');
      } finally {
        setCatalogLoading(false);
      }
    },
    [isAdmin, notebookId, runPackDownload]
  );

  useEffect(() => {
    if (activeTab === 'download' || activeTab === 'publish') {
      if (!catalogData && !catalogLoading) {
        void loadRemoteCatalog('', autoRunPending && activeTab === 'download');
      }
    }
  }, [activeTab, autoRunPending, catalogData, catalogLoading, loadRemoteCatalog]);

  const selectedPacksList = useMemo(() => {
    return (catalogData?.packs || []).filter((p) => selectedPackIds[p.pack_id]);
  }, [catalogData, selectedPackIds]);

  const handleDownloadSelected = () => {
    if (!isAdmin) {
      setCatalogError('자료 설치는 관리자(내 PC 로컬 모드)에서만 실행할 수 있습니다.');
      return;
    }
    const items: Array<{ pack_id: string; code: string }> = [];
    for (const p of selectedPacksList) {
      const code = (packCodes[p.pack_id] || '').trim();
      if (!code) {
        setCatalogError(`"${p.title}"의 다운로드 코드(${p.code_prefix}...)를 입력해 주세요.`);
        return;
      }
      items.push({ pack_id: p.pack_id, code });
    }
    if (!items.length) {
      setCatalogError('다운로드할 PDF 자료를 하나 이상 선택해 주세요.');
      return;
    }
    setCatalogError('');
    void runPackDownload(items);
  };

  const handleSaveServerUrl = async (urlToSave: string) => {
    if (!isAdmin) return;
    setSavingServerUrl(true);
    setServerUrlNotice('');
    try {
      const res = await api.updatePdfPackSettings(urlToSave);
      setCatalogUrlInput(res.catalog_url);
      setServerUrlNotice(urlToSave.trim() ? '사용자 지정 자료 서버 주소를 저장했습니다.' : '기본 공식 자료 서버로 복원했습니다.');
      await loadRemoteCatalog(res.catalog_url, false);
    } catch (e) {
      setCatalogError(e instanceof Error ? e.message : '서버 주소 저장에 실패했습니다.');
    } finally {
      setSavingServerUrl(false);
    }
  };

  const handleDismissPending = async () => {
    try {
      await api.dismissPendingPdfPacks();
      setCatalogData((prev) => (prev ? { ...prev, pending_installer_request: null } : prev));
    } catch (e) {
      setCatalogError(e instanceof Error ? e.message : '요청 안내를 닫지 못했습니다.');
    }
  };

  const handlePublishSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isAdmin || pubBusy) return;
    setPubErr('');
    setPubMsg('');
    const pid = pubPackId.trim().toLowerCase();
    const code = pubCode.trim();
    if (!pid || !/^[a-z0-9_-]{2,24}$/.test(pid)) {
      setPubErr('팩 ID는 영문 소문자·숫자로 입력해 주세요. (예: a5, a6)');
      return;
    }
    if (code.length < 4) {
      setPubErr('다운로드 코드를 4자 이상 입력해 주세요. (예: a5-church-새규정2026)');
      return;
    }
    if (pubSourceMode === 'file' && !pubFile) {
      setPubErr('서버에 올릴 PDF 파일을 선택해 주세요.');
      return;
    }
    if (pubSourceMode === 'existing' && !pubDocId) {
      setPubErr('내 서고에서 암호화 발행할 문서를 선택해 주세요.');
      return;
    }

    setPubBusy(true);
    try {
      const res = await api.publishPdfPack({
        pack_id: pid,
        code,
        title: pubTitle.trim(),
        category: pubCategory.trim() || '일반 자료',
        description: pubDescription.trim(),
        doc_id: pubSourceMode === 'existing' ? pubDocId : '',
        file: pubSourceMode === 'file' ? pubFile : null,
        sync_github: pubSyncGithub && Boolean(catalogData?.gh_available),
      });
      setPubMsg(res.message);
      setPubFile(null);
      setPubTitle('');
      setPubDescription('');
      const numMatch = /^a(\d+)$/i.exec(pid);
      if (numMatch) {
        const nextN = parseInt(numMatch[1], 10) + 1;
        setPubPackId(`a${nextN}`);
        setPubCode(`a${nextN}-church-`);
      }
      await loadRemoteCatalog('', false);
    } catch (ex) {
      setPubErr(ex instanceof Error ? ex.message : 'PDF 자료 발행에 실패했습니다.');
    } finally {
      setPubBusy(false);
    }
  };

  const [deleteHostedTarget, setDeleteHostedTarget] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !packJob.running && !pubBusy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [packJob.running, pubBusy, onClose]);

  const handleDeleteHosted = async (packId: string) => {
    if (!isAdmin || deletingHostedId) return;
    setDeleteHostedTarget(packId);
  };

  const confirmDeleteHosted = async () => {
    if (!deleteHostedTarget) return;
    const packId = deleteHostedTarget;
    setDeleteHostedTarget(null);
    setDeletingHostedId(packId);
    try {
      await api.deleteHostedPdfPack(packId);
      await loadRemoteCatalog('', false);
    } catch (ex) {
      setPubErr(ex instanceof Error ? ex.message : '삭제 실패');
    } finally {
      setDeletingHostedId('');
    }
  };

  const resultMap = useMemo(() => {
    const m: Record<string, (typeof packJob.results)[number]> = {};
    for (const r of packJob.results) {
      m[r.pack_id] = r;
    }
    return m;
  }, [packJob.results]);

  return (
    <>
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={() => {
        if (!packJob.running && !pubBusy) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="전체 자료 라이브러리"
        data-modal="library"
        className="modal-enter flex h-[min(90dvh,780px)] w-full max-w-5xl flex-col overflow-hidden rounded-xl border border-lx-border bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top Header */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-lx-accent-soft text-lx-accent">
              <Library className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h3 className="truncate text-sm font-bold text-lx-ink">
                자료 라이브러리 · 폴더 및 재귀 관리
              </h3>
              <p className="truncate text-[11.5px] text-lx-muted">
                내 서고({documents.length}권)를 다단계 폴더·순서 변경·재귀 규칙으로 정리하거나 서버에서 PDF를 내려받습니다.
              </p>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              disabled={packJob.running || pubBusy}
              onClick={onClose}
              aria-label="닫기"
              className="rounded-md p-1.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* 3-Tab Underline Bar (unified with AdminModal & StandardizationWorkspace) */}
        <div className="flex shrink-0 items-center gap-4 overflow-x-auto border-b border-lx-border bg-lx-surface px-5">
          <button
            type="button"
            data-library-tab="library"
            onClick={() => setActiveTab('library')}
            className={`chip-nowrap inline-flex items-center gap-1.5 border-b-2 py-2.5 text-xs font-semibold transition ${
              activeTab === 'library'
                ? 'border-lx-accent text-lx-ink'
                : 'border-transparent text-lx-muted hover:text-lx-ink'
            }`}
          >
            <Library className="h-3.5 w-3.5" />
            <span>내 서고 · 폴더 ({documents.length}권)</span>
          </button>

          <button
            type="button"
            data-library-tab="download"
            onClick={() => setActiveTab('download')}
            className={`chip-nowrap inline-flex items-center gap-1.5 border-b-2 py-2.5 text-xs font-semibold transition ${
              activeTab === 'download'
                ? 'border-lx-accent text-lx-ink'
                : 'border-transparent text-lx-muted hover:text-lx-ink'
            }`}
          >
            <CloudDownload className="h-3.5 w-3.5" />
            <span>서버 자료 코드 다운로드</span>
            {catalogData?.pending_installer_request?.items?.length ? (
              <span className="chip-nowrap rounded-full bg-amber-500 px-1.5 py-0.5 text-[11.5px] font-bold text-white">
                {catalogData.pending_installer_request.items.length}
              </span>
            ) : null}
          </button>

          {isAdmin && (
            <button
              type="button"
              data-library-tab="publish"
              onClick={() => setActiveTab('publish')}
              className={`chip-nowrap inline-flex items-center gap-1.5 border-b-2 py-2.5 text-xs font-semibold transition ${
                activeTab === 'publish'
                  ? 'border-lx-accent text-lx-ink'
                  : 'border-transparent text-lx-muted hover:text-lx-ink'
              }`}
            >
              <CloudUpload className="h-3.5 w-3.5" />
              <span>서버 자료 발행</span>
            </button>
          )}
        </div>

        {/* ================= TAB 1: MY LIBRARY (FOLDERS, ORDERING & RECURSIVE LOGIC) ================= */}
        {activeTab === 'library' && (
          <LibraryFolderManager
            notebookId={notebookId}
            documents={documents}
            shelf={shelf}
            shelfDocIds={shelfDocIds}
            isAdmin={isAdmin}
            onToggleUserPin={onToggleUserPin}
            onToggleShelfLoad={onToggleShelfLoad}
            onBatchLoadToShelf={onBatchLoadToShelf}
            onOpenViewer={onOpenViewer}
            onOpenDownloadTab={() => setActiveTab('download')}
            onEditDocument={(doc) => setUpdateTarget(doc)}
            onBatchDeleteDocuments={(docs, onDeleted) => setDeleteBatch({ docs, onDeleted })}
            onRefresh={onRefresh}
          />
        )}

        {/* ================= TAB 2: SERVER CODE-LOCKED PDF DOWNLOAD ================= */}
        {activeTab === 'download' && (
          <>
            {/* Server Connection Bar */}
            <div className="shrink-0 space-y-2.5 border-b border-black/[0.07] bg-white px-5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative flex min-w-[220px] flex-1 items-center">
                  <Server className="pointer-events-none absolute left-3 h-3.5 w-3.5 text-lx-muted" />
                  <input
                    type="url"
                    value={catalogUrlInput}
                    onChange={(e) => setCatalogUrlInput(e.target.value)}
                    placeholder="자료 서버 카탈로그 주소 (비워두면 기본 공식 서버 사용)"
                    className="w-full rounded-lg border border-black/[0.1] bg-lx-surface py-1.5 pr-3 pl-8.5 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent focus:bg-white"
                  />
                </div>
                <button
                  type="button"
                  disabled={catalogLoading}
                  onClick={() => void loadRemoteCatalog(catalogUrlInput.trim(), false)}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${catalogLoading ? 'animate-spin' : ''}`} />
                  <span>목록 새로고침</span>
                </button>
                {isAdmin && (
                  <>
                    <button
                      type="button"
                      disabled={savingServerUrl}
                      onClick={() => void handleSaveServerUrl(catalogUrlInput.trim())}
                      className="chip-nowrap rounded-lg border border-lx-accent-border bg-lx-accent/[0.06] px-2.5 py-1.5 text-xs font-semibold text-lx-accent hover:bg-lx-accent/[0.12] disabled:opacity-50"
                    >
                      서버 주소 저장
                    </button>
                    {catalogData?.default_catalog_url &&
                      catalogUrlInput.trim() !== catalogData.default_catalog_url && (
                        <button
                          type="button"
                          disabled={savingServerUrl}
                          onClick={() => void handleSaveServerUrl('')}
                          title="공식 클라우드 자료 서버 주소로 되돌리기"
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2 py-1.5 text-xs text-lx-ink-2 hover:bg-lx-hover"
                        >
                          <RotateCcw className="h-3 w-3" />
                          <span>기본 서버</span>
                        </button>
                      )}
                  </>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[11.5px] text-lx-ink-2">
                  <Lock className="mr-1 inline h-3 w-3 text-lx-accent" />
                  각 PDF는 전용 코드(<code className="rounded bg-lx-subtle px-1 text-lx-ink">a1-교회이름-...</code>)로 암호화되어 있어 정확한 코드를 입력해야 내려받을 수 있습니다.
                </p>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={packJob.running || selectedPacksList.length === 0 || !isAdmin}
                    onClick={handleDownloadSelected}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3.5 py-1.5 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-45"
                  >
                    {packJob.running ? (
                      <span className="h-2 w-2 rounded-full bg-current opacity-75" />
                    ) : (
                      <CloudDownload className="h-3.5 w-3.5" />
                    )}
                    <span>선택한 자료 코드 다운로드 ({selectedPacksList.length}개)</span>
                  </button>
                </div>
              </div>

              {catalogData?.pending_installer_request?.items?.length ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                  <span>
                    설치 마법사에서 선택한 <strong>{catalogData.pending_installer_request.items.length}개 PDF</strong>와 입력하신 코드가 자동으로 채워졌습니다.
                  </span>
                  <div className="flex items-center gap-1.5">
                    {!packJob.running && (
                      <button
                        type="button"
                        onClick={handleDownloadSelected}
                        className="chip-nowrap rounded-md bg-amber-700 px-2.5 py-1 text-[11.5px] font-semibold text-white hover:bg-amber-800"
                      >
                        지금 설치 실행
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleDismissPending()}
                      className="chip-nowrap rounded-md border border-amber-300 bg-white px-2 py-1 text-[11.5px] font-medium text-amber-900 hover:bg-amber-100"
                    >
                      나중에 받기
                    </button>
                  </div>
                </div>
              ) : null}

              {serverUrlNotice && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs text-emerald-800">
                  {serverUrlNotice}
                </div>
              )}

              {catalogData?.warning && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-800">
                  {catalogData.warning}
                </div>
              )}

              {catalogError && (
                <div className="flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                  <span>{catalogError}</span>
                </div>
              )}

              {(packJob.message || packJob.error) && (
                <div className="space-y-1.5">
                  {packJob.message && (
                    <div className="rounded-lg border border-lx-accent-border bg-lx-accent/[0.04] px-3 py-2">
                      <div className="flex items-center justify-between gap-2 text-xs font-medium text-lx-ink">
                        <div className="flex min-w-0 items-center gap-2">
                          {packJob.running ? (
                            <span className="h-2 w-2 shrink-0 rounded-full bg-lx-accent" />
                          ) : packJob.error ? (
                            <AlertCircle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                          )}
                          <span className="truncate">{packJob.message}</span>
                        </div>
                        <span className="chip-nowrap font-semibold text-lx-accent">{packJob.progress}%</span>
                      </div>
                      <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-black/[0.07]">
                        <div
                          className="h-full rounded-full bg-lx-accent transition-all"
                          style={{ width: `${packJob.progress}%` }}
                        />
                      </div>
                    </div>
                  )}
                  {packJob.error && (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700">
                      {packJob.error}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Pack Checklist */}
            <div className="settings-scroll flex-1 overflow-y-auto p-4 sm:p-5">
              {catalogLoading && !catalogData ? (
                <div className="space-y-3 py-8">
                  <LxSkeleton lines={4} />
                  <div className="text-center text-xs text-lx-muted">서버에서 제공 중인 PDF 목록을 불러오는 중...</div>
                </div>
              ) : !catalogData?.packs?.length ? (
                <LxEmptyState
                  title="서버에 등록된 PDF 자료가 없습니다"
                  hint="서버 주소를 확인하거나 새로고침해 주세요."
                />
              ) : (
                <div className="space-y-2.5">
                  {catalogData.packs.map((pack: PdfPackItem) => {
                    const checked = Boolean(selectedPackIds[pack.pack_id]);
                    const res = resultMap[pack.pack_id];
                    return (
                      <div
                        key={pack.pack_id}
                        className={`rounded-xl border p-3.5 transition ${
                          checked
                            ? 'border-lx-accent-border bg-lx-accent/[0.03]'
                            : 'border-black/[0.08] bg-white hover:bg-lx-hover'
                        }`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-2.5">
                            <input
                              type="checkbox"
                              checked={checked}
                              disabled={packJob.running}
                              onChange={(e) =>
                                setSelectedPackIds((prev) => ({
                                  ...prev,
                                  [pack.pack_id]: e.target.checked,
                                }))
                              }
                              className="mt-1 h-4 w-4 shrink-0 rounded border-black/25 accent-[#0f4c81]"
                            />
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="chip-nowrap rounded border border-lx-border bg-lx-pill px-1.5 py-0.5 font-mono text-[11.5px] font-bold text-lx-ink">
                                  {pack.pack_id}
                                </span>
                                <span className="text-xs font-semibold text-lx-ink">{pack.title}</span>
                                <span className="chip-nowrap rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-medium text-lx-ink-2">
                                  {pack.category}
                                </span>
                                {pack.installed && (
                                  <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-emerald-100 px-1.5 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                                    <Check className="h-2.5 w-2.5" />
                                    설치됨
                                  </span>
                                )}
                              </div>
                              {pack.description && (
                                <p className="mt-1 text-[11.5px] leading-relaxed text-lx-ink-2">{pack.description}</p>
                              )}
                              <p className="mt-1 text-[11.5px] text-lx-faint">
                                {pack.page_count ? `${pack.page_count}쪽` : 'PDF 원문'}
                                {pack.form_count ? ` · 서식 ${pack.form_count}건 포함` : ''}
                                {' · '}용량 {formatBytes(pack.size_bytes)}
                                {' · '}코드 접두사 <code className="font-mono text-lx-ink-2">{pack.code_prefix}</code>
                              </p>
                            </div>
                          </label>
                        </div>

                        {checked && (
                          <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-black/[0.06] pt-2.5 pl-6">
                            <div className="relative min-w-[220px] flex-1">
                              <KeyRound className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-lx-accent" />
                              <input
                                type="text"
                                value={packCodes[pack.pack_id] || ''}
                                disabled={packJob.running}
                                onChange={(e) =>
                                  setPackCodes((prev) => ({
                                    ...prev,
                                    [pack.pack_id]: e.target.value,
                                  }))
                                }
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') {
                                    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                                    e.preventDefault();
                                    handleDownloadSelected();
                                  }
                                }}
                                placeholder={`다운로드 코드 입력 (예: ${pack.code_hint || `${pack.code_prefix}교회이름-문서명`})`}
                                className="w-full rounded-lg border border-lx-accent-border bg-white py-1.5 pr-3 pl-8 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent"
                              />
                            </div>
                            <button
                              type="button"
                              disabled={packJob.running || !isAdmin}
                              onClick={() => {
                                const c = (packCodes[pack.pack_id] || '').trim();
                                if (!c) {
                                  setCatalogError(`"${pack.title}"의 다운로드 코드를 입력해 주세요.`);
                                  return;
                                }
                                setCatalogError('');
                                void runPackDownload([{ pack_id: pack.pack_id, code: c }]);
                              }}
                              className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-45"
                            >
                              <CloudDownload className="h-3 w-3" />
                              <span>이 자료만 받기</span>
                            </button>
                          </div>
                        )}

                        {res && (
                          <div
                            className={`mt-2 ml-6 rounded-lg px-2.5 py-1.5 text-[11.5px] font-medium ${
                              res.status === 'ok'
                                ? 'bg-emerald-50 text-emerald-800'
                                : 'bg-red-50 text-red-700'
                            }`}
                          >
                            {res.status === 'ok'
                              ? `설치 완료 (${res.result?.page_count || pack.page_count}쪽 · 즉시 검색 가능)`
                              : res.error || '코드 검증 실패'}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </>
        )}

        {/* ================= TAB 3: ADMIN PUBLISH PDF PACK TO SERVER ================= */}
        {activeTab === 'publish' && isAdmin && (
          <div className="settings-scroll flex-1 overflow-y-auto p-5">
            <div className="space-y-5">
              <div className="rounded-xl border border-lx-accent-border bg-lx-accent/[0.03] p-3.5 text-xs leading-relaxed text-lx-ink">
                <p className="font-semibold text-lx-accent">설치 파일을 다시 만들지 않고 새 PDF를 서버에 추가하기</p>
                <p className="mt-1 text-[11.5px] text-lx-ink-2">
                  새 PDF와 전용 코드(<code className="rounded bg-white px-1">a5-교회이름-문서명</code>)를 입력해 발행하면,
                  원본 파일은 암호화된 <code className="rounded bg-white px-1">.qapack</code>으로 변환되어 서버에 올라갑니다.
                  사용자들은 앱 안의 <strong>[서버 자료 코드 다운로드]</strong>에서 새로고침 후 코드를 입력해 바로 내려받을 수 있습니다.
                </p>
              </div>

              <form onSubmit={(e) => void handlePublishSubmit(e)} className="space-y-3.5 rounded-xl border border-black/[0.08] bg-white p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold text-lx-ink">발행할 PDF 원본</span>
                  <div className="inline-flex rounded-lg bg-lx-subtle p-0.5">
                    <button
                      type="button"
                      onClick={() => setPubSourceMode('file')}
                      className={`chip-nowrap rounded-md px-2.5 py-1 text-[11.5px] font-semibold ${
                        pubSourceMode === 'file' ? 'bg-white text-lx-ink shadow-2xs' : 'text-lx-muted'
                      }`}
                    >
                      새 PDF 파일 업로드
                    </button>
                    <button
                      type="button"
                      onClick={() => setPubSourceMode('existing')}
                      className={`chip-nowrap rounded-md px-2.5 py-1 text-[11.5px] font-semibold ${
                        pubSourceMode === 'existing' ? 'bg-white text-lx-ink shadow-2xs' : 'text-lx-muted'
                      }`}
                    >
                      내 서고 문서에서 선택
                    </button>
                  </div>
                </div>

                {pubSourceMode === 'file' ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      ref={publishFileRef}
                      type="file"
                      accept=".pdf"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0] || null;
                        setPubFile(f);
                        if (f && !pubTitle.trim()) {
                          setPubTitle(f.name.replace(/\.pdf$/i, ''));
                        }
                      }}
                    />
                    <button
                      type="button"
                      onClick={() => publishFileRef.current?.click()}
                      className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-2 text-xs font-semibold text-lx-ink hover:bg-lx-hover"
                    >
                      <Upload className="h-3.5 w-3.5" />
                      <span>PDF 파일 선택</span>
                    </button>
                    <span className="min-w-0 flex-1 truncate text-xs text-lx-ink-2">
                      {pubFile ? `${pubFile.name} (${formatBytes(pubFile.size)})` : '선택된 파일 없음'}
                    </span>
                  </div>
                ) : (
                  <select
                    value={pubDocId}
                    onChange={(e) => {
                      setPubDocId(e.target.value);
                      const d = documents.find((x) => x.id === e.target.value);
                      if (d) {
                        setPubTitle(d.title);
                        setPubCategory(d.category || '일반 자료');
                      }
                    }}
                    className="w-full rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-2 text-xs text-lx-ink"
                  >
                    <option value="">-- 내 서고 문서 선택 (색인·서식까지 함께 패키징되어 2초 즉시 설치됨) --</option>
                    {documents.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.title} ({d.page_count}쪽 · {d.category})
                      </option>
                    ))}
                  </select>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">자료 번호 (Pack ID)</label>
                    <input
                      type="text"
                      value={pubPackId}
                      onChange={(e) => setPubPackId(e.target.value)}
                      placeholder="예: a5"
                      className="w-full rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-2 font-mono text-xs text-lx-ink lx-focus-ring focus:border-lx-accent focus:bg-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">전용 다운로드 코드 (암호화 키)</label>
                    <input
                      type="text"
                      value={pubCode}
                      onChange={(e) => setPubCode(e.target.value)}
                      placeholder="예: a5-church-새매뉴얼2026"
                      className="w-full rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-2 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent focus:bg-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">문서 표시 제목</label>
                    <input
                      type="text"
                      value={pubTitle}
                      onChange={(e) => setPubTitle(e.target.value)}
                      placeholder="예: 2026년 교회 행정 매뉴얼"
                      className="w-full rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-2 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent focus:bg-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">분류</label>
                    <input
                      type="text"
                      value={pubCategory}
                      onChange={(e) => setPubCategory(e.target.value)}
                      placeholder="예: 행정·실무 규정"
                      className="w-full rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-2 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent focus:bg-white"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">간단 설명 (선택)</label>
                  <input
                    type="text"
                    value={pubDescription}
                    onChange={(e) => setPubDescription(e.target.value)}
                    placeholder="사용자가 목록에서 확인할 수 있는 한 줄 안내"
                    className="w-full rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-2 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent focus:bg-white"
                  />
                </div>

                {catalogData?.gh_available && (
                  <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-black/[0.08] bg-lx-surface px-3 py-2 text-xs text-lx-ink">
                    <input
                      type="checkbox"
                      checked={pubSyncGithub}
                      onChange={(e) => setPubSyncGithub(e.target.checked)}
                      className="h-4 w-4 accent-[#0f4c81]"
                    />
                    <Cloud className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                    <span>24시간 클라우드 자료 서버(GitHub pdf-packs)에도 자동으로 함께 발행</span>
                  </label>
                )}

                {pubErr && (
                  <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{pubErr}</div>
                )}
                {pubMsg && (
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">{pubMsg}</div>
                )}

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={pubBusy}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-2 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-50"
                  >
                    {pubBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CloudUpload className="h-3.5 w-3.5" />}
                    <span>암호화 팩 생성 및 서버 발행</span>
                  </button>
                </div>
              </form>

              {/* Locally Hosted Packs List */}
              <div className="space-y-2">
                <h4 className="text-xs font-semibold text-lx-ink">
                  이 PC 서버에서 제공 중인 암호화 PDF 팩 ({catalogData?.hosted_packs?.length || 0}개)
                </h4>
                {!catalogData?.hosted_packs?.length ? (
                  <p className="rounded-xl border border-dashed border-black/[0.1] p-4 text-center text-xs text-lx-faint">
                    아직 로컬에서 발행한 팩이 없습니다. 위 양식에서 PDF를 선택해 바로 발행할 수 있습니다.
                  </p>
                ) : (
                  <div className="space-y-1.5">
                    {catalogData.hosted_packs.map((hp) => (
                      <div
                        key={hp.pack_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-black/[0.08] bg-white px-3.5 py-2.5"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="chip-nowrap rounded border border-lx-border bg-lx-pill px-1.5 py-0.5 font-mono text-[11.5px] font-bold text-lx-ink">
                              {hp.pack_id}
                            </span>
                            <span className="truncate text-xs font-semibold text-lx-ink">{hp.title}</span>
                          </div>
                          <p className="mt-0.5 truncate text-[11.5px] text-lx-muted">
                            {hp.filename} · {formatBytes(hp.size_bytes)} · 접두사 {hp.code_prefix}
                          </p>
                        </div>
                        <button
                          type="button"
                          disabled={deletingHostedId === hp.pack_id}
                          onClick={() => void handleDeleteHosted(hp.pack_id)}
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1 text-[11.5px] font-medium text-lx-muted hover:bg-red-50 hover:text-red-600"
                        >
                          <Trash2 className="h-3 w-3" />
                          <span>삭제</span>
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>

      <Suspense fallback={null}>
        {updateTarget && (
          <UpdateDocumentModal doc={updateTarget} onUpdated={onRefresh} onClose={() => setUpdateTarget(null)} />
        )}

        {deleteBatch && deleteBatch.docs.length > 0 && (
          <AdminPinConfirmModal
            title={
              deleteBatch.docs.length === 1
                ? '서고 자료 완전 삭제 확인'
                : `서고 자료 ${deleteBatch.docs.length}권 일괄 삭제 확인`
            }
            targetName={
              deleteBatch.docs.length === 1
                ? deleteBatch.docs[0].title
                : `${deleteBatch.docs[0].title} 외 ${deleteBatch.docs.length - 1}권 (총 ${deleteBatch.docs.length}권)`
            }
            onConfirm={async (pin) => {
              const batch = deleteBatch.docs;
              for (let i = 0; i < batch.length; i += 5) {
                await Promise.all(batch.slice(i, i + 5).map((d) => api.deleteDocument(d.id, pin)));
              }
              deleteBatch.onDeleted?.();
              onRefresh();
            }}
            onClose={() => setDeleteBatch(null)}
          />
        )}
      </Suspense>

      <ConfirmModal
        open={Boolean(deleteHostedTarget)}
        title="배포 자료 삭제"
        description={`로컬 서버 목록에서 "${deleteHostedTarget || ''}" 자료를 삭제하시겠습니까?`}
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setDeleteHostedTarget(null)}
        onConfirm={confirmDeleteHosted}
      />
    </>
  );
};
