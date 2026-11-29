import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Cloud,
  CloudDownload,
  CloudUpload,
  Eye,
  FileSpreadsheet,
  FileText,
  KeyRound,
  Layers,
  Library,
  Loader2,
  Lock,
  Pin,
  PinOff,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Server,
  ShieldCheck,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { ShelfState } from '../libraryStore';
import type { DocumentItem, PdfPackCatalogResponse, PdfPackItem } from '../types';
import { AdminPinConfirmModal } from './AdminPinConfirmModal';
import { UpdateDocumentModal } from './UpdateDocumentModal';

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

  // --- Tab 1: My Shelf / Library State ---
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('전체');
  const [sortBy, setSortBy] = useState<'priority' | 'recent' | 'title'>('priority');
  const [uploadState, setUploadState] = useState<{ running: boolean; progress: number; message: string }>({
    running: false,
    progress: 0,
    message: '',
  });
  const [err, setErr] = useState('');
  const [updateTarget, setUpdateTarget] = useState<DocumentItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null);
  const [busyDocId, setBusyDocId] = useState('');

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

  const categories = useMemo(() => {
    const s = new Set<string>(['전체']);
    documents.forEach((d) => s.add(d.category || '일반 자료'));
    return Array.from(s);
  }, [documents]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = documents.filter((d) => {
      if (category !== '전체' && (d.category || '일반 자료') !== category) return false;
      if (!q) return true;
      return (
        d.title.toLowerCase().includes(q) ||
        (d.category || '').toLowerCase().includes(q) ||
        (d.original_filename || '').toLowerCase().includes(q) ||
        (d.tags || []).some((t) => t.toLowerCase().includes(q))
      );
    });
    return [...list].sort((a, b) => {
      if (sortBy === 'title') return a.title.localeCompare(b.title, 'ko');
      if (sortBy === 'recent') return (b.created_at || '').localeCompare(a.created_at || '');
      const pinDiff = Number(Boolean(b.is_pinned_default)) - Number(Boolean(a.is_pinned_default));
      if (pinDiff !== 0) return pinDiff;
      return (b.priority || 0) - (a.priority || 0);
    });
  }, [documents, query, category, sortBy]);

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
          if (st.status === 'done' || st.status === 'error') {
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
        setPubCode((prev) => prev || `a${nextNum}-목포사랑의교회-`);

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

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || !files.length || !isAdmin) return;
    setErr('');
    setUploadState({ running: true, progress: 8, message: `${files.length}개 파일 서고에 등록 중...` });
    try {
      const { job_id } = await api.uploadDocuments(notebookId, Array.from(files));
      while (true) {
        await new Promise((r) => setTimeout(r, 900));
        const st = await api.getJob(job_id);
        setUploadState({ running: st.status === 'running', progress: st.progress, message: st.message });
        if (st.status === 'done') {
          onRefresh();
          setTimeout(() => setUploadState({ running: false, progress: 0, message: '' }), 1800);
          break;
        }
        if (st.status === 'error') {
          setErr(st.error || '색인 중 오류가 발생했습니다.');
          setUploadState({ running: false, progress: 0, message: '' });
          break;
        }
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : '업로드 실패');
      setUploadState({ running: false, progress: 0, message: '' });
    }
  };

  const handleToggleAdminPin = async (doc: DocumentItem) => {
    if (!isAdmin || busyDocId) return;
    setBusyDocId(doc.id);
    try {
      await api.updateDocumentLibrary(doc.id, { is_pinned_default: !doc.is_pinned_default });
      onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : '필수 고정 변경 실패');
    } finally {
      setBusyDocId('');
    }
  };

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
    } catch {
      // ignore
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
      setPubErr('다운로드 코드를 4자 이상 입력해 주세요. (예: a5-목포사랑의교회-새규정2026)');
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
        setPubCode(`a${nextN}-목포사랑의교회-`);
      }
      await loadRemoteCatalog('', false);
    } catch (ex) {
      setPubErr(ex instanceof Error ? ex.message : 'PDF 자료 발행에 실패했습니다.');
    } finally {
      setPubBusy(false);
    }
  };

  const handleDeleteHosted = async (packId: string) => {
    if (!isAdmin || deletingHostedId) return;
    if (!window.confirm(`로컬 서버 목록에서 "${packId}" 자료를 삭제할까요?`)) return;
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
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={onClose}
    >
      <div
        data-modal="library"
        className="flex h-[min(88dvh,740px)] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-black/[0.08] bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top Header */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-black/[0.08] bg-[#fafaf9] px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#0f4c81] text-white">
              <Library className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h3 className="truncate text-sm font-semibold text-[#18181b]">
                자료 라이브러리 · 서버 PDF 코드 다운로드
              </h3>
              <p className="truncate text-[11px] text-[#71717a]">
                내 서고({documents.length}권)를 관리하거나, 전용 코드로 서버에서 필요한 PDF만 골라 내려받을 수 있습니다.
              </p>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {isAdmin && activeTab === 'library' && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept=".pdf,.zip,.txt,.md,.docx,.hwpx,.xlsx"
                  className="hidden"
                  onChange={(e) => {
                    void handleUploadFiles(e.target.files);
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-[#18181b] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#27272a]"
                >
                  <Upload className="h-3.5 w-3.5" />
                  <span>내 PC 파일 추가</span>
                </button>
              </>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-[#71717a] hover:bg-black/[0.06]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* 3-Tab Switcher Bar */}
        <div className="flex shrink-0 items-center gap-1 overflow-x-auto border-b border-black/[0.07] bg-white px-5 py-2">
          <button
            type="button"
            data-library-tab="library"
            onClick={() => setActiveTab('library')}
            className={`chip-nowrap inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              activeTab === 'library'
                ? 'bg-[#18181b] text-white'
                : 'text-[#52525b] hover:bg-[#f4f4f2] hover:text-[#18181b]'
            }`}
          >
            <Library className="h-3.5 w-3.5" />
            <span>내 서고 ({documents.length}권)</span>
          </button>

          <button
            type="button"
            data-library-tab="download"
            onClick={() => setActiveTab('download')}
            className={`chip-nowrap inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              activeTab === 'download'
                ? 'bg-[#0f4c81] text-white'
                : 'text-[#52525b] hover:bg-[#f4f4f2] hover:text-[#18181b]'
            }`}
          >
            <CloudDownload className="h-3.5 w-3.5" />
            <span>서버 자료 코드 다운로드</span>
            {catalogData?.pending_installer_request?.items?.length ? (
              <span className="chip-nowrap rounded-full bg-amber-500 px-1.5 py-0.2 text-[10px] font-bold text-white">
                {catalogData.pending_installer_request.items.length}
              </span>
            ) : null}
          </button>

          {isAdmin && (
            <button
              type="button"
              data-library-tab="publish"
              onClick={() => setActiveTab('publish')}
              className={`chip-nowrap inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === 'publish'
                  ? 'bg-[#18181b] text-white'
                  : 'text-[#52525b] hover:bg-[#f4f4f2] hover:text-[#18181b]'
              }`}
            >
              <CloudUpload className="h-3.5 w-3.5" />
              <span>서버 자료 발행</span>
            </button>
          )}
        </div>

        {/* ================= TAB 1: MY LIBRARY ================= */}
        {activeTab === 'library' && (
          <>
            <div className="shrink-0 space-y-2.5 border-b border-black/[0.07] bg-white px-5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative min-w-[200px] flex-1">
                  <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[#a1a1aa]" />
                  <input
                    type="text"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="문서 제목, 분류, 파일명, 태그로 검색..."
                    className="w-full rounded-lg border border-black/[0.1] bg-[#fafaf9] py-2 pr-3 pl-8.5 text-xs text-[#18181b] outline-none focus:border-[#18181b] focus:bg-white"
                  />
                </div>

                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as 'priority' | 'recent' | 'title')}
                  className="rounded-lg border border-black/[0.1] bg-white px-2.5 py-2 text-xs text-[#3f3f46]"
                >
                  <option value="priority">중요도 · 고정 우선</option>
                  <option value="recent">최신 등록순</option>
                  <option value="title">가나다순</option>
                </select>

                <button
                  type="button"
                  onClick={() => onBatchLoadToShelf(filtered.map((d) => d.id), false)}
                  disabled={filtered.length === 0}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-[#0f4c81]/30 bg-[#0f4c81]/[0.06] px-2.5 py-2 text-xs font-semibold text-[#0f4c81] hover:bg-[#0f4c81]/[0.12] disabled:opacity-40"
                >
                  <Layers className="h-3.5 w-3.5" />
                  <span>현재 목록 작업대로 불러오기 ({filtered.length})</span>
                </button>

                <button
                  type="button"
                  onClick={() => onBatchLoadToShelf([], true)}
                  title="필수 고정 문서만 남기고 나머지 임시 불러온 문서를 작업대에서 내립니다"
                  className="chip-nowrap rounded-lg border border-black/[0.1] bg-white px-2.5 py-2 text-xs font-medium text-[#52525b] hover:bg-[#f7f7f5]"
                >
                  고정 문서만 남기기
                </button>
              </div>

              <div className="flex gap-1 overflow-x-auto pb-0.5">
                {categories.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setCategory(cat)}
                    className={`chip-nowrap rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
                      category === cat
                        ? 'bg-[#18181b] text-white'
                        : 'bg-[#f7f7f5] text-[#52525b] hover:bg-[#ededeb]'
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>

              {(uploadState.message || err) && (
                <div className="space-y-1.5">
                  {uploadState.message && (
                    <div className="flex items-center gap-2 rounded-lg border border-black/[0.08] bg-[#fafaf9] px-3 py-2 text-xs text-[#18181b]">
                      {uploadState.running && <Loader2 className="h-3.5 w-3.5 animate-spin text-[#0f4c81]" />}
                      <span className="flex-1">{uploadState.message}</span>
                      <span className="font-semibold text-[#0f4c81]">{uploadState.progress}%</span>
                    </div>
                  )}
                  {err && (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700">{err}</div>
                  )}
                </div>
              )}
            </div>

            <div className="settings-scroll flex-1 overflow-y-auto p-4 sm:p-5">
              {filtered.length === 0 ? (
                <div className="rounded-xl border border-dashed border-black/[0.12] p-10 text-center">
                  <p className="text-xs font-medium text-[#71717a]">
                    {documents.length === 0
                      ? '아직 서고에 설치된 PDF 자료가 없습니다.'
                      : '조건에 맞는 문서가 서고에 없습니다.'}
                  </p>
                  {documents.length === 0 && (
                    <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
                      <button
                        type="button"
                        onClick={() => setActiveTab('download')}
                        className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-[#0f4c81] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#0c3d68]"
                      >
                        <CloudDownload className="h-3.5 w-3.5" />
                        <span>서버에서 PDF 코드로 내려받기</span>
                      </button>
                      {isAdmin && (
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-black/[0.12] bg-white px-3.5 py-2 text-xs font-semibold text-[#18181b] hover:bg-[#f7f7f5]"
                        >
                          <Upload className="h-3.5 w-3.5" />
                          <span>내 PC 파일 직접 올리기</span>
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <div className="space-y-2">
                  {filtered.map((doc) => {
                    const isAdminPin = Boolean(doc.is_pinned_default);
                    const isUserPin = shelf.pinnedIds.includes(doc.id);
                    const onShelf = shelfDocIds.has(doc.id);
                    return (
                      <div
                        key={doc.id}
                        className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3 transition ${
                          onShelf
                            ? 'border-[#0f4c81]/30 bg-[#0f4c81]/[0.03]'
                            : 'border-black/[0.08] bg-white hover:bg-[#fafaf9]'
                        }`}
                      >
                        <div className="flex min-w-0 flex-1 items-start gap-2.5">
                          <div
                            className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
                              onShelf ? 'bg-[#0f4c81] text-white' : 'bg-[#f4f4f2] text-[#71717a]'
                            }`}
                          >
                            {doc.file_type === 'xlsx' ? (
                              <FileSpreadsheet className="h-4 w-4" />
                            ) : (
                              <FileText className="h-4 w-4" />
                            )}
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="truncate text-xs font-semibold text-[#18181b]">{doc.title}</span>
                              {isAdminPin && (
                                <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-[#0f4c81]/12 px-1.5 py-0.5 text-[10px] font-semibold text-[#0f4c81]">
                                  <ShieldCheck className="h-2.5 w-2.5" />
                                  필수 고정
                                </span>
                              )}
                              {isUserPin && !isAdminPin && (
                                <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-[#18181b] px-1.5 py-0.5 text-[10px] font-semibold text-white">
                                  <Pin className="h-2.5 w-2.5" />
                                  내 고정
                                </span>
                              )}
                              {onShelf && !isAdminPin && !isUserPin && (
                                <span className="chip-nowrap rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800">
                                  작업대 올라감
                                </span>
                              )}
                            </div>
                            <p className="mt-0.5 truncate text-[11px] text-[#71717a]">
                              {doc.category} · {doc.page_count}쪽 · {doc.original_filename}
                            </p>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => onToggleUserPin(doc.id)}
                            title={isUserPin ? '내 고정 해제' : '왼쪽 작업대 최상단에 고정(Pin)'}
                            className={`chip-nowrap inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition ${
                              isUserPin
                                ? 'border-[#18181b] bg-[#18181b] text-white'
                                : 'border-black/[0.1] bg-white text-[#3f3f46] hover:bg-[#f7f7f5]'
                            }`}
                          >
                            {isUserPin ? <PinOff className="h-3 w-3" /> : <Pin className="h-3 w-3" />}
                            <span>{isUserPin ? '고정 해제' : '고정'}</span>
                          </button>

                          {!isAdminPin && !isUserPin && (
                            <button
                              type="button"
                              onClick={() => onToggleShelfLoad(doc.id)}
                              className={`chip-nowrap inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold transition ${
                                onShelf
                                  ? 'border border-black/[0.1] bg-white text-[#52525b] hover:bg-amber-50 hover:text-amber-800'
                                  : 'bg-[#0f4c81] text-white hover:bg-[#0c3d68]'
                              }`}
                            >
                              {onShelf ? <Check className="h-3 w-3" /> : <Plus className="h-3 w-3" />}
                              <span>{onShelf ? '작업대에서 내리기' : '작업대 불러오기'}</span>
                            </button>
                          )}

                          <button
                            type="button"
                            onClick={() => onOpenViewer(doc.id, 1)}
                            title="원본 보기"
                            className="rounded-lg border border-black/[0.08] bg-white p-1.5 text-[#52525b] hover:bg-[#f7f7f5] hover:text-[#18181b]"
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </button>

                          {isAdmin && (
                            <>
                              <button
                                type="button"
                                disabled={busyDocId === doc.id}
                                onClick={() => void handleToggleAdminPin(doc)}
                                title={isAdminPin ? '전체 팀원 필수 고정 해제' : '전체 팀원 왼쪽 작업대에 필수 고정'}
                                className={`chip-nowrap rounded-lg border px-2 py-1.5 text-[11px] font-medium transition ${
                                  isAdminPin
                                    ? 'border-[#0f4c81] bg-[#0f4c81]/10 text-[#0f4c81]'
                                    : 'border-black/[0.08] bg-white text-[#71717a] hover:text-[#18181b]'
                                }`}
                              >
                                {isAdminPin ? '필수 해제' : '필수 고정'}
                              </button>
                              <button
                                type="button"
                                onClick={() => setUpdateTarget(doc)}
                                title="파일 교체 · 메타 수정"
                                className="rounded-lg border border-black/[0.08] bg-white p-1.5 text-[#52525b] hover:bg-[#f7f7f5]"
                              >
                                <RefreshCw className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(doc)}
                                title="서고에서 완전 삭제 (관리자 PIN 필요)"
                                className="rounded-lg border border-black/[0.08] bg-white p-1.5 text-[#8a8a8e] hover:bg-red-50 hover:text-red-600"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </>
        )}

        {/* ================= TAB 2: SERVER CODE-LOCKED PDF DOWNLOAD ================= */}
        {activeTab === 'download' && (
          <>
            {/* Server Connection Bar */}
            <div className="shrink-0 space-y-2.5 border-b border-black/[0.07] bg-white px-5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative flex min-w-[220px] flex-1 items-center">
                  <Server className="pointer-events-none absolute left-3 h-3.5 w-3.5 text-[#71717a]" />
                  <input
                    type="url"
                    value={catalogUrlInput}
                    onChange={(e) => setCatalogUrlInput(e.target.value)}
                    placeholder="자료 서버 카탈로그 주소 (비워두면 기본 공식 서버 사용)"
                    className="w-full rounded-lg border border-black/[0.1] bg-[#fafaf9] py-1.5 pr-3 pl-8.5 text-xs text-[#18181b] outline-none focus:border-[#0f4c81] focus:bg-white"
                  />
                </div>
                <button
                  type="button"
                  disabled={catalogLoading}
                  onClick={() => void loadRemoteCatalog(catalogUrlInput.trim(), false)}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#18181b] hover:bg-[#f7f7f5] disabled:opacity-50"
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
                      className="chip-nowrap rounded-lg border border-[#0f4c81]/30 bg-[#0f4c81]/[0.06] px-2.5 py-1.5 text-xs font-semibold text-[#0f4c81] hover:bg-[#0f4c81]/[0.12] disabled:opacity-50"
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
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2 py-1.5 text-xs text-[#52525b] hover:bg-[#f7f7f5]"
                        >
                          <RotateCcw className="h-3 w-3" />
                          <span>기본 서버</span>
                        </button>
                      )}
                  </>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[11px] text-[#52525b]">
                  <Lock className="mr-1 inline h-3 w-3 text-[#0f4c81]" />
                  각 PDF는 전용 코드(<code className="rounded bg-[#f4f4f2] px-1 text-[#18181b]">a1-교회이름-...</code>)로 암호화되어 있어 정확한 코드를 입력해야 내려받을 수 있습니다.
                </p>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={packJob.running || selectedPacksList.length === 0 || !isAdmin}
                    onClick={handleDownloadSelected}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-[#0f4c81] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#0c3d68] disabled:opacity-45"
                  >
                    {packJob.running ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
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
                        className="chip-nowrap rounded-md bg-amber-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-amber-800"
                      >
                        지금 설치 실행
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleDismissPending()}
                      className="chip-nowrap rounded-md border border-amber-300 bg-white px-2 py-1 text-[11px] font-medium text-amber-900 hover:bg-amber-100"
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
                    <div className="rounded-lg border border-[#0f4c81]/25 bg-[#0f4c81]/[0.04] px-3 py-2">
                      <div className="flex items-center justify-between gap-2 text-xs font-medium text-[#18181b]">
                        <div className="flex min-w-0 items-center gap-2">
                          {packJob.running ? (
                            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[#0f4c81]" />
                          ) : packJob.error ? (
                            <AlertCircle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                          )}
                          <span className="truncate">{packJob.message}</span>
                        </div>
                        <span className="chip-nowrap font-semibold text-[#0f4c81]">{packJob.progress}%</span>
                      </div>
                      <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-black/[0.07]">
                        <div
                          className="h-full rounded-full bg-[#0f4c81] transition-all"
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
                <div className="flex flex-col items-center justify-center gap-2 py-16 text-xs text-[#71717a]">
                  <Loader2 className="h-5 w-5 animate-spin text-[#0f4c81]" />
                  <span>서버에서 제공 중인 PDF 목록을 불러오는 중...</span>
                </div>
              ) : !catalogData?.packs?.length ? (
                <div className="rounded-xl border border-dashed border-black/[0.12] p-12 text-center text-xs text-[#71717a]">
                  현재 서버에 등록된 PDF 자료가 없습니다. 서버 주소를 확인하거나 새로고침해 주세요.
                </div>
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
                            ? 'border-[#0f4c81]/45 bg-[#0f4c81]/[0.03]'
                            : 'border-black/[0.08] bg-white hover:bg-[#fafaf9]'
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
                                <span className="chip-nowrap rounded bg-[#18181b] px-1.5 py-0.5 font-mono text-[10.5px] font-bold text-white">
                                  {pack.pack_id}
                                </span>
                                <span className="text-xs font-semibold text-[#18181b]">{pack.title}</span>
                                <span className="chip-nowrap rounded bg-[#f4f4f2] px-1.5 py-0.5 text-[10px] font-medium text-[#52525b]">
                                  {pack.category}
                                </span>
                                {pack.installed && (
                                  <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800">
                                    <Check className="h-2.5 w-2.5" />
                                    설치됨
                                  </span>
                                )}
                              </div>
                              {pack.description && (
                                <p className="mt-1 text-[11px] leading-relaxed text-[#52525b]">{pack.description}</p>
                              )}
                              <p className="mt-1 text-[10.5px] text-[#8a8a8e]">
                                {pack.page_count ? `${pack.page_count}쪽` : 'PDF 원문'}
                                {pack.form_count ? ` · 서식 ${pack.form_count}건 포함` : ''}
                                {' · '}용량 {formatBytes(pack.size_bytes)}
                                {' · '}코드 접두사 <code className="font-mono text-[#52525b]">{pack.code_prefix}</code>
                              </p>
                            </div>
                          </label>
                        </div>

                        {checked && (
                          <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-black/[0.06] pt-2.5 pl-6">
                            <div className="relative min-w-[220px] flex-1">
                              <KeyRound className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[#0f4c81]" />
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
                                    e.preventDefault();
                                    handleDownloadSelected();
                                  }
                                }}
                                placeholder={`다운로드 코드 입력 (예: ${pack.code_hint || `${pack.code_prefix}교회이름-문서명`})`}
                                className="w-full rounded-lg border border-[#0f4c81]/35 bg-white py-1.5 pr-3 pl-8 text-xs text-[#18181b] outline-none focus:border-[#0f4c81]"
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
                              className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-[#18181b] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#27272a] disabled:opacity-45"
                            >
                              <CloudDownload className="h-3 w-3" />
                              <span>이 자료만 받기</span>
                            </button>
                          </div>
                        )}

                        {res && (
                          <div
                            className={`mt-2 ml-6 rounded-lg px-2.5 py-1.5 text-[11px] font-medium ${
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
              <div className="rounded-xl border border-[#0f4c81]/20 bg-[#0f4c81]/[0.03] p-3.5 text-xs leading-relaxed text-[#27272a]">
                <p className="font-semibold text-[#0f4c81]">설치 파일을 다시 만들지 않고 새 PDF를 서버에 추가하기</p>
                <p className="mt-1 text-[11.5px] text-[#52525b]">
                  새 PDF와 전용 코드(<code className="rounded bg-white px-1">a5-교회이름-문서명</code>)를 입력해 발행하면,
                  원본 파일은 암호화된 <code className="rounded bg-white px-1">.qapack</code>으로 변환되어 서버에 올라갑니다.
                  사용자들은 앱 안의 <strong>[서버 자료 코드 다운로드]</strong>에서 새로고침 후 코드를 입력해 바로 내려받을 수 있습니다.
                </p>
              </div>

              <form onSubmit={(e) => void handlePublishSubmit(e)} className="space-y-3.5 rounded-xl border border-black/[0.08] bg-white p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold text-[#18181b]">발행할 PDF 원본</span>
                  <div className="inline-flex rounded-lg bg-[#f4f4f2] p-0.5">
                    <button
                      type="button"
                      onClick={() => setPubSourceMode('file')}
                      className={`chip-nowrap rounded-md px-2.5 py-1 text-[11px] font-semibold ${
                        pubSourceMode === 'file' ? 'bg-white text-[#18181b] shadow-2xs' : 'text-[#71717a]'
                      }`}
                    >
                      새 PDF 파일 업로드
                    </button>
                    <button
                      type="button"
                      onClick={() => setPubSourceMode('existing')}
                      className={`chip-nowrap rounded-md px-2.5 py-1 text-[11px] font-semibold ${
                        pubSourceMode === 'existing' ? 'bg-white text-[#18181b] shadow-2xs' : 'text-[#71717a]'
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
                      className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-black/[0.12] bg-[#fafaf9] px-3 py-2 text-xs font-semibold text-[#18181b] hover:bg-[#f0f0ee]"
                    >
                      <Upload className="h-3.5 w-3.5" />
                      <span>PDF 파일 선택</span>
                    </button>
                    <span className="min-w-0 flex-1 truncate text-xs text-[#52525b]">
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
                    className="w-full rounded-lg border border-black/[0.12] bg-[#fafaf9] px-3 py-2 text-xs text-[#18181b]"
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
                    <label className="mb-1 block text-[11px] font-semibold text-[#3f3f46]">자료 번호 (Pack ID)</label>
                    <input
                      type="text"
                      value={pubPackId}
                      onChange={(e) => setPubPackId(e.target.value)}
                      placeholder="예: a5"
                      className="w-full rounded-lg border border-black/[0.12] bg-[#fafaf9] px-3 py-2 font-mono text-xs text-[#18181b] outline-none focus:border-[#0f4c81] focus:bg-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-[#3f3f46]">전용 다운로드 코드 (암호화 키)</label>
                    <input
                      type="text"
                      value={pubCode}
                      onChange={(e) => setPubCode(e.target.value)}
                      placeholder="예: a5-목포사랑의교회-새매뉴얼2026"
                      className="w-full rounded-lg border border-black/[0.12] bg-[#fafaf9] px-3 py-2 text-xs text-[#18181b] outline-none focus:border-[#0f4c81] focus:bg-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-[#3f3f46]">문서 표시 제목</label>
                    <input
                      type="text"
                      value={pubTitle}
                      onChange={(e) => setPubTitle(e.target.value)}
                      placeholder="예: 2026년 목포사랑의교회 행정 매뉴얼"
                      className="w-full rounded-lg border border-black/[0.12] bg-[#fafaf9] px-3 py-2 text-xs text-[#18181b] outline-none focus:border-[#0f4c81] focus:bg-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-[#3f3f46]">분류</label>
                    <input
                      type="text"
                      value={pubCategory}
                      onChange={(e) => setPubCategory(e.target.value)}
                      placeholder="예: 행정·실무 규정"
                      className="w-full rounded-lg border border-black/[0.12] bg-[#fafaf9] px-3 py-2 text-xs text-[#18181b] outline-none focus:border-[#0f4c81] focus:bg-white"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] font-semibold text-[#3f3f46]">간단 설명 (선택)</label>
                  <input
                    type="text"
                    value={pubDescription}
                    onChange={(e) => setPubDescription(e.target.value)}
                    placeholder="사용자가 목록에서 확인할 수 있는 한 줄 안내"
                    className="w-full rounded-lg border border-black/[0.12] bg-[#fafaf9] px-3 py-2 text-xs text-[#18181b] outline-none focus:border-[#0f4c81] focus:bg-white"
                  />
                </div>

                {catalogData?.gh_available && (
                  <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-black/[0.08] bg-[#fafaf9] px-3 py-2 text-xs text-[#27272a]">
                    <input
                      type="checkbox"
                      checked={pubSyncGithub}
                      onChange={(e) => setPubSyncGithub(e.target.checked)}
                      className="h-4 w-4 accent-[#0f4c81]"
                    />
                    <Cloud className="h-3.5 w-3.5 shrink-0 text-[#0f4c81]" />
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
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-[#0f4c81] px-4 py-2 text-xs font-semibold text-white hover:bg-[#0c3d68] disabled:opacity-50"
                  >
                    {pubBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CloudUpload className="h-3.5 w-3.5" />}
                    <span>암호화 팩 생성 및 서버 발행</span>
                  </button>
                </div>
              </form>

              {/* Locally Hosted Packs List */}
              <div className="space-y-2">
                <h4 className="text-xs font-semibold text-[#18181b]">
                  이 PC 서버에서 제공 중인 암호화 PDF 팩 ({catalogData?.hosted_packs?.length || 0}개)
                </h4>
                {!catalogData?.hosted_packs?.length ? (
                  <p className="rounded-xl border border-dashed border-black/[0.1] p-4 text-center text-xs text-[#8a8a8e]">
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
                            <span className="chip-nowrap rounded bg-[#18181b] px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                              {hp.pack_id}
                            </span>
                            <span className="truncate text-xs font-semibold text-[#18181b]">{hp.title}</span>
                          </div>
                          <p className="mt-0.5 truncate text-[11px] text-[#71717a]">
                            {hp.filename} · {formatBytes(hp.size_bytes)} · 접두사 {hp.code_prefix}
                          </p>
                        </div>
                        <button
                          type="button"
                          disabled={deletingHostedId === hp.pack_id}
                          onClick={() => void handleDeleteHosted(hp.pack_id)}
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1 text-[11px] font-medium text-[#71717a] hover:bg-red-50 hover:text-red-600"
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

      {updateTarget && (
        <UpdateDocumentModal doc={updateTarget} onUpdated={onRefresh} onClose={() => setUpdateTarget(null)} />
      )}

      {deleteTarget && (
        <AdminPinConfirmModal
          title="서고 자료 완전 삭제 확인"
          targetName={deleteTarget.title}
          onConfirm={async (pin) => {
            await api.deleteDocument(deleteTarget.id, pin);
            onRefresh();
          }}
          onClose={() => setDeleteTarget(null)}
        />
      )}
    </div>
  );
};
