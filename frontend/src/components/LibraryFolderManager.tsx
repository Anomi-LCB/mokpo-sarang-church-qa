import React, { Suspense, lazy, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlignLeft,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BookmarkCheck,
  Check,
  ChevronDown,
  ChevronRight,
  ChevronsDown,
  ChevronsUp,
  CloudDownload,
  Download,
  Eye,
  FileCode2,
  FileSpreadsheet,
  FileText,
  Folder,
  FolderInput,
  FolderOpen,
  FolderPlus,
  GitBranch,
  GripVertical,
  Hash,
  Layers,
  ListOrdered,
  Loader2,
  Minus,
  Network,
  Pencil,
  Pin,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  ShieldCheck,
  Tag,
  Trash2,
  Upload,
  Zap,
  X,
} from 'lucide-react';
import { api, triggerTicketDownload } from '../api';
import type { ShelfState } from '../libraryStore';
import type { DocumentItem, LibraryFolder, TripleContextGraph } from '../types';
import { ConfirmModal } from './ConfirmModal';
import type { FolderRuleDraft } from './library/FolderRulePanel';
import { LxEmptyState, LxSkeleton } from './ui/LxPrimitives';

const AdminPinConfirmModal = lazy(() =>
  import('./AdminPinConfirmModal').then((m) => ({ default: m.AdminPinConfirmModal }))
);
const BatchUpdateModal = lazy(() =>
  import('./library/BatchUpdateModal').then((m) => ({ default: m.BatchUpdateModal }))
);
const FolderRulePanel = lazy(() =>
  import('./library/FolderRulePanel').then((m) => ({ default: m.FolderRulePanel }))
);

interface Props {
  notebookId: string;
  documents: DocumentItem[];
  shelf: ShelfState;
  shelfDocIds: Set<string>;
  isAdmin: boolean;
  onToggleUserPin: (docId: string) => void;
  onToggleShelfLoad: (docId: string) => void;
  onBatchLoadToShelf: (docIds: string[], replaceLoaded?: boolean) => void;
  onOpenViewer: (docId: string, pageNo: number) => void;
  onOpenDownloadTab: () => void;
  onEditDocument: (doc: DocumentItem) => void;
  onBatchDeleteDocuments: (docs: DocumentItem[], onDeleted?: () => void) => void;
  onRefresh: () => void;
}

type VirtualFolderId = '__all__' | '__unfiled__' | string;
type SortMode = 'manual' | 'priority' | 'recent' | 'title';
type DocShelfStatus = 'admin_pin' | 'user_pin' | 'shelf' | 'archive';

const SORT_LABELS: Record<SortMode, string> = {
  manual: '사용자 지정 순서',
  priority: '중요도 · 고정 우선',
  recent: '최신 등록순',
  title: '가나다 자연순 (1→2→10)',
};

function cleanTitleText(
  raw: string,
  opts: {
    replaceUnderscore: boolean;
    stripSuffixes: boolean;
    findText: string;
    replaceText: string;
    prefix: string;
  }
): string {
  let out = raw;
  if (opts.stripSuffixes) {
    // Strip common Korean church draft/print/date/version suffixes
    out = out.replace(/[\s_-]*(?:최종|배포용|인쇄용?|교정|출판용|수정판|초안|복사본)\d*/g, '');
    out = out.replace(/[\s_-]*\d{2,4}[-.]\d{2}[-.]\d{2}/g, '');
    out = out.replace(/[\s_-]+v\d+(?:\.\d+)?(?=\s|$)/gi, '');
    out = out.replace(/\s+\d+$/, '');
  }
  if (opts.replaceUnderscore) {
    out = out.replace(/_+/g, ' ');
  }
  if (opts.findText) {
    out = out.split(opts.findText).join(opts.replaceText);
  }
  out = out.replace(/\s{2,}/g, ' ').trim();
  if (opts.prefix && !out.startsWith(opts.prefix)) {
    out = `${opts.prefix}${out}`;
  }
  return out || raw;
}

const IconTipBtn: React.FC<{
  tip: string;
  align?: 'left' | 'center' | 'right';
  active?: boolean;
  primary?: boolean;
  danger?: boolean;
  disabled?: boolean;
  badge?: number;
  hideTip?: boolean;
  onClick?: () => void;
  children: React.ReactNode;
}> = ({
  tip,
  align = 'center',
  active = false,
  primary = false,
  danger = false,
  disabled = false,
  badge,
  hideTip = false,
  onClick,
  children,
}) => (
  <div className="group/tip relative inline-flex items-center">
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      aria-label={tip}
      className={`relative inline-flex h-8 w-8 items-center justify-center rounded-md border transition disabled:cursor-not-allowed disabled:opacity-35 ${
        primary
          ? 'border-transparent bg-lx-accent text-lx-accent-ink hover:opacity-90'
          : active
            ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-accent'
            : danger
              ? 'border-lx-border bg-lx-elevated text-lx-muted hover:border-red-400/40 hover:bg-lx-danger-bg hover:text-lx-danger-ink'
              : 'border-lx-border bg-lx-elevated text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
      }`}
    >
      {children}
      {typeof badge === 'number' && badge > 0 && (
        <span className="absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-lx-accent px-1 text-[11.5px] font-bold text-lx-accent-ink">
          {badge}
        </span>
      )}
    </button>
    {!hideTip && tip && (
      <div
        role="tooltip"
        className={`pointer-events-none invisible absolute top-full z-50 mt-1.5 whitespace-nowrap rounded-md bg-lx-ink px-2 py-1 text-[11.5px] font-medium text-lx-surface opacity-0 shadow-lg transition duration-100 group-hover/tip:visible group-hover/tip:opacity-100 ${
          align === 'left' ? 'left-0' : align === 'right' ? 'right-0' : 'left-1/2 -translate-x-1/2'
        }`}
      >
        {tip}
      </div>
    )}
  </div>
);

