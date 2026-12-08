import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Check,
  ChevronDown,
  ChevronRight,
  CloudDownload,
  Eye,
  FileSpreadsheet,
  FileText,
  Folder,
  FolderInput,
  FolderOpen,
  FolderPlus,
  GitBranch,
  GripVertical,
  Layers,
  Loader2,
  Pencil,
  Pin,
  PinOff,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  ShieldCheck,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { ShelfState } from '../libraryStore';
import type { DocumentItem, LibraryFolder } from '../types';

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
  onDeleteDocument: (doc: DocumentItem) => void;
  onRefresh: () => void;
}

type VirtualFolderId = '__all__' | '__unfiled__' | string;
type SortMode = 'manual' | 'priority' | 'recent' | 'title';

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
  onDeleteDocument,
  onRefresh,
}) => {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const folderInputRef = useRef<HTMLInputElement>(null);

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

  // Folder recursive settings drawer
  const [showRulePanel, setShowRulePanel] = useState(false);
  const [ruleDraft, setRuleDraft] = useState<{
    recursive_include: boolean;
    inherit_rules: boolean;
    default_category: string;
    default_priority: string;
    auto_pin: 'none' | 'true' | 'false';
    exclude_patterns: string;
    max_depth: number;
  }>({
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
  const [category, setCategory] = useState('전체');
  const [sortBy, setSortBy] = useState<SortMode>('manual');
  const [checkedDocIds, setCheckedDocIds] = useState<Set<string>>(new Set());
  const [batchTargetFolder, setBatchTargetFolder] = useState('');

  // Drag & Drop state
  const [dragDocId, setDragDocId] = useState<string | null>(null);
  const [dragFolderId, setDragFolderId] = useState<string | null>(null);
  const [dropTargetFolderId, setDropTargetFolderId] = useState<string | null>(null);
  const [dropTargetDocId, setDropTargetDocId] = useState<string | null>(null);

  // Status & jobs
  const [busyDocId, setBusyDocId] = useState('');
  const [reordering, setReordering] = useState(false);
  const [notice, setNotice] = useState('');
  const [err, setErr] = useState('');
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

  // Sync rule drawer draft & recursiveView whenever selected folder changes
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

  // Compute descendant folder IDs client-side (respecting max_depth) for instant zero-lag filtering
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
    const q = query.trim().toLowerCase();
    const list = documents.filter((d) => {
      const fid = d.folder_id && folderMap.has(d.folder_id) ? d.folder_id : '';
      if (activeFolderIdSet && !activeFolderIdSet.has(fid)) return false;
      if (category !== '전체' && (d.category || '일반 자료') !== category) return false;
      if (!q) return true;
      const folderPath = fid ? folderMap.get(fid)?.path || '' : '';
      return (
        d.title.toLowerCase().includes(q) ||
        (d.category || '').toLowerCase().includes(q) ||
        (d.original_filename || '').toLowerCase().includes(q) ||
        folderPath.toLowerCase().includes(q) ||
        (d.tags || []).some((t) => t.toLowerCase().includes(q))
      );
    });
    return [...list].sort((a, b) => {
      if (sortBy === 'manual') {
        const soDiff = (a.sort_order ?? 0) - (b.sort_order ?? 0);
        if (soDiff !== 0) return soDiff;
        return (b.priority || 0) - (a.priority || 0);
      }
      if (sortBy === 'title') return a.title.localeCompare(b.title, 'ko');
      if (sortBy === 'recent') return (b.created_at || '').localeCompare(a.created_at || '');
      const pinDiff = Number(Boolean(b.is_pinned_default)) - Number(Boolean(a.is_pinned_default));
      if (pinDiff !== 0) return pinDiff;
      return (b.priority || 0) - (a.priority || 0);
    });
  }, [documents, folderMap, activeFolderIdSet, category, query, sortBy]);

  // Visible tree rows honoring collapsed ancestors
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

  const handleDeleteFolder = async (f: LibraryFolder) => {
    if (!isAdmin) return;
    const msg =
      f.recursive_doc_count > 0
        ? `"${f.name}" 폴더를 삭제할까요?\n(확인: 안의 문서 ${f.recursive_doc_count}건은 상위/미분류로 안전하게 이동되고 폴더만 삭제됩니다.)`
        : `"${f.name}" 폴더를 삭제할까요?`;
    if (!window.confirm(msg)) return;
    setErr('');
    try {
      await api.deleteFolder(f.id, 'move_to_parent');
      if (selectedFolderId === f.id) {
        setSelectedFolderId(f.parent_id || '__all__');
      }
      await loadFolders();
      onRefresh();
      flash(`"${f.name}" 폴더를 삭제했습니다. (문서는 안전하게 보존됨)`);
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

  const handleSaveRules = async () => {
    if (!selectedFolder || !isAdmin) return;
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
    } catch (e) {
      setErr(e instanceof Error ? e.message : '폴더 설정 저장 실패');
    } finally {
      setSavingRules(false);
    }
  };

  const handleApplyRulesRecursive = async () => {
    if (!selectedFolder || !isAdmin) return;
    setSavingRules(true);
    setErr('');
    try {
      // Save current draft first so the user doesn't have to click twice
      await handleSaveRules();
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
    // Splice the reordered visible items back into the full notebook document order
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

  const handleDropOnDoc = async (targetDocId: string) => {
    if (!isAdmin || !dragDocId || dragDocId === targetDocId) return;
    const fromIdx = filtered.findIndex((d) => d.id === dragDocId);
    const toIdx = filtered.findIndex((d) => d.id === targetDocId);
    if (fromIdx < 0 || toIdx < 0) return;
    const next = [...filtered];
    const [item] = next.splice(fromIdx, 1);
    next.splice(toIdx, 0, item);
    setDragDocId(null);
    setDropTargetDocId(null);
    await persistVisibleOrder(next);
    flash('자료 순서를 변경했습니다.');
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

  // ---- Upload Single/Multiple Files into Active Folder ----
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
      if (st.status === 'error') {
        setErr(st.error || '색인 중 오류가 발생했습니다.');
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

  const toggleDocCheck = (docId: string) => {
    setCheckedDocIds((prev) => {
      const next = new Set(prev);
      if (next.has(docId)) next.delete(docId);
      else next.add(docId);
      return next;
    });
  };

  const allVisibleChecked =
    filtered.length > 0 && filtered.every((d) => checkedDocIds.has(d.id));

  return (
    <div className="flex min-h-0 flex-1 flex-col md:flex-row">
      {/* Hidden Inputs for File & Recursive PC Folder Upload */}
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
      <aside className="flex max-h-56 shrink-0 flex-col border-b border-[#eceae4] bg-[#f7f6f3] md:max-h-none md:w-[252px] md:border-r md:border-b-0">
        <div className="flex items-center justify-between border-b border-[#eceae4] px-3 py-2.5">
          <span className="text-[11px] font-bold tracking-wide text-[#787774]">폴더 구조</span>
          {isAdmin && (
            <button
              type="button"
              onClick={() => {
                setCreatingUnderId('');
                setNewFolderName('');
              }}
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-[#37352f] transition hover:bg-[#efeee9]"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              <span>새 폴더</span>
            </button>
          )}
        </div>

        <div className="settings-scroll flex-1 space-y-0.5 overflow-y-auto p-2 text-[12.5px]">
          {/* Virtual Root: All Docs */}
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
                ? 'bg-[#e6e4de] ring-1 ring-[#2f3437]'
                : selectedFolderId === '__all__'
                  ? 'bg-[#eceae4] font-semibold text-[#191919]'
                  : 'text-[#37352f] hover:bg-[#efeee9]'
            }`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <Layers className="h-3.5 w-3.5 shrink-0 text-[#787774]" />
              <span className="truncate">전체 서고</span>
            </span>
            <span className="text-[11px] text-[#787774]">{documents.length}</span>
          </button>

          {/* Virtual Node: Unfiled Docs */}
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
                ? 'bg-[#e6e4de] ring-1 ring-[#2f3437]'
                : selectedFolderId === '__unfiled__'
                  ? 'bg-[#eceae4] font-semibold text-[#191919]'
                  : 'text-[#52514e] hover:bg-[#efeee9]'
            }`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <FileText className="h-3.5 w-3.5 shrink-0 text-[#9b9a97]" />
              <span className="truncate">미분류</span>
            </span>
            <span className="text-[11px] text-[#787774]">{unfiledCount}</span>
          </button>

          <div className="my-1.5 border-t border-[#eceae4]" />

          {/* Inline Root Folder Creation Input */}
          {creatingUnderId === '' && isAdmin && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleCreateFolder('');
              }}
              className="flex items-center gap-1 rounded-md border border-[#dcdad3] bg-white px-2 py-1"
            >
              <input
                type="text"
                autoFocus
                value={newFolderName}
                onChange={(e) => setNewFolderName(e.target.value)}
                placeholder="새 폴더 이름..."
                className="min-w-0 flex-1 bg-transparent text-[12px] text-[#191919] outline-none"
              />
              <button
                type="submit"
                className="rounded px-1.5 py-0.5 text-[11px] font-semibold text-[#2f3437] hover:bg-[#efeee9]"
              >
                추가
              </button>
              <button
                type="button"
                onClick={() => setCreatingUnderId(null)}
                className="rounded p-0.5 text-[#787774] hover:bg-[#efeee9]"
              >
                <X className="h-3 w-3" />
              </button>
            </form>
          )}

          {/* Nested Folder Tree */}
          {foldersLoading && folders.length === 0 ? (
            <div className="px-2 py-4 text-center text-[11.5px] text-[#9b9a97]">폴더 불러오는 중...</div>
          ) : visibleFolders.length === 0 ? (
            <div className="rounded-md border border-dashed border-[#dcdad3] px-3 py-4 text-center text-[11.5px] leading-relaxed text-[#787774]">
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
                        ? 'bg-[#e6e4de] ring-1 ring-[#2f3437]'
                        : isSelected
                          ? 'bg-[#eceae4] font-semibold text-[#191919]'
                          : 'text-[#37352f] hover:bg-[#efeee9]'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setCollapsedFolders((prev) => ({ ...prev, [f.id]: !prev[f.id] }));
                      }}
                      className={`flex h-4 w-4 shrink-0 items-center justify-center rounded text-[#787774] hover:bg-black/[0.06] ${
                        f.child_count === 0 ? 'invisible' : ''
                      }`}
                    >
                      {isCollapsed ? (
                        <ChevronRight className="h-3 w-3" />
                      ) : (
                        <ChevronDown className="h-3 w-3" />
                      )}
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
                          className="min-w-0 flex-1 rounded border border-[#2f3437] bg-white px-1.5 py-0.5 text-[12px] outline-none"
                        />
                        <button type="submit" className="text-[11px] font-semibold text-[#191919]">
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
                          <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[#2f3437]" />
                        ) : (
                          <Folder className="h-3.5 w-3.5 shrink-0 text-[#787774]" />
                        )}
                        <span className="truncate">{f.name}</span>
                        {f.recursive_include && f.child_count > 0 && (
                          <span
                            title="하위 폴더 재귀 포함 활성"
                            className="shrink-0 text-[9.5px] font-medium text-[#787774]"
                          >
                            재귀
                          </span>
                        )}
                      </button>
                    )}

                    <span className="shrink-0 text-[10.5px] text-[#787774] group-hover:hidden">
                      {f.recursive_doc_count !== f.direct_doc_count
                        ? `${f.direct_doc_count}/${f.recursive_doc_count}`
                        : f.direct_doc_count}
                    </span>

                    {isAdmin && renamingFolderId !== f.id && (
                      <div className="hidden shrink-0 items-center gap-0.5 group-hover:flex">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setCreatingUnderId(f.id);
                            setNewFolderName('');
                            setCollapsedFolders((prev) => ({ ...prev, [f.id]: false }));
                          }}
                          title="하위 폴더 추가"
                          className="rounded p-0.5 text-[#52514e] hover:bg-black/[0.08]"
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
                            title="폴더 위로 이동"
                            className="rounded p-0.5 text-[#52514e] hover:bg-black/[0.08]"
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
                            title="폴더 아래로 이동"
                            className="rounded p-0.5 text-[#52514e] hover:bg-black/[0.08]"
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
                          title="폴더 이름 변경"
                          className="rounded p-0.5 text-[#52514e] hover:bg-black/[0.08]"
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
                          className="rounded p-0.5 text-[#787774] hover:bg-red-50 hover:text-red-600"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Inline Child Folder Creation */}
                  {creatingUnderId === f.id && isAdmin && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        void handleCreateFolder(f.id);
                      }}
                      style={{ marginLeft: `${22 + Math.min(f.depth, 4) * 14}px` }}
                      className="mt-1 mr-1 flex items-center gap-1 rounded-md border border-[#dcdad3] bg-white px-2 py-1"
                    >
                      <input
                        type="text"
                        autoFocus
                        value={newFolderName}
                        onChange={(e) => setNewFolderName(e.target.value)}
                        placeholder={`${f.name} 하위 폴더...`}
                        className="min-w-0 flex-1 bg-transparent text-[11.5px] text-[#191919] outline-none"
                      />
                      <button
                        type="submit"
                        className="rounded px-1.5 py-0.5 text-[11px] font-semibold text-[#2f3437] hover:bg-[#efeee9]"
                      >
                        추가
                      </button>
                      <button
                        type="button"
                        onClick={() => setCreatingUnderId(null)}
                        className="rounded p-0.5 text-[#787774]"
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
          <div className="border-t border-[#eceae4] px-3 py-2 text-[10.5px] leading-relaxed text-[#787774]">
            문서나 폴더를 끌어다 놓으면 폴더 이동 · 순서 변경이 바로 저장됩니다.
          </div>
        )}
      </aside>

      {/* ================= RIGHT PANE: DOCUMENTS & RECURSIVE CONTROLS ================= */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-white">
        {/* Top Breadcrumb + Recursive Mode + Action Buttons */}
        <div className="shrink-0 space-y-2.5 border-b border-[#eceae4] px-4 py-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate text-[13.5px] font-bold text-[#191919]">
                {selectedFolderId === '__all__'
                  ? '전체 서고'
                  : selectedFolderId === '__unfiled__'
                    ? '미분류 자료'
                    : selectedFolder?.path || '폴더'}
              </span>
              <span className="rounded bg-[#f1f0ec] px-1.5 py-0.5 text-[11px] font-semibold text-[#52514e]">
                {filtered.length}권
              </span>

              {selectedFolder && (
                <button
                  type="button"
                  onClick={() => setRecursiveView((v) => !v)}
                  title="선택한 폴더의 모든 하위 폴더 자료를 재귀적으로 포함하여 표시·불러오기 합니다"
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-semibold transition ${
                    recursiveView
                      ? 'border-[#2f3437] bg-[#2f3437] text-white'
                      : 'border-[#dcdad3] bg-white text-[#52514e] hover:bg-[#f7f6f3]'
                  }`}
                >
                  <GitBranch className="h-3 w-3" />
                  <span>하위 폴더 포함 {recursiveView ? 'ON' : 'OFF'}</span>
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {selectedFolder && isAdmin && (
                <button
                  type="button"
                  onClick={() => setShowRulePanel((v) => !v)}
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 text-[11.5px] font-semibold transition ${
                    showRulePanel
                      ? 'border-[#2f3437] bg-[#f7f6f3] text-[#191919]'
                      : 'border-[#dcdad3] bg-white text-[#37352f] hover:bg-[#f7f6f3]'
                  }`}
                >
                  <Settings2 className="h-3.5 w-3.5" />
                  <span>재귀 · 규칙 설정</span>
                </button>
              )}

              {isAdmin && (
                <>
                  <button
                    type="button"
                    onClick={() => setShowFolderImportPanel((v) => !v)}
                    className={`chip-nowrap inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 text-[11.5px] font-semibold transition ${
                      showFolderImportPanel
                        ? 'border-[#2f3437] bg-[#f7f6f3] text-[#191919]'
                        : 'border-[#dcdad3] bg-white text-[#37352f] hover:bg-[#f7f6f3]'
                    }`}
                  >
                    <FolderInput className="h-3.5 w-3.5" />
                    <span>PC 폴더 재귀 가져오기</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-[#2f3437] px-2.5 py-1.5 text-[11.5px] font-semibold text-white hover:bg-[#191919]"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    <span>파일 추가</span>
                  </button>
                </>
              )}
            </div>
          </div>

          {/* Collapsible Folder Recursive Logic Settings Panel */}
          {showRulePanel && selectedFolder && isAdmin && (
            <div className="rounded-lg border border-[#eceae4] bg-[#f7f6f3] p-3.5 text-[12px]">
              <div className="flex items-center justify-between">
                <div className="font-bold text-[#191919]">
                  &ldquo;{selectedFolder.name}&rdquo; 재귀적 로직 및 규칙 설정
                </div>
                <button
                  type="button"
                  onClick={() => setShowRulePanel(false)}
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
                  <span>제외 폴더·파일 패턴 (쉼표 구분, PC 폴더 재귀 가져오기 시 적용)</span>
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
                  onClick={() => void handleSaveRules()}
                  className="rounded-md bg-[#2f3437] px-3 py-1.5 text-[11.5px] font-semibold text-white hover:bg-[#191919] disabled:opacity-45"
                >
                  {savingRules ? '저장 중...' : '폴더 설정 저장'}
                </button>
                <button
                  type="button"
                  disabled={savingRules}
                  onClick={() => void handleApplyRulesRecursive()}
                  className="inline-flex items-center gap-1 rounded-md border border-[#2f3437] bg-white px-3 py-1.5 text-[11.5px] font-semibold text-[#191919] hover:bg-[#efeee9] disabled:opacity-45"
                >
                  <GitBranch className="h-3.5 w-3.5" />
                  <span>하위 폴더·자료에 일괄 재귀 적용</span>
                </button>
              </div>
            </div>
          )}

          {/* Collapsible PC Folder Recursive Import Drawer */}
          {showFolderImportPanel && isAdmin && (
            <div className="rounded-lg border border-[#eceae4] bg-[#fbfbf9] p-3.5 text-[12px]">
              <div className="flex items-center justify-between">
                <div className="font-bold text-[#191919]">
                  PC 폴더 재귀 가져오기{' '}
                  <span className="font-normal text-[#787774]">
                    (대상: {selectedFolder ? selectedFolder.path : '최상위 루트'})
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowFolderImportPanel(false)}
                  className="rounded p-1 text-[#787774] hover:bg-[#efeee9]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="mt-2.5 grid gap-2.5 sm:grid-cols-3">
                <label className="flex items-center gap-2 rounded-md border border-[#eceae4] bg-white px-2.5 py-2 text-[#37352f]">
                  <input
                    type="checkbox"
                    checked={importCreateSubfolders}
                    onChange={(e) => setImportCreateSubfolders(e.target.checked)}
                  />
                  <span>PC 하위 폴더 구조 자동 생성</span>
                </label>

                <label className="flex items-center justify-between gap-2 rounded-md border border-[#eceae4] bg-white px-2.5 py-1.5 text-[#37352f]">
                  <span>탐색 깊이</span>
                  <select
                    value={importMaxDepth}
                    onChange={(e) => setImportMaxDepth(Number(e.target.value) || 0)}
                    className="rounded border border-[#dcdad3] bg-[#fbfbf9] px-2 py-0.5 text-[11.5px]"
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
                  className="rounded-md border border-[#dcdad3] bg-white px-2.5 py-1.5 text-[12px] text-[#191919] outline-none focus:border-[#2f3437]"
                />
              </div>
              <div className="mt-2.5 flex items-center justify-between gap-2">
                <span className="text-[11px] text-[#787774]">
                  PDF · DOCX · HWPX · XLSX · TXT · MD · ZIP 파일만 자동 선별해 색인합니다.
                </span>
                <button
                  type="button"
                  onClick={() => folderInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 rounded-md bg-[#2f3437] px-3 py-1.5 text-[11.5px] font-semibold text-white hover:bg-[#191919]"
                >
                  <FolderInput className="h-3.5 w-3.5" />
                  <span>PC 폴더 선택하여 시작</span>
                </button>
              </div>
            </div>
          )}

          {/* Search, Sort & Shelf Batch Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[180px] flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[#9b9a97]" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="문서 제목, 폴더 경로, 파일명 검색..."
                className="w-full rounded-md border border-[#eceae4] bg-[#fbfbf9] py-1.5 pr-3 pl-8 text-[12.5px] text-[#191919] outline-none focus:border-[#2f3437] focus:bg-white"
              />
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortMode)}
              className="rounded-md border border-[#eceae4] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#37352f]"
            >
              <option value="manual">사용자 지정 순서</option>
              <option value="priority">중요도 · 고정 우선</option>
              <option value="recent">최신 등록순</option>
              <option value="title">가나다순</option>
            </select>

            <button
              type="button"
              onClick={() => onBatchLoadToShelf(filtered.map((d) => d.id), false)}
              disabled={filtered.length === 0}
              className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-[#2f3437]/25 bg-[#f7f6f3] px-2.5 py-1.5 text-[11.5px] font-semibold text-[#191919] hover:bg-[#eceae4] disabled:opacity-40"
            >
              <Layers className="h-3.5 w-3.5" />
              <span>작업대에 불러오기 ({filtered.length})</span>
            </button>

            <button
              type="button"
              onClick={() => onBatchLoadToShelf([], true)}
              title="필수 고정 문서만 남기고 나머지 임시 불러온 문서를 작업대에서 내립니다"
              className="chip-nowrap rounded-md border border-[#eceae4] bg-white px-2.5 py-1.5 text-[11.5px] font-medium text-[#52514e] hover:bg-[#f7f6f3]"
            >
              고정만 남기기
            </button>
          </div>

          {/* Category Filter Chips + Select All */}
          <div className="flex items-center justify-between gap-2">
            <div className="flex gap-1 overflow-x-auto pb-0.5">
              {categories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setCategory(cat)}
                  className={`chip-nowrap rounded-md px-2 py-0.5 text-[11px] font-semibold transition ${
                    category === cat
                      ? 'bg-[#2f3437] text-white'
                      : 'bg-[#f7f6f3] text-[#52514e] hover:bg-[#eceae4]'
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
            {isAdmin && filtered.length > 0 && (
              <label className="chip-nowrap flex cursor-pointer items-center gap-1.5 text-[11px] text-[#787774]">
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

          {/* Multi-select Batch Action Bar */}
          {isAdmin && checkedDocIds.size > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#dcdad3] bg-[#f7f6f3] px-3 py-2 text-[12px]">
              <span className="font-semibold text-[#191919]">선택됨 {checkedDocIds.size}권</span>
              <div className="flex flex-wrap items-center gap-1.5">
                <select
                  value={batchTargetFolder}
                  onChange={(e) => setBatchTargetFolder(e.target.value)}
                  className="rounded-md border border-[#dcdad3] bg-white px-2 py-1 text-[11.5px] text-[#191919]"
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
                  className="rounded-md bg-[#2f3437] px-2.5 py-1 text-[11.5px] font-semibold text-white hover:bg-[#191919]"
                >
                  폴더 이동
                </button>
                <button
                  type="button"
                  onClick={() => onBatchLoadToShelf(Array.from(checkedDocIds), false)}
                  className="rounded-md border border-[#dcdad3] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-[#37352f] hover:bg-[#efeee9]"
                >
                  선택만 작업대 불러오기
                </button>
                <button
                  type="button"
                  onClick={() => setCheckedDocIds(new Set())}
                  className="rounded-md px-2 py-1 text-[11px] text-[#787774] hover:text-[#191919]"
                >
                  해제
                </button>
              </div>
            </div>
          )}

          {/* Upload Progress / Notice / Error */}
          {(uploadState.message || notice || err) && (
            <div className="space-y-1">
              {uploadState.message && (
                <div className="flex items-center gap-2 rounded-md border border-[#eceae4] bg-[#f7f6f3] px-3 py-1.5 text-[12px] text-[#191919]">
                  {uploadState.running && <Loader2 className="h-3.5 w-3.5 animate-spin text-[#2f3437]" />}
                  <span className="flex-1">{uploadState.message}</span>
                  <span className="font-semibold">{uploadState.progress}%</span>
                </div>
              )}
              {notice && (
                <div className="rounded-md border border-[#eceae4] bg-[#f7f6f3] px-3 py-1.5 text-[12px] font-medium text-[#2f3437]">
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

        {/* Document List (Draggable + Up/Down Orderable) */}
        <div className="settings-scroll flex-1 overflow-y-auto p-3 sm:p-4">
          {filtered.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[#dcdad3] p-10 text-center">
              <p className="text-[12.5px] font-medium text-[#787774]">
                {documents.length === 0
                  ? '아직 서고에 설치된 PDF 자료가 없습니다.'
                  : '이 폴더(또는 검색 조건)에 해당하는 자료가 없습니다.'}
              </p>
              {documents.length === 0 && (
                <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
                  <button
                    type="button"
                    onClick={onOpenDownloadTab}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-md bg-[#2f3437] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#191919]"
                  >
                    <CloudDownload className="h-3.5 w-3.5" />
                    <span>서버에서 PDF 코드로 내려받기</span>
                  </button>
                  {isAdmin && (
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="chip-nowrap inline-flex items-center gap-1.5 rounded-md border border-[#dcdad3] bg-white px-3.5 py-2 text-xs font-semibold text-[#191919] hover:bg-[#f7f6f3]"
                    >
                      <Upload className="h-3.5 w-3.5" />
                      <span>내 PC 파일 직접 올리기</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-1.5">
              {filtered.map((doc, idx) => {
                const isAdminPin = Boolean(doc.is_pinned_default);
                const isUserPin = shelf.pinnedIds.includes(doc.id);
                const onShelf = shelfDocIds.has(doc.id);
                const docFolder = doc.folder_id ? folderMap.get(doc.folder_id) : null;
                const isDropTarget = dropTargetDocId === doc.id && dragDocId !== doc.id;

                return (
                  <div
                    key={doc.id}
                    draggable={isAdmin}
                    onDragStart={() => {
                      if (!isAdmin) return;
                      setDragDocId(doc.id);
                      setDragFolderId(null);
                    }}
                    onDragEnd={() => {
                      setDragDocId(null);
                      setDropTargetDocId(null);
                      setDropTargetFolderId(null);
                    }}
                    onDragOver={(e) => {
                      if (!isAdmin || !dragDocId) return;
                      e.preventDefault();
                      setDropTargetDocId(doc.id);
                    }}
                    onDragLeave={() => {
                      if (dropTargetDocId === doc.id) setDropTargetDocId(null);
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      void handleDropOnDoc(doc.id);
                    }}
                    className={`flex flex-wrap items-center justify-between gap-2.5 rounded-lg border px-2.5 py-2.5 transition ${
                      isDropTarget
                        ? 'border-t-2 border-t-[#191919] bg-[#f7f6f3]'
                        : onShelf
                          ? 'border-[#dcdad3] bg-[#fbfbf9]'
                          : 'border-[#eceae4] bg-white hover:bg-[#fbfbf9]'
                    }`}
                  >
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      {isAdmin && (
                        <div className="flex shrink-0 items-center gap-1">
                          <span
                            title="끌어서 순서 변경 또는 왼쪽 폴더로 이동"
                            className="cursor-grab text-[#9b9a97] hover:text-[#37352f] active:cursor-grabbing"
                          >
                            <GripVertical className="h-4 w-4" />
                          </span>
                          <input
                            type="checkbox"
                            checked={checkedDocIds.has(doc.id)}
                            onChange={() => toggleDocCheck(doc.id)}
                            aria-label={`${doc.title} 선택`}
                          />
                        </div>
                      )}

                      <div
                        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md ${
                          onShelf ? 'bg-[#2f3437] text-white' : 'bg-[#f1f0ec] text-[#787774]'
                        }`}
                      >
                        {doc.file_type === 'xlsx' ? (
                          <FileSpreadsheet className="h-3.5 w-3.5" />
                        ) : (
                          <FileText className="h-3.5 w-3.5" />
                        )}
                      </div>

                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="truncate text-[13px] font-semibold text-[#191919]">
                            {doc.title}
                          </span>
                          {docFolder && (
                            <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-[#f1f0ec] px-1.5 py-0.5 text-[10px] font-medium text-[#52514e]">
                              <Folder className="h-2.5 w-2.5" />
                              {docFolder.path}
                            </span>
                          )}
                          {isAdminPin && (
                            <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-[#e8eef5] px-1.5 py-0.5 text-[10px] font-semibold text-[#0f4c81]">
                              <ShieldCheck className="h-2.5 w-2.5" />
                              필수
                            </span>
                          )}
                          {isUserPin && !isAdminPin && (
                            <span className="chip-nowrap inline-flex items-center gap-0.5 rounded bg-[#2f3437] px-1.5 py-0.5 text-[10px] font-semibold text-white">
                              <Pin className="h-2.5 w-2.5" />
                              고정
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 truncate text-[11px] text-[#787774]">
                          {doc.category} · {doc.page_count}쪽 · 중요도 {doc.priority} · {doc.original_filename}
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1">
                      {/* Explicit 1-click Up / Down Reorder Buttons */}
                      {isAdmin && (
                        <div className="mr-0.5 flex items-center rounded-md border border-[#eceae4] bg-white">
                          <button
                            type="button"
                            disabled={reordering || idx === 0}
                            onClick={() => void handleMoveDocStep(doc.id, -1)}
                            title="위로 이동"
                            aria-label={`${doc.title} 위로 이동`}
                            className="p-1 text-[#52514e] hover:bg-[#f7f6f3] disabled:opacity-25"
                          >
                            <ArrowUp className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            disabled={reordering || idx === filtered.length - 1}
                            onClick={() => void handleMoveDocStep(doc.id, 1)}
                            title="아래로 이동"
                            aria-label={`${doc.title} 아래로 이동`}
                            className="border-l border-[#eceae4] p-1 text-[#52514e] hover:bg-[#f7f6f3] disabled:opacity-25"
                          >
                            <ArrowDown className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      )}

                      {/* Quick Inline Folder Assignment Dropdown */}
                      {isAdmin && folders.length > 0 && (
                        <select
                          aria-label={`${doc.title} 폴더 지정`}
                          value={doc.folder_id && folderMap.has(doc.folder_id) ? doc.folder_id : ''}
                          onChange={(e) => void handleMoveDocsToFolder([doc.id], e.target.value)}
                          className="max-w-[120px] truncate rounded-md border border-[#eceae4] bg-white px-1.5 py-1 text-[11px] text-[#52514e] hover:border-[#dcdad3]"
                        >
                          <option value="">미분류</option>
                          {folders.map((f) => (
                            <option key={f.id} value={f.id}>
                              {f.path}
                            </option>
                          ))}
                        </select>
                      )}

                      <button
                        type="button"
                        onClick={() => onToggleUserPin(doc.id)}
                        title={isUserPin ? '내 고정 해제' : '왼쪽 작업대 최상단에 고정'}
                        className={`chip-nowrap inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-semibold transition ${
                          isUserPin
                            ? 'border-[#2f3437] bg-[#2f3437] text-white'
                            : 'border-[#eceae4] bg-white text-[#52514e] hover:bg-[#f7f6f3]'
                        }`}
                      >
                        {isUserPin ? <PinOff className="h-3 w-3" /> : <Pin className="h-3 w-3" />}
                        <span>{isUserPin ? '해제' : '고정'}</span>
                      </button>

                      {!isAdminPin && !isUserPin && (
                        <button
                          type="button"
                          onClick={() => onToggleShelfLoad(doc.id)}
                          className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold transition ${
                            onShelf
                              ? 'border border-[#eceae4] bg-white text-[#52514e] hover:bg-[#f7f6f3]'
                              : 'bg-[#2f3437] text-white hover:bg-[#191919]'
                          }`}
                        >
                          {onShelf ? <Check className="h-3 w-3" /> : <Plus className="h-3 w-3" />}
                          <span>{onShelf ? '내리기' : '불러오기'}</span>
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => onOpenViewer(doc.id, 1)}
                        title="원본 보기"
                        className="rounded-md border border-[#eceae4] bg-white p-1.5 text-[#52514e] hover:bg-[#f7f6f3] hover:text-[#191919]"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </button>

                      {isAdmin && (
                        <>
                          <button
                            type="button"
                            disabled={busyDocId === doc.id}
                            onClick={() => void handleToggleAdminPin(doc)}
                            title={isAdminPin ? '필수 고정 해제' : '전체 필수 고정'}
                            className={`chip-nowrap rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                              isAdminPin
                                ? 'border-[#0f4c81] bg-[#e8eef5] text-[#0f4c81]'
                                : 'border-[#eceae4] bg-white text-[#787774] hover:text-[#191919]'
                            }`}
                          >
                            {isAdminPin ? '필수 해제' : '필수'}
                          </button>
                          <button
                            type="button"
                            onClick={() => onEditDocument(doc)}
                            title="파일 교체 · 메타 수정"
                            className="rounded-md border border-[#eceae4] bg-white p-1.5 text-[#52514e] hover:bg-[#f7f6f3]"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => onDeleteDocument(doc)}
                            title="완전 삭제"
                            className="rounded-md border border-[#eceae4] bg-white p-1.5 text-[#9b9a97] hover:bg-red-50 hover:text-red-600"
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
      </div>
    </div>
  );
};
