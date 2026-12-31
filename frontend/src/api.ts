import type {
  AiConnectionMode,
  AiTestResult,
  AnnotationItem,
  AuditLogItem,
  AuthState,
  BackupItem,
  BlastRadiusReport,
  BookBlueprint,
  ChatSession,
  ChurchProfile,
  Citation,
  CliSettings,
  CollabGroup,
  DeviceSessionInfo,
  DocVersionItem,
  DocumentItem,
  EngineStatus,
  FeedbackCategory,
  FeedbackInboxResponse,
  FeedbackItem,
  FeedbackStatus,
  FormItem,
  GroupsResponse,
  KeyCiteStatus,
  LecternBroadcastState,
  LectureAiDiff,
  LectureBlock,
  LectureBookSummary,
  LectureBoundDoc,
  LectureCourse,
  LectureCrossHit,
  LectureMetaResponse,
  LecturePageContent,
  LecturePlan,
  LectureSnapshot,
  LibraryFolder,
  MeetingQuorumAudit,
  MeetingRecord,
  MemberDirectoryItem,
  NetworkReachability,
  NetworkSummary,
  Notebook,
  OcrBbox,
  OcrCleanReport,
  OllamaStatus,
  PdfPackCatalogResponse,
  PdfPackItem,
  QualityAuditReport,
  QuickSearchResult,
  RegulationDiffResponse,
  ResolutionLedgerItem,
  ScriptureLookupResponse,
  SealVerificationResult,
  StdBoard,
  StdBoardDetail,
  StdComment,
  StdConfig,
  StdCrossMemory,
  StdDiffReport,
  StdManuscriptDraft,
  StdProposal,
  StdProposalOption,
  StdPublication,
  StdSubmission,
  StructuredFormDraft,
  TriPillarGraph,
  TripleContextGraph,
  TwinVaultSyncResult,
  UpdateCheckResponse,
  UpdateProgress,
  UpdateSettings,
  VerificationResult,
  WatchtowerStatus,
  StudioArtifactDetail,
  StudioArtifactSummary,
  StudioArtifactType,
  StudioArtifactTypeInfo,
  StudioCustomizeMeta,
  StudioGenerateOptions,
} from './types';
import { cacheFormPdfBlob, getCachedFormPdf, purgeAllOfflineData, type OfflineBundle } from './offlineStore';

const LEGACY_TOKEN_STORAGE_KEY = 'church_search_auth_token';
const CLIENT_ID_KEY = 'church_search_client_id';
let _memoryAuthToken = '';

export function isIOS(): boolean {
  if (typeof navigator === 'undefined') return false;
  const ua = navigator.userAgent || '';
  return (
    /iPad|iPhone|iPod/.test(ua) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
  );
}

export function isStandalonePWA(): boolean {
  if (typeof window === 'undefined') return false;
  return (
    window.matchMedia?.('(display-mode: standalone)')?.matches === true ||
    (window.navigator as unknown as { standalone?: boolean }).standalone === true
  );
}

export function getClientId(): string {
  try {
    let cid = localStorage.getItem(CLIENT_ID_KEY);
    if (!cid) {
      cid = 'dev_' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
      localStorage.setItem(CLIENT_ID_KEY, cid);
    }
    return cid;
  } catch {
    return 'dev_default';
  }
}

export function getStoredToken(): string {
  return _memoryAuthToken;
}

export function setStoredToken(token: string): void {
  _memoryAuthToken = token || '';
  try {
    // P0-05: Never persist auth tokens in localStorage; purge any legacy key
    localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
  } catch {
    // ignore
  }
}

export function handleWipeResponseHeaders(res: Response): void {
  try {
    const wipeHeader = res.headers.get('X-Lexia-Wipe-Offline');
    if (wipeHeader === '1' || res.status === 401) {
      _memoryAuthToken = '';
      void purgeAllOfflineData();
    }
  } catch {
    // ignore
  }
}

export function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const tok = getStoredToken();
  return tok ? { Authorization: `Bearer ${tok}`, ...extra } : { ...extra };
}

/** Same-origin GET requests use HttpOnly cookie cleanly with zero long-lived token in URLs. */
export function safeAssetUrl(path: string): string {
  return path;
}

function parseFilenameFromDisposition(cd: string | null, fallback: string): string {
  if (!cd) return fallback;
  const utf8Match = cd.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      // ignore
    }
  }
  const plainMatch = cd.match(/filename="?([^";]+)"?/i);
  if (plainMatch?.[1]) return plainMatch[1].trim();
  return fallback;
}

async function deliverBlobOnDevice(blob: Blob, filename: string): Promise<void> {
  const mime = blob.type || (filename.endsWith('.pdf') ? 'application/pdf' : 'application/octet-stream');
  const file = new File([blob], filename, { type: mime });
  const nav = navigator as Navigator & {
    canShare?: (data: { files?: File[] }) => boolean;
    share?: (data: { files?: File[]; title?: string }) => Promise<void>;
  };

  if (nav.share && (!nav.canShare || nav.canShare({ files: [file] }))) {
    try {
      await nav.share({ files: [file], title: filename });
      return;
    } catch (err) {
      if (err instanceof Error && err.name === 'AbortError') return;
    }
  }

  // Safe fallback for iOS standalone PWA (never hijack window.location.href!)
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = objUrl;
  a.download = filename;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(objUrl), 60_000);
}

/** Copy text safely on both HTTPS/localhost and plain HTTP church LAN origins. */
export async function copyTextSafe(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to execCommand fallback
  }
  try {
    if (typeof document === 'undefined') return false;
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', 'true');
    ta.style.position = 'fixed';
    ta.style.top = '-9999px';
    ta.style.left = '-9999px';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    ta.setSelectionRange(0, text.length);
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return Boolean(ok);
  } catch {
    return false;
  }
}

/**
 * Smart download handler:
 * - On iOS/Safari/PWA: fetches blob + opens native iOS Share Sheet ("파일에 저장 / 프린트 / AirDrop") & caches PDFs offline!
 * - In offline mode: serves previously cached form PDFs from Cache Storage!
 * - On Desktop / Android APK: triggers direct short-lived ticket download.
 */
export async function triggerTicketDownload(path: string, fallbackName = 'document.pdf'): Promise<void> {
  const formPdfMatch = path.match(/\/api\/forms\/([^/]+)\/download\/pdf/i);
  const formId = formPdfMatch ? decodeURIComponent(formPdfMatch[1]) : '';

  if (typeof navigator !== 'undefined' && !navigator.onLine) {
    if (formId) {
      const cached = await getCachedFormPdf(formId);
      if (cached) {
        await deliverBlobOnDevice(cached.blob, cached.filename);
        return;
      }
    }
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('lexia:notice', {
          detail: formId
            ? '오프라인 상태이며 이 서식 PDF가 아직 기기에 저장되지 않았습니다. 온라인 연결 시 [설정 → 오프라인 서식 저장]을 눌러두면 오프라인에서도 열 수 있습니다.'
            : '오프라인 상태에서는 이 파일 내보내기를 사용할 수 없습니다. 온라인 연결 후 다시 시도해 주세요.',
        })
      );
    }
    return;
  }

  if (isIOS() || isStandalonePWA()) {
    try {
      const res = await fetch(path, {
        credentials: 'include',
        headers: authHeaders(),
      });
      if (!res.ok) throw new Error(`다운로드 오류 (${res.status})`);
      const blob = await res.blob();
      const filename = parseFilenameFromDisposition(res.headers.get('Content-Disposition'), fallbackName);
      if (formId) {
        void cacheFormPdfBlob(formId, blob, filename);
      }
      await deliverBlobOnDevice(blob, filename);
      return;
    } catch {
      if (formId) {
        const cached = await getCachedFormPdf(formId);
        if (cached) {
          await deliverBlobOnDevice(cached.blob, cached.filename);
          return;
        }
      }
    }
  }

  try {
    const { ticket } = await api.issueTicket();
    const sep = path.includes('?') ? '&' : '?';
    window.location.href = `${path}${sep}ticket=${encodeURIComponent(ticket)}`;
  } catch {
    if (formId) {
      const cached = await getCachedFormPdf(formId);
      if (cached) {
        await deliverBlobOnDevice(cached.blob, cached.filename);
        return;
      }
    }
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('lexia:notice', {
          detail: '파일 다운로드 티켓 발급에 실패했습니다. 잠시 후 다시 시도하거나 로그인 상태를 확인해 주세요.',
        })
      );
    }
  }
}

