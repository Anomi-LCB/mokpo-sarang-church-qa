import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRightLeft,
  ChevronDown,
  Copy,
  History,
  Image as ImageIcon,
  Mic,
  Network,
  Palette,
  PanelLeft,
  PanelRight,
  Plus,
  Redo2,
  ShieldCheck,
  SlidersHorizontal,
  Undo2,
  X,
} from 'lucide-react';
import { api, authHeaders } from '../../api';
import { ConfirmModal } from '../ConfirmModal';
import { QualityAuditModal } from '../QualityAuditModal';
import type {
  AuthState,
  BookBlueprint,
  CollabGroup,
  LectureAiDiff,
  LectureBlock,
  LectureBlockType,
  LectureBookSummary,
  LectureBoundDoc,
  LectureCourse,
  LectureCourseWeek,
  LectureCrossHit,
  LectureMetaResponse,
  LecturePageParagraph,
  LecturePlan,
  LibraryFolder,
  QualityAuditReport,
} from '../../types';
import { BlockEditorPane } from './BlockEditorPane';
import { CrossSearchAiDrawer } from './CrossSearchAiDrawer';
import {
  BookBlueprintModal,
  CreateStudioModal,
  ExportPreviewModal,
  LecternViewModal,
  SnapshotsModal,
  TocEditorModal,
} from './LecternAndExportModals';
import { LectureLeftRail } from './LectureLeftRail';
import { SeriesCurriculumView } from './SeriesCurriculumView';
import { SourceReaderPane } from './SourceReaderPane';
import { PolicyTranspilerModal } from './PolicyTranspilerModal';
import { TriPillarGraphDrawer } from './TriPillarGraphDrawer';
import { VisualStudioModal } from './VisualStudioModal';
import { STATUS_META } from './constants';

export interface LectureStudioV2Props {
  notebookId: string;
  auth: AuthState;
  groups: CollabGroup[];
  refreshTick: number;
  sidebarOpen?: boolean;
  onCloseMobileSidebar?: () => void;
  rightDrawerOpen?: boolean;
  onToggleRightDrawer?: () => void;
  onOpenViewer?: (docId: string, pageNo: number, highlightText?: string) => void;
  onUploadBookFile?: (file: File) => Promise<void>;
}

