import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRightLeft,
  BookCheck,
  Calendar,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Columns2,
  Copy,
  Download,
  Eye,
  FileCheck2,
  FileDiff,
  FileEdit,
  FilePlus2,
  FileSpreadsheet,
  FileText,
  Folder,
  FolderKanban,
  FolderUp,
  GitBranch,
  GitFork,
  GitMerge,
  Image as ImageIcon,
  Layers,
  Loader2,
  MessageSquarePlus,
  Pencil,
  Plus,
  Presentation,
  Radar,
  RefreshCw,
  RotateCcw,
  Save,
  ScanSearch,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Stamp,
  Trash2,
  Upload,
  Users,
  Vote,
  X,
} from 'lucide-react';
import { api, authHeaders, safeAssetUrl, triggerTicketDownload } from '../api';
import type {
  CollabGroup,
  DocumentItem,
  QualityAuditReport,
  SealVerificationResult,
  StdBoard,
  StdBoardDetail,
  StdBulkJobStatus,
  StdConfig,
  StdCrossMemory,
  StdDiffReport,
  StdManuscriptDraft,
  StdProposal,
  StdPublication,
  StdSubmission,
} from '../types';
import { MarkdownView } from './MarkdownView';
import { ConfirmModal } from './ConfirmModal';
import { QualityAuditModal } from './QualityAuditModal';
import { StdConfigModal } from './StdConfigModal';
import { StdDiffModal, StdManuscriptEditorModal } from './StdManuscriptEditorModal';
import { SubmissionExplorerPane } from './std/SubmissionExplorerPane';
import { StdProposalCompareModal } from './StdProposalCompareModal';
import { StdBlastRadiusModal } from './std/StdBlastRadiusModal';
import { StdCreateBoardModal } from './std/StdCreateBoardModal';
import { AuthImg } from './ui/AuthImg';
import { LxEmptyState, LxSkeleton } from './ui/LxPrimitives';
import {
  IMAGE_EXTS,
  STD_ACCEPT_ATTR,
  STD_MAX_BULK_FILES,
  STD_MAX_FILE_MB,
  STD_PAGE_SIZE,
  STD_UPLOAD_CHUNK_SIZE,
  STATUS_META,
  computeDeadlineInfo,
  formatFileSize,
  isImageSubmission,
  isZipFile,
} from './std/stdHelpers';
import { StdSubmissionLightbox } from './std/StdSubmissionLightbox';

interface Props {
  isAdmin: boolean;
  currentOwnerId: string;
  qaDocuments: DocumentItem[];
  activeNotebookId: string;
  groups?: CollabGroup[];
  refreshTick?: number;
  initialBoardId?: string;
  sidebarOpen?: boolean;
  onCloseMobileSidebar?: () => void;
  onOpenGroups?: () => void;
  onQaDocumentsUpdated: () => void;
}

type SubTab = 'submissions' | 'voting' | 'memory' | 'publish';