async function reqJson<T>(url: string, init: RequestInit = {}, timeoutMs = 0): Promise<T> {
  const controller = timeoutMs > 0 ? new AbortController() : null;
  const timer = controller ? window.setTimeout(() => controller.abort(), timeoutMs) : null;
  const onExternalAbort = () => controller?.abort();
  if (controller && init.signal) {
    if (init.signal.aborted) controller.abort();
    else init.signal.addEventListener('abort', onExternalAbort, { once: true });
  }
  let res: Response;
  try {
    res = await fetch(url, {
      credentials: 'include',
      ...init,
      signal: controller ? controller.signal : init.signal,
      headers: authHeaders(
        init.body instanceof FormData
          ? (init.headers as Record<string, string>) || {}
          : { 'Content-Type': 'application/json', ...((init.headers as Record<string, string>) || {}) }
      ),
    });
  } finally {
    if (timer !== null) window.clearTimeout(timer);
    if (controller && init.signal) init.signal.removeEventListener('abort', onExternalAbort);
  }
  handleWipeResponseHeaders(res);
  if (!res.ok) {
    let msg = `요청 오류 (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) msg = data.detail;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  authMe: () => reqJson<AuthState>('/api/auth/me', {}, 5000),
  issueTicket: () => reqJson<{ ticket: string; expires_in: number }>('/api/auth/ticket', { method: 'POST' }),
  login: async (pin: string, label: string) => {
    const res = await reqJson<{
      ok: boolean;
      role: 'member' | 'admin';
      label: string;
      owner_id: string;
      is_default_pin: boolean;
      token: string;
    }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ pin, label, client_id: getClientId() }),
    });
    setStoredToken(res.token);
    return res;
  },
  logout: async () => {
    setStoredToken('');
    await purgeAllOfflineData();
    await reqJson('/api/auth/logout', { method: 'POST' }).catch(() => {});
  },
  updatePins: async (member_pin?: string, admin_pin?: string, revoke_existing = true) => {
    const res = await reqJson<{ ok: boolean; token?: string; is_default_pin: boolean }>('/api/admin/pins', {
      method: 'PUT',
      body: JSON.stringify({
        member_pin: member_pin || null,
        admin_pin: admin_pin || null,
        revoke_existing,
      }),
    });
    if (res.token) setStoredToken(res.token);
    return res;
  },
  revokeAllSessions: async () => {
    const res = await reqJson<{ ok: boolean; token?: string; token_version: number }>(
      '/api/admin/revoke-sessions',
      { method: 'POST' }
    );
    if (res.token) setStoredToken(res.token);
    return res;
  },

  listNotebooks: () => reqJson<Notebook[]>('/api/notebooks'),
  createNotebook: (name: string, description: string, system_rules: string) =>
    reqJson<Notebook>('/api/notebooks', {
      method: 'POST',
      body: JSON.stringify({ name, description, system_rules }),
    }),
  updateNotebook: (id: string, payload: { name?: string; description?: string; system_rules?: string }) =>
    reqJson<Notebook>(`/api/notebooks/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteNotebook: (id: string, adminPin: string) =>
    reqJson<{ ok: boolean }>(`/api/notebooks/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      headers: { 'X-Admin-Pin': adminPin },
    }),

  listDocuments: (notebookId: string) =>
    reqJson<DocumentItem[]>(`/api/notebooks/${encodeURIComponent(notebookId)}/documents`),
  getOfflineBundle: (notebookId: string) =>
    reqJson<Omit<OfflineBundle, 'synced_at'>>(
      `/api/notebooks/${encodeURIComponent(notebookId)}/offline-bundle`
    ),
  getOfflineBundleConditional: async (
    notebookId: string,
    etag = ''
  ): Promise<
    | { notModified: true; etag: string }
    | { notModified: false; etag: string; bundle: Omit<OfflineBundle, 'synced_at'> }
  > => {
    const hdrs: Record<string, string> = authHeaders();
    if (etag) hdrs['If-None-Match'] = etag;
    const res = await fetch(`/api/notebooks/${encodeURIComponent(notebookId)}/offline-bundle`, {
      credentials: 'include',
      headers: hdrs,
    });
    handleWipeResponseHeaders(res);
    if (res.status === 304) {
      return { notModified: true, etag: res.headers.get('ETag') || etag };
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const bundle = (await res.json()) as Omit<OfflineBundle, 'synced_at'>;
    return { notModified: false, etag: res.headers.get('ETag') || '', bundle };
  },
  uploadDocuments: (
    notebookId: string,
    files: File[],
    category = '일반 자료',
    priority = 50,
    folderId = ''
  ) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('category', category);
    fd.append('priority', String(priority));
    if (folderId) fd.append('folder_id', folderId);
    return reqJson<{ job_id: string; status: string }>(
      `/api/notebooks/${encodeURIComponent(notebookId)}/documents/upload`,
      { method: 'POST', body: fd }
    );
  },

  // ---- Library Folders, Reordering & Recursive Logic ----
  listFolders: (notebookId: string) =>
    reqJson<LibraryFolder[]>(`/api/notebooks/${encodeURIComponent(notebookId)}/folders`),
  createFolder: (
    notebookId: string,
    payload: {
      name: string;
      parent_id?: string;
      recursive_include?: boolean;
      inherit_rules?: boolean;
      default_category?: string;
      default_priority?: number | null;
      auto_pin?: boolean | null;
      exclude_patterns?: string;
      max_depth?: number;
    }
  ) =>
    reqJson<LibraryFolder>(`/api/notebooks/${encodeURIComponent(notebookId)}/folders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateFolder: (
    folderId: string,
    payload: {
      name?: string;
      parent_id?: string;
      recursive_include?: boolean;
      inherit_rules?: boolean;
      default_category?: string;
      default_priority?: number | null;
      clear_default_priority?: boolean;
      auto_pin?: boolean | null;
      clear_auto_pin?: boolean;
      exclude_patterns?: string;
      max_depth?: number;
    }
  ) =>
    reqJson<LibraryFolder>(`/api/folders/${encodeURIComponent(folderId)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteFolder: (
    folderId: string,
    mode: 'move_to_parent' | 'delete_recursive' = 'move_to_parent',
    adminPin?: string
  ) =>
    reqJson<{ ok: boolean; mode: string; deleted_folders: number; moved_docs?: number; deleted_docs?: number }>(
      `/api/folders/${encodeURIComponent(folderId)}?mode=${encodeURIComponent(mode)}`,
      {
        method: 'DELETE',
        headers: adminPin ? { 'X-Admin-Pin': adminPin } : undefined,
      }
    ),
  reorderFolders: (notebookId: string, parentId: string, orderedFolderIds: string[]) =>
    reqJson<LibraryFolder[]>(`/api/notebooks/${encodeURIComponent(notebookId)}/folders/reorder`, {
      method: 'PUT',
      body: JSON.stringify({ parent_id: parentId, ordered_folder_ids: orderedFolderIds }),
    }),
  reorderDocuments: (notebookId: string, orderedDocIds: string[]) =>
    reqJson<DocumentItem[]>(`/api/notebooks/${encodeURIComponent(notebookId)}/documents/reorder`, {
      method: 'PUT',
      body: JSON.stringify({ ordered_doc_ids: orderedDocIds }),
    }),
  moveDocuments: (
    notebookId: string,
    docIds: string[],
    folderId: string,
    applyFolderRules = true
  ) =>
    reqJson<{ ok: boolean; moved: number; folder_id: string }>(
      `/api/notebooks/${encodeURIComponent(notebookId)}/documents/move`,
      {
        method: 'PUT',
        body: JSON.stringify({
          doc_ids: docIds,
          folder_id: folderId,
          apply_folder_rules: applyFolderRules,
        }),
      }
    ),
  applyFolderRulesRecursive: (folderId: string, includeSubfolders = true, maxDepth = 0) =>
    reqJson<{
      ok: boolean;
      folder_id: string;
      target_folders: number;
      folders_updated: number;
      docs_updated: number;
    }>(`/api/folders/${encodeURIComponent(folderId)}/apply-recursive`, {
      method: 'POST',
      body: JSON.stringify({ include_subfolders: includeSubfolders, max_depth: maxDepth }),
    }),
  uploadFolderRecursive: (
    notebookId: string,
    files: File[],
    relativePaths: string[],
    opts: {
      baseFolderId?: string;
      createSubfolders?: boolean;
      maxDepth?: number;
      excludePatterns?: string;
      category?: string;
      priority?: number;
    } = {}
  ) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('relative_paths_json', JSON.stringify(relativePaths));
    fd.append('base_folder_id', opts.baseFolderId || '');
    fd.append('create_subfolders', String(opts.createSubfolders ?? true));
    fd.append('max_depth', String(opts.maxDepth ?? 0));
    fd.append('exclude_patterns', opts.excludePatterns || '');
    fd.append('category', opts.category || '일반 자료');
    fd.append('priority', String(opts.priority ?? 50));
    return reqJson<{ job_id: string; status: string; queued: number; skipped_count: number }>(
      `/api/notebooks/${encodeURIComponent(notebookId)}/documents/upload-folder`,
      { method: 'POST', body: fd }
    );
  },
  updateDocumentMeta: (docId: string, payload: { title?: string; category?: string; priority?: number }) =>
    reqJson<DocumentItem>(`/api/documents/${encodeURIComponent(docId)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  updateDocumentLibrary: (docId: string, payload: { is_pinned_default?: boolean; tags?: string[] }) =>
    reqJson<DocumentItem>(`/api/documents/${encodeURIComponent(docId)}/library`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  replaceDocument: (
    docId: string,
    file: File,
    meta: { title?: string; category?: string; priority?: number } = {}
  ) => {
    const fd = new FormData();
    fd.append('file', file);
    if (meta.title !== undefined) fd.append('title', meta.title);
    if (meta.category !== undefined) fd.append('category', meta.category);
    if (meta.priority !== undefined) fd.append('priority', String(meta.priority));
    return reqJson<{ job_id: string; status: string }>(
      `/api/documents/${encodeURIComponent(docId)}/replace`,
      { method: 'POST', body: fd }
    );
  },
  getJob: (jobId: string, signal?: AbortSignal) =>
    reqJson<{
      id: string;
      status: string;
      progress: number;
      message: string;
      error: string;
      processed?: number;
      total?: number;
      succeeded?: number;
      skipped_duplicates?: number;
      failed?: number;
      skipped_count?: number;
      skipped_items?: Array<{ path: string; reason: string }>;
      current_file?: string;
      results?: Array<{
        pack_id: string;
        title: string;
        status: 'ok' | 'wrong_code' | 'error';
        error?: string;
        result?: {
          doc_id?: string;
          title?: string;
          page_count?: number;
          form_count?: number;
        };
      }>;
    }>(`/api/jobs/${encodeURIComponent(jobId)}`, signal ? { signal } : undefined),
  cancelJob: (jobId: string) =>
    reqJson<{ ok: boolean; id: string; status: string; cancel_requested: boolean }>(
      `/api/jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: 'POST' }
    ),
  getDocumentMarkdown: (docId: string, refresh = false) =>
    reqJson<{
      doc_id: string;
      title: string;
      file_name: string;
      path: string;
      size_bytes: number;
      char_count: number;
      page_count: number;
      updated_at: string;
      content: string;
    }>(`/api/documents/${encodeURIComponent(docId)}/markdown${refresh ? '?refresh=1' : ''}`),
  getNotebookMarkdownStatus: (notebookId: string) =>
    reqJson<{
      notebook_id: string;
      output_dir: string;
      total_docs: number;
      converted_count: number;
      total_bytes: number;
      files: Array<{
        doc_id: string;
        title: string;
        file_name: string;
        size_bytes: number;
        updated_at: string;
      }>;
    }>(`/api/notebooks/${encodeURIComponent(notebookId)}/markdown/status`),
  convertAllNotebookMarkdown: (
    notebookId: string,
    payload: { doc_ids?: string[]; force?: boolean } = {}
  ) =>
    reqJson<{
      notebook_id: string;
      output_dir: string;
      total: number;
      converted: number;
      skipped: number;
      failed: number;
    }>(`/api/notebooks/${encodeURIComponent(notebookId)}/markdown/convert-all`, {
      method: 'POST',
      body: JSON.stringify({ doc_ids: payload.doc_ids ?? [], force: Boolean(payload.force) }),
    }),
  convertPdfToMarkdown: (file: File, saveToExports = true) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('save_to_exports', saveToExports ? 'true' : 'false');
    return reqJson<{
      ok: boolean;
      title: string;
      file_name: string;
      saved_path: string;
      page_count: number;
      ocr_pages: number;
      char_count: number;
      markdown: string;
    }>('/api/tools/pdf-to-markdown', { method: 'POST', body: fd });
  },
  getStorageAudit: () =>
    reqJson<{
      db_bytes: number;
      db_freelist_bytes: number;
      db_redundant_bytes: number;
      fts_contentless?: boolean;
      fts_redundant_bytes?: number;
      docs_active_bytes: number;
      docs_active_count: number;
      docs_pruned_count: number;
      docs_orphan_bytes: number;
      docs_orphan_count: number;
      markdown_bytes: number;
      markdown_gzip_count: number;
      markdown_raw_count: number;
      std_active_bytes: number;
      std_orphan_bytes: number;
      std_orphan_dirs: number;
      exports_bytes: number;
      backups_bytes: number;
      packs_bytes?: number;
      releases_bytes?: number;
      total_bytes: number;
      reclaimable_safe_bytes: number;
      reclaimable_prune_originals_bytes: number;
      policy: {
        compact_markdown_gzip: boolean;
        compact_pdf_streams: boolean;
        compact_images_webp: boolean;
        prune_original_after_index: boolean;
      };
    }>('/api/storage/audit'),
  updateStoragePolicy: (patch: {
    compact_markdown_gzip?: boolean;
    compact_pdf_streams?: boolean;
    compact_images_webp?: boolean;
    prune_original_after_index?: boolean;
  }) =>
    reqJson<{
      ok: boolean;
      policy: {
        compact_markdown_gzip: boolean;
        compact_pdf_streams: boolean;
        compact_images_webp: boolean;
        prune_original_after_index: boolean;
      };
    }>('/api/storage/policy', { method: 'PUT', body: JSON.stringify(patch) }),
  optimizeStorage: (opts: { compact_pdfs?: boolean; clean_exports_days?: number; compact_db?: boolean } = {}) =>
    reqJson<{
      before_bytes: number;
      after_bytes: number;
      saved_bytes: number;
      details: Record<string, number | boolean>;
      audit: {
        total_bytes: number;
        reclaimable_safe_bytes: number;
        fts_contentless?: boolean;
        fts_redundant_bytes?: number;
        markdown_gzip_count: number;
        markdown_raw_count: number;
        policy: {
          compact_markdown_gzip: boolean;
          compact_pdf_streams: boolean;
          compact_images_webp: boolean;
          prune_original_after_index: boolean;
        };
      };
    }>('/api/storage/optimize', { method: 'POST', body: JSON.stringify(opts) }),
  pruneOriginalsToMarkdown: (
    payload: { notebook_id?: string; doc_ids?: string[] },
    adminPin: string
  ) =>
    reqJson<{
      ok: boolean;
      pruned_count: number;
      reclaimed_bytes: number;
      errors: string[];
      audit: {
        total_bytes: number;
        docs_active_bytes: number;
        docs_active_count: number;
        docs_pruned_count: number;
        markdown_bytes: number;
      };
    }>('/api/storage/prune-originals', {
      method: 'POST',
      headers: { 'X-Admin-Pin': adminPin },
      body: JSON.stringify(payload),
    }),

  getRemotePdfPacks: (notebookId: string, url = '') => {
    const q = new URLSearchParams({ notebook_id: notebookId });
    if (url.trim()) q.set('url', url.trim());
    return reqJson<PdfPackCatalogResponse>(`/api/packs/remote-catalog?${q.toString()}`);
  },
  downloadPdfPacks: (payload: {
    notebook_id: string;
    catalog_url?: string;
    items: Array<{ pack_id: string; code: string }>;
  }) =>
    reqJson<{ ok: boolean; job_id: string; status: string }>('/api/packs/download', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  dismissPendingPdfPacks: () =>
    reqJson<{ ok: boolean }>('/api/packs/pending/dismiss', {
      method: 'POST',
    }),
  updatePdfPackSettings: (catalogUrl: string) =>
    reqJson<{ ok: boolean; catalog_url: string }>('/api/packs/settings', {
      method: 'PUT',
      body: JSON.stringify({ catalog_url: catalogUrl }),
    }),
  publishPdfPack: (payload: {
    pack_id: string;
    code: string;
    title?: string;
    category?: string;
    priority?: number;
    description?: string;
    doc_id?: string;
    file?: File | null;
    sync_github?: boolean;
  }) => {
    const fd = new FormData();
    fd.append('pack_id', payload.pack_id);
    fd.append('code', payload.code);
    if (payload.title !== undefined) fd.append('title', payload.title);
    if (payload.category !== undefined) fd.append('category', payload.category);
    if (payload.priority !== undefined) fd.append('priority', String(payload.priority));
    if (payload.description !== undefined) fd.append('description', payload.description);
    if (payload.doc_id) fd.append('doc_id', payload.doc_id);
    if (payload.file) fd.append('file', payload.file);
    fd.append('sync_github', payload.sync_github ? 'true' : 'false');
    return reqJson<{ ok: boolean; entry: PdfPackItem; github_synced: boolean; message: string }>(
      '/api/packs/publish',
      { method: 'POST', body: fd }
    );
  },
  deleteHostedPdfPack: (packId: string) =>
    reqJson<{ ok: boolean }>(`/api/packs/hosted/${encodeURIComponent(packId)}`, {
      method: 'DELETE',
    }),
  deleteDocument: (docId: string, adminPin: string) =>
    reqJson<{ ok: boolean }>(`/api/documents/${encodeURIComponent(docId)}`, {
      method: 'DELETE',
      headers: { 'X-Admin-Pin': adminPin },
    }),
  getPageText: (docId: string, pageNo: number) =>
    reqJson<{
      doc_id: string;
      doc_title: string;
      file_type: string;
      page_count: number;
      page_no: number;
      is_ocr: boolean;
      has_original?: boolean;
      text: string;
      bboxes?: OcrBbox[];
      page_offset?: number;
      keycite?: KeyCiteStatus;
    }>(`/api/documents/${encodeURIComponent(docId)}/page/${pageNo}/text`),
  getPageDetail: (docId: string, pageNo: number) =>
    reqJson<{
      doc_id: string;
      doc_title?: string;
      file_type?: string;
      page_count?: number;
      page_no: number;
      is_ocr?: boolean;
      has_original?: boolean;
      text?: string;
      bboxes?: OcrBbox[];
      page_offset?: number;
      keycite?: KeyCiteStatus;
    }>(`/api/documents/${encodeURIComponent(docId)}/page/${pageNo}`),

  listSessions: (notebookId: string) =>
    reqJson<ChatSession[]>(`/api/notebooks/${encodeURIComponent(notebookId)}/sessions`),
  getSessionMessages: (sessionId: string) =>
    reqJson<
      Array<{
        id: number;
        role: 'user' | 'assistant';
        content: string;
        mode: 'auto' | 'practical' | 'strict' | 'advisory' | 'instant';
        citations: Citation[];
        forms: FormItem[];
        verification?: VerificationResult;
        provider: string;
        author_label?: string;
        author_owner_id?: string;
      }>
    >(`/api/sessions/${encodeURIComponent(sessionId)}/messages`),
  updateSession: (sessionId: string, payload: { title?: string; is_shared?: boolean; group_id?: string }) =>
    reqJson<ChatSession>(`/api/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteSession: (sessionId: string) =>
    reqJson<{ ok: boolean }>(`/api/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'DELETE',
    }),

  listForms: (notebookId: string, q = '') =>
    reqJson<FormItem[]>(
      `/api/notebooks/${encodeURIComponent(notebookId)}/forms${q ? `?q=${encodeURIComponent(q)}` : ''}`
    ),
  autofillForm: (formId: string, instruction: string, profile?: Record<string, string>) =>
    reqJson<{
      ok: boolean;
      filename: string;
      download_url: string;
      structured: Partial<StructuredFormDraft>;
    }>(`/api/forms/${encodeURIComponent(formId)}/autofill`, {
      method: 'POST',
      body: JSON.stringify({ instruction, use_cli: true, profile: profile || null }),
    }),
  renderFormDocx: (formId: string, draft: StructuredFormDraft) =>
    reqJson<{ ok: boolean; filename: string; download_url: string }>(
      `/api/forms/${encodeURIComponent(formId)}/render-docx`,
      {
        method: 'POST',
        body: JSON.stringify(draft),
      }
    ),
  renderFormHwpx: (formId: string, draft: StructuredFormDraft) =>
    reqJson<{ ok: boolean; filename: string; download_url: string }>(
      `/api/forms/${encodeURIComponent(formId)}/render-hwpx`,
      {
        method: 'POST',
        body: JSON.stringify(draft),
      }
    ),

  // Feedback & Creator-only Inbox
  submitFeedback: (payload: {
    category: FeedbackCategory;
    title: string;
    description: string;
    device_info?: string;
    context_info?: string;
  }) =>
    reqJson<{ ok: boolean; id: number; relayed_remote: boolean; created_at: string }>('/api/feedback', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listCreatorFeedback: (creatorPin: string, status = '') =>
    reqJson<FeedbackInboxResponse>(
      `/api/admin/feedback${status ? `?status=${encodeURIComponent(status)}` : ''}`,
      { headers: { 'X-Creator-Pin': creatorPin } }
    ),
  updateCreatorFeedback: (
    feedbackId: number,
    creatorPin: string,
    payload: { status?: FeedbackStatus; creator_note?: string }
  ) =>
    reqJson<FeedbackItem>(`/api/admin/feedback/${feedbackId}`, {
      method: 'PATCH',
      headers: { 'X-Creator-Pin': creatorPin },
      body: JSON.stringify(payload),
    }),
  deleteCreatorFeedback: (feedbackId: number, creatorPin: string) =>
    reqJson<{ ok: boolean }>(`/api/admin/feedback/${feedbackId}`, {
      method: 'DELETE',
      headers: { 'X-Creator-Pin': creatorPin },
    }),
  updateCreatorSettings: (
    creatorPin: string,
    payload: { new_creator_pin?: string; creator_relay_url?: string; creator_relay_token_out?: string }
  ) =>
    reqJson<{ ok: boolean; has_custom_creator_pin: boolean }>('/api/admin/creator-settings', {
      method: 'PUT',
      headers: { 'X-Creator-Pin': creatorPin },
      body: JSON.stringify(payload),
    }),

  exportReportDocx: (payload: {
    notebook_name: string;
    question: string;
    answer: string;
    mode: string;
    citations: Citation[];
    verification?: VerificationResult;
  }) =>
    reqJson<{ ok: boolean; filename: string; download_url: string }>('/api/reports/export-docx', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getCliSettings: () => reqJson<CliSettings>('/api/admin/cli'),
  updateCliSettings: (payload: {
    connection_mode: AiConnectionMode;
    provider: string;
    model: string;
    api_provider: string;
    api_model: string;
    api_base_url: string;
    api_key?: string;
    clear_api_key?: boolean;
    max_concurrent: number;
    custom_public_url: string;
    cli_failover_enabled: boolean;
    default_double_verify: boolean;
    default_chat_shared: boolean;
    audit_log_enabled: boolean;
    local_auto_login?: boolean;
    keep_tray_on_close?: boolean;
  }) => reqJson<{ ok: boolean }>('/api/admin/cli', { method: 'PUT', body: JSON.stringify(payload) }),
  testAiConnection: (payload: {
    mode: 'api' | 'cli';
    provider: string;
    api_key?: string;
    model?: string;
    base_url?: string;
  }) => reqJson<AiTestResult>('/api/admin/ai/test', { method: 'POST', body: JSON.stringify(payload) }),
  quickConnectGemini: (payload: { api_key: string; model?: string; connection_mode?: 'api' | 'auto' }) =>
    reqJson<{ ok: boolean; model?: string; latency_ms?: number; message: string }>(
      '/api/admin/ai/quick-connect-gemini',
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  getOllamaStatus: () => reqJson<OllamaStatus>('/api/admin/ollama/status'),
  setupOllama: (model: string) =>
    reqJson<{ ok: boolean; started?: boolean; already_running?: boolean; setup_state: OllamaStatus['setup_state'] }>(
      '/api/admin/ollama/setup',
      { method: 'POST', body: JSON.stringify({ model }) }
    ),
  activateOllama: (model: string) =>
    reqJson<{ ok: boolean; model: string; message: string }>('/api/admin/ollama/activate', {
      method: 'POST',
      body: JSON.stringify({ model }),
    }),

  // ---- Engine v4.0 Status, Local ONNX Neural Pack & Re-Index ----
  getEngineStatus: (notebookId = 'mokpo-sarang-church') =>
    reqJson<EngineStatus>(`/api/engine/status?notebook_id=${encodeURIComponent(notebookId)}`),
  reindexEngineV4: (notebookId = 'mokpo-sarang-church') =>
    reqJson<{ ok: boolean; job_id: string; status: string }>(
      `/api/admin/engine/reindex?notebook_id=${encodeURIComponent(notebookId)}`,
      { method: 'POST' }
    ),
  installNeuralPack: (notebookId = 'mokpo-sarang-church', includeReranker = true) =>
    reqJson<{ ok: boolean; started?: boolean; already_running?: boolean; neural: EngineStatus['neural'] }>(
      `/api/admin/engine/neural/install?notebook_id=${encodeURIComponent(notebookId)}&include_reranker=${includeReranker ? 'true' : 'false'}`,
      { method: 'POST' }
    ),
  removeNeuralPack: (notebookId = 'mokpo-sarang-church') =>
    reqJson<{ ok: boolean; neural: EngineStatus['neural'] }>(
      `/api/admin/engine/neural?notebook_id=${encodeURIComponent(notebookId)}`,
      { method: 'DELETE' }
    ),
  clearEngineCache: () =>
    reqJson<{ ok: boolean; cache: EngineStatus['cache'] }>('/api/admin/engine/cache/clear', {
      method: 'POST',
    }),

  // ---- Opt-In Updates ----
  checkUpdates: (force = false) =>
    reqJson<UpdateCheckResponse>(`/api/updates/check${force ? '?force=1' : ''}`),
  getUpdateStatus: () =>
    reqJson<{ current_version: string; progress: UpdateProgress }>('/api/updates/status'),
  saveUpdateSettings: (payload: Partial<UpdateSettings>) =>
    reqJson<{ ok: boolean; settings: UpdateSettings }>('/api/updates/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  skipUpdateVersion: (version: string) =>
    reqJson<{ ok: boolean; skipped_version: string }>('/api/updates/skip', {
      method: 'POST',
      body: JSON.stringify({ version }),
    }),
  downloadUpdate: () =>
    reqJson<{ ok: boolean; already_running?: boolean; progress: UpdateProgress }>('/api/updates/download', {
      method: 'POST',
    }),
  uploadOfflinePatch: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return reqJson<{ ok: boolean; version: string; progress: UpdateProgress }>('/api/updates/upload-patch', {
      method: 'POST',
      body: fd,
    });
  },
  applyUpdate: () =>
    reqJson<{ ok: boolean; restarting: boolean; install_mode: string; message: string }>('/api/updates/apply', {
      method: 'POST',
    }),

  listAuditLogs: () => reqJson<AuditLogItem[]>('/api/admin/audit-logs'),
  clearAuditLogs: () => reqJson<{ ok: boolean }>('/api/admin/audit-logs', { method: 'DELETE' }),

  listBackups: () => reqJson<BackupItem[]>('/api/admin/backups'),
  createBackup: () => reqJson<BackupItem>('/api/admin/backups', { method: 'POST' }),
  restoreBackup: (name: string) =>
    reqJson<{ ok: boolean; restored: string; safety_backup: string }>(
      `/api/admin/backups/${encodeURIComponent(name)}/restore`,
      { method: 'POST' }
    ),

  getNetwork: (lanIp = '') =>
    reqJson<NetworkSummary>(`/api/admin/network${lanIp ? `?lan_ip=${encodeURIComponent(lanIp)}` : ''}`),
  setPreferredLanIp: (lan_ip: string) =>
    reqJson<NetworkSummary>('/api/admin/network/lan-ip', {
      method: 'PUT',
      body: JSON.stringify({ lan_ip }),
    }),
  testNetworkReachability: () => reqJson<NetworkReachability>('/api/admin/network/test'),
  startTunnel: (kind: 'tailscale' | 'cloudflare', token = '') =>
    reqJson<{ ok: boolean; url?: string; approval_url?: string; message: string }>('/api/admin/tunnel/start', {
      method: 'POST',
      body: JSON.stringify({ kind, token }),
    }),
  stopTunnel: (kind: 'tailscale' | 'cloudflare') =>
    reqJson<{ ok: boolean; message: string }>('/api/admin/tunnel/stop', {
      method: 'POST',
      body: JSON.stringify({ kind }),
    }),
  updateMobileHostSettings: (payload: { windows_startup?: boolean; keep_tray_on_close?: boolean }) =>
    reqJson<{
      ok: boolean;
      windows_startup: { supported: boolean; enabled: boolean };
      keep_tray_on_close: boolean;
      message: string;
    }>('/api/admin/network/mobile-host', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  installTailscale: () =>
    reqJson<{ ok: boolean; message: string; path?: string; download_page?: string }>(
      '/api/admin/network/tailscale/install',
      { method: 'POST' }
    ),

  // ---- Groups, Invites, Member Permissions, Recovery & Quick Search ----
  listGroups: () => reqJson<GroupsResponse>('/api/groups'),
  createGroup: (name: string, description = '') =>
    reqJson<CollabGroup>('/api/groups', { method: 'POST', body: JSON.stringify({ name, description }) }),
  joinGroup: (invite_code: string) =>
    reqJson<{ ok: boolean; group: CollabGroup }>('/api/groups/join', {
      method: 'POST',
      body: JSON.stringify({ invite_code }),
    }),
  inviteGroupMember: (groupId: string, owner_id: string, member_label = '') =>
    reqJson<{ ok: boolean; group: CollabGroup }>(`/api/groups/${encodeURIComponent(groupId)}/invite`, {
      method: 'POST',
      body: JSON.stringify({ owner_id, member_label }),
    }),
  regenerateGroupCode: (groupId: string) =>
    reqJson<{ ok: boolean; group: CollabGroup }>(`/api/groups/${encodeURIComponent(groupId)}/regenerate-code`, {
      method: 'POST',
    }),
  getGroupInviteQr: (groupId: string) =>
    reqJson<{ invite_code: string; join_url: string; qr_data_url: string }>(
      `/api/groups/${encodeURIComponent(groupId)}/invite-qr`
    ),
  removeGroupMember: (groupId: string, memberOwnerId: string) =>
    reqJson<{ ok: boolean }>(
      `/api/groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(memberOwnerId)}`,
      { method: 'DELETE' }
    ),
  deleteGroup: (groupId: string) =>
    reqJson<{ ok: boolean }>(`/api/groups/${encodeURIComponent(groupId)}`, { method: 'DELETE' }),
  listMembersAdmin: () => reqJson<MemberDirectoryItem[]>('/api/admin/members'),
  setMemberGroupPermission: (ownerId: string, can_create_group: boolean) =>
    reqJson<MemberDirectoryItem>(`/api/admin/members/${encodeURIComponent(ownerId)}/permissions`, {
      method: 'PATCH',
      body: JSON.stringify({ can_create_group }),
    }),
  setRecoveryCode: (code: string) =>
    reqJson<{ ok: boolean }>('/api/auth/recovery-code', { method: 'POST', body: JSON.stringify({ code }) }),
  claimRecoveryCode: async (code: string) => {
    const res = await reqJson<{ ok: boolean; owner_id: string; label: string; role: 'member' | 'admin'; token: string }>(
      '/api/auth/claim-recovery',
      { method: 'POST', body: JSON.stringify({ code }) }
    );
    if (res.token) setStoredToken(res.token);
    return res;
  },
  quickSearch: (q: string, notebookId = 'mokpo-sarang-church', signal?: AbortSignal) =>
    reqJson<QuickSearchResult>(
      `/api/search/quick?notebook_id=${encodeURIComponent(notebookId)}&q=${encodeURIComponent(q)}`,
      { signal }
    ),

  // ---- Administrative Standardization Workspace ----
  stdGetCapacity: () =>
    reqJson<{
      ok: boolean;
      disk_ok: boolean;
      unlimited_files: boolean;
      max_bulk_files: number;
      max_file_mb: number;
      min_headroom_gb: number;
      free_gb: number;
      compact_policy: Record<string, boolean>;
    }>('/api/std/capacity'),
  stdGetConfig: () => reqJson<StdConfig>('/api/std/config'),
  stdSaveConfig: (payload: Partial<StdConfig>) =>
    reqJson<StdConfig>('/api/std/config', { method: 'PUT', body: JSON.stringify(payload) }),
  stdResetConfig: () => reqJson<StdConfig>('/api/std/config/reset', { method: 'POST' }),
  stdListBoards: () => reqJson<StdBoard[]>('/api/std/boards'),
  stdCreateBoard: (payload: {
    title: string;
    category: string;
    work_type: string;
    description: string;
    guidelines: string;
    deadline: string;
    vote_visibility: 'named' | 'anonymous';
    submission_anonymous: boolean;
    allow_vote_change: boolean;
    auto_route_enabled: boolean;
    group_id?: string;
    quorum_target?: number;
  }) =>
    reqJson<StdBoard & { matched_memories?: StdCrossMemory[] }>('/api/std/boards', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stdGetBoard: (boardId: string, signal?: AbortSignal) =>
    reqJson<StdBoardDetail>(`/api/std/boards/${encodeURIComponent(boardId)}`, { signal }),
  stdUpdateBoard: (boardId: string, payload: Record<string, unknown>) =>
    reqJson<StdBoard>(`/api/std/boards/${encodeURIComponent(boardId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  stdDeleteBoard: (boardId: string) =>
    reqJson<{ ok: boolean }>(`/api/std/boards/${encodeURIComponent(boardId)}`, { method: 'DELETE' }),
  stdSubmit: (boardId: string, payload: { title: string; notes: string; file?: File | null; use_ai?: boolean }) => {
    const fd = new FormData();
    fd.append('title', payload.title);
    fd.append('notes', payload.notes);
    fd.append('use_ai', payload.use_ai === false ? 'false' : 'true');
    if (payload.file) fd.append('file', payload.file);
    return reqJson<{
      ok: boolean;
      submission: StdSubmission;
      duplicate_of?: { id: string; title: string; file_name: string } | null;
      analysis: { memories: StdCrossMemory[]; auto_applied_count: number };
    }>(`/api/std/boards/${encodeURIComponent(boardId)}/submissions`, { method: 'POST', body: fd });
  },
  stdUpdateSubmission: (
    subId: string,
    payload: { title?: string; notes?: string; ai_cluster_key?: string; reanalyze?: boolean; use_ai?: boolean }
  ) =>
    reqJson<{ ok: boolean; submission: StdSubmission }>(`/api/std/submissions/${encodeURIComponent(subId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  stdDeleteSubmission: (subId: string) =>
    reqJson<{ ok: boolean }>(`/api/std/submissions/${encodeURIComponent(subId)}`, { method: 'DELETE' }),
  stdGetSubmission: (subId: string) =>
    reqJson<StdSubmission>(`/api/std/submissions/${encodeURIComponent(subId)}`),
  stdBulkSubmit: (boardId: string, fd: FormData) =>
    reqJson<{
      ok: boolean;
      job_id: string;
      queued: number;
      skipped_count: number;
      skipped_items: Array<{ path: string; reason: string }>;
    }>(`/api/std/boards/${encodeURIComponent(boardId)}/submissions/bulk`, {
      method: 'POST',
      body: fd,
    }),
  stdBulkDeleteSubmissions: (boardId: string, submissionIds: string[]) =>
    reqJson<{ ok: boolean; deleted: number }>(
      `/api/std/boards/${encodeURIComponent(boardId)}/submissions/bulk-delete`,
      { method: 'POST', body: JSON.stringify({ submission_ids: submissionIds }) }
    ),
  stdBulkAnalyzeSubmissions: (boardId: string, submissionIds?: string[], useAi = true) =>
    reqJson<{ ok: boolean; job_id: string; total: number }>(
      `/api/std/boards/${encodeURIComponent(boardId)}/submissions/bulk-analyze`,
      {
        method: 'POST',
        body: JSON.stringify({ submission_ids: submissionIds ?? [], use_ai: useAi }),
      }
    ),
  stdListCrossMemories: (boardId = '', status = '') => {
    const qs = new URLSearchParams();
    if (boardId) qs.set('board_id', boardId);
    if (status) qs.set('status', status);
    const s = qs.toString();
    return reqJson<StdCrossMemory[]>(`/api/std/cross-memory${s ? `?${s}` : ''}`);
  },
  stdScanMemory: (boardId: string) =>
    reqJson<{ ok: boolean; matched: StdCrossMemory[] }>(`/api/std/boards/${encodeURIComponent(boardId)}/scan-memory`, {
      method: 'POST',
    }),
  stdApplyMemory: (
    memId: string,
    payload: { action: 'move' | 'copy' | 'merge' | 'dismiss' | 'revert'; target_board_id?: string; merged_title?: string }
  ) =>
    reqJson<{ ok: boolean; memory: StdCrossMemory }>(`/api/std/cross-memory/${encodeURIComponent(memId)}/apply`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stdBatchAction: (payload: {
    action: 'move' | 'copy' | 'merge';
    submission_ids: string[];
    target_board_id: string;
    merged_title?: string;
  }) =>
    reqJson<{ ok: boolean }>('/api/std/submissions/batch-action', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stdGenerateProposals: (boardId: string, useAi = true) =>
    reqJson<{ ok: boolean; created: StdProposal[]; count: number }>(
      `/api/std/boards/${encodeURIComponent(boardId)}/generate-proposals?use_ai=${useAi ? 'true' : 'false'}`,
      { method: 'POST' }
    ),
  stdCreateProposal: (
    boardId: string,
    payload: { cluster_title: string; category_tag: string; summary: string; options: Array<{ label: string; title: string; content_md: string }> }
  ) =>
    reqJson<StdProposal>(`/api/std/boards/${encodeURIComponent(boardId)}/proposals`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stdCastVote: (proposalId: string, optionId: string, comment = '') =>
    reqJson<{ ok: boolean; proposal: StdProposal }>(`/api/std/proposals/${encodeURIComponent(proposalId)}/vote`, {
      method: 'POST',
      body: JSON.stringify({ option_id: optionId, comment }),
    }),
  stdUpdateProposal: (proposalId: string, payload: { status?: 'open' | 'closed' | 'adopted'; winning_option_id?: string }) =>
    reqJson<StdProposal>(`/api/std/proposals/${encodeURIComponent(proposalId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  stdUpdateProposalOption: (
    optionId: string,
    payload: { label?: string; title?: string; content_md?: string }
  ) =>
    reqJson<{ ok: boolean; option: StdProposalOption }>(
      `/api/std/proposal-options/${encodeURIComponent(optionId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }
    ),
  stdDeleteProposal: (proposalId: string) =>
    reqJson<{ ok: boolean }>(`/api/std/proposals/${encodeURIComponent(proposalId)}`, { method: 'DELETE' }),
  stdAddComment: (
    boardId: string,
    payload: { content: string; proposal_id?: string; submission_id?: string; kind?: 'improvement' | 'question' | 'decision' }
  ) =>
    reqJson<StdComment>(`/api/std/boards/${encodeURIComponent(boardId)}/comments`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stdFinalizeManuscript: (
    boardId: string,
    payload: {
      version_label?: string;
      manuscript: StdManuscriptDraft;
      law_audit: Array<{ source: string; status: string; note: string }>;
      vote_summary: Array<Record<string, unknown>>;
      approval_preset_id?: string;
      custom_approval_slots?: string[];
      ai_engine?: string;
      include_images?: boolean;
    }
  ) =>
    reqJson<{ ok: boolean; publication: StdPublication }>(
      `/api/std/boards/${encodeURIComponent(boardId)}/compile/finalize`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  stdGetPublicationDiff: (pubId: string) =>
    reqJson<{
      id: string;
      version_label: string;
      title: string;
      diff_report: StdDiffReport;
      manuscript: StdManuscriptDraft;
      law_audit: Array<{ source: string; status: string; note: string }>;
    }>(`/api/std/publications/${encodeURIComponent(pubId)}/diff`),
  stdSearchSubmissions: (
    boardId: string,
    params: {
      q?: string;
      cluster?: string;
      status?: string;
      page?: number;
      page_size?: number;
      sort?: 'newest' | 'oldest' | 'title' | 'size';
    } = {}
  ) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set('q', params.q);
    if (params.cluster && params.cluster !== 'all') qs.set('cluster', params.cluster);
    if (params.status) qs.set('status', params.status);
    if (params.page) qs.set('page', String(params.page));
    if (params.page_size) qs.set('page_size', String(params.page_size));
    if (params.sort) qs.set('sort', params.sort);
    return reqJson<{
      items: Array<Record<string, unknown>>;
      total: number;
      page: number;
      page_size: number;
      total_pages: number;
      clusters: Array<{ key: string; count: number }>;
      search_engine: 'fts5' | 'like' | 'index';
    }>(`/api/std/boards/${encodeURIComponent(boardId)}/submissions?${qs.toString()}`);
  },
  stdCreateUploadSession: (
    boardId: string,
    body: { total_expected: number; use_ai: boolean; skip_duplicates: boolean }
  ) =>
    reqJson<{ ok: boolean; session_id: string; board_id: string; status: string }>(
      `/api/std/boards/${encodeURIComponent(boardId)}/upload-sessions`,
      { method: 'POST', body: JSON.stringify(body) }
    ),
  stdUploadSessionChunk: async (
    sessionId: string,
    files: File[],
    relPaths: string[],
    chunkIndex: number
  ) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    relPaths.forEach((rp) => fd.append('rel_paths', rp));
    fd.append('chunk_index', String(chunkIndex));
    const res = await fetch(`/api/std/upload-sessions/${encodeURIComponent(sessionId)}/chunk`, {
      method: 'POST',
      headers: authHeaders(),
      body: fd,
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      throw new Error(txt || `청크 업로드 실패 (${res.status})`);
    }
    return (await res.json()) as {
      ok: boolean;
      session_id: string;
      chunk_index: number;
      staged_count: number;
      total_staged: number;
      skipped_count: number;
    };
  },
  stdCommitUploadSession: (sessionId: string) =>
    reqJson<{
      ok: boolean;
      job_id: string;
      total: number;
      skipped_count: number;
      skipped_items: Array<{ name: string; reason: string }>;
    }>(`/api/std/upload-sessions/${encodeURIComponent(sessionId)}/commit`, {
      method: 'POST',
    }),
  stdPreviewManuscript: (
    boardId: string,
    body: {
      version_label?: string;
      manuscript: StdManuscriptDraft;
      law_audit: Array<Record<string, unknown>>;
      approval_preset_id?: string;
      custom_approval_slots?: string[];
      revalidate?: boolean;
    }
  ) =>
    reqJson<{ ok: boolean; html: string; law_audit: Array<Record<string, unknown>> }>(
      `/api/std/boards/${encodeURIComponent(boardId)}/manuscript-preview`,
      { method: 'POST', body: JSON.stringify(body) }
    ),
  stdPublishToQa: (
    pubId: string,
    payload: { notebook_id?: string; replace_doc_id?: string; title?: string; category?: string; priority?: number }
  ) =>
    reqJson<{ ok: boolean; document: DocumentItem }>(`/api/std/publications/${encodeURIComponent(pubId)}/publish-to-qa`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stdRegisterPublicationForms: (pubId: string, notebookId = 'mokpo-sarang-church') =>
    reqJson<{ ok: boolean; document: DocumentItem; registered_count: number }>(
      `/api/std/publications/${encodeURIComponent(pubId)}/register-forms`,
      {
        method: 'POST',
        body: JSON.stringify({ notebook_id: notebookId }),
      }
    ),
  stdEvaluateBoardQuality: (boardId: string) =>
    reqJson<{ ok: boolean } & QualityAuditReport>(
      `/api/std/boards/${encodeURIComponent(boardId)}/evaluate-quality`,
      { method: 'POST' }
    ),

  // ---- Lecture Preparation Studio v2 ----
  lectureGetMeta: () => reqJson<LectureMetaResponse>('/api/lecture/meta'),
  lectureListBooks: (notebookId = 'mokpo-sarang-church', folderId = '') => {
    const qs = new URLSearchParams({ notebook_id: notebookId });
    if (folderId) qs.set('folder_id', folderId);
    return reqJson<{ books: LectureBookSummary[] }>(`/api/lecture/books?${qs.toString()}`);
  },
  lectureGetBlueprint: (docId: string, signal?: AbortSignal) =>
    reqJson<{ blueprint: BookBlueprint }>(`/api/lecture/books/${encodeURIComponent(docId)}/blueprint`, { signal }),
  lectureUpdateToc: (
    docId: string,
    payload: {
      chapters?: Array<{ title: string; page_start: number; page_end: number; part?: string }>;
      page_offset?: number;
      lock?: boolean;
      reset_auto?: boolean;
    }
  ) =>
    reqJson<{ blueprint: BookBlueprint }>(`/api/lecture/books/${encodeURIComponent(docId)}/toc`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  lectureAnalyzeBook: (
    docId: string,
    payload: {
      mode: 'quick' | 'chapter' | 'hybrid' | 'full';
      chapter_indices?: number[];
      page_start?: number;
      page_end?: number;
      use_ai?: boolean;
    }
  ) =>
    reqJson<{ blueprint: BookBlueprint }>(`/api/lecture/books/${encodeURIComponent(docId)}/analyze`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  lectureGetPage: (docId: string, pageNo: number, signal?: AbortSignal) =>
    reqJson<LecturePageContent>(`/api/lecture/books/${encodeURIComponent(docId)}/pages/${pageNo}`, { signal }),
  lectureFetchPageImageBlob: async (docId: string, pageNo: number, zoom = 1.4, signal?: AbortSignal): Promise<Blob> => {
    const resp = await fetch(
      `/api/lecture/books/${encodeURIComponent(docId)}/pages/${pageNo}/image?zoom=${zoom}`,
      { headers: authHeaders(), signal }
    );
    if (!resp.ok) throw new Error(`PDF 페이지 이미지 로드 실패 (${resp.status})`);
    return resp.blob();
  },
  lectureCrossSearch: (docIds: string[], query: string, topK = 8, signal?: AbortSignal) =>
    reqJson<{ hits: LectureCrossHit[] }>('/api/lecture/search/cross', {
      method: 'POST',
      signal,
      body: JSON.stringify({ doc_ids: docIds, query, top_k: topK }),
    }),
  lectureScriptureLookup: (ref: string, opts?: { docId?: string; notebookId?: string; limit?: number; signal?: AbortSignal }) => {
    const qs = new URLSearchParams({ ref });
    if (opts?.docId) qs.set('doc_id', opts.docId);
    if (opts?.notebookId) qs.set('notebook_id', opts.notebookId);
    if (opts?.limit) qs.set('limit', String(opts.limit));
    return reqJson<ScriptureLookupResponse>(`/api/lecture/scripture-lookup?${qs.toString()}`, { signal: opts?.signal });
  },
  evaluateQuality: (
    deliverableType: string,
    payload: Record<string, unknown>,
    context: Record<string, unknown> = {}
  ) =>
    reqJson<{ ok: boolean } & QualityAuditReport>('/api/quality/evaluate', {
      method: 'POST',
      body: JSON.stringify({ deliverable_type: deliverableType, payload, context }),
    }),
  lectureListCourses: (groupId = '') =>
    reqJson<{ courses: LectureCourse[] }>(
      `/api/lecture/courses${groupId ? `?group_id=${encodeURIComponent(groupId)}` : ''}`
    ),
  lectureGenerateCourse: (payload: {
    doc_id?: string;
    doc_ids?: string[];
    title?: string;
    total_weeks: number;
    lecture_mode?: string;
    audience_preset: string;
    duration_minutes: number;
    start_date?: string;
    group_id?: string;
    is_shared?: boolean;
    use_ai?: boolean;
  }) =>
    reqJson<{ course: LectureCourse }>('/api/lecture/courses/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  lectureUpdateCourse: (courseId: string, payload: Record<string, unknown>) =>
    reqJson<{ course: LectureCourse }>(`/api/lecture/courses/${encodeURIComponent(courseId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  lectureForkCourse: (courseId: string, groupId = '') =>
    reqJson<{ course: LectureCourse }>(`/api/lecture/courses/${encodeURIComponent(courseId)}/fork`, {
      method: 'POST',
      body: JSON.stringify({ group_id: groupId }),
    }),
  lectureDeleteCourse: (courseId: string) =>
    reqJson<{ ok: boolean }>(`/api/lecture/courses/${encodeURIComponent(courseId)}`, { method: 'DELETE' }),
  lectureListPlans: (params?: { scope?: string; course_id?: string; doc_id?: string; group_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.scope) qs.set('scope', params.scope);
    if (params?.course_id) qs.set('course_id', params.course_id);
    if (params?.doc_id) qs.set('doc_id', params.doc_id);
    if (params?.group_id) qs.set('group_id', params.group_id);
    const s = qs.toString();
    return reqJson<{ plans: LecturePlan[] }>(`/api/lecture/plans${s ? `?${s}` : ''}`);
  },
  lectureGetPlan: (planId: string, signal?: AbortSignal) =>
    reqJson<{ plan: LecturePlan }>(`/api/lecture/plans/${encodeURIComponent(planId)}`, { signal }),
  lectureGeneratePlan: (payload: {
    doc_id: string;
    bound_doc_ids?: string[];
    chapter_index?: number;
    page_start?: number;
    page_end?: number;
    generation_mode: 'fast_draft' | 'deep_write';
    lecture_mode: string;
    density: string;
    audience_preset: string;
    duration_minutes: number;
    custom_focus?: string;
    course_id?: string;
    week_no?: number;
    group_id?: string;
    is_shared?: boolean;
    use_ai?: boolean;
  }) =>
    reqJson<{ plan: LecturePlan }>('/api/lecture/plans/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  lectureUpdatePlan: (planId: string, payload: Record<string, unknown>) =>
    reqJson<{ plan: LecturePlan }>(`/api/lecture/plans/${encodeURIComponent(planId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  lectureAutosaveBlocks: (
    planId: string,
    payload: {
      blocks: LectureBlock[];
      title?: string;
      subtitle?: string;
      bound_docs?: LectureBoundDoc[];
      duration_minutes?: number;
      status?: string;
    }
  ) =>
    reqJson<{ plan: LecturePlan }>(`/api/lecture/plans/${encodeURIComponent(planId)}/blocks`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  lectureRefineBlock: (
    planId: string,
    blockId: string,
    payload: {
      action: 'deepen_source' | 'pulpit_tone' | 'add_questions' | 'condense' | 'custom';
      instruction?: string;
      page_start?: number;
      page_end?: number;
      use_ai?: boolean;
    }
  ) =>
    reqJson<{ diff: LectureAiDiff }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/blocks/${encodeURIComponent(blockId)}/ai-refine`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  lectureTransformDensity: (
    planId: string,
    payload: { density: string; include_locked?: boolean; use_ai?: boolean }
  ) =>
    reqJson<{ plan: LecturePlan; snapshot: LectureSnapshot; protected_count: number; changed_count: number }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/transform-density`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  lectureListSnapshots: (planId: string) =>
    reqJson<{ snapshots: LectureSnapshot[] }>(`/api/lecture/plans/${encodeURIComponent(planId)}/snapshots`),
  lectureCreateSnapshot: (planId: string, label: string) =>
    reqJson<{ snapshot: LectureSnapshot }>(`/api/lecture/plans/${encodeURIComponent(planId)}/snapshots`, {
      method: 'POST',
      body: JSON.stringify({ label }),
    }),
  lectureRestoreSnapshot: (planId: string, snapId: string) =>
    reqJson<{ plan: LecturePlan }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/snapshots/${encodeURIComponent(snapId)}/restore`,
      { method: 'POST' }
    ),
  lectureForkPlan: (planId: string, groupId = '') =>
    reqJson<{ plan: LecturePlan }>(`/api/lecture/plans/${encodeURIComponent(planId)}/fork`, {
      method: 'POST',
      body: JSON.stringify({ group_id: groupId }),
    }),
  lectureDeletePlan: (planId: string) =>
    reqJson<{ ok: boolean }>(`/api/lecture/plans/${encodeURIComponent(planId)}`, { method: 'DELETE' }),
  lectureGetKakao: (planId: string, signal?: AbortSignal) =>
    reqJson<{ kakao_cards: { pre_notice: string; post_review: string } }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/kakao`,
      { signal }
    ),
  lectureGetInfographicHtml: (planId: string, theme = 'academy_quadrant', palette = 'navy', signal?: AbortSignal) =>
    reqJson<{ html: string }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/infographic/html?theme=${encodeURIComponent(theme)}&palette=${encodeURIComponent(palette)}`,
      { signal }
    ),
  lectureGenerateIllustration: (planId: string) =>
    reqJson<{ ok: boolean; has_illustration: boolean; message: string }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/infographic/illustrate`,
      { method: 'POST' }
    ),
  lectureGetHandoutHtml: (planId: string, variant = 'student_worksheet', theme = 'academy_workbook', signal?: AbortSignal) =>
    reqJson<{ html: string }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/handout/html?variant=${encodeURIComponent(variant)}&theme=${encodeURIComponent(theme)}`,
      { signal }
    ),
  lectureDownloadExport: async (
    planId: string,
    opts: { format: string; variant?: string; theme?: string; template?: string; palette?: string; filenameFallback?: string }
  ) => {
    const qs = new URLSearchParams({ format: opts.format });
    if (opts.variant) qs.set('variant', opts.variant);
    if (opts.theme) qs.set('theme', opts.theme);
    if (opts.template) qs.set('template', opts.template);
    if (opts.palette) qs.set('palette', opts.palette);
    const resp = await fetch(`/api/lecture/plans/${encodeURIComponent(planId)}/export?${qs.toString()}`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      throw new Error(`파일 내보내기 실패 (${resp.status})`);
    }
    const blob = await resp.blob();
    let filename = opts.filenameFallback || `lecture.${opts.format === 'infographic_pdf' ? 'pdf' : opts.format}`;
    const cd = resp.headers.get('Content-Disposition') || '';
    const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
    if (m?.[1]) {
      try {
        filename = decodeURIComponent(m[1]);
      } catch {
        // fallback
      }
    }
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 15000);
  },

  lectureGetMediaPresets: () =>
    reqJson<import('./types').LectureMediaPresets>('/api/lecture/media/presets'),
  lectureListAssets: (planId: string) =>
    reqJson<{ assets: import('./types').LectureVisualAsset[] }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/assets`
    ),
  lectureGenerateAsset: (
    planId: string,
    payload: {
      preset_id: string;
      style_id: string;
      custom_title?: string;
      custom_subtitle?: string;
      custom_body?: string;
      custom_prompt?: string;
      use_ai?: boolean;
    }
  ) =>
    reqJson<{ ok: boolean; asset: import('./types').LectureVisualAsset }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/assets/generate`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  lectureBatchGenerateAssets: (
    planId: string,
    payload: { style_id?: string; use_ai?: boolean; max_blocks?: number; overwrite?: boolean }
  ) =>
    reqJson<{
      ok: boolean;
      created_count: number;
      attached_block_ids: string[];
      assets: import('./types').LectureVisualAsset[];
      plan: import('./types').LecturePlan;
    }>(`/api/lecture/plans/${encodeURIComponent(planId)}/assets/batch-generate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  lectureUploadAsset: (planId: string, file: File, caption = '') => {
    const fd = new FormData();
    fd.append('file', file);
    if (caption) fd.append('caption', caption);
    return reqJson<{ ok: boolean; asset: import('./types').LectureVisualAsset }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/assets/upload`,
      { method: 'POST', body: fd }
    );
  },
  lectureDeleteAsset: (planId: string, assetId: string) =>
    reqJson<{ ok: boolean }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/assets/${encodeURIComponent(assetId)}`,
      { method: 'DELETE' }
    ),
  lectureAddCreativeAddon: (planId: string, addonId: string, useAi = true) =>
    reqJson<{ ok: boolean; block: LectureBlock; engine: string; plan: LecturePlan }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/creative-addon`,
      { method: 'POST', body: JSON.stringify({ addon_id: addonId, use_ai: useAi }) }
    ),

  // ---- Phase 2: Church Profile, OCR Auto-Cleaner, Admin Meeting & Diff OS ----
  getChurchProfile: () => reqJson<{ profile: ChurchProfile }>('/api/profile'),
  saveChurchProfile: (payload: Partial<ChurchProfile> & { sync_default_notebook?: boolean }) =>
    reqJson<{ ok: boolean; profile: ChurchProfile }>('/api/profile', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  resetChurchProfile: () => reqJson<{ ok: boolean; profile: ChurchProfile }>('/api/profile/reset', { method: 'POST' }),
  cleanOcrAll: (notebookId = 'mokpo-sarang-church') =>
    reqJson<{ ok: boolean; total_fixes: number; reports: OcrCleanReport[] }>(
      `/api/admin/ocr-clean-all?notebook_id=${encodeURIComponent(notebookId)}`,
      { method: 'POST' }
    ),
  cleanOcrDoc: (docId: string) =>
    reqJson<{ ok: boolean; report: OcrCleanReport }>(`/api/admin/ocr-clean/${encodeURIComponent(docId)}`, {
      method: 'POST',
    }),
  listMeetings: () =>
    reqJson<{ meeting_types: Array<{ id: string; label: string; quorum_rule: string; notice_rule: string }>; meetings: MeetingRecord[] }>(
      '/api/admin-os/meetings'
    ),
  auditMeetingQuorum: (payload: {
    meeting_type: string;
    total_members: number;
    present_members: number;
    proxy_members: number;
    resolution_kind: string;
    notebook_id?: string;
  }) =>
    reqJson<{ audit: MeetingQuorumAudit }>('/api/admin-os/quorum-audit', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  createMeeting: (payload: Record<string, unknown>) =>
    reqJson<{ meeting: MeetingRecord }>('/api/admin-os/meetings', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateMeeting: (id: string, payload: Record<string, unknown>) =>
    reqJson<{ meeting: MeetingRecord }>(`/api/admin-os/meetings/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteMeeting: (id: string) =>
    reqJson<{ ok: boolean }>(`/api/admin-os/meetings/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  publishMeetingToQa: (id: string, notebookId = 'mokpo-sarang-church') =>
    reqJson<{ ok: boolean; meeting: MeetingRecord; doc_id: string }>(
      `/api/admin-os/meetings/${encodeURIComponent(id)}/publish-qa?notebook_id=${encodeURIComponent(notebookId)}`,
      { method: 'POST' }
    ),
  downloadMeetingDocx: async (id: string, titleFallback = '회의록') => {
    const resp = await fetch(`/api/admin-os/meetings/${encodeURIComponent(id)}/export-docx`, {
      headers: authHeaders(),
    });
    if (!resp.ok) throw new Error(`다운로드 실패 (${resp.status})`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${titleFallback}.docx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 10000);
  },
  compareRegulations: (oldDocId: string, newDocId: string) =>
    reqJson<{ diff: RegulationDiffResponse }>(
      `/api/admin-os/diff?old_doc_id=${encodeURIComponent(oldDocId)}&new_doc_id=${encodeURIComponent(newDocId)}`
    ),

  // ---- v12.0 Section 4.2 Extensions (Library Twin-Vault, Annotations, Standardization Flagships, Lecture Broadcast/Transpiler, Watchtower/QR/Emergency Kit) ----
  syncTwinVault: (notebookId: string) =>
    reqJson<TwinVaultSyncResult>('/api/library/twin-vault/sync', {
      method: 'POST',
      body: JSON.stringify({ notebook_id: notebookId }),
    }),
  getLibraryGraph: (notebookId: string, docId?: string) => {
    const qs = new URLSearchParams({ notebook_id: notebookId });
    if (docId) qs.set('doc_id', docId);
    return reqJson<TripleContextGraph>(`/api/library/graph?${qs.toString()}`);
  },
  listDocAnnotations: async (docId: string): Promise<{ annotations: AnnotationItem[] }> => {
    const res = await reqJson<AnnotationItem[] | { annotations: AnnotationItem[] }>(
      `/api/documents/${encodeURIComponent(docId)}/annotations`
    );
    return Array.isArray(res) ? { annotations: res } : res;
  },
  createDocAnnotation: (
    docId: string,
    payload: { notebook_id: string; page_no: number; quote_selector: string; color?: string; note: string; parent_key?: string; bbox_json?: string }
  ) =>
    reqJson<{ annotation: AnnotationItem }>(`/api/documents/${encodeURIComponent(docId)}/annotations`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteDocAnnotation: (docId: string, annotationId: string) =>
    reqJson<{ ok: boolean }>(`/api/documents/${encodeURIComponent(docId)}/annotations?annotation_id=${encodeURIComponent(annotationId)}`, {
      method: 'DELETE',
    }),
  listDocVersions: (docId: string) =>
    reqJson<{ versions: DocVersionItem[] }>(`/api/documents/${encodeURIComponent(docId)}/versions`),

  stdBlastRadius: (payload: { doc_id?: string; board_id?: string; edited_clauses?: Array<Record<string, unknown>> }) =>
    reqJson<BlastRadiusReport>('/api/std/blast-radius', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  stdForkPublication: (pubId: string) =>
    reqJson<{ ok: boolean; board_id?: string; manuscript?: StdManuscriptDraft }>(`/api/std/publications/${encodeURIComponent(pubId)}/fork`, {
      method: 'POST',
    }),
  stdGetSeal: (pubId: string) =>
    reqJson<SealVerificationResult>(`/api/std/publications/${encodeURIComponent(pubId)}/seal`),
  stdVerifySeal: (pubId: string) =>
    reqJson<SealVerificationResult>(`/api/std/publications/${encodeURIComponent(pubId)}/verify-seal`, {
      method: 'POST',
    }),
  stdComparePublications: (leftId: string, rightId: string) =>
    reqJson<{ diff_report: StdDiffReport }>(
      `/api/std/publications/compare?left_id=${encodeURIComponent(leftId)}&right_id=${encodeURIComponent(rightId)}`
    ),
  stdRetryFailedJob: (jobId: string) =>
    reqJson<{
      ok: boolean;
      retried: number;
      succeeded: number;
      failed: number;
      job?: Record<string, unknown>;
    }>(`/api/std/jobs/${encodeURIComponent(jobId)}/retry-failed`, {
      method: 'POST',
    }),

  listResolutionLedger: () =>
    reqJson<{ resolutions: ResolutionLedgerItem[] }>('/api/admin-os/resolutions/ledger'),
  supersedeResolution: (id: string, supersededById: string) =>
    reqJson<{ ok: boolean }>(`/api/admin-os/resolutions/${encodeURIComponent(id)}/supersede`, {
      method: 'POST',
      body: JSON.stringify({ superseded_by_id: supersededById }),
    }),

  lectureTriPillarGraph: (params: { ref?: string; doc_id?: string }) => {
    const qs = new URLSearchParams();
    if (params.ref) qs.set('ref', params.ref);
    if (params.doc_id) qs.set('doc_id', params.doc_id);
    return reqJson<TriPillarGraph>(`/api/lecture/tri-pillar-graph?${qs.toString()}`);
  },
  lectureTranspileFromPolicy: (payload: {
    pub_id?: string;
    doc_id?: string;
    meeting_id?: string;
    target_audience: string;
    duration_minutes: number;
  }) =>
    reqJson<{ plan: LecturePlan; generated_outputs?: Record<string, unknown> }>('/api/lecture/transpile-from-policy', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  lectureGetLecternState: async (planId: string): Promise<LecternBroadcastState> => {
    const res = await reqJson<LecternBroadcastState | { ok?: boolean; state?: LecternBroadcastState }>(
      `/api/lecture/lectern/${encodeURIComponent(planId)}/state`
    );
    return (res as { state?: LecternBroadcastState })?.state ?? (res as LecternBroadcastState);
  },
  lectureSetLecternState: async (planId: string, state: Partial<LecternBroadcastState>): Promise<LecternBroadcastState> => {
    const res = await reqJson<LecternBroadcastState | { ok?: boolean; state?: LecternBroadcastState }>(
      `/api/lecture/lectern/${encodeURIComponent(planId)}/state`,
      {
        method: 'POST',
        body: JSON.stringify(state),
      }
    );
    return (res as { state?: LecternBroadcastState })?.state ?? (res as LecternBroadcastState);
  },
  lectureListHighlights: (planId: string, docId?: string, pageNo?: number) => {
    const qs = new URLSearchParams();
    if (docId) qs.set('doc_id', docId);
    if (pageNo !== undefined) qs.set('page_no', String(pageNo));
    return reqJson<{
      ok: boolean;
      highlights: Array<{
        id: string;
        plan_id: string;
        doc_id: string;
        page_no: number;
        quote: string;
        note: string;
        color: string;
        created_at: string;
      }>;
    }>(`/api/lecture/plans/${encodeURIComponent(planId)}/highlights?${qs.toString()}`);
  },
  lectureCreateHighlight: (
    planId: string,
    body: { doc_id: string; page_no: number; quote: string; note?: string; color?: string }
  ) =>
    reqJson<{
      ok: boolean;
      highlight: {
        id: string;
        plan_id: string;
        doc_id: string;
        page_no: number;
        quote: string;
        note: string;
        color: string;
        created_at: string;
      };
    }>(`/api/lecture/plans/${encodeURIComponent(planId)}/highlights`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  lectureDeleteHighlight: (planId: string, highlightId: string) =>
    reqJson<{ ok: boolean }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/highlights/${encodeURIComponent(highlightId)}`,
      { method: 'DELETE' }
    ),
  lectureDownloadPack: (planId: string, theme = 'sanctuary_parchment') =>
    triggerTicketDownload(
      `/api/lecture/plans/${encodeURIComponent(planId)}/export/pack?theme=${encodeURIComponent(theme)}`,
      `lecture_pack_${planId}.zip`
    ),
  lectureAutosaveBlocksVersioned: (
    planId: string,
    payload: {
      blocks: LectureBlock[];
      title?: string;
      subtitle?: string;
      bound_docs?: LectureBoundDoc[];
      duration_minutes?: number;
      status?: string;
      expected_version?: number;
    }
  ) =>
    reqJson<{ plan: LecturePlan }>(`/api/lecture/plans/${encodeURIComponent(planId)}/blocks`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  syncDelta: (since: number, notebookId = '') => {
    const qs = new URLSearchParams({ since: String(since) });
    if (notebookId) qs.set('notebook_id', notebookId);
    return reqJson<{ latest_seq: number; corpus_seq: number; events: Array<Record<string, unknown>> }>(`/api/sync?${qs.toString()}`);
  },
  createQrPair: (payload: { role?: 'member' | 'admin'; label?: string } = {}) =>
    reqJson<{ ok: boolean; code: string; qr_data_uri?: string; qr_url?: string; expires_in?: number }>('/api/auth/qr-pair/create', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  redeemQrPair: async (code: string, deviceName = '') => {
    const res = await reqJson<{
      ok: boolean;
      role: 'member' | 'admin';
      label: string;
      owner_id: string;
      is_default_pin?: boolean;
      token?: string;
    }>('/api/auth/qr-pair/redeem', {
      method: 'POST',
      body: JSON.stringify({ code, device_name: deviceName, client_id: getClientId() }),
    });
    if (res.token) setStoredToken(res.token);
    return res;
  },
  listDeviceSessions: () =>
    reqJson<{ devices: DeviceSessionInfo[] }>('/api/auth/devices'),
  revokeDeviceSession: (deviceId: string) =>
    reqJson<{ ok: boolean }>(`/api/auth/devices/${encodeURIComponent(deviceId)}`, {
      method: 'DELETE',
    }),
  exportEmergencyKit: async (passphrase = '') => {
    const resp = await fetch('/api/vault/emergency-kit/export', {
      method: 'POST',
      credentials: 'include',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ passphrase }),
    });
    handleWipeResponseHeaders(resp);
    if (!resp.ok) throw new Error(`비상 키트 생성 실패 (${resp.status})`);
    return resp.json() as Promise<{
      ok: boolean;
      bundle_download_url?: string;
      recovery_card_html?: string;
      sha256?: string;
      recovery_key?: string;
    }>;
  },
  restoreEmergencyKit: (file: File, passphrase = '') => {
    const fd = new FormData();
    fd.append('file', file);
    if (passphrase) fd.append('passphrase', passphrase);
    return reqJson<{ ok: boolean; message?: string }>('/api/vault/emergency-kit/restore', {
      method: 'POST',
      body: fd,
    });
  },
  getWatchtowerStatus: () =>
    reqJson<WatchtowerStatus>('/api/admin/watchtower'),

  // ---- LEXIA One-Click Studio Suite ----
  getStudioTypes: () =>
    reqJson<{ types: StudioArtifactTypeInfo[] }>('/api/studio/types'),
  lectureStudioCustomizeMeta: (planId: string, artifactType: StudioArtifactType) =>
    reqJson<StudioCustomizeMeta>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/studio/customize-meta?artifact_type=${encodeURIComponent(artifactType)}`
    ),
  lectureStudioListArtifacts: (planId: string) =>
    reqJson<{ ok: boolean; items: StudioArtifactSummary[] }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/studio/artifacts`
    ),
  lectureStudioGenerate: (
    planId: string,
    payload: {
      artifact_type: StudioArtifactType;
      topic?: string;
      title?: string;
      use_ai?: boolean;
      options?: StudioGenerateOptions;
    }
  ) =>
    reqJson<{ ok: boolean; artifact: StudioArtifactDetail }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/studio/generate`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  lectureStudioGenerateBatch: (
    planId: string,
    payload: { artifact_types?: StudioArtifactType[]; topic?: string } = {}
  ) =>
    reqJson<{ ok: boolean; artifacts: StudioArtifactDetail[]; errors: string[] }>(
      `/api/lecture/plans/${encodeURIComponent(planId)}/studio/generate-batch`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  getStudioCustomizeMeta: (notebookId: string, artifactType: StudioArtifactType, docIds?: string[]) => {
    const qs = new URLSearchParams({
      notebook_id: notebookId,
      artifact_type: artifactType,
    });
    if (docIds && docIds.length > 0) qs.set('doc_ids', docIds.join(','));
    return reqJson<StudioCustomizeMeta>(`/api/studio/customize-meta?${qs.toString()}`);
  },
  listStudioArtifacts: (notebookId: string, limit = 40) =>
    reqJson<{ items: StudioArtifactSummary[]; total: number }>(
      `/api/studio/artifacts?notebook_id=${encodeURIComponent(notebookId)}&limit=${limit}`
    ),
  generateStudioArtifact: (payload: {
    notebook_id: string;
    artifact_type: StudioArtifactType;
    doc_ids?: string[];
    topic?: string;
    title?: string;
    use_ai?: boolean;
    options?: StudioGenerateOptions;
  }) =>
    reqJson<{ ok: boolean; artifact: StudioArtifactDetail }>('/api/studio/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  generateStudioBatch: (payload: {
    notebook_id: string;
    artifact_types?: StudioArtifactType[];
    doc_ids?: string[];
    topic?: string;
  }) =>
    reqJson<{ ok: boolean; artifacts: StudioArtifactDetail[]; errors: string[] }>('/api/studio/generate-batch', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getStudioArtifact: (artifactId: string) =>
    reqJson<{ artifact: StudioArtifactDetail }>(`/api/studio/artifacts/${encodeURIComponent(artifactId)}`),
  updateStudioArtifact: (artifactId: string, patch: { title?: string; pinned?: boolean }) =>
    reqJson<{ ok: boolean; artifact: StudioArtifactDetail }>(
      `/api/studio/artifacts/${encodeURIComponent(artifactId)}`,
      { method: 'PATCH', body: JSON.stringify(patch) }
    ),
  deleteStudioArtifact: (artifactId: string) =>
    reqJson<{ ok: boolean }>(`/api/studio/artifacts/${encodeURIComponent(artifactId)}`, {
      method: 'DELETE',
    }),
  regenerateStudioSlideImage: (
    artifactId: string,
    body: { slide_no: number; prompt?: string; use_ai?: boolean }
  ) =>
    reqJson<{ ok: boolean; artifact: StudioArtifactDetail }>(
      `/api/studio/artifacts/${encodeURIComponent(artifactId)}/slide-image`,
      { method: 'POST', body: JSON.stringify(body) }
    ),
  synthesizeStudioAudio: (
    artifactId: string,
    body: { voice_a?: string; voice_b?: string } = {}
  ) =>
    reqJson<{
      ok: boolean;
      audio_ready: boolean;
      error: string | null;
      fallback?: string;
      artifact: StudioArtifactDetail;
    }>(`/api/studio/artifacts/${encodeURIComponent(artifactId)}/audio`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  patchStudioPayload: (
    artifactId: string,
    body: {
      theme_id?: string;
      title?: string;
      slides?: Array<Record<string, unknown>>;
      payload_patch?: Record<string, unknown>;
    }
  ) =>
    reqJson<{ ok: boolean; artifact: StudioArtifactDetail }>(
      `/api/studio/artifacts/${encodeURIComponent(artifactId)}/payload`,
      { method: 'PATCH', body: JSON.stringify(body) }
    ),
  studioArtifactExportUrl: (artifactId: string, fmt: string) =>
    `/api/studio/artifacts/${encodeURIComponent(artifactId)}/export/${encodeURIComponent(fmt)}`,
  fetchStudioMediaBlobUrl: async (mediaUrl: string): Promise<string> => {
    const res = await fetch(mediaUrl, { headers: authHeaders() });
    if (!res.ok) {
      throw new Error(`미디어 로드 실패 (${res.status})`);
    }
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  // ---- LV.20: Cloud Mirror Backup, Unified iCal Feed & AI Monthly Token Budget Guard ----
  getSyncBridgeStatus: () =>
    reqJson<{
      mirror: {
        enabled: boolean;
        target_dir: string;
        keep_last: number;
        include_markdown: boolean;
        last_mirror_at: string;
        last_mirror_file: string;
        last_mirror_sha256: string;
        last_mirror_bytes: number;
        last_error: string;
      };
      ical: { token: string; feed_path: string };
      ai_budget: {
        month: string;
        monthly_token_limit: number;
        warn_threshold_pct: number;
        enforce_hard_cap: boolean;
        usage_pct: number;
        is_warning: boolean;
        is_exceeded: boolean;
        usage: {
          total_tokens: number;
          prompt_tokens: number;
          completion_tokens: number;
          call_count: number;
          by_provider: Record<string, number>;
        };
      };
    }>('/api/admin/sync-bridge'),
  saveMirrorConfig: (body: {
    enabled?: boolean;
    target_dir?: string;
    keep_last?: number;
    include_markdown?: boolean;
  }) =>
    reqJson<{ ok: boolean; mirror: Record<string, unknown> }>('/api/admin/sync-bridge/mirror', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  runMirrorBackup: (body: { target_dir?: string; keep_last?: number; include_markdown?: boolean } = {}) =>
    reqJson<{ ok: boolean; name: string; path: string; bytes: number; sha256: string; pruned: string[] }>(
      '/api/admin/sync-bridge/mirror/run',
      { method: 'POST', body: JSON.stringify(body) }
    ),
  rotateIcalToken: () =>
    reqJson<{ ok: boolean; token: string; feed_path: string }>('/api/admin/sync-bridge/ical/rotate', {
      method: 'POST',
    }),
  saveAiBudget: (body: {
    monthly_token_limit: number;
    warn_threshold_pct?: number;
    enforce_hard_cap?: boolean;
  }) =>
    reqJson<{
      month: string;
      monthly_token_limit: number;
      warn_threshold_pct: number;
      enforce_hard_cap: boolean;
      usage_pct: number;
      is_warning: boolean;
      is_exceeded: boolean;
      usage: { total_tokens: number; call_count: number; by_provider: Record<string, number> };
    }>('/api/admin/ai-budget', { method: 'PUT', body: JSON.stringify(body) }),
  listStdJobs: (boardId?: string) =>
    reqJson<{ jobs: Array<Record<string, unknown>> }>(
      boardId ? `/api/std/jobs?board_id=${encodeURIComponent(boardId)}` : '/api/std/jobs'
    ),
  getSmartVaultStatus: () =>
    reqJson<{
      rust_accelerator: { available: boolean; binary: string; mode: string };
      ffmpeg_available: boolean;
      cas_blobs_count: number;
      cas_saved_bytes: number;
      ledger_files_count: number;
      policy: Record<string, boolean | number>;
      last_run: { finished_at?: string; total_saved_bytes?: number; trigger?: string } | null;
      last_verify: {
        ok?: boolean;
        checked?: number;
        valid?: number;
        missing_count?: number;
        corrupted_count?: number;
        accelerator?: string;
        verified_at?: string;
        elapsed_ms?: number;
      } | null;
    }>('/api/storage/vault-status'),
  runSmartVaultOptimize: () =>
    reqJson<{
      ok: boolean;
      total_saved_bytes: number;
      elapsed_ms: number;
      integrity: { ok: boolean; valid: number; checked: number; accelerator: string };
      cas_dedup: { deduped_files: number; bytes_saved: number; accelerator: string };
      markdown_sync: { notebook_md_synced: number; std_md_synced: number };
      media_optimize: { images_optimized: number; audio_flac_converted: number; video_faststart_remuxed: number };
    }>('/api/storage/vault-optimize', { method: 'POST' }),
  verifySmartVaultIntegrity: () =>
    reqJson<{
      ok: boolean;
      accelerator: string;
      checked: number;
      valid: number;
      missing_count: number;
      corrupted_count: number;
      elapsed_ms: number;
      verified_at: string;
    }>('/api/storage/vault-verify', { method: 'POST' }),
  updateStoragePolicyPatch: (patch: Record<string, boolean | number>) =>
    reqJson<{ ok: boolean; policy: Record<string, boolean | number> }>('/api/storage/policy', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),
};