export const LectureStudioV2: React.FC<LectureStudioV2Props> = ({
  notebookId,
  auth,
  groups,
  refreshTick,
  sidebarOpen,
  onCloseMobileSidebar,
  rightDrawerOpen,
  onToggleRightDrawer,
  onOpenViewer,
  onUploadBookFile,
}) => {
  const [meta, setMeta] = useState<LectureMetaResponse | null>(null);
  const [folders, setFolders] = useState<LibraryFolder[]>([]);
  const [selectedFolderId, setSelectedFolderId] = useState<string>('');
  const [allBooks, setAllBooks] = useState<LectureBookSummary[]>([]);
  const [courses, setCourses] = useState<LectureCourse[]>([]);
  const [plans, setPlans] = useState<LecturePlan[]>([]);
  const [activePlan, setActivePlan] = useState<LecturePlan | null>(null);
  const [activeCourseId, setActiveCourseId] = useState<string | null>(null);

  // A+C Hybrid Layout Toggles (controlled by unified App shell when props provided)
  const [leftOpen, setLeftOpen] = useState(true);
  const [leftTab, setLeftTab] = useState<'lectures' | 'toc'>('toc');
  const [rightOpen, setRightOpen] = useState(false); // Variant C right panel: collapsed by default!
  const [splitPercent, setSplitPercent] = useState<number>(() => {
    try {
      const saved = Number(localStorage.getItem('lexia_lecture_split_pct'));
      if (Number.isFinite(saved) && saved >= 24 && saved <= 76) return Math.round(saved);
    } catch {
      // ignore
    }
    return 46;
  });
  const effectiveLeftOpen = sidebarOpen !== undefined ? sidebarOpen : leftOpen;
  const effectiveRightOpen = rightDrawerOpen !== undefined ? rightDrawerOpen : rightOpen;
  const handleToggleRight = () => {
    if (onToggleRightDrawer) onToggleRightDrawer();
    else setRightOpen((v) => !v);
  };
  const handleCloseRight = () => {
    if (onToggleRightDrawer) {
      if (effectiveRightOpen) onToggleRightDrawer();
    } else {
      setRightOpen(false);
    }
  };

  // Active Source Reader State
  const [activeBookId, setActiveBookId] = useState('');
  const [sourcePage, setSourcePage] = useState(1);
  const [pulsedExcerpt, setPulsedExcerpt] = useState('');
  const [blueprint, setBlueprint] = useState<BookBlueprint | null>(null);

  // Editable Plan & 30-step Undo/Redo
  const [draftTitle, setDraftTitle] = useState('');
  const [draftBlocks, setDraftBlocks] = useState<LectureBlock[]>([]);
  const [focusedBlockId, setFocusedBlockId] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<'saved' | 'saving' | 'dirty'>('saved');
  const [qualityModal, setQualityModal] = useState<QualityAuditReport | null>(null);
  const [checkingQuality, setCheckingQuality] = useState(false);
  const undoRef = useRef<LectureBlock[][]>([]);
  const redoRef = useRef<LectureBlock[][]>([]);
  const saveTimerRef = useRef<number | null>(null);
  const activePlanIdRef = useRef<string | null>(null);
  const pendingSaveRef = useRef<{ planId: string; blocks: LectureBlock[]; title: string; boundDocs?: LectureBoundDoc[] } | null>(null);
  const saveSeqRef = useRef(0);
  const openPlanSeqRef = useRef(0);
  const lastTypingUndoAtRef = useRef(0);
  const undoActionRef = useRef<() => void>(() => {});
  const redoActionRef = useRef<() => void>(() => {});
  const didResumeRef = useRef(false);
  const [mobilePane, setMobilePane] = useState<'source' | 'editor'>('editor');
  const [showVisualStudio, setShowVisualStudio] = useState(false);
  const [visualInitialTab, setVisualInitialTab] = useState<'image' | 'infographic' | 'addon'>('image');
  const [showPolicyTranspiler, setShowPolicyTranspiler] = useState(false);
  const [showTriPillar, setShowTriPillar] = useState(false);
  const [lockConflictPlanId, setLockConflictPlanId] = useState<string | null>(null);

  useEffect(() => {
    activePlanIdRef.current = activePlan?.id || null;
  }, [activePlan?.id]);

  // Warn before closing tab with unsaved changes
  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (pendingSaveRef.current || saveState !== 'saved') {
        e.preventDefault();
        e.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [saveState]);

  const [confirmDeletePlan, setConfirmDeletePlan] = useState<LecturePlan | null>(null);
  const [confirmDeleteCourse, setConfirmDeleteCourse] = useState<LectureCourse | null>(null);
  const [generatingWeekNo, setGeneratingWeekNo] = useState<number | null>(null);

  useEffect(() => {
    return () => {
      if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
      const pending = pendingSaveRef.current;
      if (pending) {
        pendingSaveRef.current = null;
        try {
          void fetch(`/api/lecture/plans/${encodeURIComponent(pending.planId)}/blocks`, {
            method: 'PATCH',
            keepalive: true,
            credentials: 'include',
            headers: { 'Content-Type': 'application/json', ...authHeaders() },
            body: JSON.stringify({
              blocks: pending.blocks,
              title: pending.title,
              bound_docs: pending.boundDocs,
            }),
          }).catch(() => {});
        } catch {
          // best-effort unload flush
        }
      }
    };
  }, []);

  // AI Co-Author Diff State
  const [aiBusyBlockId, setAiBusyBlockId] = useState<string | null>(null);
  const [pendingDiff, setPendingDiff] = useState<LectureAiDiff | null>(null);

  // Popovers & Modals
  const [toastMsg, setToastMsg] = useState('');
  const [exportOpen, setExportOpen] = useState(false);
  const [exportAnchor, setExportAnchor] = useState<{ top: number; right: number } | null>(null);
  const exportBtnRef = useRef<HTMLButtonElement>(null);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [toolsAnchor, setToolsAnchor] = useState<{ top: number; right: number } | null>(null);
  const toolsBtnRef = useRef<HTMLButtonElement>(null);
  const [densityConfirm, setDensityConfirm] = useState<string | null>(null);
  useEffect(() => {
    if (!densityConfirm) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDensityConfirm(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [densityConfirm]);
  const [showLectern, setShowLectern] = useState(false);
  const [showTocModal, setShowTocModal] = useState(false);
  const [showBlueprintModal, setShowBlueprintModal] = useState(false);
  const [showSnapshots, setShowSnapshots] = useState(false);
  const [createModalKind, setCreateModalKind] = useState<'lecture' | 'series' | null>(null);
  const [exportPreview, setExportPreview] = useState<'worksheet' | 'summary' | 'kakao' | null>(null);

  const splitContainerRef = useRef<HTMLDivElement>(null);

  const toast = useCallback((msg: string) => {
    setToastMsg(msg);
    window.setTimeout(() => setToastMsg((cur) => (cur === msg ? '' : cur)), 3200);
  }, []);

  // Load initial workspace data (and immediately resume last worked lecture!)
  const loadWorkspace = useCallback(async () => {
    const [mRes, bRes, fRes, cRes, pRes] = await Promise.all([
      api.lectureGetMeta(),
      api.lectureListBooks(notebookId),
      api.listFolders(notebookId).catch(() => [] as LibraryFolder[]),
      api.lectureListCourses(),
      api.lectureListPlans({ scope: 'all' }),
    ]);
    setMeta(mRes);
    setAllBooks(bRes.books);
    const fList = Array.isArray(fRes) ? fRes : [];
    setFolders(fList);
    setCourses(cRes.courses);
    setPlans(pRes.plans);

    // Default folder filter to '강의자료' if present
    setSelectedFolderId((prev) => {
      if (prev) return prev;
      const lecFld = fList.find((f) => f.name === '강의자료');
      return lecFld ? lecFld.id : '';
    });

    if (!didResumeRef.current) {
      didResumeRef.current = true;
      if (pRes.plans.length > 0) {
        const last = pRes.plans[0];
        setActivePlan(last);
        setDraftTitle(last.title);
        setDraftBlocks(last.blocks || []);
        setFocusedBlockId(last.blocks?.[0]?.id || null);
        setActiveBookId(last.doc_id || bRes.books[0]?.doc_id || '');
        setSourcePage(last.page_start || 1);
      } else if (bRes.books.length > 0) {
        const preferBook =
          bRes.books.find((b) => b.title.includes('요한계시록2')) ||
          bRes.books.find((b) => fList.some((f) => f.name === '강의자료' && f.id === b.folder_id)) ||
          bRes.books[0];
        setActiveBookId(preferBook.doc_id);
      }
    }
  }, [notebookId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace, refreshTick]);

  // Responsive collapse on narrow split screens (<1024px)
  useEffect(() => {
    const onResize = () => {
      if (window.innerWidth < 1024) {
        setLeftOpen(false);
        setRightOpen(false);
      }
    };
    onResize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  // Load 4-tier hybrid blueprint whenever activeBookId changes
  useEffect(() => {
    if (!activeBookId) return;
    let alive = true;
    api
      .lectureGetBlueprint(activeBookId)
      .then((r) => {
        if (!alive) return;
        setBlueprint(r.blueprint);
      })
      .catch(() => {
        if (alive) setBlueprint(null);
      });
    return () => {
      alive = false;
    };
  }, [activeBookId]);

  // Flush pending autosave strictly bound to the originating planId (with 409 optimistic lock conflict detection)
  const flushAutosave = useCallback(async (forceOverwrite = false) => {
    if (saveTimerRef.current) {
      window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    const payload = pendingSaveRef.current;
    if (!payload) return;
    pendingSaveRef.current = null;
    const seq = ++saveSeqRef.current;
    if (activePlanIdRef.current === payload.planId) {
      setSaveState('saving');
    }
    try {
      const expectedVersion = !forceOverwrite && activePlan?.id === payload.planId ? activePlan.version : undefined;
      const res = await api.lectureAutosaveBlocksVersioned(payload.planId, {
        blocks: payload.blocks,
        title: payload.title,
        bound_docs: payload.boundDocs,
        ...(typeof expectedVersion === 'number' ? { expected_version: expectedVersion } : {}),
      });
      setPlans((prev) => prev.map((x) => (x.id === res.plan.id ? res.plan : x)));
      if (activePlanIdRef.current === payload.planId && saveSeqRef.current === seq) {
        setActivePlan(res.plan);
        setSaveState('saved');
      }
    } catch (err) {
      if (activePlanIdRef.current === payload.planId) {
        pendingSaveRef.current = payload;
        setSaveState('dirty');
        const msg = err instanceof Error ? err.message : '';
        if (msg.includes('409') || msg.includes('충돌') || msg.toLowerCase().includes('version')) {
          setLockConflictPlanId(payload.planId);
        } else {
          toast('저장에 실패했습니다. 잠시 후 다시 시도하세요.');
        }
      }
    }
  }, [toast, activePlan?.id, activePlan?.version]);

  // Select Plan (flushes prior plan edits first & guards against stale async overwrite)
  const openPlan = async (planId: string) => {
    try {
      if (activePlanIdRef.current && activePlanIdRef.current !== planId) {
        await flushAutosave();
      }
      const reqSeq = ++openPlanSeqRef.current;
      setActiveCourseId(null);
      const res = await api.lectureGetPlan(planId);
      if (openPlanSeqRef.current !== reqSeq) return;
      const p = res.plan;
      activePlanIdRef.current = p.id;
      setActivePlan(p);
      setDraftTitle(p.title);
      setDraftBlocks(p.blocks || []);
      setFocusedBlockId(p.blocks?.[0]?.id || null);
      setActiveBookId(p.doc_id || activeBookId);
      setSourcePage(p.page_start || 1);
      setPendingDiff(null);
      undoRef.current = [];
      redoRef.current = [];
      setSaveState('saved');
      setPlans((prev) => [p, ...prev.filter((x) => x.id !== p.id)]);
    } catch (e) {
      toast(e instanceof Error ? e.message : '강의안을 불러오지 못했습니다.');
    }
  };

  const handleClosePlan = async () => {
    try {
      await flushAutosave();
    } catch {
      /* ignore transient flush error */
    }
    pendingSaveRef.current = null;
    setActivePlan(null);
    setPendingDiff(null);
    setMobilePane('editor');
    toast('현재 강의안을 저장하고 닫았습니다. 좌측 [목차·강의]에서 언제든 다시 열 수 있습니다.');
  };

  const handleOpenNewPlanFromCurrentBook = async () => {
    try {
      await flushAutosave();
    } catch {
      /* ignore */
    }
    setCreateModalKind('lecture');
  };

  // Debounced 0.8s Autosave (increments saveSeqRef immediately so earlier in-flight saves can't clobber 'dirty')
  const scheduleAutosave = useCallback(
    (nextBlocks: LectureBlock[], nextTitle: string, nextBoundDocs?: LectureBoundDoc[]) => {
      const planId = activePlanIdRef.current;
      if (!planId) return;
      saveSeqRef.current += 1;
      pendingSaveRef.current = { planId, blocks: nextBlocks, title: nextTitle, boundDocs: nextBoundDocs };
      setSaveState('dirty');
      if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = window.setTimeout(() => {
        void flushAutosave();
      }, 800);
    },
    [flushAutosave]
  );

  const pushUndo = (snapshot: LectureBlock[]) => {
    undoRef.current = [...undoRef.current.slice(-29), snapshot];
    redoRef.current = [];
  };

  const applyBlocks = (next: LectureBlock[], skipUndo = false) => {
    if (!skipUndo) pushUndo(draftBlocks);
    setDraftBlocks(next);
    scheduleAutosave(next, draftTitle);
  };

  const handleUndo = () => {
    const prev = undoRef.current.pop();
    if (!prev) return;
    redoRef.current.push(draftBlocks);
    setDraftBlocks(prev);
    scheduleAutosave(prev, draftTitle);
    toast('실행을 취소했습니다.');
  };

  const handleRedo = () => {
    const next = redoRef.current.pop();
    if (!next) return;
    undoRef.current.push(draftBlocks);
    setDraftBlocks(next);
    scheduleAutosave(next, draftTitle);
    toast('다시 실행했습니다.');
  };

  undoActionRef.current = handleUndo;
  redoActionRef.current = handleRedo;

  // Keyboard Ctrl+Z / Ctrl+Shift+Z (bound once via refs)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z') return;
      const el = document.activeElement;
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) return;
      e.preventDefault();
      if (e.shiftKey) redoActionRef.current();
      else undoActionRef.current();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Bound multi-book docs for active workspace
  const filteredBooks = selectedFolderId
    ? allBooks.filter((b) => b.folder_id === selectedFolderId)
    : allBooks;

  const boundDocs: LectureBoundDoc[] =
    activePlan?.bound_docs && activePlan.bound_docs.length > 0
      ? activePlan.bound_docs
      : activeBookId
        ? [{ doc_id: activeBookId, title: allBooks.find((b) => b.doc_id === activeBookId)?.title || '교재' }]
        : [];

  const toggleBindBook = (book: LectureBookSummary) => {
    if (!activePlan) {
      setActiveBookId(book.doc_id);
      return;
    }
    const exists = boundDocs.some((d) => d.doc_id === book.doc_id);
    const next = exists
      ? boundDocs.filter((d) => d.doc_id !== book.doc_id)
      : [...boundDocs, { doc_id: book.doc_id, title: book.title }];
    if (next.length === 0) return;
    setActivePlan({ ...activePlan, bound_docs: next });
    scheduleAutosave(draftBlocks, draftTitle, next);
    toast(exists ? `${book.title} 연결 해제` : `${book.title} 교차 참조 연결됨`);
  };

  // Insert Quote from Left Source Reader
  const handleInsertQuote = (para: LecturePageParagraph, bookTitle: string, docId: string) => {
    if (!activePlan) {
      toast('먼저 강의안을 열거나 새로 만든 뒤 인용을 넣어 주세요.');
      return;
    }
    if (isReadOnlyBankPlan) {
      toast('읽기 전용 공유 강의안은 복제 후 편집할 수 있습니다.');
      return;
    }
    const newBlk: LectureBlock = {
      id: `blk_${Date.now()}`,
      type: para.kind === 'verse' ? 'scripture' : 'quote',
      order: draftBlocks.length,
      title: para.ref ? `원문 근거 · ${para.ref}` : `원문 발췌 (${bookTitle} p.${para.page})`,
      body: '이 원문이 보여주는 핵심 강조점을 강사 멘트로 정리하세요.',
      quote: para.text,
      minutes: 5,
      citations: [{ doc_id: docId, book_title: bookTitle, page: para.page, excerpt: para.text.slice(0, 200), verified: true }],
      origin: 'book_quote',
      locked_by_human: true,
      private: false,
    };
    const idx = draftBlocks.findIndex((b) => b.id === focusedBlockId);
    const next = [...draftBlocks];
    if (idx >= 0) next.splice(idx + 1, 0, newBlk);
    else next.push(newBlk);
    applyBlocks(next);
    setFocusedBlockId(newBlk.id);
    toast(`[${bookTitle} p.${para.page}] 인용 블록을 추가했습니다.`);
  };

  // Insert Hit from Right Cross-Search Drawer
  const handleInsertCrossHit = (hit: LectureCrossHit) => {
    const newBlk: LectureBlock = {
      id: `blk_${Date.now()}`,
      type: 'quote',
      order: draftBlocks.length,
      title: `교차 근거 · ${hit.book_title} (p.${hit.page})`,
      body: '연결된 보조 교재에서 가져온 참고 근거입니다.',
      quote: hit.snippet,
      minutes: 4,
      citations: [{ doc_id: hit.doc_id, book_title: hit.book_title, page: hit.page, excerpt: hit.snippet.slice(0, 200), verified: true }],
      origin: 'book_quote',
      locked_by_human: true,
      private: false,
    };
    applyBlocks([...draftBlocks, newBlk]);
    setFocusedBlockId(newBlk.id);
    toast(`[${hit.book_title} p.${hit.page}] 교차 근거를 추가했습니다.`);
  };

  // AI Refine Single Block -> Inline Diff Card
  const handleTriggerBlockAi = async (
    blockId: string,
    action: 'deepen_source' | 'pulpit_tone' | 'add_questions' | 'condense' | 'custom',
    instruction?: string,
    pageStart?: number,
    pageEnd?: number
  ) => {
    if (!activePlan) return;
    setAiBusyBlockId(blockId);
    try {
      await flushAutosave();
      const res = await api.lectureRefineBlock(activePlan.id, blockId, {
        action,
        instruction,
        page_start: pageStart,
        page_end: pageEnd,
        use_ai: true,
      });
      setPendingDiff(res.diff);
    } catch {
      toast('AI 제안을 불러오지 못했습니다.');
    } finally {
      setAiBusyBlockId(null);
    }
  };

  const handleApplyDiff = (mode: 'replace' | 'append' | 'cancel') => {
    if (!pendingDiff || mode === 'cancel') {
      setPendingDiff(null);
      return;
    }
    const next = draftBlocks.map((b) => {
      if (b.id !== pendingDiff.block_id) return b;
      return {
        ...b,
        title: mode === 'replace' ? pendingDiff.proposed_title : b.title,
        body: mode === 'replace' ? pendingDiff.proposed_body : `${b.body}\n\n${pendingDiff.proposed_body}`,
        quote: pendingDiff.proposed_quote || b.quote,
        citations: pendingDiff.proposed_citations.length ? pendingDiff.proposed_citations : b.citations,
        origin: 'human_edited' as const,
        locked_by_human: true,
      };
    });
    applyBlocks(next);
    setPendingDiff(null);
    toast(mode === 'replace' ? 'AI 제안으로 교체했습니다.' : '블록 아래에 덧붙였습니다.');
  };

  // Safe Density Switch
  const handleDensityTransform = async (includeLocked: boolean) => {
    if (!activePlan || !densityConfirm) return;
    const target = densityConfirm;
    setDensityConfirm(null);
    toast('밀도를 안전하게 변환 중입니다 (자동 백업됨)...');
    try {
      await flushAutosave();
      const res = await api.lectureTransformDensity(activePlan.id, {
        density: target,
        include_locked: includeLocked,
        use_ai: true,
      });
      setActivePlan(res.plan);
      setDraftBlocks(res.plan.blocks);
      toast(`변환 완료 (보호된 블록 ${res.protected_count}개)`);
    } catch {
      toast('밀도 변환에 실패했습니다.');
    }
  };

  // Draggable split divider (persisted)
  const startSplitDrag = (e: React.MouseEvent) => {
    e.preventDefault();
    const container = splitContainerRef.current;
    if (!container) return;
    const onMove = (ev: MouseEvent) => {
      const rect = container.getBoundingClientRect();
      const pct = Math.round(Math.min(76, Math.max(24, ((ev.clientX - rect.left) / rect.width) * 100)));
      setSplitPercent(pct);
      try {
        localStorage.setItem('lexia_lecture_split_pct', String(pct));
      } catch {
        // ignore
      }
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  const activeCourse = courses.find((c) => c.id === activeCourseId) || null;
  const focusedBlock = draftBlocks.find((b) => b.id === focusedBlockId) || draftBlocks[0] || null;
  const isReadOnlyBankPlan = Boolean(
    activePlan &&
      auth.role !== 'admin' &&
      activePlan.owner_id &&
      activePlan.owner_id !== (auth.owner_id || '')
  );

  const generateWeekPlan = async (wk: LectureCourseWeek) => {
    if (!activeCourse || generatingWeekNo !== null) return;
    const primaryDoc = wk.chapter_refs?.[0]?.doc_id || activeCourse.doc_id;
    setGeneratingWeekNo(wk.week_no);
    toast(`${wk.week_no}주차 초안을 생성 중입니다...`);
    try {
      const res = await api.lectureGeneratePlan({
        doc_id: primaryDoc,
        bound_doc_ids: (activeCourse.bound_docs || []).map((b) => b.doc_id),
        chapter_index: wk.chapter_refs?.[0]?.chapter_index,
        page_start: wk.page_start,
        page_end: wk.page_end,
        generation_mode: 'fast_draft',
        lecture_mode: activeCourse.lecture_mode || 'discipleship',
        density: 'pulpit_spoken',
        audience_preset: activeCourse.audience_preset || 'discipleship',
        duration_minutes: activeCourse.duration_minutes || 50,
        course_id: activeCourse.id,
        week_no: wk.week_no,
        use_ai: true,
      });
      await loadWorkspace();
      await openPlan(res.plan.id);
      toast(`${wk.week_no}주차 강의안을 생성했습니다.`);
    } catch (e) {
      toast(e instanceof Error ? e.message : '주차 강의안 초안 생성에 실패했습니다.');
    } finally {
      setGeneratingWeekNo(null);
    }
  };

  // Click outside or Escape closes export & tools dropdowns
  useEffect(() => {
    if (!exportOpen && !toolsOpen) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (exportOpen && !target?.closest('[data-export-menu]') && !target?.closest('[data-export-trigger]')) {
        setExportOpen(false);
      }
      if (toolsOpen && !target?.closest('[data-tools-menu]') && !target?.closest('[data-tools-trigger]')) {
        setToolsOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setExportOpen(false);
        setToolsOpen(false);
      }
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [exportOpen, toolsOpen]);

  return (
    <div className="relative flex min-h-0 w-full max-w-full flex-1 overflow-hidden bg-lx-canvas text-lx-ink">
      {effectiveLeftOpen && onCloseMobileSidebar && (
        <div
          aria-hidden="true"
          onClick={onCloseMobileSidebar}
          className="fixed inset-0 z-30 bg-black/25 backdrop-blur-[1px] lg:hidden"
        />
      )}
      <LectureLeftRail
        open={effectiveLeftOpen}
        tab={leftTab}
        onTabChange={setLeftTab}
        courses={courses}
        plans={plans}
        ownerId={auth.owner_id || ''}
        activePlanId={activePlan?.id || null}
        activeCourseId={activeCourseId}
        onSelectPlan={(id) => {
          onCloseMobileSidebar?.();
          void openPlan(id);
        }}
        onSelectCourse={(cid) => {
          onCloseMobileSidebar?.();
          setActiveCourseId(cid);
        }}
        onOpenNewLecture={() => {
          onCloseMobileSidebar?.();
          setCreateModalKind('lecture');
        }}
        onOpenNewSeries={() => {
          onCloseMobileSidebar?.();
          setCreateModalKind('series');
        }}
        onForkPlan={async (id) => {
          try {
            const res = await api.lectureForkPlan(id);
            await loadWorkspace();
            await openPlan(res.plan.id);
            onCloseMobileSidebar?.();
            toast('내 작업실로 안전하게 복제했습니다 (원작자 메모 제외됨).');
          } catch (e) {
            toast(e instanceof Error ? e.message : '강의안 복제에 실패했습니다.');
          }
        }}
        onDeletePlan={(id) => {
          const target = plans.find((p) => p.id === id);
          if (target) setConfirmDeletePlan(target);
        }}
        onForkCourse={async (cid) => {
          try {
            const res = await api.lectureForkCourse(cid);
            await loadWorkspace();
            setActiveCourseId(res.course.id);
            onCloseMobileSidebar?.();
            toast('시리즈를 내 작업실로 복제했습니다.');
          } catch (e) {
            toast(e instanceof Error ? e.message : '시리즈 복제에 실패했습니다.');
          }
        }}
        onDeleteCourse={(cid) => {
          const target = courses.find((c) => c.id === cid);
          if (target) setConfirmDeleteCourse(target);
        }}
        folders={folders}
        selectedFolderId={selectedFolderId}
        onSelectFolderId={setSelectedFolderId}
        books={filteredBooks}
        totalBookCount={allBooks.length}
        boundDocs={boundDocs}
        activeBookId={activeBookId}
        onSelectBook={(did) => {
          setActiveCourseId(null);
          setActiveBookId(did);
          setSourcePage(1);
          setMobilePane('source');
          onCloseMobileSidebar?.();
        }}
        onToggleBindBook={toggleBindBook}
        blueprint={blueprint}
        activePage={sourcePage}
        onJumpToChapter={(pg, did) => {
          setActiveCourseId(null);
          setActiveBookId(did);
          setSourcePage(pg);
          setPulsedExcerpt('');
          setMobilePane('source');
          onCloseMobileSidebar?.();
        }}
        onOpenTocEditor={() => setShowTocModal(true)}
        onOpenBlueprint={() => setShowBlueprintModal(true)}
        onUploadBookFile={
          onUploadBookFile
            ? async (file) => {
                toast(`${file.name} 업로드 · 색인 중...`);
                await onUploadBookFile(file);
                await loadWorkspace();
                toast(`${file.name} 교재가 추가되었습니다.`);
              }
            : undefined
        }
      />

      {/* Right Main Column: optional context toolbar + body (aligned with Q&A / Standardization shell) */}
      <div className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-lx-subtle">
        {/* Slim Studio Bar — crisp 2-zone editorial toolbar */}
        {((activePlan && !activeCourse) || sidebarOpen === undefined) && (
        <div className="flex min-h-[44px] shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1.5 border-b border-lx-border bg-lx-canvas px-3 py-1.5">
          {/* Left Zone: Mode, Density, Save state */}
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {sidebarOpen === undefined && (
              <button
                type="button"
                onClick={() => setLeftOpen((v) => !v)}
                className={`chip-nowrap inline-flex h-7 items-center gap-1 rounded-[6px] border px-2 text-[11.5px] font-medium transition ${
                  leftOpen
                    ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-accent'
                    : 'border-lx-border bg-lx-elevated text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink'
                }`}
                title="내 강의 / 교재·목차 레일 토글"
              >
                <PanelLeft className="h-3.5 w-3.5" />
                목차·강의
              </button>
            )}

            {activePlan && !activeCourse && (
              <>
                <select
                  value={activePlan.lecture_mode}
                  disabled={isReadOnlyBankPlan}
                  onChange={async (e) => {
                    if (isReadOnlyBankPlan) return;
                    try {
                      await flushAutosave();
                      const res = await api.lectureUpdatePlan(activePlan.id, { lecture_mode: e.target.value });
                      setActivePlan(res.plan);
                      setPlans((prev) => prev.map((x) => (x.id === res.plan.id ? res.plan : x)));
                    } catch (err) {
                      toast(err instanceof Error ? err.message : '강의 유형 변경에 실패했습니다.');
                    }
                  }}
                  className="lx-focus-ring h-7 max-w-[148px] truncate rounded-[6px] border border-lx-border bg-lx-elevated px-2 text-[11.5px] text-lx-ink disabled:opacity-55"
                >
                  {(meta?.lecture_modes || []).map((m) => (
                    <option key={m.id} value={m.id}>{m.label}</option>
                  ))}
                </select>

                <div className="flex shrink-0 rounded-[6px] border border-lx-border bg-lx-rail p-0.5">
                  {(meta?.density_modes || []).map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      disabled={isReadOnlyBankPlan}
                      title={isReadOnlyBankPlan ? '읽기 전용 공유 강의안은 복제 후 변경하세요.' : d.label}
                      onClick={() => {
                        if (!isReadOnlyBankPlan && d.id !== activePlan.density) setDensityConfirm(d.id);
                      }}
                      className={`chip-nowrap rounded-[4px] px-2 py-0.5 text-[11.5px] font-medium transition disabled:opacity-50 ${
                        activePlan.density === d.id
                          ? 'bg-lx-elevated text-lx-ink shadow-[var(--lx-shadow-xs)]'
                          : 'text-lx-muted hover:text-lx-ink'
                      }`}
                    >
                      {d.label.replace('구어체 ', '').replace(' 인도자', '').replace('형', '')}
                    </button>
                  ))}
                </div>

                <span
                  title={saveState === 'saving' ? '저장 중…' : saveState === 'dirty' ? '수정됨' : '저장됨'}
                  className="inline-flex shrink-0 items-center gap-1.5 px-1 text-[11.5px] text-lx-muted"
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      saveState === 'saving'
                        ? 'animate-pulse bg-lx-accent'
                        : saveState === 'dirty'
                          ? 'bg-amber-500'
                          : 'bg-emerald-500'
                    }`}
                    aria-hidden="true"
                  />
                  <span className="hidden xl:inline">
                    {saveState === 'saving' ? '저장 중…' : saveState === 'dirty' ? '수정됨' : '저장됨'}
                  </span>
                </span>
              </>
            )}
          </div>

          {/* Right Zone: History | Primary Actions | Tools Menu | Export */}
          <div className="flex max-w-full flex-wrap items-center gap-1 sm:gap-1.5">
            {activePlan && !activeCourse && (
              <>
                <button
                  type="button"
                  onClick={handleUndo}
                  aria-label="실행 취소"
                  className="rounded-[6px] p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
                  title="실행 취소 (Ctrl+Z)"
                >
                  <Undo2 className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={handleRedo}
                  aria-label="다시 실행"
                  className="rounded-[6px] p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
                  title="다시 실행 (Ctrl+Shift+Z)"
                >
                  <Redo2 className="h-3.5 w-3.5" />
                </button>
                <span className="mx-0.5 h-4 w-px bg-lx-border" aria-hidden="true" />

                <button
                  type="button"
                  onClick={() => {
                    setVisualInitialTab('image');
                    setShowVisualStudio(true);
                  }}
                  className="chip-nowrap inline-flex h-7 items-center gap-1.5 rounded-[6px] border border-[var(--lx-accent-border)] bg-lx-accent-soft px-2.5 text-[11.5px] font-semibold text-lx-accent transition hover:opacity-90"
                  title="이미지·카드뉴스·포스터·인포그래픽 생성"
                >
                  <ImageIcon className="h-3.5 w-3.5" />
                  <span>이미지 생성</span>
                </button>

                <button
                  type="button"
                  onClick={() => setShowLectern(true)}
                  className="chip-nowrap inline-flex h-7 items-center gap-1.5 rounded-[6px] border border-lx-border bg-lx-elevated px-2.5 text-[11.5px] font-medium text-lx-ink transition hover:bg-lx-hover"
                >
                  <Mic className="h-3.5 w-3.5" />
                  <span>강단 뷰</span>
                </button>

                {/* Grouped Tools Dropdown */}
                <button
                  ref={toolsBtnRef}
                  data-tools-trigger
                  type="button"
                  onClick={() => {
                    setExportOpen(false);
                    const rect = toolsBtnRef.current?.getBoundingClientRect();
                    if (rect) {
                      setToolsAnchor({ top: rect.bottom + 6, right: Math.max(8, window.innerWidth - rect.right) });
                    }
                    setToolsOpen((v) => !v);
                  }}
                  className={`chip-nowrap inline-flex h-7 items-center gap-1.5 rounded-[6px] border px-2.5 text-[11.5px] font-medium transition ${
                    toolsOpen
                      ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-accent'
                      : 'border-lx-border bg-lx-elevated text-lx-ink hover:bg-lx-hover'
                  }`}
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" />
                  <span>도구</span>
                  {typeof activePlan.quality_report?.overall_score === 'number' && (
                    <span className="tabular-nums-safe rounded bg-lx-accent-soft px-1 font-mono text-[11.5px] font-semibold text-lx-accent">
                      {activePlan.quality_report.overall_score.toFixed(0)}
                    </span>
                  )}
                  <ChevronDown className="h-3 w-3 opacity-70" />
                </button>

                {/* Export Dropdown (rendered via fixed positioning so it can never be clipped) */}
                <button
                  ref={exportBtnRef}
                  data-export-trigger
                  type="button"
                  onClick={() => {
                    setToolsOpen(false);
                    const rect = exportBtnRef.current?.getBoundingClientRect();
                    if (rect) {
                      setExportAnchor({ top: rect.bottom + 6, right: Math.max(8, window.innerWidth - rect.right) });
                    }
                    setExportOpen((v) => !v);
                  }}
                  className="chip-nowrap inline-flex h-7 items-center gap-1 rounded-[6px] bg-lx-ink px-2.5 text-[11.5px] font-semibold text-lx-surface transition hover:opacity-90"
                >
                  <span>내보내기</span>
                  <ChevronDown className="h-3.5 w-3.5" />
                </button>

                <span className="mx-0.5 h-4 w-px bg-lx-border" aria-hidden="true" />

                <button
                  type="button"
                  onClick={() => void handleOpenNewPlanFromCurrentBook()}
                  title="현재 강의안 자동 저장 후 새 강의안 만들기"
                  className="lx-focus-ring chip-nowrap inline-flex h-7 items-center gap-1 rounded-[6px] border border-lx-border bg-lx-elevated px-2 text-[11.5px] font-medium text-lx-ink transition hover:bg-lx-hover"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span className="hidden xl:inline">새 강의안</span>
                </button>

                <button
                  type="button"
                  onClick={() => void handleClosePlan()}
                  aria-label="현재 강의안 저장 후 닫기"
                  title="저장 후 닫기"
                  className="lx-focus-ring chip-nowrap inline-flex h-7 items-center gap-1 rounded-[6px] border border-lx-border bg-lx-elevated px-2 text-[11.5px] font-medium text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
                >
                  <X className="h-3.5 w-3.5" />
                  <span className="hidden xl:inline">닫기</span>
                </button>
              </>
            )}
          </div>
        </div>
        )}

        {/* Main A+C Hybrid Body */}
        <div className="relative flex min-h-0 flex-1 overflow-hidden">

        {activeCourse ? (
          <SeriesCurriculumView
            course={activeCourse}
            groups={groups}
            isReadOnly={Boolean(activeCourse.owner_id && activeCourse.owner_id !== auth.owner_id && auth.role !== 'admin')}
            generatingWeekNo={generatingWeekNo}
            onClose={() => setActiveCourseId(null)}
            onUpdateCurriculum={async (next, extra) => {
              try {
                const res = await api.lectureUpdateCourse(activeCourse.id, { curriculum: next, ...(extra || {}) });
                setCourses((prev) => prev.map((c) => (c.id === res.course.id ? res.course : c)));
              } catch (e) {
                toast(e instanceof Error ? e.message : '커리큘럼 저장에 실패했습니다.');
              }
            }}
            onOpenWeekPlan={(wk) => {
              if (wk.plan_id) void openPlan(wk.plan_id);
            }}
            onGenerateWeekPlan={(wk) => void generateWeekPlan(wk)}
            onForkCourse={async () => {
              try {
                const res = await api.lectureForkCourse(activeCourse.id);
                await loadWorkspace();
                setActiveCourseId(res.course.id);
                toast('시리즈를 내 작업실로 복제했습니다.');
              } catch (e) {
                toast(e instanceof Error ? e.message : '시리즈 복제에 실패했습니다.');
              }
            }}
          />
        ) : (
          <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
            {/* Read-only Team Bank Banner */}
            {isReadOnlyBankPlan && activePlan && (
              <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-amber-200 bg-amber-50/90 px-4 py-1.5 text-[12px] text-amber-900 dark:border-amber-700/40 dark:bg-amber-950/35 dark:text-amber-200">
                <span>
                  <strong>팀 공유 강의안 (읽기 전용)</strong> · 작성자: {activePlan.owner_label || '교역자'}
                </span>
                <button
                  type="button"
                  onClick={async () => {
                    const res = await api.lectureForkPlan(activePlan.id);
                    await loadWorkspace();
                    await openPlan(res.plan.id);
                    toast('내 작업실로 복제했습니다. 이제 자유롭게 편집할 수 있습니다.');
                  }}
                  className="inline-flex items-center gap-1 rounded-md bg-amber-900 px-2.5 py-1 text-[11.5px] font-semibold text-white hover:bg-amber-800 dark:bg-amber-400 dark:text-amber-950"
                >
                  <Copy className="h-3 w-3" /> 내 작업실로 복제
                </button>
              </div>
            )}

            {/* Mobile (< lg) Source / Editor Switcher */}
            {activePlan && (
              <div className="flex shrink-0 border-b border-lx-border bg-lx-rail px-3 py-1.5 lg:hidden">
                <div className="grid w-full grid-cols-2 gap-1 rounded-lg border border-lx-border bg-lx-surface p-0.5">
                  <button
                    type="button"
                    onClick={() => setMobilePane('source')}
                    className={`rounded-md py-1 text-[12px] font-semibold ${
                      mobilePane === 'source' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-ink-2'
                    }`}
                  >
                    원문 보기
                  </button>
                  <button
                    type="button"
                    onClick={() => setMobilePane('editor')}
                    className={`rounded-md py-1 text-[12px] font-semibold ${
                      mobilePane === 'editor' ? 'bg-lx-ink text-lx-elevated' : 'text-lx-ink-2'
                    }`}
                  >
                    강의 편집기
                  </button>
                </div>
              </div>
            )}

            {/* Mobile (< lg) Quick Create Bar when no plan is open */}
            {!activePlan && (
              <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-rail px-3 py-2 lg:hidden">
                <span className="truncate text-[12px] font-medium text-lx-ink-2">새 강의안으로 집필 시작</span>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setCreateModalKind('lecture')}
                    className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink"
                  >
                    <Plus className="h-3 w-3" /> 새 강의안
                  </button>
                  <button
                    type="button"
                    onClick={() => setCreateModalKind('series')}
                    className="chip-nowrap rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-medium text-lx-ink"
                  >
                    시리즈
                  </button>
                </div>
              </div>
            )}

            <div ref={splitContainerRef} className="flex min-w-0 flex-1 overflow-hidden">
              {/* Left: Source Reader */}
              <div
                style={{ '--split-w': `${activePlan ? splitPercent : 50}%` } as React.CSSProperties}
                className={`h-full min-w-0 shrink overflow-hidden ${
                  activePlan && mobilePane !== 'source'
                    ? 'hidden lg:block lg:w-[var(--split-w)]'
                    : 'w-full lg:w-[var(--split-w)]'
                }`}
              >
                <SourceReaderPane
                  planId={activePlan?.id}
                  boundDocs={boundDocs}
                  activeBookId={activeBookId}
                  onSelectBook={(did) => {
                    setActiveBookId(did);
                    setSourcePage(1);
                  }}
                  pageNo={sourcePage}
                  onPageChange={(pg) => {
                    setSourcePage(pg);
                    setPulsedExcerpt('');
                  }}
                  pulsedExcerpt={pulsedExcerpt}
                  readOnly={isReadOnlyBankPlan}
                  onToast={toast}
                  onInsertQuote={handleInsertQuote}
                  onOpenViewer={onOpenViewer}
                />
              </div>

              {/* Visible Draggable Splitter with tactile grip */}
              <div
                role="separator"
                aria-orientation="vertical"
                aria-label="좌우 폭 조절"
                onMouseDown={startSplitDrag}
                onDoubleClick={() => {
                  setSplitPercent(48);
                  try {
                    localStorage.setItem('lexia_lecture_split_pct', '48');
                  } catch {
                    // ignore
                  }
                }}
                title="좌우 폭 드래그 조절 (더블클릭 초기화)"
                className="group relative hidden w-[11px] shrink-0 cursor-col-resize items-center justify-center bg-transparent lg:flex"
              >
                <span className="h-full w-px bg-lx-border transition group-hover:w-[2px] group-hover:bg-lx-accent" />
                <span
                  aria-hidden="true"
                  className="pointer-events-none absolute h-10 w-1 rounded-full bg-lx-border-strong transition-all group-hover:h-14 group-hover:bg-lx-accent"
                />
              </div>

              {/* Right: Editable Block Canvas OR First-Run Guide */}
              {activePlan ? (
                <div className={`min-w-0 flex-1 flex-col overflow-hidden ${mobilePane !== 'editor' ? 'hidden lg:flex' : 'flex'}`}>
                  {Boolean(activeBookId && activePlan.doc_id && activeBookId !== activePlan.doc_id) && (
                    <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-lx-accent-border bg-lx-accent-soft/75 px-4 py-2 text-[12px] text-lx-ink">
                      <span className="min-w-0">
                        왼쪽에 열린{' '}
                        <strong className="font-semibold text-lx-accent">
                          &apos;{allBooks.find((b) => b.doc_id === activeBookId)?.title || '다른 교재'}&apos;
                        </strong>{' '}
                        책으로 새 강의안을 만드시겠어요? <span className="text-lx-muted">(현재 강의안은 자동 저장됨)</span>
                      </span>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => void handleOpenNewPlanFromCurrentBook()}
                          className="lx-focus-ring chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink transition hover:opacity-90"
                        >
                          <Plus className="h-3 w-3" />
                          <span>이 교재로 새 강의안</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleClosePlan()}
                          className="lx-focus-ring chip-nowrap rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
                        >
                          현재 강의안 닫기
                        </button>
                      </div>
                    </div>
                  )}
                  <div className="flex min-h-0 flex-1 overflow-hidden">
                  <BlockEditorPane
                    title={draftTitle}
                    onTitleChange={(t) => {
                      if (isReadOnlyBankPlan) return;
                      setDraftTitle(t);
                      scheduleAutosave(draftBlocks, t);
                    }}
                    status={activePlan.status}
                    onCycleStatus={async () => {
                      if (isReadOnlyBankPlan) return;
                      try {
                        await flushAutosave();
                        const nextStatus = STATUS_META[activePlan.status]?.next || 'draft';
                        const res = await api.lectureUpdatePlan(activePlan.id, { status: nextStatus });
                        setActivePlan(res.plan);
                        setPlans((prev) => prev.map((x) => (x.id === res.plan.id ? res.plan : x)));
                      } catch (e) {
                        toast(e instanceof Error ? e.message : '상태 변경에 실패했습니다.');
                      }
                    }}
                    targetMinutes={activePlan.duration_minutes}
                    blocks={draftBlocks}
                    focusedBlockId={focusedBlockId}
                    onFocusBlock={setFocusedBlockId}
                    readOnly={isReadOnlyBankPlan}
                    onUpdateBlock={(id, patch) => {
                      if (isReadOnlyBankPlan) return;
                      const now = Date.now();
                      const shouldPushUndo = now - lastTypingUndoAtRef.current > 600;
                      if (shouldPushUndo) {
                        pushUndo(draftBlocks);
                      }
                      lastTypingUndoAtRef.current = now;
                      const next = draftBlocks.map((b) => (b.id === id ? { ...b, ...patch } : b));
                      applyBlocks(next, true);
                    }}
                    onMoveBlock={(id, dir) => {
                      if (isReadOnlyBankPlan) return;
                      const idx = draftBlocks.findIndex((b) => b.id === id);
                      const tgt = idx + dir;
                      if (idx < 0 || tgt < 0 || tgt >= draftBlocks.length) return;
                      const next = [...draftBlocks];
                      const [item] = next.splice(idx, 1);
                      next.splice(tgt, 0, item);
                      applyBlocks(next);
                    }}
                    onReorderBlocks={(from, to) => {
                      if (isReadOnlyBankPlan) return;
                      const next = [...draftBlocks];
                      const [item] = next.splice(from, 1);
                      next.splice(to, 0, item);
                      applyBlocks(next);
                    }}
                    onDeleteBlock={(id) => {
                      if (isReadOnlyBankPlan) return;
                      if (draftBlocks.length <= 1) {
                        toast('최소 1개의 블록은 유지되어야 합니다.');
                        return;
                      }
                      applyBlocks(draftBlocks.filter((b) => b.id !== id));
                    }}
                    onInsertBlockAfter={(afterId, type: LectureBlockType) => {
                      if (isReadOnlyBankPlan) return;
                      const nb: LectureBlock = {
                        id: `blk_${Date.now()}`,
                        type,
                        order: draftBlocks.length,
                        title: '',
                        body: '',
                        quote: '',
                        minutes: type === 'private_note' ? 0 : 5,
                        citations: [],
                        origin: 'human_authored',
                        locked_by_human: true,
                        private: type === 'private_note',
                      };
                      const idx = draftBlocks.findIndex((b) => b.id === afterId);
                      const next = [...draftBlocks];
                      if (idx >= 0) next.splice(idx + 1, 0, nb);
                      else next.push(nb);
                      applyBlocks(next);
                      setFocusedBlockId(nb.id);
                    }}
                    onJumpToCitation={(did, pg, ex) => {
                      if (did) setActiveBookId(did);
                      setSourcePage(pg);
                      setPulsedExcerpt(ex);
                      setMobilePane('source');
                    }}
                    onOpenVisualForBlock={(bid) => {
                      setFocusedBlockId(bid);
                      setVisualInitialTab('image');
                      setShowVisualStudio(true);
                    }}
                    onDetachBlockImage={(bid) => {
                      if (isReadOnlyBankPlan) return;
                      const next = draftBlocks.map((b) =>
                        b.id === bid ? { ...b, image_asset_id: '', image_url: '', image_caption: '' } : b
                      );
                      applyBlocks(next);
                      toast('블록에서 이미지 연결을 해제했습니다.');
                    }}
                    onTriggerBlockAi={(bid, act, inst, ps, pe) => void handleTriggerBlockAi(bid, act, inst, ps, pe)}
                    aiBusyBlockId={aiBusyBlockId}
                    pendingDiff={pendingDiff}
                    onApplyDiff={handleApplyDiff}
                    forkedFromAuthor={activePlan.forked_from_author}
                  />
                  </div>
                </div>
              ) : (
              <div className="hidden flex-1 flex-col items-center justify-center bg-lx-surface px-6 text-center lg:flex">
                <div className="max-w-lg space-y-3">
                  <div className="font-mono text-[11.5px] font-semibold tracking-[0.14em] text-lx-accent">
                    LECTURE STUDIO · 원문 공동 집필
                  </div>
                  <h2 className="font-serif text-[26px] font-bold leading-[1.32] tracking-[-0.028em] text-lx-ink">
                    원문을 곁에 두고 강의를 설계합니다
                  </h2>
                  <p className="text-[13.5px] leading-[1.7] text-lx-muted">
                    서고의 강의 교재를 선택해 인쇄 목차를 확인하고, 원본 페이지와 나란히 보며 블록 단위로 원고·PPT·학습지를 집필하세요.
                  </p>
                  <div className="grid grid-cols-1 gap-3 pt-4 text-left sm:grid-cols-2">
                    <button
                      type="button"
                      onClick={() => setCreateModalKind('lecture')}
                      className="group rounded-xl border border-lx-border bg-lx-elevated p-4 shadow-[var(--lx-shadow-xs)] transition hover:-translate-y-0.5 hover:border-lx-accent-border"
                    >
                      <div className="flex items-center gap-2 text-[13px] font-semibold text-lx-ink group-hover:text-lx-accent">
                        <Plus className="h-4 w-4 text-lx-accent" />
                        <span>새 강의안 집필</span>
                      </div>
                      <p className="mt-1.5 text-[11.5px] leading-relaxed text-lx-muted">
                        단일 교재의 목차·원문을 대조하며 원고·인포그래픽·강단 뷰를 제작합니다.
                      </p>
                    </button>
                    <button
                      type="button"
                      onClick={() => setCreateModalKind('series')}
                      className="group rounded-xl border border-lx-border bg-lx-rail p-4 transition hover:-translate-y-0.5 hover:border-lx-accent-border hover:bg-lx-elevated"
                    >
                      <div className="flex items-center gap-2 text-[13px] font-semibold text-lx-ink group-hover:text-lx-accent">
                        <Plus className="h-4 w-4 text-lx-muted group-hover:text-lx-accent" />
                        <span>다중 교재 시리즈</span>
                      </div>
                      <p className="mt-1.5 text-[11.5px] leading-relaxed text-lx-muted">
                        여러 권의 도서를 엮어 주차별 커리큘럼과 연속 과정을 설계합니다.
                      </p>
                    </button>
                  </div>
                </div>
              </div>
            )}
            </div>
          </div>
        )}

        {/* Right Toggleable Drawer: Lecture Studio (9 tools) + Cross-Search & AI */}
        {activePlan && !activeCourse && (
          <CrossSearchAiDrawer
            open={effectiveRightOpen}
            onClose={handleCloseRight}
            planId={activePlan.id}
            planTitle={draftTitle || activePlan.title}
            blockCount={draftBlocks.length}
            boundDocs={boundDocs}
            focusedBlock={focusedBlock}
            onFlushAutosave={async () => {
              await flushAutosave();
            }}
            onInsertIllustrationBlock={(title, body) => {
              if (isReadOnlyBankPlan) {
                toast('읽기 전용 공유 강의안에는 블록을 삽입할 수 없습니다.');
                return;
              }
              const newBlk: LectureBlock = {
                id: `blk_${Date.now().toString(36)}`,
                order: draftBlocks.length,
                type: 'illustration',
                title,
                body,
                quote: '',
                minutes: 5,
                origin: 'ai_draft',
                locked_by_human: false,
                private: false,
                citations: [],
              };
              applyBlocks([...draftBlocks, newBlk]);
              setFocusedBlockId(newBlk.id);
              toast(`'${title}' 예화 블록을 강의안 하단에 삽입했습니다.`);
            }}
            onTriggerBlockAi={(bid, act, inst) => void handleTriggerBlockAi(bid, act, inst)}
            aiBusy={Boolean(aiBusyBlockId)}
            onInsertCrossHit={handleInsertCrossHit}
            onJumpToCitation={(did, pg, ex) => {
              setActiveBookId(did);
              setSourcePage(pg);
              setPulsedExcerpt(ex);
            }}
          />
        )}
        </div>
      </div>

      {/* Density Safe-Transform Confirm Bar */}
      {densityConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4" onClick={() => setDensityConfirm(null)}>
          <div onClick={(e) => e.stopPropagation()} className="w-full max-w-[440px] rounded-[12px] border border-lx-border bg-lx-elevated p-5 shadow-xl">
            <h3 className="text-[15px] font-bold">출력 밀도 안전 전환</h3>
            <p className="mt-2 text-[12.5px] leading-[1.6] text-lx-muted">
              직접 수정하신 블록과 강사 전용 메모는 기본적으로 보호됩니다. 변환 직전 현재 원고는 스냅샷으로 자동 백업됩니다.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button type="button" onClick={() => setDensityConfirm(null)} className="rounded border border-lx-border-strong px-3 py-1.5 text-[12px]">취소</button>
              <button
                type="button"
                onClick={() => void handleDensityTransform(false)}
                className="rounded bg-lx-ink px-3.5 py-1.5 text-[12px] font-semibold text-lx-surface"
              >
                강사 수정 블록 보호하고 변환
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmModal
        open={Boolean(confirmDeletePlan)}
        title="강의안 삭제"
        description={`'${confirmDeletePlan?.title || ''}' 강의안을 영구 삭제하시겠습니까?`}
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setConfirmDeletePlan(null)}
        onConfirm={async () => {
          if (!confirmDeletePlan) return;
          const targetId = confirmDeletePlan.id;
          setConfirmDeletePlan(null);
          try {
            await api.lectureDeletePlan(targetId);
            if (activePlan?.id === targetId) setActivePlan(null);
            await loadWorkspace();
            toast('강의안을 삭제했습니다.');
          } catch (e) {
            toast(e instanceof Error ? e.message : '강의안 삭제에 실패했습니다.');
          }
        }}
      />

      <ConfirmModal
        open={Boolean(confirmDeleteCourse)}
        title="시리즈 과정 삭제"
        description={`'${confirmDeleteCourse?.title || ''}' 시리즈를 삭제하시겠습니까?`}
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setConfirmDeleteCourse(null)}
        onConfirm={async () => {
          if (!confirmDeleteCourse) return;
          const targetId = confirmDeleteCourse.id;
          setConfirmDeleteCourse(null);
          try {
            await api.lectureDeleteCourse(targetId);
            if (activeCourseId === targetId) setActiveCourseId(null);
            await loadWorkspace();
            toast('시리즈를 삭제했습니다.');
          } catch (e) {
            toast(e instanceof Error ? e.message : '시리즈 삭제에 실패했습니다.');
          }
        }}
      />

      {/* Modals */}
      <LecternViewModal
        open={showLectern}
        onClose={() => setShowLectern(false)}
        planId={activePlan?.id}
        title={draftTitle || activePlan?.title || ''}
        targetMinutes={activePlan?.duration_minutes || 50}
        blocks={draftBlocks}
      />
      <PolicyTranspilerModal
        open={showPolicyTranspiler}
        notebookId={notebookId}
        onTranspiled={(p) => {
          void loadWorkspace();
          void openPlan(p.id);
          toast('행정규정 기반 강의안·교재 키트를 생성했습니다.');
        }}
        onClose={() => setShowPolicyTranspiler(false)}
      />
      <TriPillarGraphDrawer
        open={showTriPillar}
        docId={activeBookId}
        onOpenViewer={(did, pg, ex) => {
          setActiveBookId(did);
          setSourcePage(pg);
          if (ex) setPulsedExcerpt(ex);
        }}
        onClose={() => setShowTriPillar(false)}
      />
      <ConfirmModal
        open={Boolean(lockConflictPlanId)}
        title="동시 편집 충돌 감지 (409)"
        description="다른 기기 또는 팀원이 이 강의안을 먼저 수정했습니다. 내 편집본으로 덮어쓰거나 서버 최신본을 다시 불러오세요."
        confirmLabel="내 편집본으로 덮어쓰기"
        cancelLabel="최신본 다시 불러오기"
        tone="warning"
        onConfirm={() => {
          setLockConflictPlanId(null);
          void flushAutosave(true);
        }}
        onCancel={() => {
          const targetId = lockConflictPlanId;
          setLockConflictPlanId(null);
          pendingSaveRef.current = null;
          if (targetId) void openPlan(targetId);
        }}
      />
      <TocEditorModal
        open={showTocModal}
        onClose={() => setShowTocModal(false)}
        blueprint={blueprint}
        isAdmin={auth.role === 'admin'}
        onSaved={(bp) => {
          setBlueprint(bp);
          toast('보정된 목차를 저장하고 잠갔습니다.');
        }}
      />
      <BookBlueprintModal
        open={showBlueprintModal}
        onClose={() => setShowBlueprintModal(false)}
        blueprint={blueprint}
        onUpdated={(bp) => {
          setBlueprint(bp);
          toast('도서 저자 의도 해부가 갱신되었습니다.');
        }}
      />
      <SnapshotsModal
        open={showSnapshots}
        onClose={() => setShowSnapshots(false)}
        planId={activePlan?.id || ''}
        onRestored={(p) => {
          if (saveTimerRef.current) {
            window.clearTimeout(saveTimerRef.current);
            saveTimerRef.current = null;
          }
          pendingSaveRef.current = null;
          undoRef.current = [];
          redoRef.current = [];
          activePlanIdRef.current = p.id;
          setActivePlan(p);
          setDraftTitle(p.title);
          setDraftBlocks(p.blocks || []);
          setSaveState('saved');
          toast('선택한 버전으로 복원했습니다.');
        }}
      />
      <ExportPreviewModal
        open={Boolean(exportPreview)}
        onClose={() => setExportPreview(null)}
        plan={activePlan}
        mode={exportPreview || 'worksheet'}
      />
      <CreateStudioModal
        open={Boolean(createModalKind)}
        kind={createModalKind || 'lecture'}
        onClose={() => setCreateModalKind(null)}
        meta={meta}
        folders={folders}
        books={allBooks}
        groups={groups}
        defaultDocId={activeBookId}
        onCreatedPlan={(p) => {
          void loadWorkspace();
          void openPlan(p.id);
          toast('새 강의안을 생성했습니다.');
        }}
        onCreatedCourse={(cid) => {
          void loadWorkspace();
          setActiveCourseId(cid);
          toast('새 다중 교재 시리즈를 생성했습니다.');
        }}
      />

      {toolsOpen && activePlan && toolsAnchor && (
        <div
          data-tools-menu
          style={{ top: toolsAnchor.top, right: toolsAnchor.right }}
          className="fixed z-50 w-64 rounded-xl border border-lx-border-strong bg-lx-elevated p-2 shadow-[var(--lx-shadow-popover)]"
        >
          <div className="px-1.5 pb-1 text-[11.5px] font-semibold text-lx-faint">공유 범위</div>
          <div className="px-1 pb-1">
            <select
              disabled={isReadOnlyBankPlan}
              value={activePlan.group_id ? `group:${activePlan.group_id}` : activePlan.is_shared ? 'team' : 'private'}
              onChange={async (e) => {
                if (isReadOnlyBankPlan) return;
                const v = e.target.value;
                const patch =
                  v === 'private'
                    ? { is_shared: false, group_id: '' }
                    : v === 'team'
                      ? { is_shared: true, group_id: '' }
                      : { is_shared: false, group_id: v.slice(6) };
                try {
                  await flushAutosave();
                  const res = await api.lectureUpdatePlan(activePlan.id, patch);
                  setActivePlan(res.plan);
                  setPlans((prev) => prev.map((x) => (x.id === res.plan.id ? res.plan : x)));
                  toast(v === 'private' ? '나만 보기로 변경했습니다.' : v === 'team' ? '전체 팀 강의 은행에 공유했습니다.' : '선택 그룹에 공유했습니다.');
                } catch (err) {
                  toast(err instanceof Error ? err.message : '공유 범위 변경에 실패했습니다.');
                }
              }}
              aria-label="공유 범위 변경"
              className="lx-focus-ring h-8 w-full rounded-[6px] border border-lx-border bg-lx-surface px-2 text-[12px] font-medium text-lx-ink"
            >
              <option value="private">비공개 (나만)</option>
              {groups.map((g) => (
                <option key={g.id} value={`group:${g.id}`}>
                  그룹: {g.name}
                </option>
              ))}
              <option value="team">팀 전체 공유</option>
            </select>
          </div>

          <div className="my-1.5 h-px bg-lx-border" />
          <div className="px-1.5 py-1 text-[11.5px] font-semibold text-lx-faint">전문 도구</div>
          <button
            type="button"
            onClick={() => {
              setToolsOpen(false);
              setShowPolicyTranspiler(true);
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover"
          >
            <ArrowRightLeft className="h-3.5 w-3.5 text-lx-accent" />
            <span>규정 변환</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setToolsOpen(false);
              setShowTriPillar(true);
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover"
          >
            <Network className="h-3.5 w-3.5 text-lx-accent" />
            <span>증거 그래프</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setToolsOpen(false);
              handleToggleRight();
            }}
            className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover"
          >
            <span className="inline-flex items-center gap-2">
              <PanelRight className="h-3.5 w-3.5 text-lx-muted" />
              <span>스튜디오 · AI</span>
            </span>
            {effectiveRightOpen && (
              <span className="rounded bg-lx-accent-soft px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                열림
              </span>
            )}
          </button>

          <div className="my-1.5 h-px bg-lx-border" />
          <div className="px-1.5 py-1 text-[11.5px] font-semibold text-lx-faint">검증 · 기록</div>
          <button
            type="button"
            disabled={checkingQuality}
            onClick={async () => {
              setToolsOpen(false);
              setCheckingQuality(true);
              try {
                const rep = await api.evaluateQuality('lecture', {
                  plan: { ...activePlan, blocks: draftBlocks, title: draftTitle },
                });
                setQualityModal(rep);
              } catch (e) {
                toast(e instanceof Error ? e.message : '품질 점검에 실패했습니다.');
              } finally {
                setCheckingQuality(false);
              }
            }}
            className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover disabled:opacity-50"
          >
            <span className="inline-flex items-center gap-2">
              <ShieldCheck className="h-3.5 w-3.5 text-lx-accent" />
              <span>품질 점검</span>
            </span>
            {typeof activePlan.quality_report?.overall_score === 'number' && (
              <span className="tabular-nums-safe rounded bg-lx-accent-soft px-1.5 py-0.5 font-mono text-[11.5px] font-semibold text-lx-accent">
                {activePlan.quality_report.overall_score.toFixed(0)}점
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => {
              setToolsOpen(false);
              void flushAutosave().then(() => setShowSnapshots(true));
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] font-medium text-lx-ink transition hover:bg-lx-hover"
          >
            <History className="h-3.5 w-3.5 text-lx-muted" />
            <span>버전 기록</span>
          </button>
        </div>
      )}

      {exportOpen && activePlan && exportAnchor && (
        <div
          data-export-menu
          style={{ top: exportAnchor.top, right: exportAnchor.right }}
          className="fixed z-50 w-64 rounded-xl border border-lx-border-strong bg-lx-elevated p-1.5 shadow-[var(--lx-shadow-popover)]"
        >
          <div className="px-2 py-1 text-[11.5px] font-semibold text-lx-faint">16:9 PPTX 슬라이드 (강사메모 분리)</div>
          {(meta?.export_themes?.pptx || []).map((th) => (
            <button
              key={th.id}
              type="button"
              onClick={() => {
                setExportOpen(false);
                void flushAutosave()
                  .then(() => api.lectureDownloadExport(activePlan.id, { format: 'pptx', theme: th.id }))
                  .catch(() => toast('PPTX 내보내기에 실패했습니다.'));
                toast(`PPTX 저장 시작 (${th.label})`);
              }}
              className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-left text-[12px] text-lx-ink hover:bg-lx-hover"
            >
              <span className="truncate">{th.label}</span>
            </button>
          ))}
          <div className="my-1 h-px bg-lx-border" />
          <button
            type="button"
            onClick={() => {
              setExportOpen(false);
              void flushAutosave().then(() => setExportPreview('worksheet'));
            }}
            className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-left text-[12px] font-medium text-lx-ink hover:bg-lx-hover"
          >
            <span>A4 학습지 · 정답지 미리보기</span>
          </button>
          <div className="my-1 h-px bg-lx-border" />
          <div className="px-2 py-1 text-[11.5px] font-semibold text-lx-faint">보조 공유 · 요약</div>
          <button
            type="button"
            onClick={() => {
              setExportOpen(false);
              void flushAutosave().then(() => setExportPreview('kakao'));
            }}
            className="flex w-full items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-[12px] text-lx-ink hover:bg-lx-hover"
          >
            <Copy className="h-3.5 w-3.5 text-lx-muted" /> 카톡 예습·복습 안내 복사
          </button>
          <button
            type="button"
            onClick={() => {
              setExportOpen(false);
              setVisualInitialTab('infographic');
              setShowVisualStudio(true);
            }}
            className="flex w-full items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-[12px] text-lx-ink hover:bg-lx-hover"
          >
            <Palette className="h-3.5 w-3.5 text-lx-muted" /> 이미지 생성 · 인포그래픽
          </button>
        </div>
      )}

      <VisualStudioModal
        open={showVisualStudio}
        onClose={() => setShowVisualStudio(false)}
        plan={activePlan}
        focusedBlockId={focusedBlockId}
        initialTab={visualInitialTab}
        canEdit={!isReadOnlyBankPlan}
        onInsertAssetToBlock={(asset, blockId) => {
          const targetId = blockId || draftBlocks[0]?.id;
          if (!targetId) {
            toast('먼저 블록을 하나 추가해 주세요.');
            return;
          }
          const next = draftBlocks.map((b) =>
            b.id === targetId
              ? { ...b, image_asset_id: asset.id, image_url: asset.url, image_caption: b.image_caption || asset.title }
              : b
          );
          applyBlocks(next);
          setFocusedBlockId(targetId);
          setShowVisualStudio(false);
          toast(`선택한 블록에 '${asset.title}' 이미지를 삽입했습니다.`);
        }}
        onAssetsUpdated={(nextAssets) => {
          if (!activePlan) return;
          const updated = { ...activePlan, visual_assets: nextAssets };
          setActivePlan(updated);
          setPlans((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
        }}
        onAssetDeleted={(assetId) => {
          if (!activePlan) return;
          const touched = draftBlocks.some((b) => b.image_asset_id === assetId);
          if (!touched) return;
          const next = draftBlocks.map((b) =>
            b.image_asset_id === assetId
              ? { ...b, image_asset_id: '', image_url: '', image_caption: '' }
              : b
          );
          setDraftBlocks(next);
          scheduleAutosave(next, draftTitle);
        }}
        onFlushAutosave={async () => {
          await flushAutosave();
        }}
        onPlanUpdated={(updatedPlan) => {
          pushUndo(draftBlocks);
          setActivePlan(updatedPlan);
          setDraftBlocks(updatedPlan.blocks || []);
          setPlans((prev) => prev.map((x) => (x.id === updatedPlan.id ? updatedPlan : x)));
        }}
        onToast={toast}
      />

      {qualityModal && (
        <QualityAuditModal
          title={draftTitle || activePlan?.title || '강의안'}
          report={qualityModal}
          onClose={() => setQualityModal(null)}
        />
      )}

      {toastMsg && (
        <div className="fixed bottom-5 right-5 z-50 rounded-[9px] bg-lx-ink px-4 py-2 text-[12.5px] font-medium text-lx-surface shadow-lg bg-lx-ink ">
          {toastMsg}
        </div>
      )}
    </div>
  );
};