export const LibraryFolderManager: React.FC<Props> = ({
  notebookId,
  documents,
  shelf,
  shelfDocIds,
  isAdmin,
  onToggleUserPin,
  onToggleShelfLoad,
  onBatchLoadToShelf,
  onOpenViewer,
  onOpenDownloadTab,
  onEditDocument,
  onBatchDeleteDocuments,
  onRefresh,
}) => {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const folderInputRef = useRef<HTMLInputElement>(null);
  const batchReplaceInputRef = useRef<HTMLInputElement>(null);
  const lastCheckedIdxRef = useRef<number | null>(null);
  const listScrollRef = useRef<HTMLDivElement>(null);
  const folderScrollRef = useRef<HTMLDivElement>(null);
  const autoScrollPointerYRef = useRef<number | null>(null);
  const autoScrollTargetRef = useRef<'list' | 'folder' | null>(null);
  const sweepSelectRef = useRef<{
    active: boolean;
    mode: 'select' | 'deselect';
    anchorIdx: number;
    baseChecked: Set<string>;
    moved: boolean;
  } | null>(null);
  const suppressNextRowClickRef = useRef<boolean>(false);

  const [folders, setFolders] = useState<LibraryFolder[]>([]);
  const [foldersLoading, setFoldersLoading] = useState(false);
  const [selectedFolderId, setSelectedFolderId] = useState<VirtualFolderId>('__all__');
  const [recursiveView, setRecursiveView] = useState<boolean>(true);
  const [collapsedFolders, setCollapsedFolders] = useState<Record<string, boolean>>({});

  // Create / Rename folder inline state
  const [creatingUnderId, setCreatingUnderId] = useState<string | null>(null);
  const [newFolderName, setNewFolderName] = useState('');
  const [renamingFolderId, setRenamingFolderId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState('');

  // Top toolbar toggles & popovers
  const [showDetails, setShowDetails] = useState<boolean>(false);
  const [showSortMenu, setShowSortMenu] = useState<boolean>(false);
  const [showMdMenu, setShowMdMenu] = useState<boolean>(false);
  const [mdStatus, setMdStatus] = useState<{ total_docs: number; converted_count: number; total_bytes: number } | null>(null);
  const [storageAudit, setStorageAudit] = useState<{
    total_bytes: number;
    reclaimable_safe_bytes: number;
    docs_active_bytes: number;
    docs_active_count?: number;
    db_bytes: number;
    markdown_bytes: number;
    markdown_gzip_count: number;
    markdown_raw_count: number;
    policy: {
      compact_markdown_gzip: boolean;
      compact_pdf_streams: boolean;
      compact_images_webp: boolean;
      prune_original_after_index: boolean;
    };
  } | null>(null);
  const [prunePinTarget, setPrunePinTarget] = useState<{
    docCount: number;
    reclaimMb: number;
  } | null>(null);
  const [mdBusy, setMdBusy] = useState<boolean>(false);
  const externalPdfMdRef = useRef<HTMLInputElement>(null);
  const [openStatusDocId, setOpenStatusDocId] = useState<string | null>(null);

  // Batch update modal (for 2+ selected docs)
  const [showBatchUpdateModal, setShowBatchUpdateModal] = useState(false);
  const [batchCategory, setBatchCategory] = useState('');
  const [batchPriority, setBatchPriority] = useState('');
  const [batchFolderMove, setBatchFolderMove] = useState('__keep__');
  const [batchFiles, setBatchFiles] = useState<File[]>([]);
  const [batchCleanUnderscore, setBatchCleanUnderscore] = useState(false);
  const [batchStripSuffixes, setBatchStripSuffixes] = useState(false);
  const [batchTitlePrefix, setBatchTitlePrefix] = useState('');
  const [batchFindText, setBatchFindText] = useState('');
  const [batchReplaceText, setBatchReplaceText] = useState('');
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchProgressMsg, setBatchProgressMsg] = useState('');

  // Quick inline document rename & quick-group-into-new-folder & jump-to-rank
  const [renamingDocId, setRenamingDocId] = useState<string | null>(null);
  const [renameDocText, setRenameDocText] = useState('');
  const [quickGroupOpen, setQuickGroupOpen] = useState(false);
  const [quickGroupName, setQuickGroupName] = useState('');
  const [jumpRankInput, setJumpRankInput] = useState('');

  // Folder recursive settings drawer
  const [showRulePanel, setShowRulePanel] = useState(false);
  const [ruleDraft, setRuleDraft] = useState<FolderRuleDraft>({
    recursive_include: true,
    inherit_rules: false,
    default_category: '',
    default_priority: '',
    auto_pin: 'none',
    exclude_patterns: '',
    max_depth: 0,
  });
  const [savingRules, setSavingRules] = useState(false);

  // PC recursive folder import options drawer
  const [showFolderImportPanel, setShowFolderImportPanel] = useState(false);
  const [importCreateSubfolders, setImportCreateSubfolders] = useState(true);
  const [importMaxDepth, setImportMaxDepth] = useState(0);
  const [importExcludePatterns, setImportExcludePatterns] = useState('백업, 임시, .git');

  // Filtering, sorting, multi-select, DnD state
  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);
  const [category, setCategory] = useState('전체');
  const [sortBy, setSortBy] = useState<SortMode>('manual');
  const [checkedDocIds, setCheckedDocIds] = useState<Set<string>>(new Set());
  const [batchTargetFolder, setBatchTargetFolder] = useState('');

  // Drag & Drop state
  const [dragDocId, setDragDocId] = useState<string | null>(null);
  const [dragFolderId, setDragFolderId] = useState<string | null>(null);
  const [dropTargetFolderId, setDropTargetFolderId] = useState<string | null>(null);
  const [dropTargetDoc, setDropTargetDoc] = useState<{
    id: string;
    place: 'before' | 'after';
  } | null>(null);
  const [sweepActive, setSweepActive] = useState(false);

  // Status & jobs
  const [busyDocId, setBusyDocId] = useState('');
  const [reordering, setReordering] = useState(false);
  const [notice, setNotice] = useState('');
  const [err, setErr] = useState('');

  // v12.0 Domain 4: Twin-Vault Sync, Triple-Context Graph & Tag Editor
  const [twinSyncBusy, setTwinSyncBusy] = useState(false);
  const [showGraphModal, setShowGraphModal] = useState(false);
  const [graphData, setGraphData] = useState<TripleContextGraph | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [graphError, setGraphError] = useState('');

  useEffect(() => {
    if (!showMdMenu) return;
    const onDown = (e: MouseEvent) => {
      if (!(e.target as HTMLElement | null)?.closest('[data-md-menu="true"]')) {
        setShowMdMenu(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        setShowMdMenu(false);
      }
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey, true);
    };
  }, [showMdMenu]);
  const [tagEditDoc, setTagEditDoc] = useState<DocumentItem | null>(null);
  const [tagInputText, setTagInputText] = useState('');
  const [savingTags, setSavingTags] = useState(false);
  const [uploadState, setUploadState] = useState<{ running: boolean; progress: number; message: string }>({
    running: false,
    progress: 0,
    message: '',
  });

  const flash = useCallback((msg: string) => {
    setNotice(msg);
    setErr('');
    window.setTimeout(() => setNotice((cur) => (cur === msg ? '' : cur)), 3800);
  }, []);

  // Adaptive edge auto-scroll loop while dragging (6-dot DnD OR mouse drag-select)
  useEffect(() => {
    if (!dragDocId && !dragFolderId && !sweepActive) {
      autoScrollPointerYRef.current = null;
      autoScrollTargetRef.current = null;
      return;
    }
    let rafId = 0;
    const EDGE_PX = 76;
    const tick = () => {
      const y = autoScrollPointerYRef.current;
      const targetKey = autoScrollTargetRef.current;
      if (y !== null && targetKey) {
        const el = targetKey === 'folder' ? folderScrollRef.current : listScrollRef.current;
        if (el) {
          const rect = el.getBoundingClientRect();
          const distTop = y - rect.top;
          const distBottom = rect.bottom - y;
          if (distTop < EDGE_PX && distTop > -48) {
            const ratio = Math.min(1, Math.max(0, (EDGE_PX - distTop) / EDGE_PX));
            const speed = Math.round(3 + ratio * ratio * 22);
            el.scrollTop = Math.max(0, el.scrollTop - speed);
          } else if (distBottom < EDGE_PX && distBottom > -48) {
            const ratio = Math.min(1, Math.max(0, (EDGE_PX - distBottom) / EDGE_PX));
            const speed = Math.round(3 + ratio * ratio * 22);
            el.scrollTop = Math.min(el.scrollHeight - el.clientHeight, el.scrollTop + speed);
          }
        }
      }
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [dragDocId, dragFolderId, sweepActive]);

  // Global mousemove / mouseup cleanup for drag-sweep multi-selection
  useEffect(() => {
    if (!sweepActive) return;
    const onMove = (e: MouseEvent) => {
      autoScrollPointerYRef.current = e.clientY;
      autoScrollTargetRef.current = 'list';
    };
    const onUp = () => {
      if (sweepSelectRef.current?.moved) {
        suppressNextRowClickRef.current = true;
        window.setTimeout(() => {
          suppressNextRowClickRef.current = false;
        }, 50);
      }
      sweepSelectRef.current = null;
      autoScrollPointerYRef.current = null;
      autoScrollTargetRef.current = null;
      setSweepActive(false);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [sweepActive]);

  // Close popovers on outside click / Escape
  useEffect(() => {
    if (!showSortMenu && !openStatusDocId) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (showSortMenu && !target?.closest('[data-sort-menu="true"]')) {
        setShowSortMenu(false);
      }
      if (openStatusDocId && !target?.closest('[data-status-menu="true"]')) {
        setOpenStatusDocId(null);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        setShowSortMenu(false);
        setOpenStatusDocId(null);
      }
    };
    document.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey, true);
    return () => {
      document.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey, true);
    };
  }, [showSortMenu, openStatusDocId]);

  const loadFolders = useCallback(async () => {
    setFoldersLoading(true);
    try {
      const list = await api.listFolders(notebookId);
      setFolders(list);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '폴더 목록을 불러오지 못했습니다.');
    } finally {
      setFoldersLoading(false);
    }
  }, [notebookId]);

  useEffect(() => {
    void loadFolders();
  }, [loadFolders, documents.length]);

  const folderMap = useMemo(() => {
    const m = new Map<string, LibraryFolder>();
    folders.forEach((f) => m.set(f.id, f));
    return m;
  }, [folders]);

  const selectedFolder = useMemo(
    () =>
      selectedFolderId !== '__all__' && selectedFolderId !== '__unfiled__'
        ? folderMap.get(selectedFolderId) || null
        : null,
    [folderMap, selectedFolderId]
  );

  useEffect(() => {
    if (!selectedFolder) {
      setShowRulePanel(false);
      return;
    }
    setRecursiveView(Boolean(selectedFolder.recursive_include));
    setRuleDraft({
      recursive_include: Boolean(selectedFolder.recursive_include),
      inherit_rules: Boolean(selectedFolder.inherit_rules),
      default_category: selectedFolder.default_category || '',
      default_priority:
        selectedFolder.default_priority !== null && selectedFolder.default_priority !== undefined
          ? String(selectedFolder.default_priority)
          : '',
      auto_pin:
        selectedFolder.auto_pin === true
          ? 'true'
          : selectedFolder.auto_pin === false
            ? 'false'
            : 'none',
      exclude_patterns: selectedFolder.exclude_patterns || '',
      max_depth: selectedFolder.max_depth || 0,
    });
  }, [selectedFolder]);

  const activeFolderIdSet = useMemo(() => {
    if (selectedFolderId === '__all__') return null;
    if (selectedFolderId === '__unfiled__') return new Set<string>(['']);
    if (!recursiveView) return new Set<string>([selectedFolderId]);

    const maxD = selectedFolder?.max_depth || 0;
    const childrenMap = new Map<string, string[]>();
    for (const f of folders) {
      const arr = childrenMap.get(f.parent_id) || [];
      arr.push(f.id);
      childrenMap.set(f.parent_id, arr);
    }
    const result = new Set<string>([selectedFolderId]);
    const queue: Array<[string, number]> = [[selectedFolderId, 0]];
    while (queue.length > 0) {
      const [cur, depth] = queue.shift()!;
      if (maxD > 0 && depth >= maxD) continue;
      for (const cid of childrenMap.get(cur) || []) {
        if (!result.has(cid)) {
          result.add(cid);
          queue.push([cid, depth + 1]);
        }
      }
    }
    return result;
  }, [folders, recursiveView, selectedFolder, selectedFolderId]);

  const unfiledCount = useMemo(
    () => documents.filter((d) => !d.folder_id || !folderMap.has(d.folder_id)).length,
    [documents, folderMap]
  );

  const categories = useMemo(() => {
    const s = new Set<string>(['전체']);
    documents.forEach((d) => s.add(d.category || '일반 자료'));
    return Array.from(s);
  }, [documents]);

  const filtered = useMemo(() => {
    const q = deferredQuery.trim().toLowerCase();
    const list = documents.filter((d) => {
      const fid = d.folder_id && folderMap.has(d.folder_id) ? d.folder_id : '';
      if (activeFolderIdSet && !activeFolderIdSet.has(fid)) return false;
      if (category !== '전체' && (d.category || '일반 자료') !== category) return false;
      if (!q) return true;
      const folderPath = fid ? folderMap.get(fid)?.path || '' : '';
      // Smart Filter Tokens: tag:xxx folder:xxx ocr:true has:forms review:overdue
      const tokens = q.split(/\s+/).filter(Boolean);
      const freeTerms: string[] = [];
      for (const tok of tokens) {
        if (tok.startsWith('tag:')) {
          const tv = tok.slice(4);
          if (tv && !(d.tags || []).some((t) => t.toLowerCase().includes(tv))) return false;
        } else if (tok.startsWith('folder:')) {
          const fv = tok.slice(7);
          if (fv && !folderPath.toLowerCase().includes(fv)) return false;
        } else if (tok === 'ocr:true') {
          if ((d.ocr_pages || 0) <= 0) return false;
        } else if (tok === 'has:forms') {
          if ((d.form_count || 0) <= 0) return false;
        } else if (tok === 'review:overdue') {
          if (!d.next_review_at || d.next_review_at > new Date().toISOString().slice(0, 10)) return false;
        } else {
          freeTerms.push(tok);
        }
      }
      if (freeTerms.length === 0) return true;
      const hay = `${d.title} ${d.category || ''} ${d.original_filename || ''} ${folderPath} ${(d.tags || []).join(' ')}`.toLowerCase();
      return freeTerms.every((term) => hay.includes(term));
    });
    return [...list].sort((a, b) => {
      if (sortBy === 'manual') {
        const soDiff = (a.sort_order ?? 0) - (b.sort_order ?? 0);
        if (soDiff !== 0) return soDiff;
        return (b.priority || 0) - (a.priority || 0);
      }
      if (sortBy === 'title') {
        return a.title.localeCompare(b.title, 'ko', { numeric: true, sensitivity: 'base' });
      }
      if (sortBy === 'recent') return (b.created_at || '').localeCompare(a.created_at || '');
      const pinDiff = Number(Boolean(b.is_pinned_default)) - Number(Boolean(a.is_pinned_default));
      if (pinDiff !== 0) return pinDiff;
      return (b.priority || 0) - (a.priority || 0);
    });
  }, [documents, folderMap, activeFolderIdSet, category, deferredQuery, sortBy]);

  const selectedDocs = useMemo(
    () => documents.filter((d) => checkedDocIds.has(d.id)),
    [documents, checkedDocIds]
  );

  const visibleFolders = useMemo(() => {
    const out: LibraryFolder[] = [];
    for (const f of folders) {
      let cur = f.parent_id;
      let hidden = false;
      let guard = 0;
      while (cur && guard < 30) {
        guard += 1;
        if (collapsedFolders[cur]) {
          hidden = true;
          break;
        }
        cur = folderMap.get(cur)?.parent_id || '';
      }
      if (!hidden) out.push(f);
    }
    return out;
  }, [folders, collapsedFolders, folderMap]);

  // ---- Unified Shelf Status Handler (필수 · 고정 · 불러오기 통합) ----
  const getDocStatus = (doc: DocumentItem): DocShelfStatus => {
    if (Boolean(doc.is_pinned_default)) return 'admin_pin';
    if (shelf.pinnedIds.includes(doc.id)) return 'user_pin';
    if (shelfDocIds.has(doc.id)) return 'shelf';
    return 'archive';
  };

  const handleSetDocStatus = async (doc: DocumentItem, target: DocShelfStatus) => {
    setOpenStatusDocId(null);
    const cur = getDocStatus(doc);
    if (cur === target) return;

    const isAdminPin = Boolean(doc.is_pinned_default);
    const isUserPin = shelf.pinnedIds.includes(doc.id);
    const onShelf = shelfDocIds.has(doc.id);

    setBusyDocId(doc.id);
    setErr('');
    try {
      if (target === 'admin_pin') {
        if (!isAdmin) return;
        await api.updateDocumentLibrary(doc.id, { is_pinned_default: true });
        onRefresh();
        flash(`"${doc.title}"을(를) 전체 필수 고정했습니다.`);
        return;
      }

      // If leaving admin_pin, turn off admin default pin first
      if (isAdminPin && isAdmin) {
        await api.updateDocumentLibrary(doc.id, { is_pinned_default: false });
      }

      if (target === 'user_pin') {
        if (!isUserPin) onToggleUserPin(doc.id);
        if (isAdminPin) onRefresh();
        flash(`"${doc.title}"을(를) 내 상단에 고정했습니다.`);
      } else if (target === 'shelf') {
        if (isUserPin) onToggleUserPin(doc.id);
        if (!onShelf || isAdminPin || isUserPin) {
          onBatchLoadToShelf([doc.id], false);
        }
        if (isAdminPin) onRefresh();
        flash(`"${doc.title}"을(를) 작업대에 불러왔습니다.`);
      } else {
        // archive (remove from shelf)
        if (isUserPin) onToggleUserPin(doc.id);
        if (onShelf && !isAdminPin && !isUserPin) {
          onToggleShelfLoad(doc.id);
        }
        if (isAdminPin) onRefresh();
        flash(`"${doc.title}"을(를) 서고 보관 상태로 전환했습니다.`);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : '상태 변경 실패');
    } finally {
      setBusyDocId('');
    }
  };

  // ---- Top Toolbar Unified Update & Delete ----
  const handleTopBatchUpdateClick = () => {
    if (!isAdmin || selectedDocs.length === 0) return;
    if (selectedDocs.length === 1) {
      onEditDocument(selectedDocs[0]);
      return;
    }
    setBatchCategory('');
    setBatchPriority('');
    setBatchFolderMove('__keep__');
    setBatchFiles([]);
    setBatchCleanUnderscore(false);
    setBatchStripSuffixes(false);
    setBatchTitlePrefix('');
    setBatchFindText('');
    setBatchReplaceText('');
    setBatchProgressMsg('');
    setShowBatchUpdateModal(true);
  };

  const hasTitleCleanRule =
    batchCleanUnderscore ||
    batchStripSuffixes ||
    Boolean(batchTitlePrefix.trim()) ||
    Boolean(batchFindText);

  const titleCleanPreviews = useMemo(() => {
    if (!hasTitleCleanRule) return [];
    return selectedDocs.map((d) => ({
      id: d.id,
      before: d.title,
      after: cleanTitleText(d.title, {
        replaceUnderscore: batchCleanUnderscore,
        stripSuffixes: batchStripSuffixes,
        findText: batchFindText,
        replaceText: batchReplaceText,
        prefix: batchTitlePrefix,
      }),
    }));
  }, [
    hasTitleCleanRule,
    selectedDocs,
    batchCleanUnderscore,
    batchStripSuffixes,
    batchFindText,
    batchReplaceText,
    batchTitlePrefix,
  ]);

  const handleTopBatchDeleteClick = () => {
    if (!isAdmin || selectedDocs.length === 0) return;
    onBatchDeleteDocuments(selectedDocs, () => {
      setCheckedDocIds(new Set());
    });
  };

  const handleRunBatchUpdate = async () => {
    if (!isAdmin || selectedDocs.length === 0 || batchBusy) return;
    setBatchBusy(true);
    setErr('');
    try {
      const catTrim = batchCategory.trim();
      const prioTrim = batchPriority.trim();
      const prioNum = prioTrim !== '' ? Number(prioTrim) : undefined;

      // 1. Batch file replacement matched by original_filename or title stem
      if (batchFiles.length > 0) {
        const byOrig = new Map<string, DocumentItem>();
        const byStem = new Map<string, DocumentItem>();
        for (const d of selectedDocs) {
          byOrig.set((d.original_filename || '').toLowerCase(), d);
          byStem.set(d.title.toLowerCase(), d);
        }
        let replaced = 0;
        for (let i = 0; i < batchFiles.length; i++) {
          const f = batchFiles[i];
          const stem = f.name.replace(/\.[^.]+$/, '').toLowerCase();
          const target =
            byOrig.get(f.name.toLowerCase()) ||
            byStem.get(stem) ||
            (batchFiles.length === selectedDocs.length ? selectedDocs[i] : undefined);
          if (!target) continue;
          setBatchProgressMsg(`[${i + 1}/${batchFiles.length}] "${target.title}" 파일 교체 중...`);
          const { job_id } = await api.replaceDocument(target.id, f, {
            category: catTrim || undefined,
            priority: prioNum !== undefined && !Number.isNaN(prioNum) ? prioNum : undefined,
          });
          while (true) {
            await new Promise((r) => setTimeout(r, 700));
            const st = await api.getJob(job_id);
            if (st.status === 'done') {
              replaced += 1;
              break;
            }
            if (st.status === 'error' || st.status === 'cancelled' || st.status === 'interrupted') {
              throw new Error(st.error || `${target.title} 교체 중단(${st.status})`);
            }
          }
        }
        setBatchProgressMsg(`파일 ${replaced}건 교체 완료`);
      }

      // 2. Batch metadata & title cleaning update
      const titleMap = new Map<string, string>();
      if (hasTitleCleanRule) {
        for (const p of titleCleanPreviews) {
          if (p.after && p.after !== p.before) {
            titleMap.set(p.id, p.after);
          }
        }
      }
      if (catTrim || (prioNum !== undefined && !Number.isNaN(prioNum)) || titleMap.size > 0) {
        setBatchProgressMsg(`제목 · 메타데이터 ${selectedDocs.length}건 일괄 수정 중...`);
        for (const d of selectedDocs) {
          const newTitle = titleMap.get(d.id);
          if (!catTrim && (prioNum === undefined || Number.isNaN(prioNum)) && !newTitle) continue;
          await api.updateDocumentMeta(d.id, {
            title: newTitle || undefined,
            category: catTrim || undefined,
            priority: prioNum !== undefined && !Number.isNaN(prioNum) ? prioNum : undefined,
          });
        }
      }

      // 3. Batch folder move
      if (batchFolderMove !== '__keep__') {
        await api.moveDocuments(
          notebookId,
          selectedDocs.map((d) => d.id),
          batchFolderMove,
          false
        );
      }

      setShowBatchUpdateModal(false);
      setCheckedDocIds(new Set());
      await loadFolders();
      onRefresh();
      flash(`선택한 ${selectedDocs.length}건 일괄 업데이트를 완료했습니다.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '일괄 업데이트 실패');
    } finally {
      setBatchBusy(false);
      setBatchProgressMsg('');
    }
  };

  // ---- Folder CRUD & Reorder Handlers ----
  const handleCreateFolder = async (parentId: string) => {
    const name = newFolderName.trim();
    if (!name || !isAdmin) return;
    setErr('');
    try {
      const created = await api.createFolder(notebookId, {
        name,
        parent_id: parentId,
        recursive_include: true,
      });
      setNewFolderName('');
      setCreatingUnderId(null);
      if (parentId) {
        setCollapsedFolders((prev) => ({ ...prev, [parentId]: false }));
      }
      await loadFolders();
      setSelectedFolderId(created.id);
      flash(`폴더 "${created.name}"을(를) 만들었습니다.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '폴더 생성 실패');
    }
  };

  const handleRenameFolder = async (folderId: string) => {
    const name = renameText.trim();
    if (!name || !isAdmin) return;
    setErr('');
    try {
      await api.updateFolder(folderId, { name });
      setRenamingFolderId(null);
      await loadFolders();
      flash('폴더 이름을 변경했습니다.');
    } catch (e) {
      setErr(e instanceof Error ? e.message : '이름 변경 실패');
    }
  };

  const [deleteFolderTarget, setDeleteFolderTarget] = useState<LibraryFolder | null>(null);

  const handleDeleteFolder = (f: LibraryFolder) => {
    if (!isAdmin) return;
    setDeleteFolderTarget(f);
  };

  const confirmDeleteFolder = async () => {
    if (!deleteFolderTarget) return;
    const f = deleteFolderTarget;
    setDeleteFolderTarget(null);
    setErr('');
    try {
      await api.deleteFolder(f.id, 'move_to_parent');
      if (selectedFolderId === f.id) {
        setSelectedFolderId(f.parent_id || '__all__');
      }
      await loadFolders();
      onRefresh();
      flash(`"${f.name}" 폴더를 삭제했습니다.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '폴더 삭제 실패');
    }
  };

  const handleMoveFolderStep = async (f: LibraryFolder, dir: -1 | 1) => {
    if (!isAdmin) return;
    const siblings = folders.filter((x) => x.parent_id === f.parent_id);
    const idx = siblings.findIndex((x) => x.id === f.id);
    const targetIdx = idx + dir;
    if (idx < 0 || targetIdx < 0 || targetIdx >= siblings.length) return;
    const next = [...siblings];
    const [item] = next.splice(idx, 1);
    next.splice(targetIdx, 0, item);
    try {
      const updated = await api.reorderFolders(
        notebookId,
        f.parent_id,
        next.map((x) => x.id)
      );
      setFolders(updated);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '폴더 순서 변경 실패');
    }
  };

  const handleSaveRules = async (): Promise<boolean> => {
    if (!selectedFolder || !isAdmin) return false;
    setSavingRules(true);
    setErr('');
    try {
      const prioTrim = ruleDraft.default_priority.trim();
      const prioVal = prioTrim !== '' ? Number(prioTrim) : null;
      await api.updateFolder(selectedFolder.id, {
        recursive_include: ruleDraft.recursive_include,
        inherit_rules: ruleDraft.inherit_rules,
        default_category: ruleDraft.default_category.trim(),
        default_priority: prioVal !== null && !Number.isNaN(prioVal) ? prioVal : null,
        clear_default_priority: prioTrim === '',
        auto_pin:
          ruleDraft.auto_pin === 'true' ? true : ruleDraft.auto_pin === 'false' ? false : null,
        clear_auto_pin: ruleDraft.auto_pin === 'none',
        exclude_patterns: ruleDraft.exclude_patterns.trim(),
        max_depth: ruleDraft.max_depth,
      });
      await loadFolders();
      flash('폴더 재귀 설정을 저장했습니다.');
      return true;
    } catch (e) {
      setErr(e instanceof Error ? e.message : '폴더 설정 저장 실패');
      return false;
    } finally {
      setSavingRules(false);
    }
  };

  const handleApplyRulesRecursive = async () => {
    if (!selectedFolder || !isAdmin) return;
    setSavingRules(true);
    setErr('');
    try {
      const saved = await handleSaveRules();
      if (!saved) return;
      const res = await api.applyFolderRulesRecursive(
        selectedFolder.id,
        ruleDraft.recursive_include,
        ruleDraft.max_depth
      );
      await loadFolders();
      onRefresh();
      flash(
        `재귀 규칙 일괄 적용 완료: 하위 폴더 ${res.folders_updated}개, 문서 ${res.docs_updated}건 갱신`
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : '재귀 규칙 적용 실패');
    } finally {
      setSavingRules(false);
    }
  };

  // ---- Document Move & Reorder Handlers ----
  const handleMoveDocsToFolder = async (docIds: string[], targetFolderId: string) => {
    if (!isAdmin || !docIds.length) return;
    setErr('');
    const cleanTarget =
      targetFolderId === '__all__' || targetFolderId === '__unfiled__' ? '' : targetFolderId;
    try {
      const res = await api.moveDocuments(notebookId, docIds, cleanTarget, true);
      setCheckedDocIds(new Set());
      await loadFolders();
      onRefresh();
      const destName = cleanTarget ? folderMap.get(cleanTarget)?.name || '폴더' : '미분류';
      flash(`자료 ${res.moved}건을 "${destName}"(으)로 이동했습니다.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '폴더 이동 실패');
    }
  };

  const persistVisibleOrder = async (newVisibleList: DocumentItem[]) => {
    if (reordering) return;
    setReordering(true);
    const visibleIds = new Set(newVisibleList.map((d) => d.id));
    const fullSorted = [...documents].sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0));
    let vCursor = 0;
    const mergedIds = fullSorted.map((d) => {
      if (visibleIds.has(d.id)) {
        const replacement = newVisibleList[vCursor++];
        return replacement ? replacement.id : d.id;
      }
      return d.id;
    });
    try {
      await api.reorderDocuments(notebookId, mergedIds);
      if (sortBy !== 'manual') setSortBy('manual');
      onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : '자료 순서 저장 실패');
    } finally {
      setReordering(false);
    }
  };

  const handleMoveDocStep = async (docId: string, dir: -1 | 1) => {
    if (!isAdmin) return;
    const idx = filtered.findIndex((d) => d.id === docId);
    const targetIdx = idx + dir;
    if (idx < 0 || targetIdx < 0 || targetIdx >= filtered.length) return;
    const next = [...filtered];
    const [item] = next.splice(idx, 1);
    next.splice(targetIdx, 0, item);
    await persistVisibleOrder(next);
  };

  const handleDropOnDoc = async (targetDocId: string, place: 'before' | 'after') => {
    if (!isAdmin || !dragDocId) return;
    const movingIdSet =
      checkedDocIds.has(dragDocId) && checkedDocIds.size > 1
        ? new Set(checkedDocIds)
        : new Set([dragDocId]);

    setDragDocId(null);
    setDropTargetDoc(null);
    autoScrollPointerYRef.current = null;
    autoScrollTargetRef.current = null;

    if (movingIdSet.has(targetDocId)) return;

    const movingItems = filtered.filter((d) => movingIdSet.has(d.id));
    if (movingItems.length === 0) return;

    const remaining = filtered.filter((d) => !movingIdSet.has(d.id));
    const targetIdx = remaining.findIndex((d) => d.id === targetDocId);
    if (targetIdx < 0) return;

    const insertAt = place === 'after' ? targetIdx + 1 : targetIdx;
    const next = [...remaining];
    next.splice(insertAt, 0, ...movingItems);
    await persistVisibleOrder(next);
    flash(
      movingItems.length > 1
        ? `선택한 ${movingItems.length}권의 순서를 이동했습니다.`
        : '자료 순서를 변경했습니다.'
    );
  };

  const handleMoveSelectedBlock = async (
    action: 'top' | 'up' | 'down' | 'bottom' | { rank: number }
  ) => {
    if (!isAdmin || checkedDocIds.size === 0 || reordering) return;
    const selVisible = filtered.filter((d) => checkedDocIds.has(d.id));
    if (selVisible.length === 0) return;

    const selSet = new Set(selVisible.map((d) => d.id));
    let next: DocumentItem[];

    if (action === 'top') {
      next = [...selVisible, ...filtered.filter((d) => !selSet.has(d.id))];
    } else if (action === 'bottom') {
      next = [...filtered.filter((d) => !selSet.has(d.id)), ...selVisible];
    } else if (action === 'up') {
      next = [...filtered];
      for (let i = 1; i < next.length; i++) {
        if (selSet.has(next[i].id) && !selSet.has(next[i - 1].id)) {
          [next[i - 1], next[i]] = [next[i], next[i - 1]];
        }
      }
    } else if (action === 'down') {
      next = [...filtered];
      for (let i = next.length - 2; i >= 0; i--) {
        if (selSet.has(next[i].id) && !selSet.has(next[i + 1].id)) {
          [next[i], next[i + 1]] = [next[i + 1], next[i]];
        }
      }
    } else {
      const remaining = filtered.filter((d) => !selSet.has(d.id));
      const clampedIdx = Math.max(0, Math.min(remaining.length, action.rank - 1));
      next = [...remaining];
      next.splice(clampedIdx, 0, ...selVisible);
    }

    await persistVisibleOrder(next);
    flash(`선택한 ${selVisible.length}권의 순서를 정리했습니다.`);
  };

  const handleLockCurrentSortAsManual = async () => {
    if (!isAdmin || filtered.length === 0) return;
    await persistVisibleOrder(filtered);
    setShowSortMenu(false);
    flash(`현재 "${SORT_LABELS[sortBy]}" 순서를 사용자 지정 순서로 저장했습니다.`);
  };

  const handleInlineRenameDoc = async (docId: string) => {
    const trimmed = renameDocText.trim();
    if (!trimmed || !isAdmin) {
      setRenamingDocId(null);
      return;
    }
    try {
      await api.updateDocumentMeta(docId, { title: trimmed });
      setRenamingDocId(null);
      onRefresh();
      flash('자료 제목을 변경했습니다.');
    } catch (e) {
      setErr(e instanceof Error ? e.message : '제목 변경 실패');
    }
  };

  const handleQuickGroupIntoFolder = async () => {
    const name = quickGroupName.trim();
    if (!name || !isAdmin || checkedDocIds.size === 0) return;
    setErr('');
    try {
      const parentId = selectedFolder ? selectedFolder.id : '';
      const created = await api.createFolder(notebookId, {
        name,
        parent_id: parentId,
        recursive_include: true,
      });
      await api.moveDocuments(notebookId, Array.from(checkedDocIds), created.id, true);
      setQuickGroupName('');
      setQuickGroupOpen(false);
      setCheckedDocIds(new Set());
      if (parentId) {
        setCollapsedFolders((prev) => ({ ...prev, [parentId]: false }));
      }
      await loadFolders();
      onRefresh();
      setSelectedFolderId(created.id);
      flash(`새 폴더 "${created.name}"을(를) 만들고 선택한 자료를 묶었습니다.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '새 폴더 묶기 실패');
    }
  };

  const handleDropOnFolder = async (targetFolderId: string) => {
    setDropTargetFolderId(null);
    if (!isAdmin) return;
    const cleanTarget =
      targetFolderId === '__all__' || targetFolderId === '__unfiled__' ? '' : targetFolderId;

    if (dragFolderId) {
      const movingId = dragFolderId;
      setDragFolderId(null);
      if (movingId === cleanTarget) return;
      try {
        await api.updateFolder(movingId, { parent_id: cleanTarget });
        await loadFolders();
        flash('폴더 위치를 이동했습니다.');
      } catch (e) {
        setErr(e instanceof Error ? e.message : '폴더 이동 실패');
      }
      return;
    }

    if (dragDocId) {
      const ids = checkedDocIds.has(dragDocId) ? Array.from(checkedDocIds) : [dragDocId];
      setDragDocId(null);
      await handleMoveDocsToFolder(ids, cleanTarget);
    }
  };

  // ---- Upload Single/Multiple Files & Recursive PC Folder ----
  const pollJob = async (jobId: string, onDone?: () => void) => {
    while (true) {
      await new Promise((r) => setTimeout(r, 850));
      const st = await api.getJob(jobId);
      setUploadState({ running: st.status === 'running', progress: st.progress, message: st.message });
      if (st.status === 'done') {
        await loadFolders();
        onRefresh();
        onDone?.();
        window.setTimeout(() => setUploadState({ running: false, progress: 0, message: '' }), 2200);
        break;
      }
      if (st.status === 'error' || st.status === 'cancelled' || st.status === 'interrupted') {
        setErr(st.error || `색인이 중단되었습니다 (${st.status}).`);
        setUploadState({ running: false, progress: 0, message: '' });
        break;
      }
    }
  };

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || !files.length || !isAdmin) return;
    setErr('');
    const targetFid = selectedFolder ? selectedFolder.id : '';
    setUploadState({
      running: true,
      progress: 8,
      message: `${files.length}개 파일 서고에 등록 중...`,
    });
    try {
      const { job_id } = await api.uploadDocuments(
        notebookId,
        Array.from(files),
        selectedFolder?.default_category || '일반 자료',
        selectedFolder?.default_priority ?? 50,
        targetFid
      );
      await pollJob(job_id);
    } catch (e) {
      setErr(e instanceof Error ? e.message : '업로드 실패');
      setUploadState({ running: false, progress: 0, message: '' });
    }
  };

  const handleUploadPcFolder = async (files: FileList | null) => {
    if (!files || !files.length || !isAdmin) return;
    setErr('');
    const fileArr = Array.from(files);
    const relPaths = fileArr.map(
      (f) => (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name
    );
    const targetFid = selectedFolder ? selectedFolder.id : '';
    setUploadState({
      running: true,
      progress: 6,
      message: `PC 폴더 스캔 중 (${fileArr.length}개 항목 확인)...`,
    });
    try {
      const res = await api.uploadFolderRecursive(notebookId, fileArr, relPaths, {
        baseFolderId: targetFid,
        createSubfolders: importCreateSubfolders,
        maxDepth: importMaxDepth,
        excludePatterns: importExcludePatterns,
        category: selectedFolder?.default_category || '일반 자료',
        priority: selectedFolder?.default_priority ?? 50,
      });
      setShowFolderImportPanel(false);
      await pollJob(res.job_id);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'PC 폴더 가져오기 실패');
      setUploadState({ running: false, progress: 0, message: '' });
    }
  };

  const toggleDocCheck = (docId: string, idx?: number, shiftKey = false) => {
    setCheckedDocIds((prev) => {
      const next = new Set(prev);
      if (
        shiftKey &&
        typeof idx === 'number' &&
        lastCheckedIdxRef.current !== null &&
        lastCheckedIdxRef.current >= 0 &&
        lastCheckedIdxRef.current < filtered.length
      ) {
        const start = Math.min(lastCheckedIdxRef.current, idx);
        const end = Math.max(lastCheckedIdxRef.current, idx);
        const shouldSelect = !prev.has(docId);
        for (let i = start; i <= end; i++) {
          const id = filtered[i]?.id;
          if (!id) continue;
          if (shouldSelect) next.add(id);
          else next.delete(id);
        }
      } else {
        if (next.has(docId)) next.delete(docId);
        else next.add(docId);
      }
      if (typeof idx === 'number') {
        lastCheckedIdxRef.current = idx;
      }
      return next;
    });
  };

  const allVisibleChecked =
    filtered.length > 0 && filtered.every((d) => checkedDocIds.has(d.id));

  return (
    <div className="flex min-h-0 flex-1 flex-col md:flex-row">
      {/* Hidden File Inputs */}
      {isAdmin && (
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
          <input
            ref={folderInputRef}
            type="file"
            multiple
            webkitdirectory=""
            className="hidden"
            onChange={(e) => {
              void handleUploadPcFolder(e.target.files);
              e.target.value = '';
            }}
          />
        </>
      )}

      {/* ================= LEFT RAIL: NOTION FOLDER TREE ================= */}
      <aside className="flex max-h-56 shrink-0 flex-col border-b border-lx-border bg-lx-subtle md:max-h-none md:w-[244px] md:border-r md:border-b-0">
        <div className="flex items-center justify-between border-b border-lx-border px-3 py-2.5">
          <span className="text-[11.5px] font-bold tracking-wide text-lx-muted">폴더 구조</span>
          {isAdmin && (
            <button
              type="button"
              onClick={() => {
                setCreatingUnderId('');
                setNewFolderName('');
              }}
              title="새 폴더 추가"
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] font-semibold text-lx-ink-2 transition hover:bg-lx-hover"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              <span>새 폴더</span>
            </button>
          )}
        </div>

        <div
          ref={folderScrollRef}
          onDragOver={(e) => {
            if (!dragDocId && !dragFolderId) return;
            autoScrollPointerYRef.current = e.clientY;
            autoScrollTargetRef.current = 'folder';
          }}
          className="settings-scroll flex-1 space-y-0.5 overflow-y-auto p-2 text-[12.5px]"
        >
          <button
            type="button"
            onClick={() => setSelectedFolderId('__all__')}
            onDragOver={(e) => {
              if (!isAdmin) return;
              e.preventDefault();
              setDropTargetFolderId('__all__');
            }}
            onDragLeave={() => setDropTargetFolderId(null)}
            onDrop={(e) => {
              e.preventDefault();
              void handleDropOnFolder('__all__');
            }}
            className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left transition ${
              dropTargetFolderId === '__all__'
                ? 'bg-lx-accent-soft ring-1 ring-[var(--lx-accent-border)] text-lx-accent'
                : selectedFolderId === '__all__'
                  ? 'bg-lx-accent-soft font-semibold text-lx-accent ring-1 ring-[var(--lx-accent-border)]'
                  : 'text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink'
            }`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <Layers className={`h-3.5 w-3.5 shrink-0 ${selectedFolderId === '__all__' ? 'text-lx-accent' : 'text-lx-muted'}`} />
              <span className="truncate">전체 서고</span>
            </span>
            <span className={`font-mono text-[11.5px] tabular-nums-safe ${selectedFolderId === '__all__' ? 'text-lx-accent' : 'text-lx-muted'}`}>{documents.length}</span>
          </button>

          <button
            type="button"
            onClick={() => setSelectedFolderId('__unfiled__')}
            onDragOver={(e) => {
              if (!isAdmin) return;
              e.preventDefault();
              setDropTargetFolderId('__unfiled__');
            }}
            onDragLeave={() => setDropTargetFolderId(null)}
            onDrop={(e) => {
              e.preventDefault();
              void handleDropOnFolder('__unfiled__');
            }}
            className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left transition ${
              dropTargetFolderId === '__unfiled__'
                ? 'bg-lx-pill ring-1 ring-lx-ink'
                : selectedFolderId === '__unfiled__'
                  ? 'bg-lx-pill font-semibold text-lx-ink'
                  : 'text-lx-ink-2 hover:bg-lx-hover'
            }`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <FileText className="h-3.5 w-3.5 shrink-0 text-lx-faint" />
              <span className="truncate">미분류</span>
            </span>
            <span className="text-[11.5px] text-lx-muted">{unfiledCount}</span>
          </button>

          <div className="my-1.5 border-t border-lx-border" />

          {creatingUnderId === '' && isAdmin && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleCreateFolder('');
              }}
              className="flex items-center gap-1 rounded-md border border-lx-border bg-white px-2 py-1"
            >
              <input
                type="text"
                autoFocus
                value={newFolderName}
                onChange={(e) => setNewFolderName(e.target.value)}
                placeholder="새 폴더 이름..."
                className="min-w-0 flex-1 bg-transparent text-[12px] text-lx-ink lx-focus-ring"
              />
              <button
                type="submit"
                className="rounded px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                추가
              </button>
              <button
                type="button"
                onClick={() => setCreatingUnderId(null)}
                className="rounded p-0.5 text-lx-muted hover:bg-lx-hover"
              >
                <X className="h-3 w-3" />
              </button>
            </form>
          )}

          {foldersLoading && folders.length === 0 ? (
            <div className="px-2 py-4 text-center text-[11.5px] text-lx-faint">폴더 불러오는 중...</div>
          ) : visibleFolders.length === 0 ? (
            <div className="rounded-md border border-dashed border-lx-border px-3 py-4 text-center text-[11.5px] leading-relaxed text-lx-muted">
              아직 만든 폴더가 없습니다.
              <br />
              위 <strong>새 폴더</strong>로 분류를 시작해 보세요.
            </div>
          ) : (
            visibleFolders.map((f) => {
              const isSelected = selectedFolderId === f.id;
              const isCollapsed = Boolean(collapsedFolders[f.id]);
              const isDrop = dropTargetFolderId === f.id;
              const siblings = folders.filter((x) => x.parent_id === f.parent_id);
              const sibIdx = siblings.findIndex((x) => x.id === f.id);

              return (
                <div key={f.id}>
                  <div
                    draggable={isAdmin}
                    onDragStart={() => {
                      if (!isAdmin) return;
                      setDragFolderId(f.id);
                      setDragDocId(null);
                    }}
                    onDragEnd={() => {
                      setDragFolderId(null);
                      setDropTargetFolderId(null);
                    }}
                    onDragOver={(e) => {
                      if (!isAdmin) return;
                      e.preventDefault();
                      setDropTargetFolderId(f.id);
                    }}
                    onDragLeave={() => setDropTargetFolderId(null)}
                    onDrop={(e) => {
                      e.preventDefault();
                      void handleDropOnFolder(f.id);
                    }}
                    style={{ paddingLeft: `${8 + Math.min(f.depth, 5) * 14}px` }}
                    className={`group flex items-center gap-1 rounded-md py-1.5 pr-1.5 transition ${
                      isDrop
                        ? 'bg-lx-pill ring-1 ring-lx-ink'
                        : isSelected
                          ? 'bg-lx-pill font-semibold text-lx-ink'
                          : 'text-lx-ink-2 hover:bg-lx-hover'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setCollapsedFolders((prev) => ({ ...prev, [f.id]: !prev[f.id] }));
                      }}
                      className={`flex h-4 w-4 shrink-0 items-center justify-center rounded text-lx-muted hover:bg-black/[0.06] ${
                        f.child_count === 0 ? 'invisible' : ''
                      }`}
                    >
                      {isCollapsed ? <ChevronRight className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                    </button>

                    {renamingFolderId === f.id ? (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          void handleRenameFolder(f.id);
                        }}
                        className="flex min-w-0 flex-1 items-center gap-1"
                      >
                        <input
                          type="text"
                          autoFocus
                          value={renameText}
                          onChange={(e) => setRenameText(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Escape') {
                              e.stopPropagation();
                              setRenamingFolderId(null);
                            } else if (e.key === 'Enter' && (e.nativeEvent.isComposing || e.keyCode === 229)) {
                              e.preventDefault();
                            }
                          }}
                          className="min-w-0 flex-1 rounded border border-lx-ink bg-lx-surface px-1.5 py-0.5 text-[12px] lx-focus-ring"
                        />
                        <button type="submit" className="text-[11.5px] font-semibold text-lx-ink">
                          저장
                        </button>
                      </form>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setSelectedFolderId(f.id)}
                        className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                      >
                        {isSelected ? (
                          <FolderOpen className="h-3.5 w-3.5 shrink-0 text-lx-ink" />
                        ) : (
                          <Folder className="h-3.5 w-3.5 shrink-0 text-lx-muted" />
                        )}
                        <span className="truncate">{f.name}</span>
                      </button>
                    )}

                    <span className="shrink-0 text-[11.5px] text-lx-muted group-hover:hidden">
                      {f.recursive_doc_count !== f.direct_doc_count
                        ? `${f.direct_doc_count}/${f.recursive_doc_count}`
                        : f.direct_doc_count}
                    </span>

                    {isAdmin && renamingFolderId !== f.id && (
                      <div className="mac-hover-reveal flex shrink-0 items-center gap-0.5">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setCreatingUnderId(f.id);
                            setNewFolderName('');
                            setCollapsedFolders((prev) => ({ ...prev, [f.id]: false }));
                          }}
                          title="하위 폴더 추가"
                          className="rounded p-0.5 text-lx-ink-2 hover:bg-black/[0.08]"
                        >
                          <Plus className="h-3 w-3" />
                        </button>
                        {sibIdx > 0 && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleMoveFolderStep(f, -1);
                            }}
                            title="위로 이동"
                            className="rounded p-0.5 text-lx-ink-2 hover:bg-black/[0.08]"
                          >
                            <ArrowUp className="h-3 w-3" />
                          </button>
                        )}
                        {sibIdx < siblings.length - 1 && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleMoveFolderStep(f, 1);
                            }}
                            title="아래로 이동"
                            className="rounded p-0.5 text-lx-ink-2 hover:bg-black/[0.08]"
                          >
                            <ArrowDown className="h-3 w-3" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setRenamingFolderId(f.id);
                            setRenameText(f.name);
                          }}
                          title="이름 변경"
                          className="rounded p-0.5 text-lx-ink-2 hover:bg-black/[0.08]"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleDeleteFolder(f);
                          }}
                          title="폴더 삭제"
                          className="rounded p-0.5 text-lx-muted hover:bg-red-50 hover:text-red-600"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    )}
                  </div>

                  {creatingUnderId === f.id && isAdmin && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        void handleCreateFolder(f.id);
                      }}
                      style={{ marginLeft: `${22 + Math.min(f.depth, 4) * 14}px` }}
                      className="mt-1 mr-1 flex items-center gap-1 rounded-md border border-lx-border bg-white px-2 py-1"
                    >
                      <input
                        type="text"
                        autoFocus
                        value={newFolderName}
                        onChange={(e) => setNewFolderName(e.target.value)}
                        placeholder={`${f.name} 하위 폴더...`}
                        className="min-w-0 flex-1 bg-transparent text-[11.5px] text-lx-ink lx-focus-ring"
                      />
                      <button
                        type="submit"
                        className="rounded px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                      >
                        추가
                      </button>
                      <button
                        type="button"
                        onClick={() => setCreatingUnderId(null)}
                        className="rounded p-0.5 text-lx-muted"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </form>
                  )}
                </div>
              );
            })
          )}
        </div>

        {isAdmin && (
          <div className="border-t border-lx-border px-3 py-2 text-[11.5px] leading-relaxed text-lx-muted">
            항목을 끌어다 놓아 폴더 이동 · 순서 변경
          </div>
        )}
      </aside>

      {/* ================= RIGHT PANE: QUIET ICON TOOLBAR + CLEAN LIST ================= */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-white">
        {/* Compact Icon-Only Header & Search Bar */}
        <div className="shrink-0 space-y-2 border-b border-lx-border px-4 py-3">
          {/* Row 1: Breadcrumb + Icon-only Action Cluster */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate text-[13.5px] font-bold text-lx-ink">
                {selectedFolderId === '__all__'
                  ? '전체 서고'
                  : selectedFolderId === '__unfiled__'
                    ? '미분류 자료'
                    : selectedFolder?.path || '폴더'}
              </span>
              <span className="rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                {filtered.length}
              </span>
            </div>

            {/* Unified Icon-Only Toolbar */}
            <div className="flex flex-wrap items-center gap-1">
              {selectedFolder && (
                <>
                  <IconTipBtn
                    tip={`하위 폴더 포함(재귀): ${recursiveView ? '켜짐' : '꺼짐'}`}
                    active={recursiveView}
                    onClick={() => setRecursiveView((v) => !v)}
                  >
                    <GitBranch className="h-3.5 w-3.5" />
                  </IconTipBtn>
                  {isAdmin && (
                    <IconTipBtn
                      tip="폴더 재귀 · 규칙 설정"
                      active={showRulePanel}
                      onClick={() => setShowRulePanel((v) => !v)}
                    >
                      <Settings2 className="h-3.5 w-3.5" />
                    </IconTipBtn>
                  )}
                  <span className="mx-0.5 h-4 w-px bg-lx-pill" />
                </>
              )}

              {/* Sort Icon Button + Compact Popover */}
              <div className="relative" data-sort-menu="true" onClick={(e) => e.stopPropagation()}>
                <IconTipBtn
                  tip={`정렬: ${SORT_LABELS[sortBy]}`}
                  active={showSortMenu}
                  hideTip={showSortMenu}
                  onClick={() => {
                    setShowSortMenu((v) => !v);
                    setShowMdMenu(false);
                  }}
                >
                  <ArrowUpDown className="h-3.5 w-3.5" />
                </IconTipBtn>
                {showSortMenu && (
                  <div className="absolute top-full right-0 z-50 mt-1.5 w-52 rounded-lg border border-lx-border bg-lx-elevated p-1 shadow-xl">
                    {(['manual', 'priority', 'recent', 'title'] as SortMode[]).map((mode) => (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => {
                          setSortBy(mode);
                          setShowSortMenu(false);
                        }}
                        className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-[12px] transition ${
                          sortBy === mode
                            ? 'bg-lx-subtle font-semibold text-lx-ink'
                            : 'text-lx-ink-2 hover:bg-lx-hover'
                        }`}
                      >
                        <span>{SORT_LABELS[mode]}</span>
                        {sortBy === mode && <Check className="h-3 w-3 text-lx-ink" />}
                      </button>
                    ))}
                    {isAdmin && sortBy !== 'manual' && filtered.length > 1 && (
                      <>
                        <div className="my-1 border-t border-lx-border" />
                        <button
                          type="button"
                          onClick={() => void handleLockCurrentSortAsManual()}
                          className="flex w-full items-center gap-1.5 rounded-md px-2.5 py-1.5 text-left text-[11.5px] font-semibold text-lx-accent hover:bg-lx-hover"
                        >
                          <ListOrdered className="h-3 w-3 shrink-0" />
                          <span>현재 정렬을 사용자 순서로 저장</span>
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>

              {/* Detail Line Show/Hide Toggle */}
              <IconTipBtn
                tip={showDetails ? '상세정보 숨기기' : '상세정보 보기 (분류·쪽수·중요도·파일명)'}
                active={showDetails}
                onClick={() => setShowDetails((v) => !v)}
              >
                <AlignLeft className="h-3.5 w-3.5" />
              </IconTipBtn>

              {/* Load Current List to Shelf */}
              <IconTipBtn
                tip={`현재 목록 작업대에 불러오기 (${filtered.length}권)`}
                disabled={filtered.length === 0}
                onClick={() => onBatchLoadToShelf(filtered.map((d) => d.id), false)}
              >
                <Layers className="h-3.5 w-3.5" />
              </IconTipBtn>

              {/* Keep Pinned Only */}
              <IconTipBtn
                tip="필수·고정 문서만 작업대에 남기기"
                onClick={() => onBatchLoadToShelf([], true)}
              >
                <BookmarkCheck className="h-3.5 w-3.5" />
              </IconTipBtn>

              {/* v12.0 Twin-Vault .md Bidirectional Sync */}
              {isAdmin && (
                <IconTipBtn
                  tip="Twin-Vault 양방향 .md ↔ FTS5 동기화"
                  disabled={twinSyncBusy}
                  onClick={async () => {
                    setTwinSyncBusy(true);
                    setErr('');
                    try {
                      const res = await api.syncTwinVault(notebookId);
                      onRefresh();
                      flash(
                        `Twin-Vault 동기화 완료: 신규 ${res.imported_docs}건 · 갱신 ${res.updated_docs}건` +
                          (res.conflicts.length ? ` · 충돌 ${res.conflicts.length}건` : '')
                      );
                    } catch (ex) {
                      setErr(ex instanceof Error ? ex.message : 'Twin-Vault 동기화 실패');
                    } finally {
                      setTwinSyncBusy(false);
                    }
                  }}
                >
                  {twinSyncBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                </IconTipBtn>
              )}

              {/* v12.0 Triple-Context Knowledge Graph */}
              <IconTipBtn
                tip="삼중 지식 그래프 (조문·성경·서식 연결망)"
                onClick={async () => {
                  setShowGraphModal(true);
                  setGraphLoading(true);
                  setGraphError('');
                  try {
                    const g = await api.getLibraryGraph(notebookId);
                    setGraphData(g);
                  } catch (e) {
                    setGraphData(null);
                    setGraphError(e instanceof Error ? e.message : '지식 그래프를 불러오지 못했습니다.');
                  } finally {
                    setGraphLoading(false);
                  }
                }}
              >
                <Network className="h-3.5 w-3.5" />
              </IconTipBtn>

              {/* Native PDF -> Markdown (.md) Archive & Converter Menu */}
              <div className="relative" data-md-menu="true">
                <input
                  ref={externalPdfMdRef}
                  type="file"
                  accept=".pdf"
                  className="hidden"
                  onChange={async (e) => {
                    const f = e.target.files?.[0];
                    e.target.value = '';
                    if (!f) return;
                    setMdBusy(true);
                    try {
                      const res = await api.convertPdfToMarkdown(f, true);
                      const blob = new Blob([res.markdown], { type: 'text/markdown;charset=utf-8' });
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement('a');
                      a.href = url;
                      a.download = res.file_name;
                      document.body.appendChild(a);
                      a.click();
                      a.remove();
                      window.setTimeout(() => URL.revokeObjectURL(url), 2000);
                      setShowMdMenu(false);
                      flash(
                        `${res.file_name} 변환 완료 (${res.page_count}쪽 · ${res.char_count.toLocaleString()}자)`
                      );
                    } catch (ex) {
                      setErr(ex instanceof Error ? ex.message : 'PDF → Markdown 변환 실패');
                    } finally {
                      setMdBusy(false);
                    }
                  }}
                />
                <IconTipBtn
                  tip="Markdown (.md.gz) · 초경량 저장 최적화"
                  hideTip={showMdMenu}
                  active={showMdMenu}
                  onClick={() => {
                    const next = !showMdMenu;
                    setShowMdMenu(next);
                    setShowSortMenu(false);
                    if (next) {
                      api
                        .getNotebookMarkdownStatus(notebookId)
                        .then((st) =>
                          setMdStatus({
                            total_docs: st.total_docs,
                            converted_count: st.converted_count,
                            total_bytes: st.total_bytes,
                          })
                        )
                        .catch(() => {});
                      api
                        .getStorageAudit()
                        .then((au) => setStorageAudit(au))
                        .catch(() => {});
                    }
                  }}
                >
                  {mdBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileCode2 className="h-3.5 w-3.5" />}
                </IconTipBtn>
                {showMdMenu && (
                  <div className="absolute top-full right-0 z-50 mt-1.5 w-72 rounded-xl border border-lx-border bg-lx-elevated p-2.5 text-lx-ink shadow-xl">
                    <div className="mb-1.5 flex items-center justify-between border-b border-lx-border px-1.5 pb-1.5">
                      <span className="text-[11.5px] font-semibold">Markdown (.md.gz) · 초경량 저장</span>
                      {mdStatus && (
                        <span className="font-mono text-[11.5px] text-lx-accent tabular-nums-safe">
                          {mdStatus.converted_count}/{mdStatus.total_docs}권
                        </span>
                      )}
                    </div>
                    {mdStatus && (
                      <p className="mb-2 px-1.5 text-[11.5px] leading-snug text-lx-muted">
                        로컬 markdown/ 압축 저장 · {(mdStatus.total_bytes / 1024).toFixed(1)} KB
                      </p>
                    )}
                    <div className="space-y-1">
                      {isAdmin && (
                        <button
                          type="button"
                          disabled={mdBusy}
                          onClick={async () => {
                            setMdBusy(true);
                            try {
                              const r = await api.convertAllNotebookMarkdown(notebookId, { force: false });
                              const [st, au] = await Promise.all([
                                api.getNotebookMarkdownStatus(notebookId),
                                api.getStorageAudit(),
                              ]);
                              setMdStatus({
                                total_docs: st.total_docs,
                                converted_count: st.converted_count,
                                total_bytes: st.total_bytes,
                              });
                              setStorageAudit(au);
                              flash(
                                `Markdown 일괄 변환 완료: 신규 ${r.converted}권 · 유지 ${r.skipped}권` +
                                  (r.failed ? ` · 실패 ${r.failed}권` : '')
                              );
                            } catch (ex) {
                              setErr(ex instanceof Error ? ex.message : '일괄 변환 실패');
                            } finally {
                              setMdBusy(false);
                            }
                          }}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover disabled:opacity-45"
                        >
                          <RefreshCw className={`h-3.5 w-3.5 shrink-0 text-lx-accent ${mdBusy ? 'animate-spin' : ''}`} />
                          <span>전체 문서 .md.gz 일괄 변환·압축</span>
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={mdBusy}
                        onClick={() => {
                          setShowMdMenu(false);
                          void triggerTicketDownload(
                            `/api/notebooks/${encodeURIComponent(notebookId)}/markdown/export-zip`,
                            `${notebookId}_markdown.zip`
                          );
                        }}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover disabled:opacity-45"
                      >
                        <Download className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                        <span>전체 .md 묶음 다운로드 (.zip)</span>
                      </button>
                      <button
                        type="button"
                        disabled={mdBusy}
                        onClick={() => externalPdfMdRef.current?.click()}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover disabled:opacity-45"
                      >
                        <FileCode2 className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                        <span>외부 PDF → .md 즉시 변환</span>
                      </button>
                    </div>

                    {storageAudit && (
                      <div className="mt-2 border-t border-lx-border pt-2">
                        <div className="mb-1 flex items-center justify-between px-1.5 text-[11.5px]">
                          <span className="font-semibold text-lx-ink-2">저장공간 요약</span>
                          <span className="font-mono text-lx-muted tabular-nums-safe">
                            {(storageAudit.total_bytes / (1024 * 1024)).toFixed(1)} MB
                          </span>
                        </div>
                        <p className="mb-2 px-1.5 text-[11.5px] leading-snug text-lx-muted tabular-nums-safe">
                          DB {(storageAudit.db_bytes / (1024 * 1024)).toFixed(1)} MB · 서고 {(storageAudit.docs_active_bytes / (1024 * 1024)).toFixed(1)} MB · .md.gz {(storageAudit.markdown_bytes / (1024 * 1024)).toFixed(1)} MB
                          {storageAudit.reclaimable_safe_bytes > 1024 * 1024 && (
                            <span className="block font-medium text-lx-accent">
                              안전 절감 가능 약 {(storageAudit.reclaimable_safe_bytes / (1024 * 1024)).toFixed(1)} MB
                            </span>
                          )}
                        </p>
                        {isAdmin && (
                          <div className="space-y-1.5 px-1.5">
                            <label className="flex cursor-pointer items-center gap-2 text-[11.5px] text-lx-ink-2">
                              <input
                                type="checkbox"
                                checked={
                                  storageAudit.policy.compact_markdown_gzip &&
                                  storageAudit.policy.compact_pdf_streams &&
                                  storageAudit.policy.compact_images_webp
                                }
                                onChange={async (e) => {
                                  const on = e.target.checked;
                                  try {
                                    const res = await api.updateStoragePolicy({
                                      compact_markdown_gzip: on,
                                      compact_pdf_streams: on,
                                      compact_images_webp: on,
                                    });
                                    setStorageAudit((prev) => (prev ? { ...prev, policy: res.policy } : prev));
                                    flash(on ? '자동 초경량화(압축·WebP·.md.gz)를 켰습니다.' : '자동 초경량화를 껐습니다.');
                                  } catch (ex) {
                                    setErr(ex instanceof Error ? ex.message : '설정 변경 실패');
                                  }
                                }}
                                className="h-3.5 w-3.5 accent-[var(--lx-accent)]"
                              />
                              <span>입수 시 자동 초경량화 (.md.gz·WebP·PDF)</span>
                            </label>
                            <label className="flex cursor-pointer items-center gap-2 text-[11.5px] text-lx-ink-2">
                              <input
                                type="checkbox"
                                checked={storageAudit.policy.prune_original_after_index}
                                onChange={async (e) => {
                                  const on = e.target.checked;
                                  try {
                                    const res = await api.updateStoragePolicy({
                                      prune_original_after_index: on,
                                    });
                                    setStorageAudit((prev) => (prev ? { ...prev, policy: res.policy } : prev));
                                    flash(
                                      on
                                        ? '새 자료 색인 후 원본을 비우고 .md.gz만 보관합니다.'
                                        : '새 자료의 원본 파일을 계속 보관합니다.'
                                    );
                                  } catch (ex) {
                                    setErr(ex instanceof Error ? ex.message : '설정 변경 실패');
                                  }
                                }}
                                className="h-3.5 w-3.5 accent-[var(--lx-accent)]"
                              />
                              <span>색인 후 원본 비우기 (.md.gz만 보관)</span>
                            </label>
                            <button
                              type="button"
                              disabled={mdBusy}
                              onClick={async () => {
                                setMdBusy(true);
                                try {
                                  const res = await api.optimizeStorage({
                                    compact_pdfs: false,
                                    clean_exports_days: 7,
                                    compact_db: true,
                                  });
                                  const au = await api.getStorageAudit();
                                  setStorageAudit(au);
                                  const st = await api.getNotebookMarkdownStatus(notebookId);
                                  setMdStatus({
                                    total_docs: st.total_docs,
                                    converted_count: st.converted_count,
                                    total_bytes: st.total_bytes,
                                  });
                                  flash(
                                    `안전 최적화 완료: ${(res.saved_bytes / (1024 * 1024)).toFixed(2)} MB 절감`
                                  );
                                } catch (ex) {
                                  setErr(ex instanceof Error ? ex.message : '저장공간 최적화 실패');
                                } finally {
                                  setMdBusy(false);
                                }
                              }}
                              className="mt-1 flex w-full items-center justify-center gap-1.5 rounded-lg bg-lx-accent px-2.5 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink transition hover:opacity-90 disabled:opacity-45"
                            >
                              {mdBusy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Zap className="h-3 w-3" />}
                              <span>안전 일괄 최적화 실행</span>
                            </button>
                            <button
                              type="button"
                              disabled={mdBusy}
                              onClick={async () => {
                                setMdBusy(true);
                                try {
                                  const res = await api.optimizeStorage({
                                    compact_pdfs: true,
                                    clean_exports_days: 7,
                                    compact_db: false,
                                  });
                                  const au = await api.getStorageAudit();
                                  setStorageAudit(au);
                                  flash(
                                    `PDF 무손실 압축 완료: ${res.details.pdfs_compacted || 0}권 압축 · ${(res.saved_bytes / (1024 * 1024)).toFixed(2)} MB 절감`
                                  );
                                } catch (ex) {
                                  setErr(ex instanceof Error ? ex.message : 'PDF 압축 실패');
                                } finally {
                                  setMdBusy(false);
                                }
                              }}
                              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1.5 text-[11.5px] font-medium text-lx-ink-2 transition hover:bg-lx-hover disabled:opacity-45"
                            >
                              <RefreshCw className="h-3 w-3" />
                              <span>기존 PDF 무손실 압축</span>
                            </button>
                            {storageAudit.docs_active_bytes > 0 && (
                              <button
                                type="button"
                                disabled={mdBusy}
                                onClick={() => {
                                  setShowMdMenu(false);
                                  setPrunePinTarget({
                                    docCount: storageAudit.docs_active_count || 0,
                                    reclaimMb: storageAudit.docs_active_bytes / (1024 * 1024),
                                  });
                                }}
                                className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-lx-border px-2.5 py-1.5 text-[11.5px] font-medium text-lx-danger-ink transition hover:bg-lx-danger-bg disabled:opacity-45"
                              >
                                <Trash2 className="h-3 w-3" />
                                <span>
                                  원본 비우고 .md.gz만 보관 (약 {(storageAudit.docs_active_bytes / (1024 * 1024)).toFixed(0)} MB 절감)
                                </span>
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {isAdmin && (
                <>
                  <span className="mx-0.5 h-4 w-px bg-lx-pill" />

                  {/* Unified Batch Replace / Update Icon Button */}
                  <IconTipBtn
                    tip={
                      selectedDocs.length === 0
                        ? '파일 교체 · 일괄 수정 (먼저 자료를 체크 선택하세요)'
                        : selectedDocs.length === 1
                          ? `"${selectedDocs[0].title}" 파일 교체 · 정보 수정`
                          : `선택한 ${selectedDocs.length}권 파일 일괄 교체 · 메타 수정`
                    }
                    disabled={selectedDocs.length === 0}
                    badge={selectedDocs.length}
                    onClick={handleTopBatchUpdateClick}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                  </IconTipBtn>

                  {/* Unified Batch Delete Icon Button */}
                  <IconTipBtn
                    tip={
                      selectedDocs.length === 0
                        ? '선택 자료 일괄 삭제 (먼저 자료를 체크 선택하세요)'
                        : `선택한 ${selectedDocs.length}권 완전 삭제`
                    }
                    danger
                    disabled={selectedDocs.length === 0}
                    badge={selectedDocs.length}
                    onClick={handleTopBatchDeleteClick}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </IconTipBtn>

                  <span className="mx-0.5 h-4 w-px bg-lx-pill" />

                  {/* PC Recursive Folder Import Icon Button */}
                  <IconTipBtn
                    tip="PC 폴더 재귀 가져오기"
                    align="right"
                    active={showFolderImportPanel}
                    onClick={() => setShowFolderImportPanel((v) => !v)}
                  >
                    <FolderInput className="h-3.5 w-3.5" />
                  </IconTipBtn>

                  {/* Add File Icon Button */}
                  <IconTipBtn
                    tip="내 PC 파일 추가"
                    align="right"
                    primary
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Upload className="h-3.5 w-3.5" />
                  </IconTipBtn>
                </>
              )}
            </div>
          </div>

          {/* Collapsible Folder Recursive Logic Settings Panel */}
          {showRulePanel && selectedFolder && isAdmin && (
            <Suspense fallback={null}>
              <FolderRulePanel
                selectedFolder={selectedFolder}
                ruleDraft={ruleDraft}
                setRuleDraft={setRuleDraft}
                savingRules={savingRules}
                onSaveRules={() => void handleSaveRules()}
                onApplyRulesRecursive={() => void handleApplyRulesRecursive()}
                onClose={() => setShowRulePanel(false)}
              />
            </Suspense>
          )}

          {/* Collapsible PC Folder Recursive Import Drawer */}
          {showFolderImportPanel && isAdmin && (
            <div className="rounded-lg border border-lx-border bg-lx-surface p-3.5 text-[12px]">
              <div className="flex items-center justify-between">
                <div className="font-bold text-lx-ink">
                  PC 폴더 재귀 가져오기{' '}
                  <span className="font-normal text-lx-muted">
                    (대상: {selectedFolder ? selectedFolder.path : '최상위 루트'})
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowFolderImportPanel(false)}
                  className="rounded p-1 text-lx-muted hover:bg-lx-hover"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="mt-2.5 grid gap-2.5 sm:grid-cols-3">
                <label className="flex items-center gap-2 rounded-md border border-lx-border bg-white px-2.5 py-2 text-lx-ink-2">
                  <input
                    type="checkbox"
                    checked={importCreateSubfolders}
                    onChange={(e) => setImportCreateSubfolders(e.target.checked)}
                  />
                  <span>PC 하위 폴더 구조 자동 생성</span>
                </label>

                <label className="flex items-center justify-between gap-2 rounded-md border border-lx-border bg-white px-2.5 py-1.5 text-lx-ink-2">
                  <span>탐색 깊이</span>
                  <select
                    value={importMaxDepth}
                    onChange={(e) => setImportMaxDepth(Number(e.target.value) || 0)}
                    className="rounded border border-lx-border bg-lx-surface px-2 py-0.5 text-[11.5px]"
                  >
                    <option value={0}>무제한 (전체 하위)</option>
                    <option value={1}>1단계</option>
                    <option value={2}>2단계</option>
                    <option value={3}>3단계</option>
                    <option value={5}>5단계</option>
                  </select>
                </label>

                <input
                  type="text"
                  value={importExcludePatterns}
                  onChange={(e) => setImportExcludePatterns(e.target.value)}
                  placeholder="제외 폴더명 (예: 백업, 임시)"
                  className="rounded-md border border-lx-border bg-white px-2.5 py-1.5 text-[12px] text-lx-ink lx-focus-ring focus:border-lx-ink"
                />
              </div>
              <div className="mt-2.5 flex items-center justify-between gap-2">
                <span className="text-[11.5px] text-lx-muted">
                  PDF · DOCX · HWPX · XLSX · TXT · MD · ZIP 파일만 자동 선별해 색인합니다.
                </span>
                <button
                  type="button"
                  onClick={() => folderInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 rounded-md bg-lx-accent px-3 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90"
                >
                  <FolderInput className="h-3.5 w-3.5" />
                  <span>PC 폴더 선택하여 시작</span>
                </button>
              </div>
            </div>
          )}

          {/* Row 2: Clean Search + Categories + Select All */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[180px] flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-lx-faint" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="문서 제목, 폴더 경로, 파일명 검색..."
                className="w-full rounded-md border border-lx-border bg-lx-surface py-1.5 pr-3 pl-8 text-[12.5px] text-lx-ink lx-focus-ring focus:border-lx-ink focus:bg-white"
              />
            </div>

            {isAdmin && filtered.length > 0 && (
              <label className="chip-nowrap flex cursor-pointer items-center gap-1.5 rounded-md px-2 py-1 text-[11.5px] text-lx-muted hover:bg-lx-hover">
                <input
                  type="checkbox"
                  checked={allVisibleChecked}
                  onChange={(e) => {
                    if (e.target.checked) {
                      setCheckedDocIds(new Set(filtered.map((d) => d.id)));
                    } else {
                      setCheckedDocIds(new Set());
                    }
                  }}
                />
                <span>전체 선택</span>
              </label>
            )}
          </div>

          <div className="flex gap-1 overflow-x-auto pb-0.5">
            {categories.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setCategory(cat)}
                className={`chip-nowrap rounded-md px-2 py-0.5 text-[11.5px] font-semibold transition ${
                  category === cat
                    ? 'bg-lx-accent text-lx-accent-ink'
                    : 'bg-lx-pill text-lx-muted hover:text-lx-ink'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          {/* Upload Progress / Notice / Error */}
          {(uploadState.message || notice || err) && (
            <div className="space-y-1">
              {uploadState.message && (
                <div className="flex items-center gap-2 rounded-md border border-lx-border bg-lx-subtle px-3 py-1.5 text-[12px] text-lx-ink">
                  {uploadState.running && <Loader2 className="h-3.5 w-3.5 animate-spin text-lx-ink" />}
                  <span className="flex-1">{uploadState.message}</span>
                  <span className="font-semibold">{uploadState.progress}%</span>
                </div>
              )}
              {notice && (
                <div className="rounded-md border border-lx-border bg-lx-subtle px-3 py-1.5 text-[12px] font-medium text-lx-ink">
                  {notice}
                </div>
              )}
              {err && (
                <div className="rounded-md border border-red-200 bg-red-50 px-3 py-1.5 text-[12px] text-red-700">
                  {err}
                </div>
              )}
            </div>
          )}
        </div>

        {/* ================= ULTRA-CLEAN HOVER-REVEAL DOCUMENT LIST ================= */}
        <div
          ref={listScrollRef}
          onDragOver={(e) => {
            if (!dragDocId) return;
            e.preventDefault();
            autoScrollPointerYRef.current = e.clientY;
            autoScrollTargetRef.current = 'list';
          }}
          className="settings-scroll flex-1 overflow-y-auto px-3 py-2.5 sm:px-4"
        >
          {filtered.length === 0 ? (
            <div className="rounded-xl border border-dashed border-lx-border p-10 text-center">
              <p className="text-[12.5px] font-medium text-lx-muted">
                {documents.length === 0
                  ? '아직 서고에 설치된 PDF 자료가 없습니다.'
                  : '이 폴더(또는 검색 조건)에 해당하는 자료가 없습니다.'}
              </p>
              {documents.length === 0 && (
                <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
                  <button
                    type="button"
                    onClick={onOpenDownloadTab}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-md bg-lx-accent px-3.5 py-2 text-xs font-semibold text-lx-accent-ink hover:opacity-90"
                  >
                    <CloudDownload className="h-3.5 w-3.5" />
                    <span>서버에서 PDF 코드로 내려받기</span>
                  </button>
                  {isAdmin && (
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="chip-nowrap inline-flex items-center gap-1.5 rounded-md border border-lx-border bg-white px-3.5 py-2 text-xs font-semibold text-lx-ink hover:bg-lx-hover"
                    >
                      <Upload className="h-3.5 w-3.5" />
                      <span>내 PC 파일 직접 올리기</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="divide-y divide-[#f1f0ec]">
              {filtered.map((doc, idx) => {
                const status = getDocStatus(doc);
                const docFolder = doc.folder_id ? folderMap.get(doc.folder_id) : null;
                const dropPlace =
                  dropTargetDoc && dropTargetDoc.id === doc.id && dragDocId !== doc.id
                    ? dropTargetDoc.place
                    : null;
                const isMenuOpen = openStatusDocId === doc.id;
                const isChecked = checkedDocIds.has(doc.id);
                const isDraggingThis =
                  dragDocId === doc.id ||
                  (dragDocId !== null && checkedDocIds.has(dragDocId) && isChecked);

                const statusLabel =
                  status === 'admin_pin'
                    ? '필수'
                    : status === 'user_pin'
                      ? '고정'
                      : status === 'shelf'
                        ? '작업대'
                        : '불러오기';

                return (
                  <div
                    key={doc.id}
                    onDragOver={(e) => {
                      if (!isAdmin || !dragDocId) return;
                      e.preventDefault();
                      autoScrollPointerYRef.current = e.clientY;
                      autoScrollTargetRef.current = 'list';
                      const rect = e.currentTarget.getBoundingClientRect();
                      const place: 'before' | 'after' =
                        e.clientY < rect.top + rect.height / 2 ? 'before' : 'after';
                      setDropTargetDoc((prev) =>
                        prev && prev.id === doc.id && prev.place === place
                          ? prev
                          : { id: doc.id, place }
                      );
                    }}
                    onDragLeave={(e) => {
                      if (
                        dropTargetDoc?.id === doc.id &&
                        !e.currentTarget.contains(e.relatedTarget as Node | null)
                      ) {
                        setDropTargetDoc(null);
                      }
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      const rect = e.currentTarget.getBoundingClientRect();
                      const place: 'before' | 'after' =
                        e.clientY < rect.top + rect.height / 2 ? 'before' : 'after';
                      void handleDropOnDoc(doc.id, place);
                    }}
                    onMouseDown={(e) => {
                      if (!isAdmin || e.button !== 0 || renamingDocId === doc.id) return;
                      const target = e.target as HTMLElement;
                      if (
                        target.closest(
                          'button, input, select, textarea, [data-drag-handle="true"], [data-row-actions="true"]'
                        )
                      ) {
                        return;
                      }
                      if (e.shiftKey) return;
                      const mode: 'select' | 'deselect' = isChecked ? 'deselect' : 'select';
                      sweepSelectRef.current = {
                        active: true,
                        mode,
                        anchorIdx: idx,
                        baseChecked: new Set(checkedDocIds),
                        moved: false,
                      };
                      autoScrollPointerYRef.current = e.clientY;
                      autoScrollTargetRef.current = 'list';
                      setSweepActive(true);
                    }}
                    onMouseEnter={() => {
                      const sw = sweepSelectRef.current;
                      if (!sw || !sw.active) return;
                      if (idx !== sw.anchorIdx) sw.moved = true;
                      const start = Math.min(sw.anchorIdx, idx);
                      const end = Math.max(sw.anchorIdx, idx);
                      const next = new Set(sw.baseChecked);
                      for (let i = start; i <= end; i++) {
                        const id = filtered[i]?.id;
                        if (!id) continue;
                        if (sw.mode === 'select') next.add(id);
                        else next.delete(id);
                      }
                      lastCheckedIdxRef.current = idx;
                      setCheckedDocIds(next);
                    }}
                    onClick={(e) => {
                      if (!isAdmin || renamingDocId === doc.id) return;
                      if (suppressNextRowClickRef.current) {
                        suppressNextRowClickRef.current = false;
                        return;
                      }
                      toggleDocCheck(doc.id, idx, e.shiftKey);
                    }}
                    className={`${isMenuOpen ? '' : 'cv-auto '}group relative flex items-center justify-between gap-2 rounded-md px-2 py-2 transition ${
                      isAdmin ? 'cursor-pointer select-none' : ''
                    } ${
                      isDraggingThis
                        ? 'opacity-45'
                        : isChecked
                          ? 'bg-lx-pill/80'
                          : 'hover:bg-lx-hover'
                    }`}
                  >
                    {/* Precision Top / Bottom Drop Indicator Line */}
                    {dropPlace === 'before' && (
                      <div
                        aria-hidden="true"
                        className="pointer-events-none absolute inset-x-1 -top-[1px] z-20 flex items-center"
                      >
                        <span className="h-2 w-2 rounded-full bg-lx-ink" />
                        <span className="h-[2px] flex-1 bg-lx-ink" />
                      </div>
                    )}
                    {dropPlace === 'after' && (
                      <div
                        aria-hidden="true"
                        className="pointer-events-none absolute inset-x-1 -bottom-[1px] z-20 flex items-center"
                      >
                        <span className="h-2 w-2 rounded-full bg-lx-ink" />
                        <span className="h-[2px] flex-1 bg-lx-ink" />
                      </div>
                    )}

                    {/* Left: 6-Dot Drag Handle + Checkbox + (Rank when selecting/dragging) + Icon + Title */}
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      {isAdmin && (
                        <div className="flex shrink-0 items-center gap-1">
                          <span
                            data-drag-handle="true"
                            draggable
                            onClick={(e) => e.stopPropagation()}
                            onDragStart={(e) => {
                              e.stopPropagation();
                              setDragDocId(doc.id);
                              setDragFolderId(null);
                              e.dataTransfer.effectAllowed = 'move';
                              e.dataTransfer.setData('text/plain', doc.id);
                              const rowEl = e.currentTarget.closest('.group') as HTMLElement | null;
                              if (rowEl && e.dataTransfer.setDragImage) {
                                e.dataTransfer.setDragImage(rowEl, 24, 18);
                              }
                            }}
                            onDragEnd={() => {
                              setDragDocId(null);
                              setDropTargetDoc(null);
                              setDropTargetFolderId(null);
                              autoScrollPointerYRef.current = null;
                              autoScrollTargetRef.current = null;
                            }}
                            title={
                              checkedDocIds.has(doc.id) && checkedDocIds.size > 1
                                ? `선택한 ${checkedDocIds.size}권 한꺼번에 끌어 이동`
                                : '6점을 끌어 순서 변경 또는 폴더로 이동 (상·하단 자동 스크롤)'
                            }
                            className={`cursor-grab rounded py-0.5 text-lx-faint transition hover:bg-lx-hover hover:text-lx-ink active:cursor-grabbing ${
                              isChecked || dragDocId
                                ? 'opacity-100'
                                : 'mac-hover-reveal'
                            }`}
                          >
                            <GripVertical className="h-3.5 w-3.5" />
                          </span>
                          <input
                            type="checkbox"
                            checked={isChecked}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) =>
                              toggleDocCheck(
                                doc.id,
                                idx,
                                Boolean((e.nativeEvent as MouseEvent)?.shiftKey)
                              )
                            }
                            aria-label={`${doc.title} 선택`}
                          />
                          {(checkedDocIds.size > 0 || Boolean(dragDocId)) && (
                            <span className="w-5 text-right font-mono text-[11.5px] text-lx-faint">
                              {idx + 1}
                            </span>
                          )}
                        </div>
                      )}

                      <div
                        className={`flex h-6 w-6 shrink-0 items-center justify-center rounded ${
                          status !== 'archive'
                            ? 'border border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-accent'
                            : 'bg-lx-pill text-lx-muted'
                        }`}
                      >
                        {doc.file_type === 'xlsx' ? (
                          <FileSpreadsheet className="h-3.5 w-3.5" />
                        ) : (
                          <FileText className="h-3.5 w-3.5" />
                        )}
                      </div>

                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          {renamingDocId === doc.id ? (
                            <form
                              onClick={(e) => e.stopPropagation()}
                              onSubmit={(e) => {
                                e.preventDefault();
                                void handleInlineRenameDoc(doc.id);
                              }}
                              className="flex min-w-0 flex-1 items-center gap-1"
                            >
                              <input
                                type="text"
                                autoFocus
                                value={renameDocText}
                                onChange={(e) => setRenameDocText(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Escape') setRenamingDocId(null);
                                }}
                                onBlur={() => void handleInlineRenameDoc(doc.id)}
                                className="min-w-0 flex-1 rounded border border-lx-ink bg-white px-2 py-0.5 text-[13px] font-medium text-lx-ink lx-focus-ring"
                              />
                            </form>
                          ) : (
                            <span
                              onDoubleClick={(e) => {
                                if (!isAdmin) return;
                                e.stopPropagation();
                                setRenamingDocId(doc.id);
                                setRenameDocText(doc.title);
                              }}
                              title={isAdmin ? '더블클릭하여 제목 바로 수정' : doc.title}
                              className="truncate text-[13.5px] font-medium text-lx-ink"
                            >
                              {doc.title}
                            </span>
                          )}

                          {docFolder && (
                            <span className="chip-nowrap hidden items-center gap-0.5 rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-medium text-lx-muted sm:inline-flex">
                              <Folder className="h-2.5 w-2.5" />
                              {docFolder.path}
                            </span>
                          )}

                          {/* Quiet Resting Status Badge (only when active; hidden when hovering since unified control appears) */}
                          {status !== 'archive' && (
                            <span
                              className={`chip-nowrap inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11.5px] font-semibold transition ${
                                isMenuOpen ? 'opacity-0' : 'group-hover:opacity-0'
                              } ${
                                status === 'admin_pin'
                                  ? 'bg-lx-accent-soft text-lx-accent'
                                  : status === 'user_pin'
                                    ? 'bg-lx-pill text-lx-ink'
                                    : 'bg-lx-subtle text-lx-ink-2'
                              }`}
                            >
                              {status === 'admin_pin' && <ShieldCheck className="h-2.5 w-2.5" />}
                              {status === 'user_pin' && <Pin className="h-2.5 w-2.5" />}
                              <span>{statusLabel}</span>
                            </span>
                          )}
                        </div>

                        {/* Hidden-by-default Gray Metadata Line */}
                        {showDetails && (
                          <p className="mt-0.5 truncate text-[11.5px] text-lx-muted">
                            {doc.category} · {doc.page_count}쪽 · 중요도 {doc.priority} · {doc.original_filename}
                            {doc.tags && doc.tags.length > 0 ? ` · #${doc.tags.join(' #')}` : ''}
                          </p>
                        )}
                      </div>
                    </div>

                    {/* Right: Hover-Only Minimal Action Controls (Reorder + Unified Status + View) */}
                    <div
                      data-row-actions="true"
                      onClick={(e) => e.stopPropagation()}
                      className={`flex shrink-0 items-center gap-1 transition-opacity duration-100 ${
                        isMenuOpen
                          ? 'opacity-100'
                          : 'mac-hover-reveal'
                      }`}
                    >
                      {isAdmin && (
                        <div className="flex items-center gap-0.5">
                          <button
                            type="button"
                            disabled={reordering || idx === 0}
                            onClick={() => void handleMoveDocStep(doc.id, -1)}
                            title="위로 이동"
                            aria-label={`${doc.title} 위로 이동`}
                            className="rounded p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-25"
                          >
                            <ArrowUp className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            disabled={reordering || idx === filtered.length - 1}
                            onClick={() => void handleMoveDocStep(doc.id, 1)}
                            title="아래로 이동"
                            aria-label={`${doc.title} 아래로 이동`}
                            className="rounded p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink disabled:opacity-25"
                          >
                            <ArrowDown className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      )}

                      {/* Unified Status Control (필수 · 고정 · 불러오기 · 내리기 통합) */}
                      <div className="relative" data-status-menu="true" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          disabled={busyDocId === doc.id}
                          onClick={() => setOpenStatusDocId(isMenuOpen ? null : doc.id)}
                          title="작업대 배치 상태 변경 (불러오기 · 고정 · 필수)"
                          className={`chip-nowrap inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11.5px] font-semibold transition ${
                            status === 'admin_pin'
                              ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-accent'
                              : status === 'user_pin'
                                ? 'border-transparent bg-lx-accent text-lx-accent-ink'
                                : status === 'shelf'
                                  ? 'border-lx-border bg-lx-pill text-lx-ink'
                                  : 'border-lx-border bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover'
                          }`}
                        >
                          {status === 'admin_pin' && <ShieldCheck className="h-3 w-3" />}
                          {status === 'user_pin' && <Pin className="h-3 w-3" />}
                          {status === 'shelf' && <Layers className="h-3 w-3" />}
                          {status === 'archive' && <Plus className="h-3 w-3" />}
                          <span>{statusLabel}</span>
                          <ChevronDown className="h-3 w-3 opacity-70" />
                        </button>

                        {isMenuOpen && (
                          <div className={`absolute right-0 z-50 w-44 rounded-lg border border-lx-border bg-lx-elevated p-1 shadow-xl ${
                            idx >= filtered.length - 2 && filtered.length >= 3
                              ? 'bottom-full mb-1'
                              : 'top-full mt-1'
                          }`}>
                            {isAdmin && (
                              <button
                                type="button"
                                onClick={() => void handleSetDocStatus(doc, 'admin_pin')}
                                className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-[11.5px] transition ${
                                  status === 'admin_pin'
                                    ? 'bg-lx-accent-soft font-semibold text-lx-accent'
                                    : 'text-lx-ink-2 hover:bg-lx-hover'
                                }`}
                              >
                                <span className="flex items-center gap-1.5">
                                  <ShieldCheck className="h-3.5 w-3.5" />
                                  전체 필수 고정
                                </span>
                                {status === 'admin_pin' && <Check className="h-3 w-3" />}
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => void handleSetDocStatus(doc, 'user_pin')}
                              className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-[11.5px] transition ${
                                status === 'user_pin'
                                  ? 'bg-lx-subtle font-semibold text-lx-ink'
                                  : 'text-lx-ink-2 hover:bg-lx-hover'
                              }`}
                            >
                              <span className="flex items-center gap-1.5">
                                <Pin className="h-3.5 w-3.5" />
                                내 상단 고정
                              </span>
                              {status === 'user_pin' && <Check className="h-3 w-3" />}
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleSetDocStatus(doc, 'shelf')}
                              className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-[11.5px] transition ${
                                status === 'shelf'
                                  ? 'bg-lx-subtle font-semibold text-lx-ink'
                                  : 'text-lx-ink-2 hover:bg-lx-hover'
                              }`}
                            >
                              <span className="flex items-center gap-1.5">
                                <Layers className="h-3.5 w-3.5" />
                                작업대에 불러오기
                              </span>
                              {status === 'shelf' && <Check className="h-3 w-3" />}
                            </button>
                            <div className="my-1 border-t border-lx-border" />
                            <button
                              type="button"
                              onClick={() => void handleSetDocStatus(doc, 'archive')}
                              className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-[11.5px] transition ${
                                status === 'archive'
                                  ? 'bg-lx-subtle font-semibold text-lx-ink'
                                  : 'text-lx-muted hover:bg-lx-hover'
                              }`}
                            >
                              <span className="flex items-center gap-1.5">
                                <Minus className="h-3.5 w-3.5" />
                                서고만 보관 (내리기)
                              </span>
                              {status === 'archive' && <Check className="h-3 w-3" />}
                            </button>
                          </div>
                        )}
                      </div>

                      {isAdmin && (
                        <button
                          type="button"
                          onClick={() => {
                            setTagEditDoc(doc);
                            setTagInputText((doc.tags || []).join(', '));
                          }}
                          title="문서 태그 편집"
                          aria-label={`${doc.title} 태그 편집`}
                          className="rounded-md border border-lx-border bg-white p-1.5 text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink"
                        >
                          <Tag className="h-3.5 w-3.5" />
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => onOpenViewer(doc.id, 1)}
                        title="원본 보기"
                        aria-label={`${doc.title} 원본 보기`}
                        className="rounded-md border border-lx-border bg-white p-1.5 text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Bottom-Docked Multi-Select Action Strip (Zero Layout Shift during Drag-Select) */}
        {isAdmin && checkedDocIds.size > 0 && (
          <div className="shrink-0 space-y-1.5 border-t border-lx-border bg-lx-subtle px-4 py-2 text-[12px]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-semibold text-lx-ink">{checkedDocIds.size}권 선택</span>
                <span className="h-3.5 w-px bg-lx-pill" />
                <div className="inline-flex items-center gap-0.5">
                  <button
                    type="button"
                    disabled={reordering}
                    onClick={() => void handleMoveSelectedBlock('top')}
                    title="선택 항목 맨 위로 이동"
                    className="rounded p-1 text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink disabled:opacity-30"
                  >
                    <ChevronsUp className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={reordering}
                    onClick={() => void handleMoveSelectedBlock('up')}
                    title="선택 항목 한 칸 위로"
                    className="rounded p-1 text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink disabled:opacity-30"
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={reordering}
                    onClick={() => void handleMoveSelectedBlock('down')}
                    title="선택 항목 한 칸 아래로"
                    className="rounded p-1 text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink disabled:opacity-30"
                  >
                    <ArrowDown className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={reordering}
                    onClick={() => void handleMoveSelectedBlock('bottom')}
                    title="선택 항목 맨 아래로 이동"
                    className="rounded p-1 text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink disabled:opacity-30"
                  >
                    <ChevronsDown className="h-3.5 w-3.5" />
                  </button>
                </div>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const n = parseInt(jumpRankInput, 10);
                    if (!Number.isNaN(n) && n >= 1) {
                      void handleMoveSelectedBlock({ rank: n });
                      setJumpRankInput('');
                    }
                  }}
                  className="inline-flex items-center gap-1 rounded border border-lx-border bg-white px-1.5 py-0.5"
                  title="이동할 순번(1~N)을 입력하고 Enter"
                >
                  <Hash className="h-3 w-3 text-lx-faint" />
                  <input
                    type="number"
                    min={1}
                    max={Math.max(1, filtered.length)}
                    value={jumpRankInput}
                    onChange={(e) => setJumpRankInput(e.target.value)}
                    placeholder="순번"
                    className="w-10 bg-transparent text-[11.5px] text-lx-ink lx-focus-ring"
                  />
                  <button
                    type="submit"
                    className="text-[11.5px] font-semibold text-lx-ink-2 hover:text-lx-ink"
                  >
                    이동
                  </button>
                </form>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {folders.length > 0 && (
                  <>
                    <select
                      value={batchTargetFolder}
                      onChange={(e) => setBatchTargetFolder(e.target.value)}
                      className="rounded-md border border-lx-border bg-white px-2 py-1 text-[11.5px] text-lx-ink"
                    >
                      <option value="">미분류로 이동</option>
                      {folders.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.path}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      onClick={() =>
                        void handleMoveDocsToFolder(Array.from(checkedDocIds), batchTargetFolder)
                      }
                      className="rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90"
                    >
                      이동
                    </button>
                  </>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setQuickGroupOpen((v) => !v);
                    setQuickGroupName('');
                  }}
                  className="inline-flex items-center gap-1 rounded-md border border-lx-border bg-white px-2 py-1 text-[11.5px] font-semibold text-lx-ink-2 hover:bg-lx-hover"
                >
                  <FolderPlus className="h-3 w-3" />
                  <span>새 폴더로 묶기</span>
                </button>
                <button
                  type="button"
                  onClick={() => onBatchLoadToShelf(Array.from(checkedDocIds), false)}
                  className="rounded-md border border-lx-border bg-white px-2 py-1 text-[11.5px] font-semibold text-lx-ink-2 hover:bg-lx-hover"
                >
                  작업대
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setCheckedDocIds(new Set());
                    setQuickGroupOpen(false);
                  }}
                  className="rounded-md px-1.5 py-1 text-[11.5px] text-lx-muted hover:text-lx-ink"
                >
                  해제
                </button>
              </div>
            </div>

            {quickGroupOpen && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleQuickGroupIntoFolder();
                }}
                className="flex items-center gap-1.5 border-t border-lx-border pt-1.5"
              >
                <input
                  type="text"
                  autoFocus
                  value={quickGroupName}
                  onChange={(e) => setQuickGroupName(e.target.value)}
                  placeholder={`선택한 ${checkedDocIds.size}권을 담을 새 폴더 이름 (예: 요한계시록 시리즈)`}
                  className="min-w-0 flex-1 rounded-md border border-lx-border bg-white px-2.5 py-1 text-[12px] text-lx-ink lx-focus-ring focus:border-lx-ink"
                />
                <button
                  type="submit"
                  className="rounded-md bg-lx-accent px-3 py-1 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90"
                >
                  폴더 생성 · 이동
                </button>
              </form>
            )}
          </div>
        )}
      </div>

      {/* ================= BATCH UPDATE / FILE REPLACE MODAL (2+ SELECTED) ================= */}
      {showBatchUpdateModal && isAdmin && (
        <Suspense fallback={null}>
          <BatchUpdateModal
            selectedCount={selectedDocs.length}
            folders={folders}
            batchReplaceInputRef={batchReplaceInputRef}
            batchFiles={batchFiles}
            setBatchFiles={setBatchFiles}
            batchCategory={batchCategory}
            setBatchCategory={setBatchCategory}
            batchPriority={batchPriority}
            setBatchPriority={setBatchPriority}
            batchFolderMove={batchFolderMove}
            setBatchFolderMove={setBatchFolderMove}
            batchCleanUnderscore={batchCleanUnderscore}
            setBatchCleanUnderscore={setBatchCleanUnderscore}
            batchStripSuffixes={batchStripSuffixes}
            setBatchStripSuffixes={setBatchStripSuffixes}
            batchTitlePrefix={batchTitlePrefix}
            setBatchTitlePrefix={setBatchTitlePrefix}
            batchFindText={batchFindText}
            setBatchFindText={setBatchFindText}
            batchReplaceText={batchReplaceText}
            setBatchReplaceText={setBatchReplaceText}
            titleCleanPreviews={titleCleanPreviews}
            hasTitleCleanRule={hasTitleCleanRule}
            batchProgressMsg={batchProgressMsg}
            batchBusy={batchBusy}
            onRunBatchUpdate={() => void handleRunBatchUpdate()}
            onClose={() => setShowBatchUpdateModal(false)}
          />
        </Suspense>
      )}

      <ConfirmModal
        open={Boolean(deleteFolderTarget)}
        title="폴더 삭제"
        description={`"${deleteFolderTarget?.name || ''}" 폴더를 삭제하시겠습니까?`}
        impactNotes={
          deleteFolderTarget && deleteFolderTarget.recursive_doc_count > 0
            ? [`안의 문서 ${deleteFolderTarget.recursive_doc_count}건은 상위/미분류 폴더로 안전하게 이동됩니다.`]
            : undefined
        }
        confirmLabel="폴더 삭제"
        tone="danger"
        onCancel={() => setDeleteFolderTarget(null)}
        onConfirm={confirmDeleteFolder}
      />
      {prunePinTarget && (
        <Suspense fallback={null}>
          <AdminPinConfirmModal
            title="원본 비우기 (.md.gz만 보관)"
            targetName={`스캔 이미지 원본 ${prunePinTarget.docCount || '전체'}권 삭제 · 약 ${prunePinTarget.reclaimMb.toFixed(1)} MB 절감 (검색·강의·.md.gz는 100% 보존)`}
            onClose={() => setPrunePinTarget(null)}
            onConfirm={async (pin) => {
              const res = await api.pruneOriginalsToMarkdown({ notebook_id: notebookId }, pin);
              const au = await api.getStorageAudit();
              setStorageAudit(au);
              onRefresh();
              flash(
                `원본 비우기 완료: ${res.pruned_count}권 · ${(res.reclaimed_bytes / (1024 * 1024)).toFixed(1)} MB 회수 (.md.gz·검색 유지)`
              );
            }}
          />
        </Suspense>
      )}

      {/* Tag Editor Modal */}
      {tagEditDoc && (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
          onClick={() => setTagEditDoc(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="문서 태그 편집"
            onClick={(e) => e.stopPropagation()}
            className="modal-enter w-full max-w-md rounded-xl border border-lx-border bg-lx-elevated p-5 shadow-2xl"
          >
            <div className="mb-3 flex items-center justify-between">
              <h4 className="text-sm font-bold text-lx-ink">문서 태그 편집 · {tagEditDoc.title}</h4>
              <button
                type="button"
                onClick={() => setTagEditDoc(null)}
                aria-label="닫기"
                className="rounded p-1 text-lx-muted hover:bg-lx-hover"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mb-2 text-xs text-lx-muted">
              쉼표(,)로 구분하여 태그를 입력하세요. 검색창에서 <code className="rounded bg-lx-pill px-1">tag:당회</code> 로 빠르게 필터링할 수 있습니다.
            </p>
            <input
              type="text"
              value={tagInputText}
              onChange={(e) => setTagInputText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  e.stopPropagation();
                  setTagEditDoc(null);
                } else if (e.key === 'Enter' && (e.nativeEvent.isComposing || e.keyCode === 229)) {
                  e.preventDefault();
                }
              }}
              placeholder="예: 당회, 재정, 2026개정"
              className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-2 text-xs text-lx-ink"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setTagEditDoc(null)}
                className="rounded-lg border border-lx-border px-3 py-1.5 text-xs font-medium text-lx-muted"
              >
                취소
              </button>
              <button
                type="button"
                disabled={savingTags}
                onClick={async () => {
                  setSavingTags(true);
                  try {
                    const tags = tagInputText
                      .split(',')
                      .map((s) => s.trim())
                      .filter(Boolean);
                    await api.updateDocumentLibrary(tagEditDoc.id, { tags });
                    setTagEditDoc(null);
                    onRefresh();
                    flash('문서 태그를 저장했습니다.');
                  } catch (e) {
                    setErr(e instanceof Error ? e.message : '태그 저장에 실패했습니다.');
                  } finally {
                    setSavingTags(false);
                  }
                }}
                className="rounded-lg bg-lx-accent px-3.5 py-1.5 text-xs font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-45"
              >
                {savingTags ? '저장 중...' : '저장'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Triple-Context Knowledge Graph Modal */}
      {showGraphModal && (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
          onClick={() => setShowGraphModal(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="삼중 지식 그래프"
            onClick={(e) => e.stopPropagation()}
            className="modal-enter flex h-[min(80dvh,640px)] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-lx-border bg-lx-rail px-5 py-3.5">
              <div>
                <h4 className="text-sm font-bold text-lx-ink">삼중 지식 그래프 (조문 · 성경 · 서식 연결망)</h4>
                <p className="text-[11.5px] text-lx-muted">
                  노드 {graphData?.nodes.length || 0}개 · 연결선 {graphData?.edges.length || 0}건
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowGraphModal(false)}
                aria-label="닫기"
                className="rounded p-1 text-lx-muted hover:bg-lx-hover"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="settings-scroll flex-1 space-y-3 overflow-y-auto p-5">
              {graphLoading ? (
                <div className="space-y-2.5 py-4" aria-label="서고 연결망 그래프 분석 중">
                  <LxSkeleton className="h-12 w-full rounded-xl" />
                  <LxSkeleton className="h-24 w-full rounded-xl" />
                </div>
              ) : graphError ? (
                <div className="rounded-xl border border-lx-danger-ink/30 bg-lx-danger-bg px-4 py-3 text-xs text-lx-danger-ink">
                  {graphError}
                </div>
              ) : !graphData || graphData.nodes.length === 0 ? (
                <LxEmptyState
                  icon={Network}
                  title="표시할 교차 참조 그래프 데이터가 아직 없습니다"
                />
              ) : (
                <>
                  <div className="flex flex-wrap gap-1.5">
                    {graphData.nodes.slice(0, 60).map((n) => (
                      <span
                        key={n.id}
                        className="chip-nowrap rounded-lg border border-lx-border bg-lx-rail px-2.5 py-1 text-xs font-medium text-lx-ink"
                      >
                        <span className="mr-1 font-mono text-[11.5px] text-lx-accent">[{n.kind}]</span>
                        {n.label}
                      </span>
                    ))}
                  </div>
                  {graphData.edges.length > 0 && (
                    <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface px-3">
                      {graphData.edges.slice(0, 50).map((edge, ei) => (
                        <div key={ei} className="flex items-center justify-between gap-2 py-2 text-xs">
                          <span className="truncate font-medium text-lx-ink">{edge.source}</span>
                          <span className="shrink-0 rounded bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                            {edge.relation}
                          </span>
                          <span className="truncate text-right text-lx-ink-2">{edge.target}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