export const StandardizationWorkspace: React.FC<Props> = ({
  isAdmin,
  currentOwnerId,
  qaDocuments,
  activeNotebookId,
  groups = [],
  refreshTick = 0,
  initialBoardId = '',
  sidebarOpen = true,
  onCloseMobileSidebar,
  onOpenGroups,
  onQaDocumentsUpdated,
}) => {
  const [boards, setBoards] = useState<StdBoard[]>([]);
  const [groupFilter, setGroupFilter] = useState<string>('all');
  const [activeBoardId, setActiveBoardId] = useState<string>('');
  const [detail, setDetail] = useState<StdBoardDetail | null>(null);
  const [globalMemories, setGlobalMemories] = useState<StdCrossMemory[]>([]);
  const [showGlobalMemoryView, setShowGlobalMemoryView] = useState(false);
  const [subTab, setSubTab] = useState<SubTab>('submissions');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  // Church Taxonomy / Approval Line / PDF Cover Configuration
  const [stdConfig, setStdConfig] = useState<StdConfig | null>(null);
  const [stdCapacity, setStdCapacity] = useState<{
    unlimited_files: boolean;
    max_file_mb: number;
    min_headroom_gb: number;
    free_gb: number;
  } | null>(null);
  const [showConfigModal, setShowConfigModal] = useState(false);
  const [confirmDeleteBoard, setConfirmDeleteBoard] = useState<{ id: string; title: string } | null>(null);
  const [compileApprovalPresetId, setCompileApprovalPresetId] = useState('');
  const [compileCustomSlots, setCompileCustomSlots] = useState('');

  const leaderGroups = useMemo(
    () => (isAdmin ? groups : groups.filter((g) => g.my_role === 'leader')),
    [groups, isAdmin]
  );
  const canCreateBoard = isAdmin || leaderGroups.length > 0;

  // Create Board Modal
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newCat, setNewCat] = useState('재정부');
  const [newWorkType, setNewWorkType] = useState('규정·서식 표준화');
  const [newGroupId, setNewGroupId] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [newGuide, setNewGuide] = useState('');
  const [newDeadline, setNewDeadline] = useState('');
  const [newQuorumTarget, setNewQuorumTarget] = useState<number>(0);
  const [newVoteVis, setNewVoteVis] = useState<'named' | 'anonymous'>('named');
  const [newSubAnon, setNewSubAnon] = useState(false);
  const [newAllowChange, setNewAllowChange] = useState(true);
  const [newAutoRoute, setNewAutoRoute] = useState(false);

  // Multi-file / Folder / ZIP Bulk Submission composer
  const fileRef = useRef<HTMLInputElement>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const queuedRelPathsRef = useRef<WeakMap<File, string>>(new WeakMap());
  const bulkPollTimerRef = useRef<number | null>(null);
  const deletedBoardIdsRef = useRef<Set<string>>(new Set());
  const [subTitle, setSubTitle] = useState('');
  const [subNotes, setSubNotes] = useState('');
  const [subFiles, setSubFiles] = useState<File[]>([]);
  const [bulkAiMode, setBulkAiMode] = useState<'fast' | 'ai'>('fast');
  const [bulkSkipDuplicates, setBulkSkipDuplicates] = useState(true);
  const [bulkJob, setBulkJob] = useState<StdBulkJobStatus | null>(null);
  const [showSkippedDetails, setShowSkippedDetails] = useState(false);
  const [showSubComposer, setShowSubComposer] = useState(false);
  const [confirmDeleteSub, setConfirmDeleteSub] = useState<StdSubmission | null>(null);
  const [confirmBulkDelete, setConfirmBulkDelete] = useState<{
    ids: string[];
    title: string;
    description: string;
  } | null>(null);
  const [confirmDeleteProp, setConfirmDeleteProp] = useState<StdProposal | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploadProgressText, setUploadProgressText] = useState('');
  const [selectedSubIds, setSelectedSubIds] = useState<string[]>([]);
  const [batchTargetBoardId, setBatchTargetBoardId] = useState('');
  const [batchMergedTitle, setBatchMergedTitle] = useState('');
  const [expandedSubId, setExpandedSubId] = useState('');
  const [fullTextBySubId, setFullTextBySubId] = useState<Record<string, string>>({});
  const [loadingSubTextId, setLoadingSubTextId] = useState('');
  const [subSearch, setSubSearch] = useState('');
  const [subFolderFilter, setSubFolderFilter] = useState('all');
  const [showFolderTree, setShowFolderTree] = useState(false);
  const [subClusterFilter, setSubClusterFilter] = useState('all');
  const [subTypeFilter, setSubTypeFilter] = useState('all');
  const [subDupOnly, setSubDupOnly] = useState(false);
  const [subPage, setSubPage] = useState(1);
  const [lightboxSub, setLightboxSub] = useState<StdSubmission | null>(null);
  const [editingSubId, setEditingSubId] = useState('');
  const [editSubTitle, setEditSubTitle] = useState('');
  const [editSubNotes, setEditSubNotes] = useState('');
  const [editSubCluster, setEditSubCluster] = useState('');

  // Voting, Compare, Option Inline Polish & Comments
  const [commentText, setCommentText] = useState('');
  const [commentKind, setCommentKind] = useState<'improvement' | 'question' | 'decision'>('improvement');
  const [showManualProposal, setShowManualProposal] = useState(false);
  const [propTitle, setPropTitle] = useState('');
  const [propOptA, setPropOptA] = useState('');
  const [propOptB, setPropOptB] = useState('');
  const [voteComments, setVoteComments] = useState<Record<string, string>>({});
  const [expandedVotersOptId, setExpandedVotersOptId] = useState('');
  const [compareProposal, setCompareProposal] = useState<StdProposal | null>(null);
  const [editingOptionId, setEditingOptionId] = useState('');
  const [editOptTitle, setEditOptTitle] = useState('');
  const [editOptContent, setEditOptContent] = useState('');

  // Cross-memory manual target override for deferred items
  const [memTargetOverrides, setMemTargetOverrides] = useState<Record<string, string>>({});

  // Expert Committee Compilation (1-Click + 2-Stage Draft Editor + Revision Diff + Forms Vault Sync)
  const [compileVersion, setCompileVersion] = useState('');
  const [compileDirectives, setCompileDirectives] = useState('');
  const [compileIncludeImages, setCompileIncludeImages] = useState(true);
  const [compileStages, setCompileStages] = useState<Array<{ stage: number; role: string; message: string }>>([]);
  const [compiling, setCompiling] = useState(false);
  const [finalizingDraft, setFinalizingDraft] = useState(false);
  const [draftSession, setDraftSession] = useState<{
    version_label: string;
    manuscript: StdManuscriptDraft;
    law_audit: Array<{ source: string; status: string; note: string }>;
    vote_summary: Array<Record<string, unknown>>;
    ai_engine: string;
  } | null>(null);
  const [diffModalState, setDiffModalState] = useState<{ title: string; diff: StdDiffReport } | null>(null);
  const [previewPub, setPreviewPub] = useState<StdPublication | null>(null);
  const [previewHtml, setPreviewHtml] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState('');
  const pollFailCountRef = useRef(0);
  const [publishReplaceMap, setPublishReplaceMap] = useState<Record<string, string>>({});
  const [stdQualityModal, setStdQualityModal] = useState<QualityAuditReport | null>(null);
  const [checkingStdQuality, setCheckingStdQuality] = useState(false);

  // v12.0 Domain 2 & Flagship #1 state
  const [showBlastRadius, setShowBlastRadius] = useState(false);
  const [sealResults, setSealResults] = useState<Record<string, SealVerificationResult>>({});
  const [compareLeftPubId, setCompareLeftPubId] = useState('');
  const [compareRightPubId, setCompareRightPubId] = useState('');
  const [comparingPubs, setComparingPubs] = useState(false);
  const [retryingJob, setRetryingJob] = useState(false);

  // Group leader can fully manage their own group's boards (Pass-1 fix!)
  const canManageBoard = useMemo(() => {
    if (isAdmin) return true;
    if (!detail) return false;
    if (detail.can_manage || detail.board.can_manage) return true;
    return Boolean(detail.board.group_id && leaderGroups.some((g) => g.id === detail.board.group_id));
  }, [isAdmin, detail, leaderGroups]);

  const deadlineInfo = useMemo(() => computeDeadlineInfo(detail?.board.deadline), [detail?.board.deadline]);

  const boardMetrics = useMemo(() => {
    if (!detail) return { participants: 0, maxVotes: 0, imageCount: 0 };
    const people = new Set<string>();
    detail.submissions.forEach((s) => people.add(s.owner_id || s.author_label));
    detail.comments.forEach((c) => people.add(c.owner_id || c.author_label));
    let maxVotes = 0;
    detail.proposals.forEach((p) => {
      if (p.total_votes > maxVotes) maxVotes = p.total_votes;
    });
    const imageCount = detail.submissions.filter(isImageSubmission).length;
    return { participants: Math.max(people.size, maxVotes), maxVotes, imageCount };
  }, [detail]);

  const flashNotice = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(''), 4200);
  };

  const loadBoards = useCallback(async (selectId?: string) => {
    setLoading(true);
    try {
      const [list, mems, cfg, cap] = await Promise.all([
        api.stdListBoards(),
        api.stdListCrossMemories('', 'pending'),
        api.stdGetConfig().catch(() => null),
        api.stdGetCapacity().catch(() => null),
      ]);
      if (cfg) {
        setStdConfig(cfg);
      }
      if (cap) {
        setStdCapacity(cap);
      }
      const visibleList = list.filter((b) => !deletedBoardIdsRef.current.has(b.id));
      setBoards(visibleList);
      setGlobalMemories(mems);
      const target =
        selectId && visibleList.some((b) => b.id === selectId)
          ? selectId
          : activeBoardId && !deletedBoardIdsRef.current.has(activeBoardId) && visibleList.some((b) => b.id === activeBoardId)
            ? activeBoardId
            : visibleList[0]?.id || '';
      setActiveBoardId(target);
      if (target) {
        const d = await api.stdGetBoard(target);
        if (!deletedBoardIdsRef.current.has(target)) {
          setDetail(d);
        }
      } else {
        setDetail(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '표준화실 데이터를 불러오지 못했습니다.');
    } finally {
      setLoading(false);
    }
  }, [activeBoardId]);

  const refreshActiveBoard = useCallback(async (bid = activeBoardId) => {
    if (!bid) return;
    if (deletedBoardIdsRef.current.has(bid)) {
      await loadBoards();
      return;
    }
    try {
      const [d, list, mems] = await Promise.all([
        api.stdGetBoard(bid),
        api.stdListBoards(),
        api.stdListCrossMemories('', 'pending'),
      ]);
      if (deletedBoardIdsRef.current.has(bid)) {
        await loadBoards();
        return;
      }
      setDetail(d);
      setBoards(list.filter((b) => !deletedBoardIdsRef.current.has(b.id)));
      setGlobalMemories(mems);
    } catch {
      // ignore
    }
  }, [activeBoardId, loadBoards]);

  useEffect(() => {
    void loadBoards(initialBoardId || undefined);
  }, []);

  useEffect(() => {
    if (initialBoardId && boards.some((b) => b.id === initialBoardId)) {
      void handleSelectBoard(initialBoardId);
    }
  }, [initialBoardId]);

  useEffect(() => {
    if (refreshTick > 0) {
      if (activeBoardId && !deletedBoardIdsRef.current.has(activeBoardId)) {
        void refreshActiveBoard(activeBoardId);
      } else {
        void loadBoards();
      }
    }
  }, [refreshTick]);

  const filteredBoards = useMemo(() => {
    if (groupFilter === 'all') return boards;
    if (groupFilter === 'public') return boards.filter((b) => !b.group_id);
    return boards.filter((b) => b.group_id === groupFilter);
  }, [boards, groupFilter]);

  useEffect(() => {
    if (!previewPub?.id) {
      setPreviewHtml('');
      setPreviewError('');
      setPreviewLoading(false);
      return;
    }
    const ctrl = new AbortController();
    setPreviewLoading(true);
    setPreviewError('');
    setPreviewHtml('');
    fetch(`/api/std/publications/${encodeURIComponent(previewPub.id)}/preview`, {
      headers: authHeaders(),
      credentials: 'include',
      signal: ctrl.signal,
    })
      .then(async (res) => {
        if (!res.ok) {
          throw new Error(`미리보기를 불러오지 못했습니다 (HTTP ${res.status}).`);
        }
        return res.text();
      })
      .then((html) => {
        if (!ctrl.signal.aborted) setPreviewHtml(html);
      })
      .catch((err) => {
        if (!ctrl.signal.aborted) {
          setPreviewError(err instanceof Error ? err.message : '미리보기 로드 실패');
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setPreviewLoading(false);
      });
    return () => ctrl.abort();
  }, [previewPub?.id]);

  const openConfigModal = async () => {
    if (stdConfig) {
      setShowConfigModal(true);
      return;
    }
    try {
      const cfg = await api.stdGetConfig();
      setStdConfig(cfg);
      setShowConfigModal(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : '표준화실 설정을 불러오지 못했습니다.');
    }
  };

  const openCreateBoardModal = () => {
    if (!isAdmin && leaderGroups.length > 0 && !newGroupId) {
      setNewGroupId(leaderGroups[0].id);
    }
    setShowCreateModal(true);
  };

  const resetBoardTransientState = () => {
    stopBulkPoll();
    setBulkJob(null);
    setSelectedSubIds([]);
    setSubPage(1);
    setSubSearch('');
    setSubFolderFilter('all');
    setSubClusterFilter('all');
    setSubTypeFilter('all');
    setSubDupOnly(false);
    setExpandedSubId('');
    setFullTextBySubId({});
    setPreviewPub(null);
    setPreviewHtml('');
    setPreviewError('');
    setError('');
  };

  const handleSelectBoard = async (bid: string) => {
    setShowGlobalMemoryView(false);
    setActiveBoardId(bid);
    resetBoardTransientState();
    try {
      const d = await api.stdGetBoard(bid);
      setDetail(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : '게시글을 불러오지 못했습니다.');
    }
  };

  const handleCreateBoard = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newTitle.trim().length < 2 || busy) return;
    setBusy(true);
    setError('');
    try {
      const created = await api.stdCreateBoard({
        title: newTitle.trim(),
        category: newCat.trim() || '일반 행정',
        work_type: newWorkType.trim() || '규정·서식 표준화',
        group_id: isAdmin ? newGroupId : newGroupId || leaderGroups[0]?.id || '',
        description: newDesc.trim(),
        guidelines: newGuide.trim(),
        deadline: newDeadline.trim(),
        quorum_target: Math.max(0, Number(newQuorumTarget) || 0),
        vote_visibility: newVoteVis,
        submission_anonymous: newSubAnon,
        allow_vote_change: newAllowChange,
        auto_route_enabled: newAutoRoute,
      });
      setShowCreateModal(false);
      setNewTitle('');
      setNewDesc('');
      setNewGuide('');
      setNewDeadline('');
      setNewQuorumTarget(0);
      await loadBoards(created.id);
      const wakeCount = created.matched_memories?.length || 0;
      flashNotice(
        wakeCount > 0
          ? `새 게시글이 개설되었으며, AI가 기억해 둔 연관 파일 ${wakeCount}건을 자동으로 찾아냈습니다.`
          : `새 행정 표준화 모집 게시글 "${created.title}"이 개설되었습니다.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : '게시글 생성 실패');
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    return () => {
      if (bulkPollTimerRef.current !== null) {
        window.clearTimeout(bulkPollTimerRef.current);
        bulkPollTimerRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    setSubPage(1);
  }, [subSearch, subFolderFilter, subClusterFilter, subTypeFilter, subDupOnly, activeBoardId]);

  const getQueuedRelPath = (f: File): string => {
    const stored = queuedRelPathsRef.current.get(f);
    if (stored) return stored;
    const wPath = (f as File & { webkitRelativePath?: string }).webkitRelativePath || '';
    return wPath;
  };

  const stopBulkPoll = () => {
    if (bulkPollTimerRef.current !== null) {
      window.clearTimeout(bulkPollTimerRef.current);
      bulkPollTimerRef.current = null;
    }
  };

  const pollBulkJob = useCallback(
    (jobId: string, initialBoardId: string) => {
      stopBulkPoll();
      pollFailCountRef.current = 0;
      const tick = async () => {
        try {
          const j = await api.getJob(jobId);
          pollFailCountRef.current = 0;
          setBulkJob({
            id: j.id,
            status: j.status,
            progress: j.progress ?? 0,
            processed: j.processed,
            total: j.total,
            succeeded: j.succeeded,
            skipped_duplicates: j.skipped_duplicates,
            failed: j.failed,
            skipped_count: j.skipped_count,
            skipped_items: j.skipped_items,
            current_file: j.current_file,
            message: j.message || '',
            error: j.error || '',
          });
          if (j.status === 'done') {
            stopBulkPoll();
            await refreshActiveBoard(initialBoardId);
            flashNotice(j.message || '대량 처리가 완료되었습니다.');
            return;
          }
          if (j.status === 'cancelled') {
            stopBulkPoll();
            await refreshActiveBoard(initialBoardId);
            flashNotice(j.message || '작업이 취소되었습니다.');
            return;
          }
          if (j.status === 'interrupted' || j.status === 'partial_error') {
            stopBulkPoll();
            await refreshActiveBoard(initialBoardId);
            setError(
              j.error ||
                j.message ||
                (j.status === 'interrupted'
                  ? '이전 작업이 중단되었습니다. [실패 재시도] 또는 다시 업로드를 진행해 주세요.'
                  : '일부 파일 처리에 실패했습니다. [실패 재시도]로 복구할 수 있습니다.')
            );
            return;
          }
          if (j.status === 'error') {
            stopBulkPoll();
            setError(j.error || j.message || '대량 처리 중 오류가 발생했습니다.');
            return;
          }
        } catch {
          pollFailCountRef.current += 1;
          if (pollFailCountRef.current >= 5) {
            stopBulkPoll();
            setError('작업 진행률 조회에 연속 5회 실패했습니다. 새로고침 후 다시 확인해 주세요.');
            return;
          }
        }
        bulkPollTimerRef.current = window.setTimeout(() => void tick(), 700);
      };
      void tick();
    },
    [refreshActiveBoard]
  );

  useEffect(() => {
    if (!activeBoardId) return;
    let alive = true;
    api
      .listStdJobs(activeBoardId)
      .then((res) => {
        if (!alive || !Array.isArray(res.jobs) || res.jobs.length === 0) return;
        const latest = res.jobs[0] as Record<string, unknown>;
        const st = String(latest.status || '');
        const jid = String(latest.id || '');
        if (!jid || !['running', 'interrupted', 'partial_error'].includes(st)) return;
        const total = Number(latest.total_count ?? latest.total ?? 0);
        const done = Number(latest.done_count ?? latest.processed ?? 0);
        const failed = Number(latest.error_count ?? latest.failed ?? 0);
        setBulkJob({
          id: jid,
          status: st,
          progress: total > 0 ? Math.min(100, Math.round(((done + failed) / total) * 100)) : 0,
          processed: done + failed,
          total,
          succeeded: done,
          failed,
          message:
            st === 'running'
              ? '진행 중인 대량 작업을 이어서 추적합니다...'
              : st === 'interrupted'
                ? '서버 재시작 등으로 중단된 작업이 있습니다.'
                : `일부 항목(${failed}건)이 실패했습니다.`,
          error: String(latest.error_msg || ''),
        });
        if (st === 'running') {
          pollBulkJob(jid, activeBoardId);
        }
      })
      .catch(() => {
        // ignore transient job check failures
      });
    return () => {
      alive = false;
    };
  }, [activeBoardId, pollBulkJob]);

  const addQueuedFiles = (incoming: FileList | File[] | Array<{ file: File; relPath?: string }>) => {
    const arr: Array<File | { file: File; relPath?: string }> = Array.isArray(incoming)
      ? incoming
      : Array.from(incoming || []);
    if (arr.length === 0) return;
    setShowSubComposer(true);
    setSubFiles((prev) => {
      const seen = new Set(
        prev.map((f) => `${getQueuedRelPath(f) || f.name}:${f.size}`)
      );
      const next = [...prev];
      let overflow = 0;
      for (const item of arr) {
        const f = item instanceof File ? item : item.file;
        const explicitRel = item instanceof File ? '' : item.relPath || '';
        const rel =
          explicitRel ||
          (f as File & { webkitRelativePath?: string }).webkitRelativePath ||
          '';
        if (rel) queuedRelPathsRef.current.set(f, rel);
        const key = `${rel || f.name}:${f.size}`;
        if (!seen.has(key)) {
          if (STD_MAX_BULK_FILES > 0 && next.length >= STD_MAX_BULK_FILES) {
            overflow += 1;
            continue;
          }
          seen.add(key);
          next.push(f);
        }
      }
      if (overflow > 0 && STD_MAX_BULK_FILES > 0) {
        flashNotice(`최대 ${STD_MAX_BULK_FILES}개까지 한 번에 등록할 수 있습니다. (초과 ${overflow}개 제외)`);
      }
      return next;
    });
  };

  const collectDroppedEntries = async (
    dt: DataTransfer
  ): Promise<Array<{ file: File; relPath: string }>> => {
    const items = dt.items ? Array.from(dt.items) : [];
    const hasEntries = items.some(
      (it) => typeof (it as DataTransferItem & { webkitGetAsEntry?: () => FileSystemEntry | null }).webkitGetAsEntry === 'function'
    );
    if (!hasEntries) {
      return Array.from(dt.files || []).map((file) => ({ file, relPath: '' }));
    }

    const collected: Array<{ file: File; relPath: string }> = [];
    const readEntry = async (entry: FileSystemEntry, prefix: string): Promise<void> => {
      if (STD_MAX_BULK_FILES > 0 && collected.length >= STD_MAX_BULK_FILES) return;
      if (entry.isFile) {
        const file = await new Promise<File | null>((resolve) => {
          (entry as FileSystemFileEntry).file(
            (f) => resolve(f),
            () => resolve(null)
          );
        });
        if (file) {
          collected.push({ file, relPath: prefix ? `${prefix}/${file.name}` : file.name });
        }
      } else if (entry.isDirectory) {
        const reader = (entry as FileSystemDirectoryEntry).createReader();
        const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
        let batch: FileSystemEntry[] = [];
        do {
          batch = await new Promise<FileSystemEntry[]>((resolve) => {
            reader.readEntries(
              (entries) => resolve(entries || []),
              () => resolve([])
            );
          });
          for (const child of batch) {
            await readEntry(child, nextPrefix);
            if (STD_MAX_BULK_FILES > 0 && collected.length >= STD_MAX_BULK_FILES) return;
          }
        } while (batch.length > 0);
      }
    };

    const roots: FileSystemEntry[] = [];
    for (const it of items) {
      const entry = (it as DataTransferItem & { webkitGetAsEntry?: () => FileSystemEntry | null }).webkitGetAsEntry?.();
      if (entry) roots.push(entry);
    }
    if (roots.length === 0) {
      return Array.from(dt.files || []).map((file) => ({ file, relPath: '' }));
    }
    for (const r of roots) {
      await readEntry(r, '');
      if (STD_MAX_BULK_FILES > 0 && collected.length >= STD_MAX_BULK_FILES) break;
    }
    return collected;
  };

  const handleSubmitFile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBoardId || (subFiles.length === 0 && !subTitle.trim() && !subNotes.trim()) || busy) return;
    setBusy(true);
    setError('');
    setUploadProgressText('');
    try {
      const useBulkEndpoint =
        subFiles.length > 1 ||
        subFiles.some((f) => isZipFile(f.name) || Boolean(getQueuedRelPath(f)));

      if (useBulkEndpoint) {
        const hasZip = subFiles.some((f) => isZipFile(f.name));
        const totalSelected = subFiles.length;
        const totalChunks = Math.max(1, Math.ceil(totalSelected / STD_UPLOAD_CHUNK_SIZE));
        let finalJobId = '';
        let totalQueued = 0;
        let totalSkipped = 0;
        const mergedSkipped: Array<{ path: string; reason: string }> = [];

        if (!hasZip && totalSelected > 1) {
          // LV.14: Unified Single-Session Streaming Upload (1 job for up to 3,000 files!)
          const sess = await api.stdCreateUploadSession(activeBoardId, {
            total_expected: totalSelected,
            use_ai: bulkAiMode === 'ai',
            skip_duplicates: bulkSkipDuplicates,
          });
          for (let ci = 0; ci < totalChunks; ci++) {
            const slice = subFiles.slice(ci * STD_UPLOAD_CHUNK_SIZE, (ci + 1) * STD_UPLOAD_CHUNK_SIZE);
            setUploadProgressText(
              `통합 세션 전송 ${ci + 1}/${totalChunks} (${Math.min((ci + 1) * STD_UPLOAD_CHUNK_SIZE, totalSelected)}/${totalSelected}건)...`
            );
            const relPaths = slice.map((f) => getQueuedRelPath(f) || f.name);
            const chunkRes = await api.stdUploadSessionChunk(sess.session_id, slice, relPaths, ci);
            totalQueued = chunkRes.total_staged;
            totalSkipped += chunkRes.skipped_count;
          }
          const committed = await api.stdCommitUploadSession(sess.session_id);
          finalJobId = committed.job_id;
          totalQueued = committed.total;
          totalSkipped = committed.skipped_count;
          for (const sk of committed.skipped_items || []) {
            if (mergedSkipped.length < 50) mergedSkipped.push({ path: sk.name, reason: sk.reason });
          }
        } else {
          for (let ci = 0; ci < totalChunks; ci++) {
            const slice = subFiles.slice(ci * STD_UPLOAD_CHUNK_SIZE, (ci + 1) * STD_UPLOAD_CHUNK_SIZE);
            setUploadProgressText(
              totalChunks > 1
                ? `대량 파일 배치 ${ci + 1}/${totalChunks} 전송 중 (${Math.min((ci + 1) * STD_UPLOAD_CHUNK_SIZE, totalSelected)}/${totalSelected}건)...`
                : `대량 파일 ${totalSelected}건 전송 중...`
            );
            const fd = new FormData();
            const relPaths: string[] = [];
            for (const f of slice) {
              fd.append('files', f);
              relPaths.push(getQueuedRelPath(f) || f.name);
            }
            fd.append('relative_paths_json', JSON.stringify(relPaths));
            fd.append('notes', subNotes.trim());
            fd.append('ai_mode', bulkAiMode);
            fd.append('skip_duplicates', bulkSkipDuplicates ? 'true' : 'false');

            const res = await api.stdBulkSubmit(activeBoardId, fd);
            finalJobId = res.job_id;
            totalQueued += res.queued;
            totalSkipped += res.skipped_count;
            if (mergedSkipped.length < 50 && res.skipped_items?.length) {
              mergedSkipped.push(...res.skipped_items.slice(0, 50 - mergedSkipped.length));
            }
          }
        }

        if (!finalJobId) return;
        setSubTitle('');
        setSubNotes('');
        setSubFiles([]);
        setUploadProgressText('');
        if (fileRef.current) fileRef.current.value = '';
        if (folderRef.current) folderRef.current.value = '';
        setShowSkippedDetails(false);
        setBulkJob({
          id: finalJobId,
          status: 'running',
          progress: 0,
          processed: 0,
          total: totalQueued,
          succeeded: 0,
          skipped_duplicates: 0,
          failed: 0,
          skipped_count: totalSkipped,
          skipped_items: mergedSkipped,
          current_file: '',
          message:
            totalChunks > 1
              ? `총 ${totalQueued}건 통합 세션 병렬 처리 시작...`
              : `대량 자료 ${totalQueued}건 처리 시작 (제외/미지원 ${totalSkipped}건)...`,
          error: '',
        });
        pollBulkJob(finalJobId, activeBoardId);
        return;
      }

      const f = subFiles[0] || null;
      setUploadProgressText(
        f
          ? `처리 중: ${f.name} (내용 추출 · AI 분석 중...)`
          : '현장 의견 등록 및 AI 분석 중...'
      );
      const res = await api.stdSubmit(activeBoardId, {
        title: subTitle.trim(),
        notes: subNotes.trim(),
        file: f,
        use_ai: bulkAiMode === 'ai',
      });
      const totalMem = res.analysis?.memories?.length || 0;
      const totalAuto = res.analysis?.auto_applied_count || 0;
      const dupMsg = res.duplicate_of
        ? ` · 참고: 기존 '${res.duplicate_of.title}'와 동일 파일 감지`
        : '';

      setSubTitle('');
      setSubNotes('');
      setSubFiles([]);
      setUploadProgressText('');
      if (fileRef.current) fileRef.current.value = '';
      if (folderRef.current) folderRef.current.value = '';
      await refreshActiveBoard();

      flashNotice(
        totalAuto > 0
          ? `제출 완료 · AI가 고신뢰도 교차 분류 ${totalAuto}건을 자동 배치했습니다(되돌리기 가능)${dupMsg}`
          : totalMem > 0
            ? `제출 완료 · AI가 타 분류 추천 ${totalMem}건을 교차 기억함에 기록했습니다${dupMsg}`
            : `행정 자료 제출 및 분석이 완료되었습니다${dupMsg}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : '제출 처리 오류');
    } finally {
      setUploadProgressText('');
      setBusy(false);
    }
  };

  const handleBulkAnalyzeSelected = async (ids: string[]) => {
    if (!activeBoardId || ids.length === 0 || busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.stdBulkAnalyzeSubmissions(activeBoardId, ids, true);
      setBulkJob({
        id: res.job_id,
        status: 'running',
        progress: 0,
        processed: 0,
        total: res.total,
        succeeded: 0,
        failed: 0,
        message: `선택한 자료 ${res.total}건 AI 정밀 재분석 시작...`,
        error: '',
      });
      pollBulkJob(res.job_id, activeBoardId);
    } catch (err) {
      setError(err instanceof Error ? err.message : '일괄 재분석 시작 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleToggleExpandSub = async (s: StdSubmission) => {
    if (expandedSubId === s.id) {
      setExpandedSubId('');
      return;
    }
    setExpandedSubId(s.id);
    const totalLen = s.extracted_text_len || 0;
    const loadedLen = s.extracted_text?.length || 0;
    if (totalLen > loadedLen && !fullTextBySubId[s.id]) {
      setLoadingSubTextId(s.id);
      try {
        const full = await api.stdGetSubmission(s.id);
        setFullTextBySubId((prev) => ({ ...prev, [s.id]: full.extracted_text || '' }));
      } catch {
        // fallback to lean preview
      } finally {
        setLoadingSubTextId((prev) => (prev === s.id ? '' : prev));
      }
    }
  };

  const duplicateMeta = useMemo(() => {
    const subs = detail?.submissions || [];
    const byHash = new Map<string, StdSubmission[]>();
    for (const s of subs) {
      const h = (s.file_hash || '').trim();
      if (!h) continue;
      const list = byHash.get(h) || [];
      list.push(s);
      byHash.set(h, list);
    }
    const newerDupIds = new Set<string>();
    const allDupGroupIds = new Set<string>();
    byHash.forEach((group) => {
      if (group.length <= 1) return;
      const sorted = [...group].sort((a, b) => (a.created_at || '').localeCompare(b.created_at || ''));
      sorted.forEach((item, idx) => {
        allDupGroupIds.add(item.id);
        if (idx > 0) newerDupIds.add(item.id);
      });
    });
    return { newerDupIds, allDupGroupIds };
  }, [detail?.submissions]);

  const clusterCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const s of detail?.submissions || []) {
      const k = (s.ai_cluster_key || '').trim() || '미분류';
      counts.set(k, (counts.get(k) || 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
  }, [detail?.submissions]);

  const folderSummary = useMemo(() => {
    const subs = detail?.submissions || [];
    const hasAnyFolder = subs.some((s) => Boolean((s.meta?.rel_folder || '').trim()));
    if (!hasAnyFolder) return [] as Array<{ path: string; label: string; count: number; depth: number }>;
    const counts = new Map<string, number>();
    let rootCount = 0;
    for (const s of subs) {
      const rf = (s.meta?.rel_folder || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '').trim();
      if (!rf) {
        rootCount += 1;
        continue;
      }
      const parts = rf.split('/').filter(Boolean);
      let acc = '';
      for (const p of parts) {
        acc = acc ? `${acc}/${p}` : p;
        counts.set(acc, (counts.get(acc) || 0) + 1);
      }
    }
    const items = Array.from(counts.entries())
      .sort((a, b) => a[0].localeCompare(b[0], 'ko'))
      .map(([path, count]) => {
        const parts = path.split('/');
        return { path, label: parts[parts.length - 1], count, depth: Math.max(0, parts.length - 1) };
      });
    if (rootCount > 0) {
      items.unshift({ path: '__root__', label: '최상위 (폴더 없음)', count: rootCount, depth: 0 });
    }
    return items;
  }, [detail?.submissions]);

  const filteredSubmissions = useMemo(() => {
    const q = subSearch.trim().toLowerCase();
    return (detail?.submissions || []).filter((s) => {
      if (subDupOnly && !duplicateMeta.allDupGroupIds.has(s.id)) return false;
      if (subFolderFilter !== 'all') {
        const rf = (s.meta?.rel_folder || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '').trim();
        if (subFolderFilter === '__root__') {
          if (rf) return false;
        } else if (rf !== subFolderFilter && !rf.startsWith(`${subFolderFilter}/`)) {
          return false;
        }
      }
      if (subClusterFilter !== 'all') {
        const ck = (s.ai_cluster_key || '').trim() || '미분류';
        if (ck !== subClusterFilter) return false;
      }
      if (subTypeFilter !== 'all') {
        const ext = (s.file_type || '').toLowerCase();
        const isImg = isImageSubmission(s);
        if (subTypeFilter === 'pdf' && ext !== 'pdf') return false;
        if (subTypeFilter === 'doc' && !['docx', 'doc', 'hwpx', 'hwp', 'txt', 'md'].includes(ext)) return false;
        if (subTypeFilter === 'sheet' && !['xlsx', 'xls', 'csv'].includes(ext)) return false;
        if (subTypeFilter === 'pptx' && ext !== 'pptx' && !s.meta?.is_pptx) return false;
        if (subTypeFilter === 'image' && !isImg) return false;
      }
      if (q) {
        const hay = [
          s.title,
          s.file_name,
          s.meta?.rel_folder || '',
          s.ai_summary,
          s.ai_cluster_key,
          ...(s.ai_tags || []),
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [detail?.submissions, subSearch, subFolderFilter, subClusterFilter, subTypeFilter, subDupOnly, duplicateMeta]);

  const totalSubPages = Math.max(1, Math.ceil(filteredSubmissions.length / STD_PAGE_SIZE));
  const safeSubPage = Math.min(subPage, totalSubPages);
  const pagedSubmissions = useMemo(() => {
    const start = (safeSubPage - 1) * STD_PAGE_SIZE;
    return filteredSubmissions.slice(start, start + STD_PAGE_SIZE);
  }, [filteredSubmissions, safeSubPage]);

  const totalQueuedBytes = useMemo(
    () => subFiles.reduce((acc, f) => acc + (f.size || 0), 0),
    [subFiles]
  );

  const allFilteredSelected =
    filteredSubmissions.length > 0 &&
    filteredSubmissions.every((s) => selectedSubIds.includes(s.id));

  const handleSaveSubmissionEdit = async (subId: string, reanalyze = false) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await api.stdUpdateSubmission(subId, {
        title: editSubTitle.trim() || undefined,
        notes: editSubNotes,
        ai_cluster_key: editSubCluster.trim(),
        reanalyze,
      });
      setEditingSubId('');
      await refreshActiveBoard();
      flashNotice(reanalyze ? '자료 수정 및 AI 재분석이 완료되었습니다.' : '제출 자료 정보가 수정되었습니다.');
    } catch (err) {
      setError(err instanceof Error ? err.message : '제출 자료 수정 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleReanalyzeSubmission = async (sub: StdSubmission) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await api.stdUpdateSubmission(sub.id, { reanalyze: true, use_ai: true });
      await refreshActiveBoard();
      flashNotice(`"${sub.title}" 자료의 AI 요약·분류 재분석이 완료되었습니다.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'AI 재분석 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleApplyMemory = async (
    mem: StdCrossMemory,
    action: 'move' | 'copy' | 'merge' | 'dismiss' | 'revert'
  ) => {
    const targetId = memTargetOverrides[mem.id] || mem.target_board_id || activeBoardId;
    if (action !== 'dismiss' && action !== 'revert' && !targetId) {
      setError('대상 모집 게시글을 먼저 선택해 주세요.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await api.stdApplyMemory(mem.id, { action, target_board_id: targetId });
      await refreshActiveBoard();
      const labels: Record<string, string> = {
        move: '다른 분류로 이동 완료',
        copy: '병행 복사 완료',
        merge: '통합 병합 완료',
        dismiss: '제안 보류 처리됨',
        revert: '작업이 원래대로 되돌려졌습니다',
      };
      flashNotice(labels[action] || '처리 완료');
    } catch (err) {
      setError(err instanceof Error ? err.message : '교차 정리 실행 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleBatchAction = async (action: 'move' | 'copy' | 'merge') => {
    if (selectedSubIds.length === 0 || !batchTargetBoardId || busy) return;
    setBusy(true);
    setError('');
    try {
      await api.stdBatchAction({
        action,
        submission_ids: selectedSubIds,
        target_board_id: batchTargetBoardId,
        merged_title: batchMergedTitle.trim(),
      });
      setSelectedSubIds([]);
      setBatchMergedTitle('');
      await refreshActiveBoard();
      flashNotice(
        action === 'move'
          ? '선택 자료를 대상 게시글로 이동했습니다.'
          : action === 'copy'
            ? '선택 자료를 대상 게시글에 병행 복사했습니다.'
            : '선택 자료를 대상 게시글에 통합 병합했습니다.'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : '일괄 작업 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateProposals = async () => {
    if (!activeBoardId || busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.stdGenerateProposals(activeBoardId, true);
      await refreshActiveBoard();
      setSubTab('voting');
      flashNotice(
        res.count > 0
          ? `유사 규격 ${res.count}개 안건과 AI 통합 개선안이 자동 생성되었습니다.`
          : '새로 묶을 미등록 규격이 없거나 제출 자료가 부족합니다.'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : '투표 안건 생성 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateManualProposal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBoardId || busy) return;
    if (!propTitle.trim() || !propOptA.trim()) {
      setError('안건 제목과 A안 내용을 모두 입력해 주세요.');
      return;
    }
    setError('');
    setBusy(true);
    try {
      const opts = [{ label: 'A안', title: propOptA.trim(), content_md: propOptA.trim() }];
      if (propOptB.trim()) opts.push({ label: 'B안', title: propOptB.trim(), content_md: propOptB.trim() });
      await api.stdCreateProposal(activeBoardId, {
        cluster_title: propTitle.trim(),
        category_tag: detail?.board.category || '공통 규격',
        summary: '관리자가 직접 개설한 표준 규격 투표 안건입니다.',
        options: opts,
      });
      setPropTitle('');
      setPropOptA('');
      setPropOptB('');
      setShowManualProposal(false);
      await refreshActiveBoard();
      flashNotice('새 투표 안건이 등록되었습니다.');
    } catch (err) {
      setError(err instanceof Error ? err.message : '안건 등록 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleVote = async (proposalId: string, optionId: string) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const comment = (voteComments[proposalId] || '').trim();
      await api.stdCastVote(proposalId, optionId, comment);
      if (comment) {
        setVoteComments((prev) => ({ ...prev, [proposalId]: '' }));
      }
      await refreshActiveBoard();
      flashNotice('투표가 반영되었습니다.');
    } catch (err) {
      setError(err instanceof Error ? err.message : '투표 처리 오류');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveOptionEdit = async (optionId: string) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await api.stdUpdateProposalOption(optionId, {
        title: editOptTitle.trim() || undefined,
        content_md: editOptContent,
      });
      setEditingOptionId('');
      await refreshActiveBoard();
      flashNotice('후보안 문구가 저장되었습니다.');
    } catch (err) {
      setError(err instanceof Error ? err.message : '후보안 문구 수정 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleAddComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBoardId || commentText.trim().length < 2 || busy) return;
    setBusy(true);
    try {
      await api.stdAddComment(activeBoardId, { content: commentText.trim(), kind: commentKind });
      setCommentText('');
      await refreshActiveBoard();
    } catch (err) {
      setError(err instanceof Error ? err.message : '의견 등록 실패');
    } finally {
      setBusy(false);
    }
  };

  const _buildCompilePayload = () => {
    const customSlotsArr =
      compileApprovalPresetId === '__custom__'
        ? compileCustomSlots
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean)
        : undefined;
    return {
      version_label: compileVersion.trim(),
      custom_directives: compileDirectives.trim(),
      approval_preset_id:
        compileApprovalPresetId && compileApprovalPresetId !== '__custom__' ? compileApprovalPresetId : '',
      custom_approval_slots: customSlotsArr,
      include_images: compileIncludeImages,
    };
  };

  const handleCompilePdf = async (mode: 'direct' | 'draft' = 'direct') => {
    if (!activeBoardId || compiling) return;
    setCompiling(true);
    setCompileStages([]);
    setError('');
    try {
      const endpoint =
        mode === 'draft'
          ? `/api/std/boards/${encodeURIComponent(activeBoardId)}/compile/draft-stream`
          : `/api/std/boards/${encodeURIComponent(activeBoardId)}/compile/stream`;
      const res = await fetch(endpoint, {
        method: 'POST',
        credentials: 'include',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(_buildCompilePayload()),
      });
      if (!res.ok || !res.body) {
        if (res.status === 409) {
          const gateB64 = res.headers.get('X-Lexia-Gate-Detail');
          if (gateB64) {
            try {
              const bin = Uint8Array.from(atob(gateB64), (c) => c.charCodeAt(0));
              const decoded = JSON.parse(new TextDecoder().decode(bin)) as { code?: string; message?: string; current_voters?: number; quorum_target?: number; cluster_title?: string };
              setSubTab('voting');
              throw new Error(decoded.message || '정족수 미달 또는 투표 동률로 편찬이 보류되었습니다.');
            } catch (parseErr) {
              if (parseErr instanceof Error && parseErr.message) throw parseErr;
            }
          }
          const errBody = await res.json().catch(() => null);
          setSubTab('voting');
          throw new Error(String(errBody?.detail || '정족수 미달 또는 투표 동률로 편찬이 보류되었습니다.'));
        }
        throw new Error(`편찬 요청 오류 (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx: number;
        while ((idx = buf.indexOf('\n\n')) !== -1) {
          const block = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          let ev = 'message';
          let dataStr = '';
          for (const ln of block.split('\n')) {
            if (ln.startsWith('event:')) ev = ln.slice(6).trim();
            else if (ln.startsWith('data:')) dataStr += ln.slice(5).trim();
          }
          if (!dataStr) continue;
          let payload: Record<string, any>;
          try {
            payload = JSON.parse(dataStr);
          } catch {
            continue;
          }
          if (ev === 'stage') {
            setCompileStages((prev) => [...prev, payload as { stage: number; role: string; message: string }]);
          } else if (ev === 'draft') {
            setDraftSession({
              version_label: payload.version_label || compileVersion.trim() || 'v1.0',
              manuscript: payload.manuscript,
              law_audit: payload.law_audit || [],
              vote_summary: payload.vote_summary || [],
              ai_engine: payload.ai_engine || 'edited-manuscript',
            });
            flashNotice('원고 초안과 v4.0 법규 감사가 준비되었습니다. 검토·수정 후 최종 조판해 주세요.');
          } else if (ev === 'done') {
            setCompileVersion('');
            await refreshActiveBoard();
            if (payload.publication) setPreviewPub(payload.publication);
            flashNotice('4역할 전문가 위원회 정규 PDF · Word · 한글(HWPX) 3종 편찬이 완료되었습니다!');
          } else if (ev === 'error') {
            setError(payload.message || '편찬 오류');
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PDF 편찬 실패');
    } finally {
      setCompiling(false);
    }
  };

  const handleFinalizeEditedDraft = async (edited: StdManuscriptDraft, version: string) => {
    if (!activeBoardId || !draftSession || finalizingDraft) return;
    setFinalizingDraft(true);
    setError('');
    try {
      const cfg = _buildCompilePayload();
      const res = await api.stdFinalizeManuscript(activeBoardId, {
        version_label: version.trim() || draftSession.version_label,
        manuscript: edited,
        law_audit: draftSession.law_audit,
        vote_summary: draftSession.vote_summary,
        approval_preset_id: cfg.approval_preset_id,
        custom_approval_slots: cfg.custom_approval_slots,
        ai_engine: `${draftSession.ai_engine}+edited`,
        include_images: compileIncludeImages,
      });
      setDraftSession(null);
      setCompileVersion('');
      await refreshActiveBoard();
      if (res.publication) setPreviewPub(res.publication);
      flashNotice('직접 편집한 원고로 PDF · Word · 한글(HWPX) 3종 조판이 완료되었습니다!');
    } catch (err) {
      setError(err instanceof Error ? err.message : '최종 조판 실패');
    } finally {
      setFinalizingDraft(false);
    }
  };

  const handleOpenDiffModal = async (pub: StdPublication) => {
    if (pub.diff_report && (pub.diff_report.rows?.length || 0) > 0) {
      setDiffModalState({ title: `${pub.title} (${pub.version_label})`, diff: pub.diff_report });
      return;
    }
    try {
      const res = await api.stdGetPublicationDiff(pub.id);
      setDiffModalState({ title: `${res.title} (${res.version_label})`, diff: res.diff_report || {} });
    } catch (err) {
      setError(err instanceof Error ? err.message : '신·구조문 대조표를 불러오지 못했습니다.');
    }
  };

  const handleRegisterFormsToVault = async (pub: StdPublication) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.stdRegisterPublicationForms(pub.id, activeNotebookId);
      onQaDocumentsUpdated();
      await refreshActiveBoard();
      flashNotice(`표준 서식 ${res.registered_count}종이 오른쪽 [서식·표 보관함]에 등록되었습니다.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : '서식 보관함 등록 실패');
    } finally {
      setBusy(false);
    }
  };

  const handlePublishToQa = async (pub: StdPublication) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const replaceId = publishReplaceMap[pub.id] || '';
      const res = await api.stdPublishToQa(pub.id, {
        notebook_id: activeNotebookId,
        replace_doc_id: replaceId,
        title: `${pub.title} (${pub.version_label})`,
      });
      onQaDocumentsUpdated();
      await refreshActiveBoard();
      flashNotice(`"${res.document.title}"이(가) [행정 Q&A] 검색 자료에 정식 편입·색인되었습니다.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : '행정 Q&A 편입 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleVerifySeal = async (pubId: string) => {
    try {
      const res = await api.stdVerifySeal(pubId).catch(() => api.stdGetSeal(pubId));
      setSealResults((prev) => ({ ...prev, [pubId]: res }));
      flashNotice(res.valid ? 'SHA-256 의결 봉인 해시가 무결성 검증을 통과했습니다.' : '봉인 검증에 주의가 필요합니다.');
    } catch (err) {
      setError(err instanceof Error ? err.message : '봉인 검증 정보를 불러오지 못했습니다.');
    }
  };

  const handleForkPub = async (pub: StdPublication) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.stdForkPublication(pub.id);
      if (res.manuscript) {
        setDraftSession({
          version_label: `${pub.version_label}-rev`,
          manuscript: res.manuscript,
          law_audit: pub.law_audit || [],
          vote_summary: [],
          ai_engine: 'forked-revision',
        });
      }
      await loadBoards(res.board_id || activeBoardId);
      flashNotice(`"${pub.version_label}" 판본에서 새 개정 초안을 분기(Fork)했습니다.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : '판본 분기에 실패했습니다.');
    } finally {
      setBusy(false);
    }
  };

  const handleCompareAnyPubs = async () => {
    if (!detail || detail.publications.length < 2 || comparingPubs) return;
    const leftId = compareLeftPubId || detail.publications[1]?.id || '';
    const rightId = compareRightPubId || detail.publications[0]?.id || '';
    if (!leftId || !rightId || leftId === rightId) return;
    setComparingPubs(true);
    try {
      const res = await api.stdComparePublications(leftId, rightId);
      const lPub = detail.publications.find((p) => p.id === leftId);
      const rPub = detail.publications.find((p) => p.id === rightId);
      setDiffModalState({
        title: `${lPub?.version_label || 'A'} ↔ ${rPub?.version_label || 'B'}`,
        diff: res.diff_report || {},
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : '판본 간 비교를 불러오지 못했습니다.');
    } finally {
      setComparingPubs(false);
    }
  };

  const handleRetryFailedJob = async (jobId: string) => {
    if (retryingJob) return;
    setRetryingJob(true);
    setError('');
    try {
      const res = await api.stdRetryFailedJob(jobId);
      if (res.retried === 0) {
        flashNotice('재시도할 실패 항목이 없습니다.');
      } else if (res.failed > 0) {
        setError(`재시도 ${res.retried}건 중 성공 ${res.succeeded}건, 여전히 실패 ${res.failed}건입니다.`);
      } else {
        flashNotice(`재시도 ${res.retried}건 모두 성공 (${res.succeeded}건 처리됨).`);
      }
      await refreshActiveBoard();
    } catch (err) {
      setError(err instanceof Error ? err.message : '실패 항목 재시도에 실패했습니다.');
    } finally {
      setRetryingJob(false);
    }
  };

  const pendingForCurrentBoard = useMemo(
    () => (detail?.memories || []).filter((m) => m.status === 'pending'),
    [detail]
  );

  // D2 Keyboard Triage Shortcuts: j/ArrowDown, k/ArrowUp to step across boards/submissions, Escape to clear selection
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.isComposing || e.keyCode === 229) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (showCreateModal || showConfigModal || compareProposal || draftSession || diffModalState || showBlastRadius || lightboxSub) return;

      if (e.key === 'Escape') {
        if (expandedSubId) setExpandedSubId('');
        else if (selectedSubIds.length > 0) setSelectedSubIds([]);
        else if (showGlobalMemoryView) setShowGlobalMemoryView(false);
        return;
      }
      if (e.key === 'ArrowDown' || e.key === 'j' || e.key === 'ArrowUp' || e.key === 'k') {
        const step = e.key === 'ArrowDown' || e.key === 'j' ? 1 : -1;
        if (subTab === 'submissions' && detail && detail.submissions.length > 0) {
          e.preventDefault();
          const list = detail.submissions;
          const curIdx = list.findIndex((s) => s.id === expandedSubId);
          const nextIdx = curIdx < 0 ? 0 : Math.max(0, Math.min(list.length - 1, curIdx + step));
          setExpandedSubId(list[nextIdx].id);
        } else if (filteredBoards.length > 1) {
          e.preventDefault();
          const curIdx = filteredBoards.findIndex((b) => b.id === activeBoardId);
          const nextIdx = curIdx < 0 ? 0 : (curIdx + step + filteredBoards.length) % filteredBoards.length;
          void handleSelectBoard(filteredBoards[nextIdx].id);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [
    showCreateModal,
    showConfigModal,
    compareProposal,
    draftSession,
    diffModalState,
    showBlastRadius,
    lightboxSub,
    expandedSubId,
    selectedSubIds.length,
    showGlobalMemoryView,
    subTab,
    detail,
    filteredBoards,
    activeBoardId,
  ]);

  return (
    <div className="relative flex min-h-0 flex-1 overflow-hidden bg-lx-canvas">
      {sidebarOpen && onCloseMobileSidebar && (
        <div
          aria-hidden="true"
          onClick={onCloseMobileSidebar}
          className="fixed inset-0 z-30 bg-black/25 backdrop-blur-[1px] lg:hidden"
        />
      )}
      {/* Left Rail: Boards List & Global Cross-Memory */}
      {sidebarOpen && (
      <aside className="fixed inset-y-0 left-0 z-40 flex h-full w-[264px] max-w-[85vw] shrink-0 flex-col border-r border-lx-border bg-lx-rail shadow-xl lg:static lg:z-auto lg:w-[264px] xl:w-[280px] lg:shadow-none">
        <div className="flex items-center justify-between gap-2 border-b border-lx-border px-3.5 py-3">
          <div className="flex items-center gap-1.5">
            <FolderKanban className="h-4 w-4 text-lx-accent" />
            <span className="text-xs font-semibold text-lx-ink">행정 표준화 과제</span>
          </div>
          {canCreateBoard && (
            <div className="flex items-center gap-1">
              {isAdmin && (
                <button
                  type="button"
                  onClick={() => setShowConfigModal(true)}
                  title="분류·부서 체계 및 교회 결재선·PDF 표지 설정"
                  aria-label="표준화실 규격 및 결재선 설정"
                  className="rounded-md p-1.5 text-lx-ink-2 transition hover:bg-black/[0.06] hover:text-lx-ink"
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" />
                </button>
              )}
              <button
                type="button"
                onClick={openCreateBoardModal}
                className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-ink px-2 py-1 text-[11.5px] font-semibold text-lx-surface hover:opacity-90"
              >
                <Plus className="h-3 w-3" />
                <span>새 모집</span>
              </button>
            </div>
          )}
        </div>

        {/* Group Scope Filter Pills */}
        {(groups.length > 0 || onOpenGroups) && (
          <div className="flex flex-wrap items-center gap-1 border-b border-lx-border px-2.5 py-2">
            <button
              type="button"
              onClick={() => setGroupFilter('all')}
              className={`chip-nowrap rounded-md px-2 py-0.5 text-[11.5px] font-semibold transition ${
                groupFilter === 'all' ? 'bg-lx-ink text-lx-surface' : 'bg-white text-lx-ink-2 hover:bg-black/[0.05]'
              }`}
            >
              전체
            </button>
            <button
              type="button"
              onClick={() => setGroupFilter('public')}
              className={`chip-nowrap rounded-md px-2 py-0.5 text-[11.5px] font-semibold transition ${
                groupFilter === 'public' ? 'bg-lx-ink text-lx-surface' : 'bg-white text-lx-ink-2 hover:bg-black/[0.05]'
              }`}
            >
              공용
            </button>
            {groups.map((g) => (
              <button
                key={g.id}
                type="button"
                onClick={() => setGroupFilter(g.id)}
                className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11.5px] font-semibold transition ${
                  groupFilter === g.id
                    ? 'bg-lx-accent text-lx-accent-ink'
                    : 'bg-white text-lx-accent ring-1 ring-lx-accent-border hover:bg-lx-accent-soft'
                }`}
              >
                <Users className="h-2.5 w-2.5" />
                <span>{g.name}</span>
              </button>
            ))}
          </div>
        )}

        <div className="flex-1 space-y-1 overflow-y-auto p-2.5">
          {loading ? (
            <div className="space-y-2 py-4 px-1" aria-label="표준화 과제 목록 불러오는 중">
              <LxSkeleton className="h-9 w-full" />
              <LxSkeleton className="h-9 w-full" />
              <LxSkeleton className="h-9 w-5/6" />
            </div>
          ) : filteredBoards.length === 0 ? (
            <LxEmptyState compact title="등록된 표준화 과제가 없습니다" hint="상단의 '+ 새 모집'으로 첫 표준화 과제를 만들어 보세요." />
          ) : (
            filteredBoards.map((b) => {
              const active = !showGlobalMemoryView && b.id === activeBoardId;
              const st = STATUS_META[b.status] || STATUS_META.collecting;
              return (
                <button
                  key={b.id}
                  type="button"
                  onClick={() => void handleSelectBoard(b.id)}
                  className={`flex w-full items-start gap-2 rounded-lg px-2.5 py-2.5 text-left transition ${
                    active ? 'bg-white shadow-[0_1px_2px_rgba(0,0,0,0.05)]' : 'hover:bg-black/[0.04]'
                  }`}
                >
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${st.dot}`} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1">
                      <p className={`truncate text-[12.5px] ${active ? 'font-semibold text-lx-ink' : 'font-medium text-lx-ink-2'}`}>
                        {b.title}
                      </p>
                    </div>
                    <p className="mt-0.5 truncate text-[11.5px] text-lx-faint">
                      {b.group_name ? `[${b.group_name}] ` : ''}
                      {b.category} · 자료 {b.submission_count} · 안건 {b.proposal_count}
                    </p>
                  </div>
                  {b.pending_memory_count > 0 && (
                    <span className="chip-nowrap rounded-full bg-lx-accent-soft px-1.5 py-0.5 text-[11.5px] font-bold text-lx-accent">
                      {b.pending_memory_count}
                    </span>
                  )}
                </button>
              );
            })
          )}
        </div>

        <div className="border-t border-black/[0.06] p-2.5">
          <button
            type="button"
            onClick={() => setShowGlobalMemoryView(true)}
            className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-xs font-semibold transition ${
              showGlobalMemoryView ? 'bg-lx-ink text-lx-surface' : 'bg-white text-lx-ink ring-1 ring-black/[0.08] hover:bg-lx-hover'
            }`}
          >
            <span className="inline-flex items-center gap-1.5">
              <ArrowRightLeft className="h-3.5 w-3.5" />
              <span>전체 교차 분류 기억함</span>
            </span>
            <span className={`chip-nowrap rounded-full px-1.5 py-0.5 text-[11.5px] ${showGlobalMemoryView ? 'bg-lx-surface/20 text-lx-surface' : 'bg-lx-accent-soft text-lx-accent'}`}>
              {globalMemories.length}
            </span>
          </button>
        </div>
      </aside>
      )}

      {/* Main Content Area */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-lx-surface">
        {/* Mobile board switcher bar — includes Cross-Memory & Settings access! */}
        <div className="flex items-center justify-between gap-1.5 border-b border-lx-border bg-lx-rail px-3 py-2 lg:hidden">
          <select
            value={activeBoardId}
            onChange={(e) => void handleSelectBoard(e.target.value)}
            className="min-w-0 flex-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs font-semibold"
          >
            {boards.length === 0 ? (
              <option value="">게시글 없음</option>
            ) : (
              boards.map((b) => (
                <option key={b.id} value={b.id}>
                  [{STATUS_META[b.status]?.label}] {b.title}
                </option>
              ))
            )}
          </select>
          <button
            type="button"
            onClick={() => setShowGlobalMemoryView((v) => !v)}
            title="전체 교차 분류 기억함"
            aria-label="전체 교차 분류 기억함"
            className={`chip-nowrap inline-flex items-center gap-1 rounded-lg border px-2 py-1.5 text-xs font-semibold ${
              showGlobalMemoryView
                ? 'border-lx-ink bg-lx-ink text-lx-surface'
                : 'border-black/[0.1] bg-white text-lx-ink'
            }`}
          >
            <ArrowRightLeft className="h-3.5 w-3.5" />
            <span>{globalMemories.length}</span>
          </button>
          {isAdmin && (
            <button
              type="button"
              onClick={() => setShowConfigModal(true)}
              title="표준화실 규격·결재선·표지 설정"
              aria-label="표준화실 설정"
              className="rounded-lg border border-black/[0.1] bg-white p-1.5 text-lx-ink-2"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
            </button>
          )}
          {canCreateBoard && (
            <button
              type="button"
              onClick={openCreateBoardModal}
              className="chip-nowrap rounded-lg bg-lx-ink px-2.5 py-1.5 text-xs font-semibold text-lx-surface"
            >
              + 새 모집
            </button>
          )}
        </div>

        {(notice || error) && (
          <div className="px-4 pt-3 sm:px-6">
            {notice && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-medium text-emerald-900">
                {notice}
              </div>
            )}
            {error && (
              <div className="mt-1 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-medium text-red-700">
                {error}
              </div>
            )}
          </div>
        )}

        {showGlobalMemoryView ? (
          <div className="flex-1 overflow-y-auto p-5 sm:p-7">
            <div className="mx-auto max-w-4xl space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold text-lx-ink">전체 교차 분류 AI 기억함</h2>
                  <p className="mt-0.5 text-xs text-lx-muted">
                    다른 분류로 이동·병행 복사·통합 병합이 필요하거나 향후 새 분류 개설을 위해 기억해 둔 모든 행정 파일입니다.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowGlobalMemoryView(false)}
                  className="chip-nowrap rounded-lg border border-black/[0.1] px-3 py-1.5 text-xs font-medium text-lx-ink-2"
                >
                  게시글로 돌아가기
                </button>
              </div>
              {globalMemories.length === 0 ? (
                <div className="rounded-xl border border-dashed border-black/[0.12] p-10 text-center text-xs text-lx-faint">
                  대기 중인 교차 분류 제안이 없습니다.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {globalMemories.map((m) => (
                    <div key={m.id} className="rounded-xl border border-black/[0.08] bg-lx-surface p-4 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="chip-nowrap rounded bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                            {m.action_type === 'move' ? '이동 추천' : m.action_type === 'copy' ? '병행 복사' : m.action_type === 'merge' ? '병합 추천' : `향후 분류 기억: ${m.suggested_category}`}
                          </span>
                          <span className="text-xs font-semibold text-lx-ink">{m.submission_title}</span>
                          <span className="text-[11.5px] text-lx-muted">신뢰도 {m.confidence}%</span>
                        </div>
                        <span className="text-[11.5px] text-lx-faint">
                          출처: {m.source_board_title}
                        </span>
                      </div>
                      <p className="text-xs text-lx-ink-2">{m.reason}</p>
                      {(isAdmin || boards.some((b) => b.id === m.source_board_id && b.can_manage)) && (
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <select
                            value={memTargetOverrides[m.id] || m.target_board_id || ''}
                            onChange={(e) => setMemTargetOverrides({ ...memTargetOverrides, [m.id]: e.target.value })}
                            className="rounded-lg border border-black/[0.1] bg-white px-2.5 py-1 text-xs"
                          >
                            <option value="">대상 게시글 선택...</option>
                            {boards
                              .filter((b) => b.id !== m.source_board_id)
                              .map((b) => (
                                <option key={b.id} value={b.id}>
                                  {b.title} ({b.category})
                                </option>
                              ))}
                          </select>
                          <button type="button" onClick={() => void handleApplyMemory(m, 'move')} className="chip-nowrap rounded-md bg-lx-ink px-2.5 py-1 text-[11.5px] font-semibold text-lx-surface">이동</button>
                          <button type="button" onClick={() => void handleApplyMemory(m, 'copy')} className="chip-nowrap rounded-md border border-black/[0.12] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink">병행 복사</button>
                          <button type="button" onClick={() => void handleApplyMemory(m, 'merge')} className="chip-nowrap rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink">통합 병합</button>
                          <button type="button" onClick={() => void handleApplyMemory(m, 'dismiss')} className="chip-nowrap rounded-md px-2 py-1 text-[11.5px] text-lx-muted hover:bg-black/[0.05]">보류</button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : !detail ? (
          <div className="lx-paper-grain flex flex-1 flex-col items-center justify-center p-6 sm:p-10">
            <div className="w-full max-w-[680px] space-y-7 text-center">
              <div className="space-y-2.5">
                <span className="inline-block rounded-full bg-lx-accent-soft px-3 py-1 font-mono text-[11.5px] font-semibold tracking-[0.08em] text-lx-accent uppercase">
                  Admin Standardization Studio
                </span>
                <h2 className="font-serif text-[26px] font-bold tracking-[-0.025em] text-lx-ink sm:text-[28px]">
                  {stdConfig?.pdf_template?.church_name || 'LEXIA'} 행정 표준화실
                </h2>
                <p className="mx-auto max-w-[500px] text-[13px] leading-[1.7] text-lx-muted">
                  분류별 모집 과제를 개설해 기존 행정 파일을 한곳에 모으고, AI 교차 분류·투표 합의·4역할 전문가 검수를 거쳐 공식 정규 PDF 편람을 편찬합니다.
                </p>
              </div>

              {/* 4-Step Archival Workflow Strip */}
              <div className="grid grid-cols-2 gap-2.5 text-left sm:grid-cols-4">
                {[
                  { step: '01', title: '대량 수집', desc: 'PDF·DOCX·ZIP·폴더 일괄 업로드' },
                  { step: '02', title: 'AI 교차 분류', desc: '조항 자동 정리 · 기억함 연결' },
                  { step: '03', title: '투표 · 위원회', desc: '합의 투표 · 4역할 전문가 검수' },
                  { step: '04', title: '정규 PDF 편찬', desc: '신·구조문 대조표 · 공식 발행' },
                ].map((s) => (
                  <div
                    key={s.step}
                    className="rounded-xl border border-lx-border bg-lx-elevated p-3.5 shadow-[var(--lx-shadow-xs)]"
                  >
                    <span className="font-mono text-[11.5px] font-bold text-lx-accent">{s.step}</span>
                    <p className="mt-1 text-[12.5px] font-semibold text-lx-ink">{s.title}</p>
                    <p className="mt-0.5 text-[11.5px] leading-snug text-lx-muted">{s.desc}</p>
                  </div>
                ))}
              </div>

              {canCreateBoard && (
                <div className="flex flex-col items-center gap-3 pt-1">
                  <button
                    type="button"
                    onClick={openCreateBoardModal}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-xl bg-lx-accent px-5 py-2.5 text-[12.5px] font-semibold text-lx-accent-ink shadow-[var(--lx-shadow-xs)] transition hover:opacity-90"
                  >
                    <Plus className="h-4 w-4" />
                    <span>첫 행정 표준화 모집 게시글 만들기</span>
                  </button>
                  <p className="text-[11.5px] text-lx-faint">
                    권장 시작 과제: 임직·인사 규정 · 재정·회계 세칙 · 예배·교육 매뉴얼
                  </p>
                </div>
              )}
            </div>
          </div>
        ) : (
          <>
            {/* Board Header */}
            <div className="border-b border-black/[0.07] px-5 pt-4 pb-0 sm:px-7">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`chip-nowrap rounded-md px-2 py-0.5 text-[11.5px] font-semibold ${(STATUS_META[detail.board.status] || STATUS_META.collecting).pill}`}>
                      {(STATUS_META[detail.board.status] || STATUS_META.collecting).label}
                    </span>
                    {detail.board.group_id && (
                      <span className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent-ink">
                        <Users className="h-3 w-3" />
                        <span>{detail.board.group_name || '전용 그룹'}</span>
                      </span>
                    )}
                    <span className="text-xs font-medium text-lx-accent">{detail.board.category}</span>
                    <span className="text-xs text-lx-faint">· {detail.board.work_type}</span>
                    {detail.board.deadline && (
                      <span
                        className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11.5px] font-semibold ${
                          deadlineInfo?.expired
                            ? 'bg-red-50 text-red-700'
                            : deadlineInfo?.urgent
                              ? 'bg-amber-50 text-amber-800'
                              : 'text-lx-muted'
                        }`}
                      >
                        <Calendar className="h-3 w-3" />
                        <span>{deadlineInfo ? deadlineInfo.label : `마감 ${detail.board.deadline}`}</span>
                      </span>
                    )}
                    {!isAdmin && canManageBoard && (
                      <span className="chip-nowrap rounded-md bg-emerald-50 px-2 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                        그룹장 관리 권한
                      </span>
                    )}
                  </div>
                  <h1 className="font-serif text-[20px] font-bold tracking-[-0.022em] text-lx-ink">{detail.board.title}</h1>
                  {detail.board.description && (
                    <p className="text-xs text-lx-muted">{detail.board.description}</p>
                  )}
                  {/* Compact Mono KPI Strip */}
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-0.5 font-mono text-[11.5px] text-lx-muted tabular-nums-safe">
                    <span>
                      수집 <strong className="font-semibold text-lx-ink">{detail.submissions.length}</strong>건
                      {boardMetrics.imageCount > 0 ? ` (이미지 ${boardMetrics.imageCount})` : ''}
                    </span>
                    <span className="text-lx-border-strong">·</span>
                    <span>
                      참여 <strong className="font-semibold text-lx-ink">{boardMetrics.participants}</strong>명
                    </span>
                    <span className="text-lx-border-strong">·</span>
                    <span>
                      안건 <strong className="font-semibold text-lx-ink">{detail.proposals.length}</strong>건
                    </span>
                    {(detail.board.quorum_target || 0) > 0 && (
                      <span
                        className={`chip-nowrap rounded-md px-2 py-0.5 font-semibold ${
                          boardMetrics.maxVotes >= (detail.board.quorum_target || 0)
                            ? 'bg-lx-positive-bg text-lx-positive-ink'
                            : 'bg-lx-accent-soft text-lx-accent'
                        }`}
                      >
                        정족수 {boardMetrics.maxVotes}/{detail.board.quorum_target}명
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setShowBlastRadius(true)}
                    title="이 표준화 과제 개정안이 다른 규정·서식·강의에 미치는 파급도 분석"
                    className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-accent-border bg-lx-accent-soft px-2.5 py-1.5 text-[11.5px] font-semibold text-lx-accent hover:opacity-90"
                  >
                    <Radar className="h-3.5 w-3.5" />
                    <span>파급도 레이더</span>
                  </button>
                  {canManageBoard && (
                  <>
                    <select
                      aria-label="진행 단계"
                      value={detail.board.status}
                      onChange={(e) =>
                        void api
                          .stdUpdateBoard(detail.board.id, { status: e.target.value })
                          .then(() => refreshActiveBoard())
                          .catch((err) => setError(err instanceof Error ? err.message : '진행 단계 변경 실패'))
                      }
                      className="rounded-lg border border-black/[0.1] bg-lx-surface px-2.5 py-1.5 text-xs font-semibold text-lx-ink"
                    >
                      <option value="collecting">① 수집 중</option>
                      <option value="voting">② 투표·개선 중</option>
                      <option value="published">③ 편찬·확정</option>
                    </select>
                    <button
                      type="button"
                      onClick={() =>
                        void api
                          .stdUpdateBoard(detail.board.id, { auto_route_enabled: !detail.board.auto_route_enabled })
                          .then(() => {
                            void refreshActiveBoard();
                            flashNotice(
                              !detail.board.auto_route_enabled
                                ? 'AI 고신뢰도(85%↑) 자동 이동·복사 배치가 켜졌습니다.'
                                : 'AI 자동 배치가 꺼지고 수동 승인 모드로 전환되었습니다.'
                            );
                          })
                          .catch((err) => setError(err instanceof Error ? err.message : 'AI 자동배치 변경 실패'))
                      }
                      className={`chip-nowrap rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition ${
                        detail.board.auto_route_enabled
                          ? 'border-lx-accent bg-lx-accent-soft text-lx-accent'
                          : 'border-black/[0.1] bg-white text-lx-ink-2'
                      }`}
                    >
                      AI 자동배치 {detail.board.auto_route_enabled ? 'ON' : 'OFF'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteBoard({ id: detail.board.id, title: detail.board.title })}
                      title="게시글 삭제"
                      className="rounded-lg p-1.5 text-lx-faint hover:bg-red-50 hover:text-red-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </>
                  )}
                </div>
              </div>

              {/* Sub-Navigation Tabs */}
              <div className="scroll-fade-r mt-3 flex gap-1 overflow-x-auto">
                {(
                  [
                    { id: 'submissions', label: `수집 · 제출 (${detail.submissions.length})`, icon: <Upload className="h-3.5 w-3.5" /> },
                    { id: 'voting', label: `투표 · 개선 (${detail.proposals.length})`, icon: <Vote className="h-3.5 w-3.5" /> },
                    { id: 'memory', label: `교차 정리 (${pendingForCurrentBoard.length})`, icon: <ArrowRightLeft className="h-3.5 w-3.5" /> },
                    { id: 'publish', label: `전문가 PDF 편찬 (${detail.publications.length})`, icon: <BookCheck className="h-3.5 w-3.5" /> },
                  ] as const
                ).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSubTab(t.id)}
                    className={`chip-nowrap inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-semibold transition ${
                      subTab === t.id
                        ? 'border-lx-accent text-lx-ink'
                        : 'border-transparent text-lx-muted hover:text-lx-ink'
                    }`}
                  >
                    {t.icon}
                    <span>{t.label}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* TAB CONTENT */}
            <div className="flex-1 overflow-y-auto px-5 py-5 sm:px-7">
              <div className="mx-auto max-w-4xl space-y-5">
                {/* 1. SUBMISSIONS TAB */}
                {subTab === 'submissions' && (
                  <>
                    {/* Cross-Board Pending Memory Wake-up Banner */}
                    {pendingForCurrentBoard.length > 0 && canManageBoard && (
                      <div className="rounded-xl border border-lx-accent-border bg-lx-accent/[0.04] p-3.5 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 text-xs font-semibold text-lx-accent">
                            <GitBranch className="h-4 w-4 shrink-0" />
                            <span>AI 교차 분류 기억 {pendingForCurrentBoard.length}건 감지 — 이동 · 병행 복사 · 병합 가능</span>
                          </div>
                          <button
                            type="button"
                            onClick={() => setSubTab('memory')}
                            className="chip-nowrap rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink"
                          >
                            교차 정리함 열기
                          </button>
                        </div>
                        <p className="text-[11.5px] text-lx-ink-2">
                          {pendingForCurrentBoard[0].submission_title}: {pendingForCurrentBoard[0].reason}
                        </p>
                      </div>
                    )}

                    {/* LV.14: FTS5 Server-Paginated Explorer for large boards (auto-shown >= 25 items) */}
                    {detail.submissions.length >= 25 && (
                      <SubmissionExplorerPane
                        boardId={activeBoardId}
                        refreshTick={detail.submissions.length}
                        canManage={canManageBoard}
                        onInspect={(subId) => {
                          const target = detail.submissions.find((item) => item.id === subId);
                          if (target) void handleToggleExpandSub(target);
                        }}
                        onAnalyzeSelected={(ids) => void handleBulkAnalyzeSelected(ids)}
                        onDeleteSelected={(ids) => {
                          setConfirmBulkDelete({
                            ids,
                            title: `선택한 자료 ${ids.length}건 삭제`,
                            description: `${ids
                              .slice(0, 3)
                              .map((id) => detail.submissions.find((s) => s.id === id)?.title || id)
                              .join(', ')}${ids.length > 3 ? ` 외 ${ids.length - 3}건` : ''} 자료를 삭제합니다.`,
                          });
                        }}
                      />
                    )}

                    {/* Collapsible Bulk File / Folder / ZIP Drag & Drop Upload Composer */}
                    {!showSubComposer && subFiles.length === 0 ? (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-subtle px-4 py-2.5">
                        <span className="text-xs text-lx-muted">
                          제출 자료 <strong className="text-lx-ink">{detail.submissions.length}건</strong> · PDF, Word, HWPX, Excel, PPTX, 이미지, ZIP · PC 폴더 통째로 (
                          {STD_MAX_BULK_FILES > 0 ? `최대 ${STD_MAX_BULK_FILES}개` : '파일 수 무제한'}
                          {stdCapacity ? ` · 파일당 ${stdCapacity.max_file_mb}MB · 여유 ${stdCapacity.free_gb.toFixed(0)}GB` : ` · 파일당 ${STD_MAX_FILE_MB}MB`})
                        </span>
                        <button
                          type="button"
                          onClick={() => setShowSubComposer(true)}
                          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:opacity-90"
                        >
                          <Upload className="h-3.5 w-3.5" />
                          <span>+ 자료 제출</span>
                        </button>
                      </div>
                    ) : (
                    <form
                      onSubmit={handleSubmitFile}
                      onDragOver={(e) => {
                        e.preventDefault();
                        setDragActive(true);
                      }}
                      onDragLeave={(e) => {
                        e.preventDefault();
                        setDragActive(false);
                      }}
                      onDrop={async (e) => {
                        e.preventDefault();
                        setDragActive(false);
                        const entries = await collectDroppedEntries(e.dataTransfer);
                        if (entries.length > 0) addQueuedFiles(entries);
                      }}
                      className={`space-y-3 rounded-xl border p-4 transition ${
                        dragActive
                          ? 'border-lx-accent bg-lx-accent/5 ring-2 ring-lx-accent/25'
                          : 'border-lx-border bg-lx-subtle'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="text-xs font-semibold text-lx-ink">
                          행정 파일 · 폴더 · ZIP 대량 제출
                        </span>
                        <div className="flex items-center gap-2">
                          <span className="text-[11.5px] text-lx-muted">
                            문서 · PPTX · 이미지 · ZIP · 폴더 (
                            {STD_MAX_BULK_FILES > 0 ? `최대 ${STD_MAX_BULK_FILES.toLocaleString()}개` : '무제한 스트리밍'}
                            {stdCapacity
                              ? ` · 파일당 최대 ${stdCapacity.max_file_mb}MB · 여유 ${stdCapacity.free_gb.toFixed(0)}GB · ${stdCapacity.min_headroom_gb}GB 안전보존`
                              : ` · 파일당 최대 ${STD_MAX_FILE_MB}MB`})
                          </span>
                          <button
                            type="button"
                            onClick={() => setShowSubComposer(false)}
                            className="rounded px-2 py-0.5 text-[11.5px] text-lx-muted hover:bg-lx-hover"
                          >
                            접기
                          </button>
                        </div>
                      </div>

                      {/* Hidden File & Directory Pickers */}
                      <input
                        ref={fileRef}
                        type="file"
                        multiple
                        accept={STD_ACCEPT_ATTR}
                        className="hidden"
                        onChange={(e) => {
                          if (e.target.files?.length) addQueuedFiles(e.target.files);
                          e.target.value = '';
                        }}
                      />
                      <input
                        ref={folderRef}
                        type="file"
                        multiple
                        {...({ webkitdirectory: '', directory: '' } as Record<string, string>)}
                        className="hidden"
                        onChange={(e) => {
                          if (e.target.files?.length) addQueuedFiles(e.target.files);
                          e.target.value = '';
                        }}
                      />

                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                        <input
                          type="text"
                          value={subTitle}
                          onChange={(e) => setSubTitle(e.target.value)}
                          placeholder={subFiles.length > 1 ? '대량 제출은 파일명이 자동으로 제목이 됩니다' : '자료 제목 (파일명 자동 사용 시 비워두기)'}
                          disabled={subFiles.length > 1}
                          className="rounded-lg border border-lx-border bg-lx-surface px-3 py-2 text-[16px] text-lx-ink lx-focus-ring focus:border-lx-accent disabled:opacity-60 lg:text-xs"
                        />
                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => fileRef.current?.click()}
                            className="chip-nowrap flex min-w-0 flex-1 items-center justify-center gap-1.5 rounded-lg border border-dashed border-lx-border-strong bg-lx-surface px-3 py-2 text-xs font-medium text-lx-ink hover:border-lx-accent"
                          >
                            <FilePlus2 className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                            <span>파일 여러 개 / ZIP 선택</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => folderRef.current?.click()}
                            className="chip-nowrap inline-flex items-center justify-center gap-1.5 rounded-lg border border-dashed border-lx-border-strong bg-lx-surface px-3 py-2 text-xs font-medium text-lx-ink hover:border-lx-accent"
                          >
                            <FolderUp className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                            <span>PC 폴더 통째로 선택</span>
                          </button>
                        </div>
                      </div>

                      {subFiles.length > 0 && (
                        <div className="space-y-1.5 rounded-lg border border-lx-border bg-lx-surface p-2.5">
                          <div className="flex items-center justify-between gap-2 text-[11.5px]">
                            <span className="font-semibold text-lx-ink">
                              대기 중: <span className="font-mono text-lx-accent">{subFiles.length}개</span> · {formatFileSize(totalQueuedBytes)}
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                setSubFiles([]);
                                if (fileRef.current) fileRef.current.value = '';
                                if (folderRef.current) folderRef.current.value = '';
                              }}
                              className="text-lx-muted hover:text-lx-danger-ink"
                            >
                              비우기
                            </button>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {subFiles.slice(0, 8).map((f, fIdx) => {
                              const rel = getQueuedRelPath(f);
                              return (
                                <span
                                  key={`${rel || f.name}-${f.size}-${fIdx}`}
                                  title={rel || f.name}
                                  className="chip-nowrap inline-flex items-center gap-1.5 rounded-md border border-lx-border bg-lx-subtle px-2 py-1 text-[11.5px] font-medium text-lx-ink"
                                >
                                  {isZipFile(f.name) ? (
                                    <Layers className="h-3 w-3 text-lx-accent" />
                                  ) : IMAGE_EXTS.has((f.name.split('.').pop() || '').toLowerCase()) ? (
                                    <ImageIcon className="h-3 w-3 text-lx-accent" />
                                  ) : f.name.toLowerCase().endsWith('.pptx') ? (
                                    <Presentation className="h-3 w-3 text-amber-600" />
                                  ) : (
                                    <FileText className="h-3 w-3 text-lx-muted" />
                                  )}
                                  <span className="max-w-[180px] truncate">{rel || f.name}</span>
                                  <span className="text-[11.5px] text-lx-muted">{formatFileSize(f.size)}</span>
                                  <button
                                    type="button"
                                    onClick={() => setSubFiles((prev) => prev.filter((_, i) => i !== fIdx))}
                                    aria-label="대기 파일 제거"
                                    className="text-lx-muted hover:text-lx-danger-ink"
                                  >
                                    <X className="h-3 w-3" />
                                  </button>
                                </span>
                              );
                            })}
                            {subFiles.length > 8 && (
                              <span className="chip-nowrap inline-flex items-center rounded-md border border-lx-border bg-lx-subtle px-2 py-1 text-[11.5px] font-medium text-lx-muted">
                                + {subFiles.length - 8}개 더
                              </span>
                            )}
                          </div>
                        </div>
                      )}

                      <textarea
                        rows={2}
                        value={subNotes}
                        onChange={(e) => setSubNotes(e.target.value)}
                        placeholder="공통 메모 또는 현장에서 사용 중인 규격 설명을 적어 주세요..."
                        className="w-full rounded-lg border border-lx-border bg-lx-surface px-3 py-2 text-[16px] leading-relaxed text-lx-ink lx-focus-ring focus:border-lx-accent lg:text-xs"
                      />

                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-lx-border bg-lx-surface px-3 py-2">
                        <div className="flex flex-wrap items-center gap-3 text-[11.5px]">
                          <div className="inline-flex rounded-md border border-lx-border bg-lx-subtle p-0.5">
                            <button
                              type="button"
                              onClick={() => setBulkAiMode('fast')}
                              className={`chip-nowrap rounded px-2 py-1 font-medium transition ${
                                bulkAiMode === 'fast'
                                  ? 'bg-lx-surface text-lx-ink shadow-[var(--lx-shadow-xs)]'
                                  : 'text-lx-muted hover:text-lx-ink'
                              }`}
                            >
                              초고속 일괄 분류 (권장)
                            </button>
                            <button
                              type="button"
                              onClick={() => setBulkAiMode('ai')}
                              className={`chip-nowrap rounded px-2 py-1 font-medium transition ${
                                bulkAiMode === 'ai'
                                  ? 'bg-lx-surface text-lx-ink shadow-[var(--lx-shadow-xs)]'
                                  : 'text-lx-muted hover:text-lx-ink'
                              }`}
                            >
                              AI 정밀 분석
                            </button>
                          </div>
                          <label className="inline-flex cursor-pointer items-center gap-1.5 text-lx-ink">
                            <input
                              type="checkbox"
                              checked={bulkSkipDuplicates}
                              onChange={(e) => setBulkSkipDuplicates(e.target.checked)}
                              className="h-3.5 w-3.5 accent-[var(--lx-accent)]"
                            />
                            <span>중복 파일 자동 건너뛰기</span>
                          </label>
                        </div>
                        <span className="text-[11.5px] text-lx-muted">
                          {detail.board.submission_anonymous ? '익명 제출 게시글' : '실명 기록 게시글'}
                        </span>
                      </div>

                      {uploadProgressText && (
                        <div className="flex items-center gap-2 rounded-lg border border-lx-accent-border bg-lx-accent/5 px-3 py-2 text-xs font-medium text-lx-accent">
                          <span className="h-2 w-2 shrink-0 rounded-full bg-lx-accent" />
                          <span className="truncate">{uploadProgressText}</span>
                        </div>
                      )}

                      <div className="flex items-center justify-end gap-2">
                        <button
                          type="submit"
                          disabled={busy || (subFiles.length === 0 && !subTitle.trim() && !subNotes.trim())}
                          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-2 text-xs font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-40"
                        >
                          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                          <span>
                            {subFiles.length > 1 || subFiles.some((f) => isZipFile(f.name) || Boolean(getQueuedRelPath(f)))
                              ? `${subFiles.length}건 일괄 등록 시작`
                              : '제출 및 분석'}
                          </span>
                        </button>
                      </div>
                    </form>
                    )}

                    {/* Live Bulk Ingestion / Re-analysis Progress Bar */}
                    {bulkJob && (
                      <div className="space-y-2 rounded-xl border border-lx-border bg-lx-surface px-4 py-3 shadow-[var(--lx-shadow-xs)]">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex min-w-0 items-center gap-2">
                            {bulkJob.status === 'running' ? (
                              <span className="h-2 w-2 shrink-0 rounded-full bg-lx-accent" />
                            ) : bulkJob.status === 'done' ? (
                              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                            ) : (
                              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-lx-danger-ink" />
                            )}
                            <span className="truncate text-xs font-semibold text-lx-ink">{bulkJob.message}</span>
                          </div>
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-semibold text-lx-accent tabular-nums-safe">
                              {bulkJob.progress}%
                            </span>
                            {bulkJob.status === 'running' ? (
                              <button
                                type="button"
                                onClick={() => void api.cancelJob(bulkJob.id).catch(() => {})}
                                className="chip-nowrap rounded-md border border-lx-border bg-lx-subtle px-2 py-0.5 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover"
                              >
                                작업 취소
                              </button>
                            ) : (
                              <button
                                type="button"
                                onClick={() => {
                                  stopBulkPoll();
                                  setBulkJob(null);
                                }}
                                aria-label="진행률 닫기"
                                className="rounded p-0.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
                              >
                                <X className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-lx-subtle">
                          <div
                            className={`h-full transition-all duration-300 ${
                              bulkJob.status === 'error'
                                ? 'bg-red-500'
                                : bulkJob.status === 'done'
                                  ? 'bg-emerald-600'
                                  : 'bg-lx-accent'
                            }`}
                            style={{ width: `${Math.min(100, Math.max(0, bulkJob.progress))}%` }}
                          />
                        </div>
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-lx-muted">
                          <div className="flex flex-wrap items-center gap-2.5 font-mono tabular-nums-safe">
                            {typeof bulkJob.total === 'number' && (
                              <span>처리 {bulkJob.processed ?? 0}/{bulkJob.total}</span>
                            )}
                            {typeof bulkJob.succeeded === 'number' && (
                              <span className="text-emerald-700">성공 {bulkJob.succeeded}</span>
                            )}
                            {(bulkJob.skipped_duplicates || 0) > 0 && (
                              <span>중복 제외 {bulkJob.skipped_duplicates}</span>
                            )}
                            {(bulkJob.failed || 0) > 0 && (
                              <>
                                <span className="text-red-600">실패 {bulkJob.failed}</span>
                                <button
                                  type="button"
                                  disabled={retryingJob}
                                  onClick={() => void handleRetryFailedJob(bulkJob.id)}
                                  className="chip-nowrap rounded bg-red-600 px-2 py-0.5 text-[11.5px] font-semibold text-white hover:bg-red-700 disabled:opacity-50"
                                >
                                  {retryingJob ? '재시도 중...' : '실패 재시도'}
                                </button>
                              </>
                            )}
                            {(bulkJob.skipped_count || 0) > 0 && (
                              <button
                                type="button"
                                onClick={() => setShowSkippedDetails((v) => !v)}
                                className="underline hover:text-lx-ink"
                              >
                                제외/미지원 {bulkJob.skipped_count}건 {showSkippedDetails ? '접기' : '보기'}
                              </button>
                            )}
                          </div>
                          {bulkJob.current_file && (
                            <span className="max-w-[260px] truncate">{bulkJob.current_file}</span>
                          )}
                        </div>
                        {showSkippedDetails && bulkJob.skipped_items && bulkJob.skipped_items.length > 0 && (
                          <div className="max-h-32 overflow-y-auto rounded-lg border border-lx-border bg-lx-subtle p-2 text-[11.5px] text-lx-muted">
                            {bulkJob.skipped_items.slice(0, 30).map((it, i) => (
                              <div key={`${it.path}-${i}`} className="flex justify-between gap-2 py-0.5">
                                <span className="truncate">{it.path}</span>
                                <span className="shrink-0">{it.reason}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Scalable Submissions Browser: Search / Folder Tree / Cluster / Type / Dedup / Select-All */}
                    {detail.submissions.length > 0 && (
                      <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-lx-border bg-lx-surface px-3 py-2">
                        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
                          <div className="relative min-w-[180px] flex-1 sm:max-w-[260px]">
                            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-lx-muted" />
                            <input
                              type="text"
                              value={subSearch}
                              onChange={(e) => setSubSearch(e.target.value)}
                              placeholder="제목·파일명·폴더·요약·태그 검색"
                              className="w-full rounded-md border border-lx-border bg-lx-subtle py-1.5 pl-8 pr-2.5 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent"
                            />
                          </div>
                          {folderSummary.length > 0 && (
                            <button
                              type="button"
                              onClick={() => setShowFolderTree((v) => !v)}
                              className={`chip-nowrap inline-flex items-center gap-1 rounded-md border px-2 py-1.5 text-xs font-medium transition ${
                                showFolderTree || subFolderFilter !== 'all'
                                  ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                                  : 'border-lx-border bg-lx-subtle text-lx-ink hover:bg-lx-hover'
                              }`}
                            >
                              <Folder className="h-3.5 w-3.5" />
                              <span>폴더 트리</span>
                              <span className="font-mono text-[11.5px] opacity-80">({folderSummary.length})</span>
                            </button>
                          )}
                          <select
                            value={subClusterFilter}
                            onChange={(e) => setSubClusterFilter(e.target.value)}
                            className="rounded-md border border-lx-border bg-lx-subtle px-2 py-1.5 text-xs text-lx-ink lx-focus-ring"
                          >
                            <option value="all">전체 묶음 ({detail.submissions.length})</option>
                            {clusterCounts.map(([k, cnt]) => (
                              <option key={k} value={k}>
                                {k} ({cnt})
                              </option>
                            ))}
                          </select>
                          <select
                            value={subTypeFilter}
                            onChange={(e) => setSubTypeFilter(e.target.value)}
                            className="rounded-md border border-lx-border bg-lx-subtle px-2 py-1.5 text-xs text-lx-ink lx-focus-ring"
                          >
                            <option value="all">전체 형식</option>
                            <option value="pdf">PDF</option>
                            <option value="doc">Word·HWPX</option>
                            <option value="sheet">Excel</option>
                            <option value="pptx">PPTX</option>
                            <option value="image">이미지</option>
                          </select>
                          <label className="chip-nowrap inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-lx-border bg-lx-subtle px-2 py-1.5 text-[11.5px] font-medium text-lx-ink">
                            <input
                              type="checkbox"
                              checked={subDupOnly}
                              onChange={(e) => setSubDupOnly(e.target.checked)}
                              className="h-3.5 w-3.5 accent-[var(--lx-accent)]"
                            />
                            <span>중복만 보기 ({duplicateMeta.allDupGroupIds.size})</span>
                          </label>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          {canManageBoard && (
                            <label className="chip-nowrap inline-flex cursor-pointer items-center gap-1.5 text-[11.5px] font-medium text-lx-ink">
                              <input
                                type="checkbox"
                                checked={allFilteredSelected}
                                onChange={() => {
                                  if (allFilteredSelected) {
                                    const filteredSet = new Set(filteredSubmissions.map((s) => s.id));
                                    setSelectedSubIds((prev) => prev.filter((id) => !filteredSet.has(id)));
                                  } else {
                                    const merged = new Set([
                                      ...selectedSubIds,
                                      ...filteredSubmissions.map((s) => s.id),
                                    ]);
                                    setSelectedSubIds(Array.from(merged));
                                  }
                                }}
                                className="h-3.5 w-3.5 accent-[var(--lx-accent)]"
                              />
                              <span>전체 선택 ({filteredSubmissions.length})</span>
                            </label>
                          )}
                          {canManageBoard && duplicateMeta.newerDupIds.size > 0 && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                setConfirmBulkDelete({
                                  ids: Array.from(duplicateMeta.newerDupIds),
                                  title: '중복 파일 정리',
                                  description: `가장 먼저 제출된 원본은 유지하고, 동일한 내용의 중복 파일 ${duplicateMeta.newerDupIds.size}건을 삭제하시겠습니까?`,
                                })
                              }
                              className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-subtle px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                            >
                              <Trash2 className="h-3 w-3 text-red-600" />
                              <span>중복 {duplicateMeta.newerDupIds.size}건 정리</span>
                            </button>
                          )}
                        </div>
                      </div>
                      {showFolderTree && folderSummary.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 rounded-xl border border-lx-border bg-lx-surface p-2.5">
                          <button
                            type="button"
                            onClick={() => setSubFolderFilter('all')}
                            className={`chip-nowrap inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11.5px] font-medium transition ${
                              subFolderFilter === 'all'
                                ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                                : 'border-lx-border bg-lx-subtle text-lx-ink hover:bg-lx-hover'
                            }`}
                          >
                            <span>전체 폴더</span>
                            <span className="font-mono text-[11.5px] opacity-80">{detail.submissions.length}</span>
                          </button>
                          {folderSummary.map((f) => (
                            <button
                              key={f.path}
                              type="button"
                              onClick={() => setSubFolderFilter(f.path)}
                              style={{ paddingLeft: `${10 + f.depth * 10}px` }}
                              className={`chip-nowrap inline-flex items-center gap-1.5 rounded-md border pr-2.5 py-1 text-[11.5px] font-medium transition ${
                                subFolderFilter === f.path
                                  ? 'border-lx-accent-border bg-lx-accent-soft text-lx-accent'
                                  : 'border-lx-border bg-lx-subtle text-lx-ink-2 hover:bg-lx-hover'
                              }`}
                            >
                              <Folder className="h-3 w-3 shrink-0 opacity-75" />
                              <span>{f.label}</span>
                              <span className="font-mono text-[11.5px] opacity-75">{f.count}</span>
                            </button>
                          ))}
                        </div>
                      )}
                      </div>
                    )}

                    {/* Manager Manual Multi-Select Move / Copy / Merge / AI Analyze / Delete Bar */}
                    {canManageBoard && selectedSubIds.length > 0 && (
                      <div className="lx-tray-enter flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--lx-accent-border)] bg-lx-elevated px-4 py-2.5 text-lx-ink shadow-[var(--lx-shadow-xs)]">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-lx-accent tabular-nums-safe">
                            {selectedSubIds.length}개 자료 선택됨
                          </span>
                          <button
                            type="button"
                            onClick={() => setSelectedSubIds([])}
                            className="text-[11.5px] text-lx-muted hover:text-lx-ink"
                          >
                            해제
                          </button>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <select
                            value={batchTargetBoardId}
                            onChange={(e) => setBatchTargetBoardId(e.target.value)}
                            className="rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-xs font-medium text-lx-ink lx-focus-ring"
                          >
                            <option value="">대상 분류 게시글 선택...</option>
                            {boards
                              .filter((b) => isAdmin || b.can_manage)
                              .map((b) => (
                                <option key={b.id} value={b.id}>
                                  {b.title} ({b.category})
                                </option>
                              ))}
                          </select>
                          <input
                            type="text"
                            value={batchMergedTitle}
                            onChange={(e) => setBatchMergedTitle(e.target.value)}
                            placeholder="병합 시 새 제목 (선택)"
                            className="w-36 rounded-md border border-lx-border bg-lx-surface px-2 py-1 text-xs text-lx-ink lx-focus-ring"
                          />
                          <button
                            type="button"
                            disabled={!batchTargetBoardId || busy}
                            onClick={() => void handleBatchAction('move')}
                            className="chip-nowrap rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-40"
                          >
                            이동
                          </button>
                          <button
                            type="button"
                            disabled={!batchTargetBoardId || busy}
                            onClick={() => void handleBatchAction('copy')}
                            className="chip-nowrap rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-40"
                          >
                            병행 복사
                          </button>
                          <button
                            type="button"
                            disabled={!batchTargetBoardId || busy}
                            onClick={() => void handleBatchAction('merge')}
                            className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-40"
                          >
                            <GitMerge className="h-3 w-3" />
                            <span>통합 병합</span>
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleBulkAnalyzeSelected(selectedSubIds)}
                            className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-40"
                          >
                            <ScanSearch className="h-3 w-3 text-lx-accent" />
                            <span>선택 AI 일괄 정밀분석</span>
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              setConfirmBulkDelete({
                                ids: selectedSubIds,
                                title: '선택 자료 일괄 삭제',
                                description: `선택한 자료 ${selectedSubIds.length}건을 삭제하시겠습니까?`,
                              })
                            }
                            className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-red-600 hover:bg-red-500/10 disabled:opacity-40"
                          >
                            <Trash2 className="h-3 w-3" />
                            <span>선택 일괄 삭제</span>
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Submissions List */}
                    <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface">
                      {detail.submissions.length === 0 ? (
                        <div className="p-10 text-center text-xs text-lx-muted">
                          아직 제출된 행정 파일이 없습니다. 위 양식에서 문서·PPTX·사진·ZIP·폴더를 올려보세요.
                        </div>
                      ) : filteredSubmissions.length === 0 ? (
                        <div className="p-10 text-center text-xs text-lx-muted">
                          현재 검색·필터 조건에 맞는 제출 자료가 없습니다.
                        </div>
                      ) : (
                        pagedSubmissions.map((s) => {
                          const checked = selectedSubIds.includes(s.id);
                          const expanded = expandedSubId === s.id;
                          const isImg = isImageSubmission(s);
                          const isPptx = Boolean(s.meta?.is_pptx) || (s.file_type || '').toLowerCase() === 'pptx';
                          const canEditThis = canManageBoard || s.owner_id === currentOwnerId;
                          const isEditing = editingSubId === s.id;
                          const isDupItem = duplicateMeta.allDupGroupIds.has(s.id);
                          const relFolder = s.meta?.rel_folder || '';
                          const expandedText =
                            fullTextBySubId[s.id] !== undefined ? fullTextBySubId[s.id] : s.extracted_text;
                          return (
                            <div key={s.id} className="p-4 space-y-2.5">
                              <div className="flex items-start justify-between gap-2">
                                <div className="flex min-w-0 flex-1 items-start gap-2.5">
                                  {canManageBoard && (
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      onChange={() =>
                                        setSelectedSubIds((prev) =>
                                          prev.includes(s.id) ? prev.filter((x) => x !== s.id) : [...prev, s.id]
                                        )
                                      }
                                      className="mt-1 h-4 w-4 accent-[var(--lx-accent)]"
                                    />
                                  )}
                                  {isImg && s.stored_path && (
                                    <button
                                      type="button"
                                      onClick={() => setLightboxSub(s)}
                                      title="이미지 크게 보기"
                                      className="h-14 w-14 shrink-0 overflow-hidden rounded-lg border border-lx-border bg-lx-subtle transition hover:opacity-90"
                                    >
                                      <AuthImg
                                        src={`/api/std/submissions/${encodeURIComponent(s.id)}/file`}
                                        alt={s.title}
                                        className="h-full w-full object-cover"
                                        loading="lazy"
                                      />
                                    </button>
                                  )}
                                  <div className="min-w-0 flex-1">
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      <h3 className="text-[13.5px] font-semibold text-lx-ink">{s.title}</h3>
                                      {relFolder && (
                                        <span className="chip-nowrap inline-flex items-center gap-1 rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-medium text-lx-muted">
                                          <Folder className="h-3 w-3 text-lx-accent" />
                                          <span className="max-w-[180px] truncate">{relFolder}</span>
                                        </span>
                                      )}
                                      {s.file_name && (
                                        <span className="chip-nowrap inline-flex items-center gap-1 rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-medium text-lx-muted">
                                          {isImg ? (
                                            <ImageIcon className="h-3 w-3 text-lx-accent" />
                                          ) : isPptx ? (
                                            <Presentation className="h-3 w-3 text-amber-600" />
                                          ) : (
                                            <FileText className="h-3 w-3" />
                                          )}
                                          <span>{s.file_name}</span>
                                          {s.file_size ? <span>({formatFileSize(s.file_size)})</span> : null}
                                        </span>
                                      )}
                                      {isDupItem && (
                                        <span className="chip-nowrap rounded bg-amber-500/15 px-1.5 py-0.5 text-[11.5px] font-semibold text-amber-700">
                                          중복
                                        </span>
                                      )}
                                      {isPptx && (s.meta?.slide_count || 0) > 0 && (
                                        <span className="chip-nowrap rounded bg-amber-500/15 px-1.5 py-0.5 text-[11.5px] font-semibold text-amber-700">
                                          슬라이드 {s.meta?.slide_count}장
                                          {(s.meta?.table_count || 0) > 0 ? ` · 표 ${s.meta?.table_count}` : ''}
                                        </span>
                                      )}
                                      {isImg && (s.meta?.ocr_chars || 0) > 0 && (
                                        <span className="chip-nowrap rounded bg-emerald-500/15 px-1.5 py-0.5 text-[11.5px] font-semibold text-emerald-700">
                                          사진 글자인식 완료
                                        </span>
                                      )}
                                      {s.source_origin !== 'direct' && (
                                        <span className="chip-nowrap rounded bg-lx-accent/10 px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                                          {s.source_origin === 'moved' ? '이동됨' : s.source_origin === 'copied' ? '병행 복사본' : 'AI 통합 병합본'}
                                        </span>
                                      )}
                                    </div>
                                    <p className="mt-0.5 text-[11.5px] text-lx-muted">
                                      {s.author_label} · {s.created_at.slice(0, 16).replace('T', ' ')}
                                      {s.ai_cluster_key ? ` · 묶음: ${s.ai_cluster_key}` : ''}
                                    </p>
                                  </div>
                                </div>

                                <div className="flex shrink-0 flex-wrap items-center gap-1">
                                  {s.stored_path && s.file_name && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        void triggerTicketDownload(
                                          `/api/std/submissions/${encodeURIComponent(s.id)}/file?download=1`,
                                          s.file_name
                                        )
                                      }
                                      title="원본 파일 다운로드"
                                      className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-subtle px-2 py-1 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover"
                                    >
                                      <Download className="h-3 w-3" />
                                      <span>원본</span>
                                    </button>
                                  )}
                                  {(s.extracted_text || s.notes) && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        void triggerTicketDownload(
                                          `/api/std/submissions/${encodeURIComponent(s.id)}/markdown?download=1`,
                                          `${s.title || 'submission'}.md`
                                        )
                                      }
                                      title="Markdown(.md) 파일로 다운로드"
                                      className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-subtle px-2 py-1 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover"
                                    >
                                      <Download className="h-3 w-3" />
                                      <span>.md</span>
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => void handleToggleExpandSub(s)}
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] font-medium text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
                                  >
                                    <Eye className="h-3.5 w-3.5" />
                                    <span>{expanded ? '접기' : '내용'}</span>
                                  </button>
                                  {canEditThis && (
                                    <>
                                      <button
                                        type="button"
                                        onClick={() => {
                                          if (isEditing) {
                                            setEditingSubId('');
                                          } else {
                                            setEditingSubId(s.id);
                                            setEditSubTitle(s.title);
                                            setEditSubNotes(s.notes);
                                            setEditSubCluster(s.ai_cluster_key || '');
                                          }
                                        }}
                                        title="제목·메모·묶음 수정"
                                        className="rounded-md p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
                                      >
                                        <Pencil className="h-3.5 w-3.5" />
                                      </button>
                                      <button
                                        type="button"
                                        disabled={busy}
                                        onClick={() => void handleReanalyzeSubmission(s)}
                                        title="AI 요약·분류 다시 분석"
                                        className="rounded-md p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-accent disabled:opacity-40"
                                      >
                                        <RefreshCw className="h-3.5 w-3.5" />
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() => setConfirmDeleteSub(s)}
                                        aria-label="제출 삭제"
                                        title="제출 삭제"
                                        className="rounded-md p-1 text-lx-muted hover:bg-red-500/10 hover:text-red-600"
                                      >
                                        <Trash2 className="h-3.5 w-3.5" />
                                      </button>
                                    </>
                                  )}
                                </div>
                              </div>

                              {isEditing && (
                                <div className="ml-6 space-y-2 rounded-lg border border-lx-accent-border bg-lx-subtle p-3">
                                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                                    <input
                                      type="text"
                                      value={editSubTitle}
                                      onChange={(e) => setEditSubTitle(e.target.value)}
                                      placeholder="자료 제목"
                                      className="rounded-md border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs font-semibold text-lx-ink"
                                    />
                                    <input
                                      type="text"
                                      value={editSubCluster}
                                      onChange={(e) => setEditSubCluster(e.target.value)}
                                      placeholder="유사 규격 묶음명 (예: 재정 지출·결의 규격)"
                                      className="rounded-md border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs text-lx-ink"
                                    />
                                  </div>
                                  <textarea
                                    rows={2}
                                    value={editSubNotes}
                                    onChange={(e) => setEditSubNotes(e.target.value)}
                                    placeholder="현장 설명 및 메모"
                                    className="w-full rounded-md border border-lx-border bg-lx-surface p-2 text-xs text-lx-ink"
                                  />
                                  <div className="flex flex-wrap justify-end gap-1.5">
                                    <button
                                      type="button"
                                      onClick={() => setEditingSubId('')}
                                      className="chip-nowrap rounded-md px-2.5 py-1 text-[11.5px] text-lx-muted"
                                    >
                                      취소
                                    </button>
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => void handleSaveSubmissionEdit(s.id, false)}
                                      className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-ink px-2.5 py-1 text-[11.5px] font-semibold text-lx-surface"
                                    >
                                      <Save className="h-3 w-3" />
                                      <span>저장</span>
                                    </button>
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => void handleSaveSubmissionEdit(s.id, true)}
                                      className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink"
                                    >
                                      <RefreshCw className="h-3 w-3" />
                                      <span>저장 + AI 재분석</span>
                                    </button>
                                  </div>
                                </div>
                              )}

                              {s.ai_summary && (
                                <p className="pl-6 text-xs leading-relaxed text-lx-ink/85">{s.ai_summary}</p>
                              )}
                              {s.ai_tags.length > 0 && (
                                <div className="flex flex-wrap gap-1 pl-6">
                                  {s.ai_tags.map((tag) => (
                                    <span key={tag} className="chip-nowrap rounded bg-lx-subtle px-2 py-0.5 text-[11.5px] text-lx-muted">
                                      #{tag}
                                    </span>
                                  ))}
                                </div>
                              )}
                              {expanded && (
                                <div className="ml-6 rounded-lg border border-lx-border bg-lx-subtle p-3 text-xs leading-relaxed whitespace-pre-wrap text-lx-ink">
                                  {s.notes && <p className="mb-2 font-medium text-lx-accent">[제출 메모] {s.notes}</p>}
                                  {loadingSubTextId === s.id ? (
                                    <LxSkeleton lines={3} />
                                  ) : expandedText ? (
                                    expandedText.slice(0, 8000)
                                  ) : (
                                    '추출된 본문 없음'
                                  )}
                                  {expandedText && expandedText.length > 8000 && (
                                    <p className="mt-2 text-[11.5px] text-lx-muted">
                                      (총 {expandedText.length.toLocaleString()}자 중 앞 8,000자 미리보기 · 전체 내용은 원본 다운로드)
                                    </p>
                                  )}
                                </div>
                              )}
                            </div>
                          );
                        })
                      )}
                    </div>

                    {/* Submissions Pagination */}
                    {filteredSubmissions.length > STD_PAGE_SIZE && (
                      <div className="flex items-center justify-between gap-2 px-1 text-xs text-lx-muted">
                        <span className="font-mono tabular-nums-safe">
                          {(safeSubPage - 1) * STD_PAGE_SIZE + 1}–{Math.min(safeSubPage * STD_PAGE_SIZE, filteredSubmissions.length)} / 총 {filteredSubmissions.length}건
                        </span>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            disabled={safeSubPage <= 1}
                            onClick={() => setSubPage((p) => Math.max(1, p - 1))}
                            className="inline-flex items-center gap-0.5 rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover disabled:opacity-40"
                          >
                            <ChevronLeft className="h-3.5 w-3.5" />
                            <span>이전</span>
                          </button>
                          <span className="px-2 font-mono text-[11.5px] tabular-nums-safe">
                            {safeSubPage} / {totalSubPages}
                          </span>
                          <button
                            type="button"
                            disabled={safeSubPage >= totalSubPages}
                            onClick={() => setSubPage((p) => Math.min(totalSubPages, p + 1))}
                            className="inline-flex items-center gap-0.5 rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-medium text-lx-ink hover:bg-lx-hover disabled:opacity-40"
                          >
                            <span>다음</span>
                            <ChevronRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    )}
                  </>
                )}

                {/* 2. VOTING & IMPROVEMENTS TAB */}
                {subTab === 'voting' && (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-black/[0.07] bg-lx-surface px-4 py-3">
                      <div className="text-xs text-lx-ink-2">
                        정책:{' '}
                        <strong className="text-lx-ink">
                          {detail.board.vote_visibility === 'anonymous' ? '완전 익명 투표' : '실명 공개 투표'}
                        </strong>{' '}
                        ·{' '}
                        <strong className="text-lx-ink">
                          {detail.board.allow_vote_change ? '마감 전 재투표 가능' : '1회 확정 변경 불가'}
                        </strong>
                      </div>
                      {canManageBoard && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            disabled={busy || detail.submissions.length === 0}
                            onClick={() => void handleGenerateProposals()}
                            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-40"
                          >
                            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Layers className="h-3.5 w-3.5" />}
                            <span>AI 유사 규격 묶기 · 개선안 자동 생성</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setShowManualProposal((v) => !v)}
                            className="chip-nowrap rounded-lg border border-black/[0.1] bg-white px-3 py-1.5 text-xs font-semibold text-lx-ink"
                          >
                            + 안건 직접 추가
                          </button>
                        </div>
                      )}
                    </div>

                    {deadlineInfo?.expired && (
                      <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs font-medium text-amber-900">
                        마감일({detail.board.deadline})이 지나 투표가 자동 마감되었습니다.
                      </div>
                    )}

                    {showManualProposal && canManageBoard && (
                      <form onSubmit={handleCreateManualProposal} className="space-y-2.5 rounded-xl border border-black/[0.1] bg-white p-4">
                        <input
                          type="text"
                          value={propTitle}
                          onChange={(e) => setPropTitle(e.target.value)}
                          placeholder="투표 안건 제목 (예: 주일 사역보고서 표준 양식 선택)"
                          className="w-full rounded-lg border border-black/[0.1] px-3 py-2 text-xs"
                        />
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          <textarea
                            rows={2}
                            value={propOptA}
                            onChange={(e) => setPropOptA(e.target.value)}
                            placeholder="A안 내용 설명"
                            className="rounded-lg border border-black/[0.1] p-2.5 text-xs"
                          />
                          <textarea
                            rows={2}
                            value={propOptB}
                            onChange={(e) => setPropOptB(e.target.value)}
                            placeholder="B안 내용 설명 (선택)"
                            className="rounded-lg border border-black/[0.1] p-2.5 text-xs"
                          />
                        </div>
                        <div className="flex justify-end gap-2">
                          <button type="button" onClick={() => setShowManualProposal(false)} className="rounded-lg px-3 py-1.5 text-xs text-lx-muted">취소</button>
                          <button type="submit" className="rounded-lg bg-lx-ink px-4 py-1.5 text-xs font-semibold text-lx-surface">안건 등록</button>
                        </div>
                      </form>
                    )}

                    {detail.proposals.length === 0 ? (
                      <div className="rounded-xl border border-dashed border-black/[0.12] p-10 text-center text-xs text-lx-faint">
                        아직 투표 안건이 없습니다. 자료를 수집한 뒤 [AI 유사 규격 묶기] 또는 [+ 안건 직접 추가]를 실행하세요.
                      </div>
                    ) : (
                      <div className="space-y-4">
                        {detail.proposals.map((prop) => (
                          <div key={prop.id} className="rounded-xl border border-black/[0.08] bg-white p-4 space-y-3">
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <div className="min-w-0 flex-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <h3 className="text-sm font-semibold text-lx-ink">{prop.cluster_title}</h3>
                                  <span className="chip-nowrap rounded bg-lx-subtle px-2 py-0.5 text-[11.5px] font-medium text-lx-ink-2">
                                    총 {prop.total_votes}표
                                  </span>
                                  {prop.status === 'adopted' && (
                                    <span className="chip-nowrap rounded bg-emerald-50 px-2 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                                      채택 확정됨
                                    </span>
                                  )}
                                </div>
                                {prop.summary && <p className="mt-0.5 text-xs text-lx-muted">{prop.summary}</p>}
                              </div>
                              <div className="flex shrink-0 items-center gap-1.5">
                                {prop.options.length >= 2 && (
                                  <button
                                    type="button"
                                    onClick={() => setCompareProposal(prop)}
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-accent-soft"
                                  >
                                    <Columns2 className="h-3.5 w-3.5" />
                                    <span>나란히 비교</span>
                                  </button>
                                )}
                                {canManageBoard && (
                                  <button
                                    type="button"
                                    onClick={() => setConfirmDeleteProp(prop)}
                                    title="안건 삭제"
                                    className="rounded p-1 text-lx-faint hover:bg-red-50 hover:text-red-600"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </button>
                                )}
                              </div>
                            </div>

                            {/* Optional 1-line Vote Rationale Input */}
                            {prop.status === 'open' && !deadlineInfo?.expired && (
                              <input
                                type="text"
                                value={voteComments[prop.id] || ''}
                                onChange={(e) => setVoteComments({ ...voteComments, [prop.id]: e.target.value })}
                                placeholder="투표 이유 한 줄 메모 (선택 — 입력 후 아래 '이 안 투표' 클릭 시 함께 기록)"
                                className="w-full rounded-lg border border-black/[0.08] bg-lx-surface px-3 py-1.5 text-xs text-lx-ink lx-focus-ring focus:border-lx-accent"
                              />
                            )}

                            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                              {prop.options.map((opt) => {
                                const isMine = prop.my_vote_option_id === opt.id;
                                const isWinner = prop.winning_option_id === opt.id;
                                const isEditingOpt = editingOptionId === opt.id;
                                const showVoters = expandedVotersOptId === opt.id;
                                return (
                                  <div
                                    key={opt.id}
                                    className={`flex flex-col justify-between rounded-xl border p-3.5 transition ${
                                      isWinner
                                        ? 'border-emerald-400 bg-emerald-50/40'
                                        : isMine
                                          ? 'border-lx-ink bg-lx-surface'
                                          : opt.is_ai_improved
                                            ? 'border-lx-accent-border bg-lx-accent/[0.02]'
                                            : 'border-black/[0.08] bg-white'
                                    }`}
                                  >
                                    <div>
                                      <div className="flex items-center justify-between gap-2">
                                        <div className="flex flex-wrap items-center gap-1.5">
                                          <span
                                            className={`chip-nowrap rounded px-2 py-0.5 text-[11.5px] font-bold ${
                                              opt.is_ai_improved
                                                ? 'bg-lx-accent text-lx-accent-ink'
                                                : 'bg-lx-subtle text-lx-ink'
                                            }`}
                                          >
                                            {opt.label}
                                          </span>
                                          {opt.is_stale && (
                                            <span className="chip-nowrap rounded bg-amber-100 px-1.5 py-0.5 text-[11.5px] font-semibold text-amber-900">
                                              문구 수정됨(재투표 권장)
                                            </span>
                                          )}
                                        </div>
                                        <div className="flex items-center gap-1.5">
                                          {opt.vote_count > 0 && (
                                            <button
                                              type="button"
                                              onClick={() => setExpandedVotersOptId(showVoters ? '' : opt.id)}
                                              className="text-[11.5px] font-semibold text-lx-accent hover:underline"
                                            >
                                              {opt.vote_count}표 ({opt.vote_pct}%)
                                            </button>
                                          )}
                                          {opt.vote_count === 0 && (
                                            <span className="text-xs font-semibold text-lx-ink">0표 (0%)</span>
                                          )}
                                          {canManageBoard && (
                                            <button
                                              type="button"
                                              onClick={() => {
                                                if (isEditingOpt) {
                                                  setEditingOptionId('');
                                                } else {
                                                  setEditingOptionId(opt.id);
                                                  setEditOptTitle(opt.title);
                                                  setEditOptContent(opt.content_md);
                                                }
                                              }}
                                              title="후보안 문구 다듬기"
                                              className="rounded p-1 text-lx-muted hover:bg-black/[0.06] hover:text-lx-ink"
                                            >
                                              <Pencil className="h-3 w-3" />
                                            </button>
                                          )}
                                        </div>
                                      </div>

                                      {isEditingOpt ? (
                                        <div className="mt-2 space-y-2">
                                          <input
                                            type="text"
                                            value={editOptTitle}
                                            onChange={(e) => setEditOptTitle(e.target.value)}
                                            className="w-full rounded-md border border-black/[0.12] bg-white px-2.5 py-1 text-xs font-semibold"
                                          />
                                          <textarea
                                            rows={5}
                                            value={editOptContent}
                                            onChange={(e) => setEditOptContent(e.target.value)}
                                            className="w-full rounded-md border border-black/[0.12] bg-white p-2 text-xs leading-relaxed"
                                          />
                                          <div className="flex justify-end gap-1.5">
                                            <button
                                              type="button"
                                              onClick={() => setEditingOptionId('')}
                                              className="chip-nowrap rounded-md px-2.5 py-1 text-[11.5px] text-lx-muted"
                                            >
                                              취소
                                            </button>
                                            <button
                                              type="button"
                                              disabled={busy}
                                              onClick={() => void handleSaveOptionEdit(opt.id)}
                                              className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink"
                                            >
                                              <Save className="h-3 w-3" />
                                              <span>문구 저장</span>
                                            </button>
                                          </div>
                                        </div>
                                      ) : (
                                        <>
                                          <h4 className="mt-2 text-[13px] font-semibold text-lx-ink">{opt.title}</h4>
                                          <div className="mt-2 text-xs text-lx-ink-2">
                                            <MarkdownView content={opt.content_md} size="compact" />
                                          </div>
                                        </>
                                      )}

                                      {showVoters && opt.voters.length > 0 && (
                                        <div className="mt-2 space-y-1 rounded-lg border border-black/[0.06] bg-lx-surface p-2 text-[11.5px]">
                                          {opt.voters.map((v, vi) => (
                                            <div key={vi} className="flex items-start justify-between gap-2 text-lx-ink-2">
                                              <span>
                                                <strong className="text-lx-ink">{v.voter_label}</strong>
                                                {v.comment ? ` — ${v.comment}` : ''}
                                              </span>
                                            </div>
                                          ))}
                                        </div>
                                      )}
                                    </div>

                                    <div className="mt-3 space-y-2 border-t border-black/[0.06] pt-2.5">
                                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-black/[0.06]">
                                        <div
                                          className={`h-full rounded-full transition-all ${opt.is_ai_improved ? 'bg-lx-accent' : 'bg-lx-ink'}`}
                                          style={{ width: `${opt.vote_pct}%` }}
                                        />
                                      </div>
                                      <div className="flex items-center justify-between gap-1.5">
                                        <button
                                          type="button"
                                          disabled={busy || prop.status !== 'open' || Boolean(deadlineInfo?.expired)}
                                          onClick={() => void handleVote(prop.id, opt.id)}
                                          className={`chip-nowrap inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold transition disabled:opacity-45 ${
                                            isMine
                                              ? 'bg-lx-ink text-lx-surface'
                                              : 'border border-black/[0.12] bg-white text-lx-ink hover:bg-lx-hover'
                                          }`}
                                        >
                                          <Check className="h-3.5 w-3.5" />
                                          <span>{isMine ? '내 선택 완료' : '이 안 투표'}</span>
                                        </button>
                                        {canManageBoard && (
                                          <button
                                            type="button"
                                            disabled={busy}
                                            onClick={() =>
                                              void api
                                                .stdUpdateProposal(prop.id, { status: 'adopted', winning_option_id: opt.id })
                                                .then(() => {
                                                  void refreshActiveBoard();
                                                  flashNotice(`"${opt.title}"이(가) 최종 표준안으로 채택되었습니다.`);
                                                })
                                                .catch((err) => setError(err instanceof Error ? err.message : '최종 채택 실패'))
                                            }
                                            className="chip-nowrap rounded-lg px-2 py-1 text-[11.5px] font-medium text-emerald-800 hover:bg-emerald-50"
                                          >
                                            {isWinner ? '채택됨' : '최종 채택'}
                                          </button>
                                        )}
                                      </div>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Improvement Comments Thread */}
                    <div className="rounded-xl border border-black/[0.07] bg-lx-surface p-4 space-y-3">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-lx-ink">
                        <MessageSquarePlus className="h-4 w-4 text-lx-accent" />
                        <span>개선 의견 · 수정 제안 ({detail.comments.length}건 — 최종 PDF 편찬 시 자동 반영)</span>
                      </div>
                      <form onSubmit={handleAddComment} className="flex flex-wrap items-center gap-2">
                        <select
                          value={commentKind}
                          onChange={(e) => setCommentKind(e.target.value as 'improvement' | 'question' | 'decision')}
                          className="rounded-lg border border-black/[0.1] bg-white px-2.5 py-2 text-xs"
                        >
                          <option value="improvement">개선 제안</option>
                          <option value="question">검토 질문</option>
                          <option value="decision">합의 메모</option>
                        </select>
                        <input
                          type="text"
                          value={commentText}
                          onChange={(e) => setCommentText(e.target.value)}
                          placeholder="규격이나 서식에서 보완할 점을 자유롭게 남겨 주세요..."
                          className="min-w-0 flex-1 rounded-lg border border-black/[0.1] bg-white px-3 py-2 text-[16px] lx-focus-ring focus:border-lx-ink lg:text-xs"
                        />
                        <button
                          type="submit"
                          disabled={commentText.trim().length < 2 || busy}
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-ink px-3.5 py-2 text-xs font-semibold text-lx-surface disabled:opacity-40"
                        >
                          <Send className="h-3.5 w-3.5" />
                          <span>등록</span>
                        </button>
                      </form>
                      {detail.comments.length > 0 && (
                        <div className="divide-y divide-black/[0.05] rounded-lg border border-black/[0.06] bg-white">
                          {detail.comments.map((c) => (
                            <div key={c.id} className="px-3.5 py-2.5 text-xs">
                              <div className="flex items-center justify-between gap-2 text-[11.5px] text-lx-faint">
                                <span className="font-semibold text-lx-ink">{c.author_label}</span>
                                <span>{c.created_at.slice(5, 16).replace('T', ' ')}</span>
                              </div>
                              <p className="mt-1 text-lx-ink">{c.content}</p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </>
                )}

                {/* 3. CROSS-BOARD MEMORY TAB */}
                {subTab === 'memory' && (
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-black/[0.07] bg-lx-surface p-3.5">
                      <div>
                        <p className="text-xs font-semibold text-lx-ink">AI 교차 분류 기억 및 이동·복사·병합</p>
                        <p className="text-[11.5px] text-lx-muted">
                          다른 분류에 속하거나 양쪽에 병행·통합해야 할 파일을 AI가 기억해 두고 1클릭 실행 및 되돌리기를 지원합니다.
                        </p>
                      </div>
                      {canManageBoard && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            void api
                              .stdScanMemory(detail.board.id)
                              .then((r) => {
                                void refreshActiveBoard();
                                flashNotice(`전체 보류 기억 스캔 완료: 이 게시글과 연관된 항목 ${r.matched.length}건 확인`);
                              })
                              .catch((err) => setError(err instanceof Error ? err.message : '보류 기억 스캔 실패'))
                          }
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-3 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          <span>보류 기억 다시 스캔</span>
                        </button>
                      )}
                    </div>

                    {detail.memories.length === 0 ? (
                      <div className="rounded-xl border border-dashed border-black/[0.12] p-10 text-center text-xs text-lx-faint">
                        이 게시글과 연결된 교차 분류 기억 항목이 없습니다.
                      </div>
                    ) : (
                      detail.memories.map((m) => (
                        <div key={m.id} className="rounded-xl border border-black/[0.08] bg-white p-4 space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="chip-nowrap rounded bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                                {m.action_type === 'move' ? '이동 추천' : m.action_type === 'copy' ? '병행 복사' : m.action_type === 'merge' ? '통합 병합' : `향후 분류 기억 (${m.suggested_category})`}
                              </span>
                              <span className="text-xs font-semibold text-lx-ink">{m.submission_title}</span>
                              <span className="text-[11.5px] text-lx-muted">신뢰도 {m.confidence}%</span>
                            </div>
                            <span className="chip-nowrap rounded-full bg-lx-subtle px-2 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                              {m.status === 'pending'
                                ? '승인 대기'
                                : m.status === 'auto_applied'
                                  ? 'AI 자동 적용됨'
                                  : m.status === 'applied'
                                    ? '적용 완료'
                                    : m.status === 'reverted'
                                      ? '되돌림'
                                      : '보류됨'}
                            </span>
                          </div>
                          <p className="text-xs text-lx-ink-2">{m.reason}</p>
                          <p className="text-[11.5px] text-lx-faint">
                            {m.source_board_title} → {m.target_board_title || `새 '${m.suggested_category}' 게시글 대기`}
                          </p>
                          {canManageBoard && m.status === 'pending' && (
                            <div className="flex flex-wrap items-center gap-1.5 pt-1">
                              <select
                                value={memTargetOverrides[m.id] || m.target_board_id || ''}
                                onChange={(e) => setMemTargetOverrides({ ...memTargetOverrides, [m.id]: e.target.value })}
                                className="rounded-lg border border-black/[0.1] bg-lx-surface px-2.5 py-1 text-xs"
                              >
                                <option value="">대상 게시글 선택...</option>
                                {boards
                                  .filter((b) => b.id !== m.source_board_id && (isAdmin || b.can_manage))
                                  .map((b) => (
                                    <option key={b.id} value={b.id}>
                                      {b.title} ({b.category})
                                    </option>
                                  ))}
                              </select>
                              <button type="button" onClick={() => void handleApplyMemory(m, 'move')} className="chip-nowrap rounded-md bg-lx-ink px-2.5 py-1 text-[11.5px] font-semibold text-lx-surface">이동</button>
                              <button type="button" onClick={() => void handleApplyMemory(m, 'copy')} className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-black/[0.12] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink"><Copy className="h-3 w-3" />병행 복사</button>
                              <button type="button" onClick={() => void handleApplyMemory(m, 'merge')} className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink"><GitMerge className="h-3 w-3" />통합 병합</button>
                              <button type="button" onClick={() => void handleApplyMemory(m, 'dismiss')} className="chip-nowrap rounded-md px-2 py-1 text-[11.5px] text-lx-muted hover:bg-black/[0.05]">보류</button>
                            </div>
                          )}
                          {canManageBoard && (m.status === 'applied' || m.status === 'auto_applied') && (
                            <div className="pt-1">
                              <button
                                type="button"
                                onClick={() => void handleApplyMemory(m, 'revert')}
                                className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11.5px] font-semibold text-amber-900"
                              >
                                <RotateCcw className="h-3 w-3" />
                                <span>작업 되돌리기 (Undo)</span>
                              </button>
                            </div>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                )}

                {/* 4. 4-ROLE EXPERT PDF/WORD/HWPX PUBLISHER TAB */}
                {subTab === 'publish' && (
                  <div className="space-y-4">
                    {canManageBoard && (
                      <div className="rounded-xl border border-black/[0.08] bg-lx-surface p-4 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <Layers className="h-4 w-4 text-lx-accent" />
                            <h3 className="text-xs font-semibold text-lx-ink">
                              4역할 전문가 위원회 정규 PDF · Word · 한글(HWPX) 편찬 스튜디오
                            </h3>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={checkingStdQuality || !detail}
                              onClick={async () => {
                                if (!detail) return;
                                setCheckingStdQuality(true);
                                try {
                                  const rep = await api.stdEvaluateBoardQuality(detail.board.id);
                                  setStdQualityModal(rep);
                                } catch (e) {
                                  flashNotice(e instanceof Error ? e.message : '품질 점검에 실패했습니다.');
                                } finally {
                                  setCheckingStdQuality(false);
                                }
                              }}
                              title="54항목 전문가 품질 점검 실행"
                              className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-50"
                            >
                              <ShieldCheck className="h-3 w-3 text-lx-accent" />
                              <span>품질 점검</span>
                            </button>
                            {isAdmin && (
                              <button
                                type="button"
                                onClick={() => setShowConfigModal(true)}
                                className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                              >
                                <Stamp className="h-3 w-3 text-lx-accent" />
                                <span>표지 · 결재선 맞춤 설정</span>
                              </button>
                            )}
                          </div>
                        </div>
                        <p className="text-[11.5px] leading-relaxed text-lx-ink-2">
                          ① 체계·목차 설계 → ② 총회헌법·정관·시행세칙 수치·결재권자 정밀 충돌 감사 → ③ 표준 서식·체크리스트·신·구조문 대조표 편집 → ④ A4 PDF · Word(.docx) · 한글(.hwpx) 3종 동시 조판
                        </p>
                        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                          <input
                            type="text"
                            value={compileVersion}
                            onChange={(e) => setCompileVersion(e.target.value)}
                            placeholder="판본명 (비우면 자동 v1.0, v1.1...)"
                            className="rounded-lg border border-black/[0.1] bg-white px-3 py-2 text-xs"
                          />
                          <select
                            value={compileApprovalPresetId}
                            onChange={(e) => setCompileApprovalPresetId(e.target.value)}
                            className="rounded-lg border border-black/[0.1] bg-white px-2.5 py-2 text-xs"
                          >
                            <option value="">결재선: 부서 기본 자동 매칭</option>
                            {(stdConfig?.approval_presets || []).map((ap) => (
                              <option key={ap.id} value={ap.id}>
                                {ap.name} ({ap.slots.join('→')})
                              </option>
                            ))}
                            <option value="__custom__">직접 결재선 입력...</option>
                          </select>
                          <input
                            type="text"
                            value={compileDirectives}
                            onChange={(e) => setCompileDirectives(e.target.value)}
                            placeholder="추가 편찬 지침 (선택)"
                            className="rounded-lg border border-black/[0.1] bg-white px-3 py-2 text-xs"
                          />
                        </div>
                        {compileApprovalPresetId === '__custom__' && (
                          <input
                            type="text"
                            value={compileCustomSlots}
                            onChange={(e) => setCompileCustomSlots(e.target.value)}
                            placeholder="결재 칸을 쉼표로 입력 (예: 총무, 부장, 지도교역자, 당회장)"
                            className="w-full rounded-lg border border-lx-accent-border bg-white px-3 py-2 text-xs"
                          />
                        )}
                        <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                          <label className="flex cursor-pointer items-center gap-2 text-xs text-lx-ink-2">
                            <input
                              type="checkbox"
                              checked={compileIncludeImages}
                              onChange={(e) => setCompileIncludeImages(e.target.checked)}
                              className="accent-[#0f4c81]"
                            />
                            <span>제출된 참고 이미지(사진·양식 사본 {boardMetrics.imageCount}장)를 규정집 부록에 함께 수록</span>
                          </label>
                          <div className="flex flex-wrap items-center gap-2">
                            <button
                              type="button"
                              disabled={compiling}
                              onClick={() => void handleCompilePdf('draft')}
                              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-lx-accent bg-white px-3.5 py-2 text-xs font-semibold text-lx-accent transition hover:bg-lx-accent-soft disabled:opacity-50"
                            >
                              {compiling ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileEdit className="h-3.5 w-3.5" />}
                              <span>초안 먼저 검토 · 직접 편집</span>
                            </button>
                            <button
                              type="button"
                              disabled={compiling}
                              onClick={() => void handleCompilePdf('direct')}
                              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-4 py-2 text-xs font-semibold text-lx-surface transition hover:opacity-90 disabled:opacity-50"
                            >
                              {compiling ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BookCheck className="h-3.5 w-3.5" />}
                              <span>{compiling ? '전문가 위원회 편찬 중...' : '원클릭 PDF · Word · HWPX 편찬'}</span>
                            </button>
                          </div>
                        </div>

                        {compileStages.length > 0 && (
                          <div className="space-y-1.5 rounded-lg border border-black/[0.07] bg-white p-3">
                            {compileStages.map((st, idx) => (
                              <div key={idx} className="flex items-start gap-2 text-xs">
                                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-lx-accent" />
                                <div>
                                  <span className="font-semibold text-lx-ink">[{st.stage}/4 {st.role}]</span>{' '}
                                  <span className="text-lx-ink-2">{st.message}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Arbitrary A <-> B Publication Compare Bar */}
                    {detail.publications.length >= 2 && (
                      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-lx-border bg-lx-rail p-3">
                        <span className="text-xs font-semibold text-lx-ink">판본 임의 대조 (A ↔ B)</span>
                        <select
                          aria-label="비교 기준 판본 A"
                          value={compareLeftPubId || detail.publications[1]?.id || ''}
                          onChange={(e) => setCompareLeftPubId(e.target.value)}
                          className="rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs text-lx-ink"
                        >
                          {detail.publications.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.version_label} · {p.title}
                            </option>
                          ))}
                        </select>
                        <span className="text-xs text-lx-muted">↔</span>
                        <select
                          aria-label="비교 대상 판본 B"
                          value={compareRightPubId || detail.publications[0]?.id || ''}
                          onChange={(e) => setCompareRightPubId(e.target.value)}
                          className="rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs text-lx-ink"
                        >
                          {detail.publications.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.version_label} · {p.title}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          disabled={comparingPubs}
                          onClick={() => void handleCompareAnyPubs()}
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:opacity-90 disabled:opacity-45"
                        >
                          <FileDiff className="h-3.5 w-3.5" />
                          <span>{comparingPubs ? '비교 중...' : 'LCS 비교 열기'}</span>
                        </button>
                      </div>
                    )}

                    {/* Published Versions List */}
                    {detail.publications.length === 0 ? (
                      <div className="rounded-xl border border-dashed border-black/[0.12] p-10 text-center text-xs text-lx-faint">
                        아직 편찬된 정규 규정집 판본이 없습니다.
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {detail.publications.map((pub) => {
                          const hasDiff =
                            (pub.diff_report?.rows?.length || 0) > 0 ||
                            (pub.committee_report.diff_change_count || 0) > 0;
                          const hasHwpx = Boolean(pub.hwpx_path || pub.committee_report.has_hwpx);
                          return (
                            <div key={pub.id} className="rounded-xl border border-black/[0.08] bg-white p-4 space-y-3">
                              <div className="flex flex-wrap items-start justify-between gap-2">
                                <div>
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="chip-nowrap rounded bg-lx-ink px-2 py-0.5 text-[11.5px] font-bold text-lx-surface">
                                      {pub.version_label}
                                    </span>
                                    <h4 className="text-sm font-semibold text-lx-ink">{pub.title}</h4>
                                    {pub.published_doc_id && (
                                      <span className="chip-nowrap inline-flex items-center gap-1 rounded bg-emerald-50 px-2 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                                        <FileCheck2 className="h-3 w-3" />
                                        행정 Q&A 편입 완료
                                      </span>
                                    )}
                                    {(pub.forms_registered || 0) > 0 && (
                                      <span className="chip-nowrap inline-flex items-center gap-1 rounded bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                                        <ClipboardCheck className="h-3 w-3" />
                                        서식 보관함 {pub.forms_registered}종 등록됨
                                      </span>
                                    )}
                                    {(pub.seal_sha256 || sealResults[pub.id]?.seal_sha256) && (
                                      <span
                                        title={`SHA-256 봉인: ${sealResults[pub.id]?.seal_sha256 || pub.seal_sha256}`}
                                        className={`chip-nowrap inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[11.5px] font-semibold ${
                                          sealResults[pub.id]?.valid === false
                                            ? 'bg-red-50 text-red-700'
                                            : 'bg-emerald-50 text-emerald-800'
                                        }`}
                                      >
                                        <ShieldCheck className="h-3 w-3" />
                                        <span>
                                          SHA-256 {(sealResults[pub.id]?.seal_sha256 || pub.seal_sha256 || '').slice(0, 8)}
                                        </span>
                                      </span>
                                    )}
                                  </div>
                                  <p className="mt-1 text-[11.5px] text-lx-faint">
                                    편찬일: {pub.created_at.slice(0, 16).replace('T', ' ')} · {pub.committee_report.chapter_count || 0}개 장 · 표준 서식 {pub.committee_report.form_count || 0}종
                                    {(pub.committee_report.image_count || 0) > 0 ? ` · 참고 이미지 ${pub.committee_report.image_count}장` : ''}
                                    {' · '}PDF {Math.round((pub.committee_report.pdf_bytes || 0) / 1024)} KB
                                    {pub.committee_report.approval_slots?.length
                                      ? ` · 결재선: ${pub.committee_report.approval_slots.join('→')}`
                                      : ''}
                                  </p>
                                </div>

                                <div className="flex flex-wrap items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => setPreviewPub(previewPub?.id === pub.id ? null : pub)}
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-lx-surface px-2.5 py-1.5 text-xs font-semibold text-lx-ink"
                                  >
                                    <Eye className="h-3.5 w-3.5" />
                                    <span>{previewPub?.id === pub.id ? '미리보기 닫기' : '미리보기'}</span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void triggerTicketDownload(
                                        `/api/std/publications/${pub.id}/download/pdf`,
                                        `${pub.title}_${pub.version_label}.pdf`
                                      )
                                    }
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-ink px-3 py-1.5 text-xs font-semibold text-lx-surface"
                                  >
                                    <Download className="h-3.5 w-3.5" />
                                    <span>정규 PDF</span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void triggerTicketDownload(
                                        `/api/std/publications/${pub.id}/download/docx`,
                                        `${pub.title}_${pub.version_label}.docx`
                                      )
                                    }
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs font-medium text-lx-ink-2"
                                  >
                                    <FileText className="h-3.5 w-3.5" />
                                    <span>Word</span>
                                  </button>
                                  {hasHwpx && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        void triggerTicketDownload(
                                          `/api/std/publications/${pub.id}/download/hwpx`,
                                          `${pub.title}_${pub.version_label}.hwpx`
                                        )
                                      }
                                      className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-accent-border bg-lx-accent/[0.05] px-2.5 py-1.5 text-xs font-semibold text-lx-accent"
                                    >
                                      <FileSpreadsheet className="h-3.5 w-3.5" />
                                      <span>한글(HWPX)</span>
                                    </button>
                                  )}
                                  {hasDiff && (
                                    <button
                                      type="button"
                                      onClick={() => void handleOpenDiffModal(pub)}
                                      className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs font-semibold text-amber-900"
                                    >
                                      <FileDiff className="h-3.5 w-3.5" />
                                      <span>신·구조문 대조표</span>
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => void handleVerifySeal(pub.id)}
                                    className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover"
                                  >
                                    <ShieldCheck className="h-3.5 w-3.5 text-lx-accent" />
                                    <span>봉인 검증</span>
                                  </button>
                                  {canManageBoard && (
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => void handleForkPub(pub)}
                                      className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-2.5 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-45"
                                    >
                                      <GitFork className="h-3.5 w-3.5 text-lx-accent" />
                                      <span>개정 포크</span>
                                    </button>
                                  )}
                                </div>
                              </div>

                              {/* v4.0 Law Hierarchy Conflict Audit Summary */}
                              {pub.law_audit && pub.law_audit.length > 0 && (
                                <div className="rounded-lg border border-black/[0.06] bg-lx-surface p-3 space-y-1.5">
                                  <div className="flex items-center gap-1.5 text-[11.5px] font-semibold text-lx-accent">
                                    <ShieldCheck className="h-3.5 w-3.5" />
                                    <span>상위 법규 위계 정밀 감사 결과 ({pub.law_audit.length}건 대조)</span>
                                  </div>
                                  {pub.law_audit.slice(0, 4).map((la, i) => {
                                    const isConf = la.status.includes('충돌');
                                    const isWarn = la.status.includes('권고') || la.status.includes('보완');
                                    return (
                                      <p key={i} className="flex items-start gap-1.5 text-[11.5px] text-lx-ink-2">
                                        {isConf ? (
                                          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" />
                                        ) : isWarn ? (
                                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                                        ) : (
                                          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                                        )}
                                        <span>
                                          <strong className={isConf ? 'text-red-700' : isWarn ? 'text-amber-800' : 'text-lx-ink'}>
                                            [{la.status}] {la.source}
                                          </strong>{' '}
                                          — {la.note}
                                        </span>
                                      </p>
                                    );
                                  })}
                                </div>
                              )}

                              {/* 1-Click Publish into Main Q&A Engine + 1-Click Push to Right Forms Vault */}
                              {isAdmin && (
                                <div className="flex flex-wrap items-center gap-2 border-t border-black/[0.06] pt-3">
                                  <select
                                    value={publishReplaceMap[pub.id] || ''}
                                    onChange={(e) => setPublishReplaceMap({ ...publishReplaceMap, [pub.id]: e.target.value })}
                                    className="min-w-0 flex-1 rounded-lg border border-black/[0.1] bg-lx-surface px-2.5 py-1.5 text-xs"
                                  >
                                    <option value="">새 공식 규정 문서로 [행정 Q&A]에 등록</option>
                                    {qaDocuments.map((d) => (
                                      <option key={d.id} value={d.id}>
                                        기존 문서 개정 교체: {d.title}
                                      </option>
                                    ))}
                                  </select>
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handlePublishToQa(pub)}
                                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-45"
                                  >
                                    <FileCheck2 className="h-3.5 w-3.5" />
                                    <span>행정 Q&A 편입</span>
                                  </button>
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handleRegisterFormsToVault(pub)}
                                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-lx-accent bg-white px-3 py-1.5 text-xs font-semibold text-lx-accent hover:bg-lx-accent-soft disabled:opacity-45"
                                  >
                                    <ClipboardCheck className="h-3.5 w-3.5" />
                                    <span>서식 보관함 등록</span>
                                  </button>
                                </div>
                              )}

                              {/* Live HTML Publication Preview Frame */}
                              {previewPub?.id === pub.id && (
                                <div className="relative overflow-hidden rounded-xl border border-black/[0.12] bg-lx-subtle p-2">
                                  {previewLoading ? (
                                    <div className="flex h-[520px] items-center justify-center rounded-lg bg-lx-surface p-6">
                                      <LxSkeleton lines={6} />
                                    </div>
                                  ) : previewError ? (
                                    <div className="flex h-[240px] flex-col items-center justify-center gap-2 rounded-lg bg-lx-danger-bg p-6 text-xs text-lx-danger-ink">
                                      <span>{previewError}</span>
                                    </div>
                                  ) : (
                                    <iframe
                                      title={`${pub.title} 미리보기`}
                                      sandbox="allow-same-origin"
                                      srcDoc={previewHtml}
                                      className="h-[520px] w-full rounded-lg bg-white"
                                    />
                                  )}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </div>

      {/* Create New Board Modal */}
      {showCreateModal && (
        <StdCreateBoardModal
          stdConfig={stdConfig}
          isAdmin={isAdmin}
          leaderGroups={leaderGroups}
          busy={busy}
          newTitle={newTitle}
          setNewTitle={setNewTitle}
          newCat={newCat}
          setNewCat={setNewCat}
          newWorkType={newWorkType}
          setNewWorkType={setNewWorkType}
          newDeadline={newDeadline}
          setNewDeadline={setNewDeadline}
          newQuorumTarget={newQuorumTarget}
          setNewQuorumTarget={setNewQuorumTarget}
          newGroupId={newGroupId}
          setNewGroupId={setNewGroupId}
          newDesc={newDesc}
          setNewDesc={setNewDesc}
          newVoteVis={newVoteVis}
          setNewVoteVis={setNewVoteVis}
          newAllowChange={newAllowChange}
          setNewAllowChange={setNewAllowChange}
          newSubAnon={newSubAnon}
          setNewSubAnon={setNewSubAnon}
          newAutoRoute={newAutoRoute}
          setNewAutoRoute={setNewAutoRoute}
          onSubmit={handleCreateBoard}
          onOpenConfig={() => {
            setShowCreateModal(false);
            void openConfigModal();
          }}
          onClose={() => setShowCreateModal(false)}
        />
      )}

      {/* Church Taxonomy / Approval Line / PDF Cover Config Modal */}
      {showConfigModal && stdConfig && (
        <StdConfigModal
          config={stdConfig}
          onSaved={(next) => {
            setStdConfig(next);
            flashNotice(`${next.pdf_template?.church_name || 'LEXIA'} 표준화실 분류·결재선·PDF 표지 규격이 저장되었습니다.`);
          }}
          onClose={() => setShowConfigModal(false)}
        />
      )}

      {/* Side-by-Side Proposal Diff Comparator Modal */}
      {compareProposal && (
        <StdProposalCompareModal
          proposal={compareProposal}
          onClose={() => setCompareProposal(null)}
        />
      )}

      {/* 2-Stage Manuscript Draft Editor Modal */}
      {draftSession && (
        <StdManuscriptEditorModal
          boardId={activeBoardId}
          versionLabel={draftSession.version_label}
          initialManuscript={draftSession.manuscript}
          lawAudit={draftSession.law_audit}
          finalizing={finalizingDraft}
          onFinalize={(edited, ver) => void handleFinalizeEditedDraft(edited, ver)}
          onClose={() => setDraftSession(null)}
        />
      )}

      {/* Revision 신·구조문 대조표 Modal */}
      {diffModalState && (
        <StdDiffModal
          title={diffModalState.title}
          diffReport={diffModalState.diff}
          onClose={() => setDiffModalState(null)}
        />
      )}

      {stdQualityModal && detail && (
        <QualityAuditModal
          title={`${detail.board.title} 규정집`}
          report={stdQualityModal}
          onClose={() => setStdQualityModal(null)}
        />
      )}

      {detail && (
        <StdBlastRadiusModal
          open={showBlastRadius}
          boardId={detail.board.id}
          boardTitle={detail.board.title}
          onCreateFollowupFlag={async (summaryText) => {
            await api.stdAddComment(detail.board.id, {
              content: summaryText,
              kind: 'decision',
            });
            await refreshActiveBoard();
            flashNotice('파급도 수정 플래그가 과제 결정 기록에 등록되었습니다.');
          }}
          onClose={() => setShowBlastRadius(false)}
        />
      )}

      {/* Submitted Image Lightbox Preview Modal */}
      {lightboxSub && (
        <StdSubmissionLightbox
          submission={lightboxSub}
          onClose={() => setLightboxSub(null)}
        />
      )}

      <ConfirmModal
        open={Boolean(confirmDeleteBoard)}
        title="표준화 과제 삭제"
        description={`"${confirmDeleteBoard?.title || ''}" 게시글을 삭제하시겠습니까?`}
        impactNotes={['제출된 자료, 투표 안건 및 편찬 기록이 함께 삭제됩니다.']}
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setConfirmDeleteBoard(null)}
        onConfirm={async () => {
          if (!confirmDeleteBoard) return;
          const id = confirmDeleteBoard.id;
          setConfirmDeleteBoard(null);
          deletedBoardIdsRef.current.add(id);
          if (id === activeBoardId) {
            setActiveBoardId('');
            setDetail(null);
            resetBoardTransientState();
          }
          try {
            await api.stdDeleteBoard(id);
            await loadBoards();
          } catch (e) {
            deletedBoardIdsRef.current.delete(id);
            await loadBoards();
            flashNotice(e instanceof Error ? e.message : '삭제에 실패했습니다.');
          }
        }}
      />

      <ConfirmModal
        open={Boolean(confirmDeleteSub)}
        title="제출 자료 삭제"
        description={`"${confirmDeleteSub?.title || ''}" 제출 자료를 삭제하시겠습니까?`}
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setConfirmDeleteSub(null)}
        onConfirm={async () => {
          if (!confirmDeleteSub) return;
          const id = confirmDeleteSub.id;
          setConfirmDeleteSub(null);
          try {
            await api.stdDeleteSubmission(id);
            await refreshActiveBoard();
          } catch (e) {
            flashNotice(e instanceof Error ? e.message : '삭제에 실패했습니다.');
          }
        }}
      />

      <ConfirmModal
        open={Boolean(confirmBulkDelete)}
        title={confirmBulkDelete?.title || '일괄 삭제'}
        description={confirmBulkDelete?.description || ''}
        impactNotes={['삭제된 자료와 원본 파일은 복구할 수 없습니다.']}
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setConfirmBulkDelete(null)}
        onConfirm={async () => {
          if (!confirmBulkDelete || !activeBoardId) return;
          const ids = confirmBulkDelete.ids;
          setConfirmBulkDelete(null);
          setBusy(true);
          try {
            const res = await api.stdBulkDeleteSubmissions(activeBoardId, ids);
            setSelectedSubIds((prev) => prev.filter((id) => !ids.includes(id)));
            await refreshActiveBoard();
            flashNotice(`자료 ${res.deleted}건을 일괄 삭제했습니다.`);
          } catch (e) {
            setError(e instanceof Error ? e.message : '일괄 삭제에 실패했습니다.');
          } finally {
            setBusy(false);
          }
        }}
      />

      <ConfirmModal
        open={Boolean(confirmDeleteProp)}
        title="투표 안건 삭제"
        description={`"${confirmDeleteProp?.cluster_title || ''}" 투표 안건을 삭제하시겠습니까?`}
        impactNotes={['해당 안건의 후보안과 투표 이력이 함께 삭제됩니다.']}
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setConfirmDeleteProp(null)}
        onConfirm={async () => {
          if (!confirmDeleteProp) return;
          const id = confirmDeleteProp.id;
          setConfirmDeleteProp(null);
          try {
            await api.stdDeleteProposal(id);
            await refreshActiveBoard();
          } catch (e) {
            flashNotice(e instanceof Error ? e.message : '삭제에 실패했습니다.');
          }
        }}
      />
    </div>
  );
};
