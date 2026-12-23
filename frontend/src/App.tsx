import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpCircle,
  FileStack,
  Flag,
  FolderKanban,
  FolderOpen,
  GraduationCap,
  LogOut,
  MessageSquareText,
  Moon,
  PanelLeft,
  PanelLeftClose,
  PanelRight,
  PanelRightClose,
  PlusSquare,
  QrCode,
  Scale,
  Search,
  Server,
  Share,
  SlidersHorizontal,
  Sun,
  UserCheck,
  WifiOff,
  X,
} from 'lucide-react';
import { api, authHeaders, isIOS, isStandalonePWA, setStoredToken } from './api';
import type { AdminTab } from './components/AdminModal';
import { ChatPanel } from './components/ChatPanel';
import { FormsVault } from './components/FormsVault';
import { LexiaLogo } from './components/LexiaLogo';
import { PinGate } from './components/PinGate';
import { SourcesPanel } from './components/SourcesPanel';
import {
  loadShelfState,
  resolveShelfDocuments,
  saveShelfState,
  type ShelfState,
} from './libraryStore';
import { loadUserProfile } from './profileStore';
import { applyThemeMode, loadThemeMode, resolveIsDark, type ThemeMode } from './themeStore';

// Lazy-loaded heavy modals & secondary workspace for 2x faster cold boot
const AdminModal = lazy(() => import('./components/AdminModal').then((m) => ({ default: m.AdminModal })));
const AdminOsModal = lazy(() => import('./components/AdminOsModal').then((m) => ({ default: m.AdminOsModal })));
const AutofillModal = lazy(() => import('./components/AutofillModal').then((m) => ({ default: m.AutofillModal })));
const CommandPaletteModal = lazy(() =>
  import('./components/CommandPaletteModal').then((m) => ({ default: m.CommandPaletteModal }))
);
const FeedbackModal = lazy(() => import('./components/FeedbackModal').then((m) => ({ default: m.FeedbackModal })));
const GroupsModal = lazy(() => import('./components/GroupsModal').then((m) => ({ default: m.GroupsModal })));
const LibraryModal = lazy(() => import('./components/LibraryModal').then((m) => ({ default: m.LibraryModal })));
const PageViewerModal = lazy(() =>
  import('./components/PageViewerModal').then((m) => ({ default: m.PageViewerModal }))
);
const StandardizationWorkspace = lazy(() =>
  import('./components/StandardizationWorkspace').then((m) => ({ default: m.StandardizationWorkspace }))
);
const LectureWorkspace = lazy(() =>
  import('./components/LectureWorkspace').then((m) => ({ default: m.LectureWorkspace }))
);
const UpdateModal = lazy(() => import('./components/UpdateModal').then((m) => ({ default: m.UpdateModal })));
import {
  bundleToDocuments,
  bundleToNotebook,
  listOfflineBundles,
  loadOfflineBundle,
  saveOfflineBundle,
  searchOfflineBundle,
  type OfflineBundle,
} from './offlineStore';
import type {
  AnswerMode,
  AuthState,
  ChatMessage,
  ChatSession,
  ChurchProfile,
  CollabGroup,
  DocumentItem,
  FormItem,
  Notebook,
  UpdateCheckResponse,
} from './types';

const ANSWER_MODES: Array<{
  id: AnswerMode;
  label: string;
  badge: string;
  desc: string;
}> = [
  {
    id: 'auto',
    label: '자동',
    badge: '질문 맞춤 자동 조합',
    desc: '질문 성격을 AI가 판단해 원문 조항 인용·실무 절차 정리·적용 제언을 가장 알맞게 조합해 답변합니다.',
  },
  {
    id: 'practical',
    label: '실무',
    badge: '절차·표·체크리스트',
    desc: '근거 조항을 바탕으로 자격 요건·기한·담당 부서·처리 절차를 실무용 표와 단계별로 일목요연하게 정리합니다.',
  },
  {
    id: 'strict',
    label: '원문',
    badge: '무추측 조항 그대로',
    desc: '헌법·정관·시행세칙 원문에 명시된 내용만 엄격히 인용하며, 규정 밖의 해석이나 추측을 배제합니다.',
  },
  {
    id: 'advisory',
    label: '제언',
    badge: '근거 + 현장 실행안',
    desc: '관련 규정 원문을 먼저 제시한 뒤, 실제 교회 행정 현장에서의 적용 유의점과 보완 실행안을 함께 제언합니다.',
  },
];

function lastSessionKey(nbId: string): string {
  return `church_search_last_session_${nbId}`;
}

const ToolbarTip: React.FC<{
  label: string;
  align?: 'left' | 'center' | 'right';
  className?: string;
  children: React.ReactNode;
}> = ({ label, align = 'center', className = '', children }) => {
  const hasDisplayClass = /\b(hidden|flex|inline-flex|block|inline-block|grid)\b/.test(className);
  return (
    <div className={`group/tip relative ${hasDisplayClass ? '' : 'inline-flex'} items-center ${className}`}>
      {children}
      <div
        role="tooltip"
        className={`pointer-events-none invisible absolute top-full z-50 mt-1.5 hidden max-w-[260px] whitespace-normal rounded-lg border border-black/[0.08] bg-[#18181b] px-2.5 py-1 text-[11px] leading-snug font-medium text-white opacity-0 shadow-[0_6px_18px_rgba(0,0,0,0.18)] transition duration-120 group-hover/tip:visible group-hover/tip:opacity-100 group-has-[:focus-visible]/tip:visible group-has-[:focus-visible]/tip:opacity-100 lg:block dark:border-white/12 dark:bg-[#27272e] dark:text-[#f4f4f6] ${
          align === 'left' ? 'left-0' : align === 'right' ? 'right-0' : 'left-1/2 -translate-x-1/2'
        }`}
      >
        {label}
      </div>
    </div>
  );
};

interface AndroidBridge {
  openServerSettings?: () => void;
}

export function App() {
  const [auth, setAuth] = useState<AuthState | null>(null);
  const [notebooks, setNotebooks] = useState<Notebook[]>([]);
  const [activeNbId, setActiveNbId] = useState<string>('mokpo-sarang-church');
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [forms, setForms] = useState<FormItem[]>([]);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [mode, setMode] = useState<AnswerMode>('auto');
  const [instantMode, setInstantMode] = useState(false);
  const [doubleVerify, setDoubleVerify] = useState(false);
  const [busy, setBusy] = useState(false);

  const [isOfflineMode, setIsOfflineMode] = useState(false);
  const [offlineBundle, setOfflineBundle] = useState<OfflineBundle | null>(null);
  const [offlineSyncedAt, setOfflineSyncedAt] = useState('');
  const [dismissIosBanner, setDismissIosBanner] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_dismiss_ios_tip') === '1';
    } catch {
      return false;
    }
  });

  const [showSidebar, setShowSidebar] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_show_sidebar') !== '0';
    } catch {
      return true;
    }
  });
  const [showInspector, setShowInspector] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_show_inspector') !== '0';
    } catch {
      return true;
    }
  });
  const [disableFormsPanel, setDisableFormsPanel] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_disable_forms') === '1';
    } catch {
      return false;
    }
  });
  const [citationDisplayMode, setCitationDisplayMode] = useState<'inline' | 'popup'>(() => {
    try {
      return localStorage.getItem('church_search_citation_mode') === 'popup' ? 'popup' : 'inline';
    } catch {
      return 'inline';
    }
  });
  const [tokenSaverMode, setTokenSaverMode] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_token_saver') === '1';
    } catch {
      return false;
    }
  });
  const [themeMode, setThemeMode] = useState<ThemeMode>(() => loadThemeMode());
  const [isDark, setIsDark] = useState<boolean>(() => resolveIsDark(loadThemeMode()));
  const [profileName, setProfileName] = useState<string>(() => loadUserProfile().name || '');
  const [mobileTab, setMobileTab] = useState<'chat' | 'sources' | 'forms'>('chat');
  const [mobileDrawer, setMobileDrawer] = useState<'none' | 'sidebar' | 'inspector'>('none');
  const [isDesktopLg, setIsDesktopLg] = useState<boolean>(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(min-width: 1024px)').matches
      : true
  );

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(min-width: 1024px)');
    const sync = () => {
      setIsDesktopLg(mq.matches);
      if (mq.matches) setMobileDrawer('none');
    };
    sync();
    mq.addEventListener?.('change', sync);
    return () => mq.removeEventListener?.('change', sync);
  }, []);

  useEffect(() => {
    if (mobileDrawer === 'none') return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileDrawer('none');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mobileDrawer]);

  const sidebarVisible = isDesktopLg
    ? showSidebar
    : mobileDrawer === 'sidebar' || mobileTab === 'sources';
  const inspectorVisible = isDesktopLg
    ? showInspector
    : mobileDrawer === 'inspector' || mobileTab === 'forms';

  useEffect(() => {
    setIsDark(applyThemeMode(themeMode));
    if (themeMode !== 'system' || typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => setIsDark(applyThemeMode('system'));
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, [themeMode]);

  const handleThemeModeChange = useCallback((next: ThemeMode) => {
    setThemeMode(next);
    setIsDark(applyThemeMode(next));
  }, []);

  const toggleQuickDarkMode = useCallback(() => {
    const next: ThemeMode = isDark ? 'light' : 'dark';
    setThemeMode(next);
    setIsDark(applyThemeMode(next));
  }, [isDark]);

  const toggleSidebar = () => {
    if (!isDesktopLg) {
      if (mobileTab === 'sources') {
        setMobileTab('chat');
        setMobileDrawer('none');
        return;
      }
      setMobileDrawer((prev) => (prev === 'sidebar' ? 'none' : 'sidebar'));
      return;
    }
    setShowSidebar((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('church_search_show_sidebar', next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  };

  const toggleInspector = () => {
    if (!isDesktopLg) {
      if (mobileTab === 'forms') {
        setMobileTab('chat');
        setMobileDrawer('none');
        return;
      }
      setMobileDrawer((prev) => (prev === 'inspector' ? 'none' : 'inspector'));
      return;
    }
    setShowInspector((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('church_search_show_inspector', next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  };

  const handleDisableFormsPanel = (disabled: boolean) => {
    setDisableFormsPanel(disabled);
    try {
      localStorage.setItem('church_search_disable_forms', disabled ? '1' : '0');
    } catch {
      // ignore
    }
    if (disabled && mobileTab === 'forms') {
      setMobileTab('chat');
    }
  };

  const handleCitationDisplayMode = (next: 'inline' | 'popup') => {
    setCitationDisplayMode(next);
    try {
      localStorage.setItem('church_search_citation_mode', next);
    } catch {
      // ignore
    }
  };

  const handleTokenSaverMode = (enabled: boolean) => {
    setTokenSaverMode(enabled);
    try {
      localStorage.setItem('church_search_token_saver', enabled ? '1' : '0');
    } catch {
      // ignore
    }
  };

  const [viewerTarget, setViewerTarget] = useState<{
    docId: string;
    pageNo: number;
    highlightText?: string;
  } | null>(null);
  const [autofillTarget, setAutofillTarget] = useState<FormItem | null>(null);
  const [adminModalTab, setAdminModalTab] = useState<AdminTab | null>(null);
  const [showAdminOsModal, setShowAdminOsModal] = useState(false);
  const [churchProfile, setChurchProfile] = useState<ChurchProfile | null>(null);
  const [showFeedbackModal, setShowFeedbackModal] = useState(false);
  const [libraryModal, setLibraryModal] = useState<{
    open: boolean;
    tab: 'library' | 'download' | 'publish';
    autoRunPending: boolean;
  }>({ open: false, tab: 'library', autoRunPending: false });
  const [showGroupsModal, setShowGroupsModal] = useState(false);
  const [showCommandPalette, setShowCommandPalette] = useState(false);
  const [shelf, setShelf] = useState<ShelfState>(() => loadShelfState('mokpo-sarang-church'));
  const [groups, setGroups] = useState<CollabGroup[]>([]);
  const [stdRefreshTick, setStdRefreshTick] = useState(0);
  const [lectureRefreshTick, setLectureRefreshTick] = useState(0);
  const [stdInitialBoardId, setStdInitialBoardId] = useState('');
  const [globalNotice, setGlobalNotice] = useState('');
  const [workspace, setWorkspace] = useState<'qa' | 'std' | 'lecture'>('qa');
  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResponse | null>(null);
  const [showUpdateModal, setShowUpdateModal] = useState(false);
  const [localSkippedVer, setLocalSkippedVer] = useState<string>(() => {
    try {
      return localStorage.getItem('church_search_skipped_ver') || '';
    } catch {
      return '';
    }
  });

  const activeNbIdRef = useRef(activeNbId);
  activeNbIdRef.current = activeNbId;
  const sessionIdRef = useRef(sessionId);
  sessionIdRef.current = sessionId;
  const busyRef = useRef(busy);
  busyRef.current = busy;
  const chatAbortRef = useRef<AbortController | null>(null);
  const globalNoticeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      chatAbortRef.current?.abort();
      if (globalNoticeTimerRef.current !== null) window.clearTimeout(globalNoticeTimerRef.current);
    };
  }, []);

  const flashGlobalNotice = useCallback((msg: string) => {
    setGlobalNotice(msg);
    if (globalNoticeTimerRef.current !== null) {
      window.clearTimeout(globalNoticeTimerRef.current);
    }
    globalNoticeTimerRef.current = window.setTimeout(() => {
      setGlobalNotice('');
      globalNoticeTimerRef.current = null;
    }, 4200);
  }, []);

  const loadGroups = useCallback(async () => {
    try {
      const res = await api.listGroups();
      setGroups(res.groups || []);
    } catch {
      // ignore
    }
  }, []);

  const loadChurchProfile = useCallback(async () => {
    try {
      const res = await api.getChurchProfile();
      setChurchProfile(res.profile);
      if (res.profile?.app_title && typeof document !== 'undefined') {
        document.title = res.profile.app_title;
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    void loadChurchProfile();
  }, [loadChurchProfile]);

  // Global Ctrl+K / Cmd+K Quick Command Palette
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        if (!auth?.authenticated || isOfflineMode) return;
        e.preventDefault();
        setShowCommandPalette((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [auth?.authenticated, isOfflineMode]);

  useEffect(() => {
    if (!auth?.authenticated || isOfflineMode) return;
    // Skip external GitHub update check when PC is completely offline (zero network wait)
    if (typeof navigator !== 'undefined' && !navigator.onLine) return;
    let cancelled = false;
    // Defer update check so startup render & first interaction stay 100% snag-free
    const timer = window.setTimeout(() => {
      void api
        .checkUpdates(false)
        .then((res) => {
          if (!cancelled && res.settings?.auto_check !== false) {
            setUpdateInfo(res);
          }
        })
        .catch(() => {});
    }, 2200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [auth?.authenticated, isOfflineMode]);

  const showUpdateBadge = Boolean(
    updateInfo?.should_notify &&
      updateInfo.latest?.version &&
      updateInfo.latest.version !== localSkippedVer
  );

  const androidBridge = (window as unknown as { AndroidApp?: AndroidBridge }).AndroidApp;

  const enterOfflineModeWithBundle = useCallback((bundle: OfflineBundle) => {
    setOfflineBundle(bundle);
    setOfflineSyncedAt(bundle.synced_at || bundle.generated_at);
    setIsOfflineMode(true);
    setInstantMode(true);
    setNotebooks([bundleToNotebook(bundle)]);
    setActiveNbId(bundle.notebook.id);
    const docs = bundleToDocuments(bundle);
    setDocuments(docs);
    setSelectedDocIds(docs.map((d) => d.id));
    setForms(bundle.forms);
    setSessions([]);
    setAuth({ authenticated: true, role: 'member', label: '오프라인 모드', owner_id: 'offline' });
  }, []);

  const syncOfflineInBackground = useCallback(async (nbId: string) => {
    try {
      const existing = await loadOfflineBundle(nbId);
      if (existing) {
        setOfflineBundle(existing);
        setOfflineSyncedAt(existing.synced_at || existing.generated_at);
      }
      if (typeof navigator !== 'undefined' && !navigator.onLine) return;
      const etagKey = `church_search_offline_etag_${nbId}`;
      let savedEtag = '';
      try {
        savedEtag = existing ? localStorage.getItem(etagKey) || '' : '';
      } catch {
        // ignore
      }
      // Wait for browser idle / 4s so initial render & user interactions never compete with 919p sync
      await new Promise((r) => window.setTimeout(r, 4000));
      const res = await api.getOfflineBundleConditional(nbId, savedEtag);
      if (res.notModified) return;
      const syncedAt = new Date().toISOString();
      const full: OfflineBundle = { ...res.bundle, synced_at: syncedAt };
      await saveOfflineBundle(full);
      try {
        if (res.etag) localStorage.setItem(etagKey, res.etag);
      } catch {
        // ignore
      }
      setOfflineBundle(full);
      setOfflineSyncedAt(syncedAt);
    } catch {
      // silent background sync
    }
  }, []);

  const checkAuth = useCallback(async () => {
    // Guard IndexedDB lookup with a short timeout so corrupted browser storage can NEVER hang startup
    const cachedList = await Promise.race<OfflineBundle[]>([
      listOfflineBundles().catch(() => []),
      new Promise<OfflineBundle[]>((resolve) => window.setTimeout(() => resolve([]), 1500)),
    ]);
    const cachedDefault =
      cachedList.find((b) => b.notebook.id === 'mokpo-sarang-church') || cachedList[0] || null;
    if (cachedDefault) {
      setOfflineBundle(cachedDefault);
      setOfflineSyncedAt(cachedDefault.synced_at || cachedDefault.generated_at);
    }

    // ALWAYS probe our own server first — even when PC Wi-Fi is off (`!navigator.onLine`),
    // the local PC engine on 127.0.0.1 runs 100% offline with ALL full desktop features!
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const st = await api.authMe();
        if (st.authenticated && st.token) {
          setStoredToken(st.token);
        }
        setIsOfflineMode(false);
        setAuth(st);
        if (st.default_double_verify) {
          setDoubleVerify(true);
        }
        return;
      } catch {
        if (attempt === 0) {
          await new Promise((r) => window.setTimeout(r, 350));
        }
      }
    }

    if (cachedDefault) {
      enterOfflineModeWithBundle(cachedDefault);
    } else {
      setAuth({ authenticated: false });
    }
  }, [enterOfflineModeWithBundle]);

  useEffect(() => {
    void checkAuth();
  }, [checkAuth]);

  useEffect(() => {
    const onOffline = () => {
      if (!offlineBundle || isOfflineMode) return;
      // On a local Windows PC with Wi-Fi off, 127.0.0.1 is STILL 100% alive!
      // Only switch to stripped mobile offline mode if the backend server itself is unreachable.
      const ctrl = new AbortController();
      const t = window.setTimeout(() => ctrl.abort(), 1200);
      void fetch('/api/health', { cache: 'no-store', signal: ctrl.signal })
        .then((r) => {
          window.clearTimeout(t);
          if (!r.ok) {
            setIsOfflineMode(true);
            setInstantMode(true);
          }
        })
        .catch(() => {
          window.clearTimeout(t);
          setIsOfflineMode(true);
          setInstantMode(true);
        });
    };
    const onOnline = () => {
      if (isOfflineMode) {
        void checkAuth();
      }
    };
    window.addEventListener('offline', onOffline);
    window.addEventListener('online', onOnline);
    return () => {
      window.removeEventListener('offline', onOffline);
      window.removeEventListener('online', onOnline);
    };
  }, [offlineBundle, isOfflineMode, checkAuth]);

  const loadSessionMessages = useCallback(async (sid: string, nbId: string) => {
    try {
      const rows = await api.getSessionMessages(sid);
      setSessionId(sid);
      try {
        localStorage.setItem(lastSessionKey(nbId), sid);
      } catch {
        // ignore
      }
      setMessages(
        rows.map((r) => ({
          id: `db_${r.id}`,
          role: r.role,
          content: r.content,
          mode: r.mode || 'practical',
          citations: r.citations || [],
          forms: r.forms || [],
          verification: r.verification && Object.keys(r.verification).length > 0 ? r.verification : undefined,
          provider: r.provider,
          author_label: r.author_label || '',
          hasEvidence: r.provider !== 'grounding-gate',
          streaming: false,
        }))
      );
      setMobileTab('chat');
    } catch {
      // ignore
    }
  }, []);

  const refreshSessions = useCallback(async (nbId: string) => {
    try {
      const sessList = await api.listSessions(nbId);
      setSessions(sessList);
      return sessList;
    } catch {
      return [] as ChatSession[];
    }
  }, []);

  const loadNotebookData = useCallback(
    async (nbId: string, restoreSavedChat = true) => {
      try {
        const [docs, frms, sessList] = await Promise.all([
          api.listDocuments(nbId),
          api.listForms(nbId),
          api.listSessions(nbId),
        ]);
        setDocuments(docs);
        const nextShelf = loadShelfState(nbId);
        setShelf(nextShelf);
        const { allShelfDocs } = resolveShelfDocuments(docs, nextShelf);
        setSelectedDocIds(allShelfDocs.filter((d) => d.status === 'ready').map((d) => d.id));
        setForms(frms);
        setSessions(sessList);
        void syncOfflineInBackground(nbId);

        if (restoreSavedChat && sessList.length > 0) {
          let savedSid = '';
          try {
            savedSid = localStorage.getItem(lastSessionKey(nbId)) || '';
          } catch {
            // ignore
          }
          const target = sessList.find((s) => s.id === savedSid);
          if (target) {
            await loadSessionMessages(target.id, nbId);
          }
        }
      } catch {
        // ignore
      }
    },
    [loadSessionMessages, syncOfflineInBackground]
  );

  const loadNotebooks = useCallback(
    async (selectId?: string, restoreSavedChat = true) => {
      try {
        const list = await api.listNotebooks();
        setNotebooks(list);
        const curId = activeNbIdRef.current;
        const targetId =
          selectId && list.some((n) => n.id === selectId)
            ? selectId
            : list.some((n) => n.id === curId)
              ? curId
              : list[0]?.id || 'mokpo-sarang-church';
        setActiveNbId(targetId);
        await loadNotebookData(targetId, restoreSavedChat);
      } catch {
        // ignore
      }
    },
    [loadNotebookData]
  );

  useEffect(() => {
    if (auth?.authenticated && !isOfflineMode) {
      void loadNotebooks(undefined, true);
      void loadGroups();
    }
  }, [auth?.authenticated, isOfflineMode, loadNotebooks, loadGroups]);

  // Check if Windows installer queued user-selected code-locked PDF packs for first-launch download
  const checkedPendingPacksRef = useRef(false);
  useEffect(() => {
    if (!auth?.authenticated || isOfflineMode || checkedPendingPacksRef.current) return;
    checkedPendingPacksRef.current = true;
    const timer = window.setTimeout(() => {
      void api
        .getRemotePdfPacks(activeNbIdRef.current)
        .then((res) => {
          if (res.pending_installer_request?.items?.length) {
            setLibraryModal({ open: true, tab: 'download', autoRunPending: true });
          }
        })
        .catch(() => {
          // ignore offline/network errors silently
        });
    }, 900);
    return () => window.clearTimeout(timer);
  }, [auth?.authenticated, isOfflineMode]);

  // Handle ?join=INVITE_CODE auto-join from shared invite link / QR
  useEffect(() => {
    if (!auth?.authenticated || isOfflineMode) return;
    const params = new URLSearchParams(window.location.search);
    const code = (params.get('join') || '').trim();
    if (!code) return;
    const cleanUrl = `${window.location.pathname}${window.location.hash || ''}`;
    window.history.replaceState({}, '', cleanUrl);
    void api
      .joinGroup(code)
      .then((res) => {
        void loadGroups();
        void refreshSessions(activeNbIdRef.current);
        setStdRefreshTick((t) => t + 1);
        flashGlobalNotice(`"${res.group.name}" 그룹에 초대 코드로 참여했습니다.`);
      })
      .catch((err: unknown) => {
        flashGlobalNotice(err instanceof Error ? err.message : '초대 코드 참여에 실패했습니다.');
      });
  }, [auth?.authenticated, isOfflineMode, loadGroups, refreshSessions, flashGlobalNotice]);

  // Real-time Server-Sent Events (/api/events/stream) for live group chats & standardization boards
  useEffect(() => {
    if (!auth?.authenticated || isOfflineMode) return;
    let disposed = false;
    let controller = new AbortController();
    let reconnectTimer: number | null = null;

    let backoffMs = 2000;
    let authStopped = false;
    const connect = async () => {
      if (disposed || authStopped) return;
      if (typeof document !== 'undefined' && document.hidden) return;
      if (typeof navigator !== 'undefined' && !navigator.onLine) return;
      controller = new AbortController();
      try {
        const res = await fetch('/api/events/stream', {
          method: 'GET',
          credentials: 'include',
          headers: authHeaders({ Accept: 'text/event-stream' }),
          signal: controller.signal,
        });
        if (res.status === 401 || res.status === 403) {
          authStopped = true;
          void checkAuth();
          return;
        }
        if (!res.ok || !res.body) throw new Error(`SSE ${res.status}`);
        backoffMs = 2000;
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buf = '';
        while (!disposed) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          let idx: number;
          while ((idx = buf.indexOf('\n\n')) !== -1) {
            const block = buf.slice(0, idx);
            buf = buf.slice(idx + 2);
            let evName = 'message';
            let dataStr = '';
            for (const line of block.split('\n')) {
              if (line.startsWith('event:')) evName = line.slice(6).trim();
              else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
            }
            if (!dataStr || evName === 'connected' || evName === 'ping') continue;
            try {
              const payload = JSON.parse(dataStr);
              if (evName === 'chat_updated') {
                void refreshSessions(activeNbIdRef.current);
                if (
                  payload.session_id &&
                  payload.session_id === sessionIdRef.current &&
                  !busyRef.current
                ) {
                  void loadSessionMessages(payload.session_id, activeNbIdRef.current);
                }
              } else if (evName === 'std_updated') {
                setStdRefreshTick((t) => t + 1);
              } else if (evName === 'lecture_updated') {
                setLectureRefreshTick((t) => t + 1);
              } else if (evName === 'profile_updated') {
                void loadChurchProfile();
              } else if (evName === 'group_updated') {
                void loadGroups();
                void refreshSessions(activeNbIdRef.current);
                setStdRefreshTick((t) => t + 1);
                setLectureRefreshTick((t) => t + 1);
              }
            } catch {
              // ignore malformed SSE chunk
            }
          }
        }
      } catch {
        // automatic exponential backoff reconnect below
      }
      if (!disposed && !authStopped) {
        const jitter = Math.floor(Math.random() * 800);
        const wait = Math.min(60000, backoffMs) + jitter;
        backoffMs = Math.min(60000, backoffMs * 2);
        reconnectTimer = window.setTimeout(() => {
          void connect();
        }, wait);
      }
    };

    const onResume = () => {
      if (disposed || authStopped || document.hidden || !navigator.onLine) return;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      backoffMs = 2000;
      controller.abort();
      void connect();
    };
    document.addEventListener('visibilitychange', onResume);
    window.addEventListener('online', onResume);

    void connect();
    return () => {
      disposed = true;
      document.removeEventListener('visibilitychange', onResume);
      window.removeEventListener('online', onResume);
      controller.abort();
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
    };
  }, [auth?.authenticated, isOfflineMode, checkAuth, loadChurchProfile, loadGroups, loadSessionMessages, refreshSessions]);

  const handleNotebookSwitch = async (nbId: string) => {
    chatAbortRef.current?.abort();
    setActiveNbId(nbId);
    setMessages([]);
    setSessionId(null);
    if (isOfflineMode) {
      const b = await loadOfflineBundle(nbId);
      if (b) enterOfflineModeWithBundle(b);
      return;
    }
    await loadNotebookData(nbId, true);
  };

  const handleNewChat = () => {
    chatAbortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    try {
      localStorage.removeItem(lastSessionKey(activeNbId));
    } catch {
      // ignore
    }
    setMobileTab('chat');
  };

  const handleRenameSession = async (sid: string, title: string) => {
    await api.updateSession(sid, { title });
    await refreshSessions(activeNbId);
  };

  const handleSetSessionScope = async (
    sid: string,
    scope: { is_shared: boolean; group_id: string }
  ) => {
    await api.updateSession(sid, { is_shared: scope.is_shared, group_id: scope.group_id });
    await refreshSessions(activeNbId);
  };

  const handleDeleteSession = async (sid: string) => {
    await api.deleteSession(sid);
    if (sessionId === sid) {
      handleNewChat();
    }
    await refreshSessions(activeNbId);
  };

  const { pinnedDocs, loadedDocs, allShelfDocs } = useMemo(
    () => resolveShelfDocuments(documents, shelf),
    [documents, shelf]
  );
  const shelfDocIds = useMemo(() => new Set(allShelfDocs.map((d) => d.id)), [allShelfDocs]);
  const userPinnedIds = useMemo(() => new Set(shelf.pinnedIds), [shelf.pinnedIds]);

  const updateShelf = useCallback(
    (updater: (prev: ShelfState) => ShelfState) => {
      setShelf((prev) => {
        const next = updater(prev);
        saveShelfState(activeNbId, next);
        return next;
      });
    },
    [activeNbId]
  );

  const handleToggleUserPin = (docId: string) => {
    const currentlyPinned = shelf.pinnedIds.includes(docId);
    updateShelf((prev) => ({
      pinnedIds: currentlyPinned
        ? prev.pinnedIds.filter((id) => id !== docId)
        : [...prev.pinnedIds, docId],
      loadedIds: currentlyPinned ? prev.loadedIds : prev.loadedIds.filter((id) => id !== docId),
      unloadedIds: prev.unloadedIds.filter((id) => id !== docId),
    }));
    if (!currentlyPinned) {
      setSelectedDocIds((prev) => (prev.includes(docId) ? prev : [...prev, docId]));
    }
  };

  const handleUnloadFromShelf = (docId: string) => {
    updateShelf((prev) => ({
      pinnedIds: prev.pinnedIds.filter((id) => id !== docId),
      loadedIds: prev.loadedIds.filter((id) => id !== docId),
      unloadedIds: prev.unloadedIds.includes(docId) ? prev.unloadedIds : [...prev.unloadedIds, docId],
    }));
    setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
  };

  const handleToggleShelfLoad = (docId: string) => {
    if (shelfDocIds.has(docId)) {
      handleUnloadFromShelf(docId);
    } else {
      updateShelf((prev) => ({
        pinnedIds: prev.pinnedIds,
        loadedIds: prev.loadedIds.includes(docId) ? prev.loadedIds : [...prev.loadedIds, docId],
        unloadedIds: prev.unloadedIds.filter((id) => id !== docId),
      }));
      setSelectedDocIds((prev) => (prev.includes(docId) ? prev : [...prev, docId]));
    }
  };

  const handleBatchLoadToShelf = (docIds: string[], replaceLoaded = false) => {
    const unique = Array.from(new Set(docIds));
    updateShelf((prev) => {
      const baseLoaded = replaceLoaded ? [] : prev.loadedIds;
      const merged = Array.from(new Set([...baseLoaded, ...unique])).filter(
        (id) => !prev.pinnedIds.includes(id)
      );
      const nextUnloaded = replaceLoaded
        ? documents
            .map((d) => d.id)
            .filter((id) => !unique.includes(id) && !prev.pinnedIds.includes(id))
        : prev.unloadedIds.filter((id) => !unique.includes(id));
      return {
        pinnedIds: prev.pinnedIds,
        loadedIds: merged,
        unloadedIds: nextUnloaded,
      };
    });
    setSelectedDocIds((prev) => Array.from(new Set([...prev, ...unique])));
    flashGlobalNotice(`${unique.length}건의 자료를 왼쪽 작업대에 불러왔습니다.`);
  };

  const handleToggleDoc = (docId: string) => {
    setSelectedDocIds((prev) => (prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]));
  };

  const handleSelectAllDocs = (all: boolean) => {
    setSelectedDocIds(all ? allShelfDocs.filter((d) => d.status === 'ready').map((d) => d.id) : []);
  };

  const streamChatIntoMessage = async (
    aiMsgId: string,
    query: string,
    opts: { instant: boolean; skipUserMessage: boolean }
  ) => {
    const updateAi = (patch: Partial<ChatMessage>) => {
      setMessages((prev) => prev.map((m) => (m.id === aiMsgId ? { ...m, ...patch } : m)));
    };
    let pendingDelta = '';
    let rafId: number | null = null;
    const flushDelta = () => {
      rafId = null;
      if (!pendingDelta) return;
      const chunk = pendingDelta;
      pendingDelta = '';
      setMessages((prev) =>
        prev.map((m) => (m.id === aiMsgId ? { ...m, content: m.content + chunk } : m))
      );
    };
    const appendAiText = (delta: string) => {
      pendingDelta += delta;
      if (rafId === null) {
        rafId = window.requestAnimationFrame(flushDelta);
      }
    };

    const runOfflineAnswer = (bundle: OfflineBundle) => {
      const out = searchOfflineBundle(bundle, query, selectedDocIds, 8);
      updateAi({
        streaming: false,
        statusText: '',
        content: out.markdown,
        citations: out.citations,
        forms: out.forms,
        hasEvidence: out.hasEvidence,
        provider: 'device-offline',
        verification: out.hasEvidence
          ? {
              status: 'verified',
              verified_count: out.citations.length,
              summary: `기기 내장 오프라인 색인 직접 추출 ${out.citations.length}건`,
            }
          : {
              status: 'no_evidence',
              verified_count: 0,
              summary: '근거 미발견 차단',
            },
      });
    };

    if ((isOfflineMode || (typeof navigator !== 'undefined' && !navigator.onLine)) && offlineBundle) {
      runOfflineAnswer(offlineBundle);
      return;
    }

    chatAbortRef.current?.abort();
    const controller = new AbortController();
    chatAbortRef.current = controller;

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        credentials: 'include',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        signal: controller.signal,
        body: JSON.stringify({
          notebook_id: activeNbId,
          session_id: sessionId,
          query,
          doc_ids: selectedDocIds,
          mode,
          instant: opts.instant,
          double_verify: doubleVerify && !opts.instant,
          skip_user_message: opts.skipUserMessage,
        }),
      });
      if (!res.ok || !res.body) {
        throw new Error(`응답 오류 (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let idx: number;
        while ((idx = buffer.indexOf('\n\n')) !== -1) {
          const rawBlock = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          let evName = 'message';
          let dataStr = '';
          for (const line of rawBlock.split('\n')) {
            if (line.startsWith('event:')) evName = line.slice(6).trim();
            else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
          }
          if (!dataStr) continue;
          try {
            const payload = JSON.parse(dataStr);
            if (evName === 'meta') {
              if (payload.session_id) {
                setSessionId(payload.session_id);
                try {
                  localStorage.setItem(lastSessionKey(activeNbId), payload.session_id);
                } catch {
                  // ignore
                }
              }
              updateAi({ provider: payload.provider });
            } else if (evName === 'status') {
              updateAi({ statusText: payload.message });
            } else if (evName === 'evidence') {
              updateAi({
                hasEvidence: payload.has_evidence,
                citations: payload.citations || [],
                forms: payload.forms || [],
                engineMeta: payload.engine || undefined,
              });
            } else if (evName === 'delta') {
              appendAiText(payload.text || '');
            } else if (evName === 'replace') {
              if (rafId !== null) {
                window.cancelAnimationFrame(rafId);
                rafId = null;
              }
              pendingDelta = '';
              updateAi({ content: payload.text || '' });
            } else if (evName === 'verification') {
              updateAi({ verification: payload });
            } else if (evName === 'done') {
              const hasPolished = typeof payload.polished_text === 'string' && payload.polished_text.trim().length > 0;
              if (rafId !== null) {
                window.cancelAnimationFrame(rafId);
                rafId = null;
                if (!hasPolished) flushDelta();
                else pendingDelta = '';
              } else if (pendingDelta) {
                if (!hasPolished) flushDelta();
                else pendingDelta = '';
              }
              updateAi({
                streaming: false,
                statusText: '',
                ...(hasPolished ? { content: payload.polished_text } : {}),
                hasEvidence: payload.has_evidence,
                provider: payload.provider,
                verification: payload.verification || undefined,
              });
            } else if (evName === 'error') {
              updateAi({
                streaming: false,
                statusText: '',
                content: `오류가 발생했습니다: ${payload.message}`,
              });
            }
          } catch {
            // ignore
          }
        }
      }
      updateAi({ streaming: false, statusText: '' });
      void refreshSessions(activeNbId);
    } catch (err) {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      pendingDelta = '';
      if (err instanceof DOMException && err.name === 'AbortError') {
        updateAi({ streaming: false, statusText: '응답 생성이 중지되었습니다.' });
        return;
      }
      if (offlineBundle) {
        setIsOfflineMode(true);
        setInstantMode(true);
        runOfflineAnswer(offlineBundle);
      } else {
        updateAi({
          streaming: false,
          statusText: '',
          content: `요청 처리 중 오류가 발생했습니다: ${err instanceof Error ? err.message : '알 수 없는 오류'}`,
        });
      }
    } finally {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      if (chatAbortRef.current === controller) {
        chatAbortRef.current = null;
      }
    }
  };

  const handleSend = async (query: string) => {
    if (busy) return;
    setBusy(true);
    const useInstant = instantMode || tokenSaverMode || isOfflineMode;
    const effMode = useInstant ? 'instant' : mode;
    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: 'user',
      content: query,
      mode: effMode,
      citations: [],
      forms: [],
      author_label: auth?.label || '',
    };
    const aiMsgId = `a_${Date.now() + 1}`;
    const aiPlaceholder: ChatMessage = {
      id: aiMsgId,
      role: 'assistant',
      content: '',
      mode: effMode,
      citations: [],
      forms: [],
      streaming: true,
      statusText: useInstant ? '토큰 0원 원문 즉시 검색 중...' : '근거 조항 검색 중...',
    };
    setMessages((prev) => [...prev, userMsg, aiPlaceholder]);
    try {
      await streamChatIntoMessage(aiMsgId, query, { instant: useInstant, skipUserMessage: false });
    } finally {
      setBusy(false);
    }
  };

  const handleUpgradeMessageWithAi = async (msgId: string, query: string) => {
    if (busy || isOfflineMode || !query.trim()) return;
    setBusy(true);
    setMessages((prev) =>
      prev.map((m) =>
        m.id === msgId
          ? {
              ...m,
              mode,
              content: '',
              streaming: true,
              statusText: '확보된 원문 근거로 AI 정밀 답변 생성 중...',
              verification: undefined,
            }
          : m
      )
    );
    try {
      await streamChatIntoMessage(msgId, query, { instant: false, skipUserMessage: true });
    } finally {
      setBusy(false);
    }
  };

  if (auth === null) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-[#f7f7f5] text-sm text-[#71717a]">
        연결 확인 중...
      </div>
    );
  }

  if (!auth.authenticated) {
    return (
      <PinGate
        hasOfflineCache={Boolean(offlineBundle)}
        onEnterOffline={offlineBundle ? () => enterOfflineModeWithBundle(offlineBundle) : undefined}
        onSuccess={(role, label, ownerId, isDefaultPin) => {
          setIsOfflineMode(false);
          setAuth({ authenticated: true, role, label, owner_id: ownerId, is_default_pin: isDefaultPin });
        }}
      />
    );
  }

  const isAdmin = auth.role === 'admin' && !isOfflineMode;
  const activeNotebook = notebooks.find((n) => n.id === activeNbId) || null;
  const activeSession = sessions.find((s) => s.id === sessionId) || null;
  const showIosInstallBanner = isIOS() && !isStandalonePWA() && !dismissIosBanner;

  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden bg-white">
      {/* Notion-style Minimal Top Chrome (46px) */}
      <header className="safe-top relative z-50 flex min-h-[46px] shrink-0 items-center justify-between gap-1.5 border-b border-[#eceae4] bg-white px-2.5 py-1 sm:gap-2 sm:px-4">
        {/* Left: Sidebar Toggle + Minimal Brand + Workspace Switcher + Group + Report + Notebook */}
        <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto sm:gap-1.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          {workspace === 'qa' && (
            <ToolbarTip
              label={sidebarVisible ? '왼쪽 자료 패널 접기' : '왼쪽 자료 패널 열기'}
              align="left"
            >
              <button
                type="button"
                onClick={toggleSidebar}
                aria-label={sidebarVisible ? '왼쪽 자료 패널 접기' : '왼쪽 자료 패널 열기'}
                className={`inline-flex rounded-md p-1.5 transition ${
                  sidebarVisible ? 'text-[#191919] hover:bg-black/[0.05]' : 'text-[#787774] hover:bg-black/[0.05] hover:text-[#191919]'
                }`}
              >
                {sidebarVisible ? <PanelLeftClose className="h-[18px] w-[18px]" /> : <PanelLeft className="h-[18px] w-[18px]" />}
              </button>
            </ToolbarTip>
          )}

          <ToolbarTip
            label={`${churchProfile?.app_title || 'LEXIA (렉시아)'} — ${churchProfile?.tagline || '말씀·텍스트(Lexis) + 공간(-ia) · 문서와 책에서 지혜를 길어 올리는 지능형 작업실'}`}
            align="left"
            className="hidden sm:inline-flex"
          >
            <LexiaLogo variant="header" />
          </ToolbarTip>
          <span className="hidden h-4 w-px shrink-0 bg-[#eceae4] sm:inline-block" aria-hidden="true" />

          {/* 3-Workspace Primary Switcher: 행정 Q&A | 표준화실 | 강의 준비실 */}
          {!isOfflineMode && (
            <div className="inline-flex shrink-0 rounded-lg bg-[#f7f6f3] p-0.5 ring-1 ring-[#eceae4]">
              <ToolbarTip label="교회 법규·행정 원문 검색 및 질문" align="left">
                <button
                  type="button"
                  onClick={() => setWorkspace('qa')}
                  className={`chip-nowrap rounded-[6px] px-2.5 py-1 text-[12px] transition ${
                    workspace === 'qa'
                      ? 'bg-white font-semibold text-[#18181b] shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                      : 'font-medium text-[#71717a] hover:text-[#18181b]'
                  }`}
                >
                  행정 Q&amp;A
                </button>
              </ToolbarTip>
              <ToolbarTip label="부서 자료 수집 · 투표 · 정규 PDF 편찬" align="left">
                <button
                  type="button"
                  onClick={() => setWorkspace('std')}
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[12px] transition ${
                    workspace === 'std'
                      ? 'bg-white font-semibold text-[#18181b] shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                      : 'font-medium text-[#71717a] hover:text-[#18181b]'
                  }`}
                >
                  <FolderKanban className="hidden h-3 w-3 sm:inline" />
                  <span>표준화실</span>
                </button>
              </ToolbarTip>
              <ToolbarTip label="책 PDF 저자 의도 해부 · 강의안 · 학습지 · 인포그래픽" align="left">
                <button
                  type="button"
                  onClick={() => setWorkspace('lecture')}
                  className={`chip-nowrap inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[12px] transition ${
                    workspace === 'lecture'
                      ? 'bg-white font-semibold text-[#18181b] shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                      : 'font-medium text-[#71717a] hover:text-[#18181b]'
                  }`}
                >
                  <GraduationCap className="hidden h-3.5 w-3.5 sm:inline" />
                  <span>강의 준비실</span>
                </button>
              </ToolbarTip>
            </div>
          )}

          {/* Feedback icon moved right next to 표준화실 on the left (Group is in left sidebar beside 대화) */}
          {!isOfflineMode && (
            <div className="flex shrink-0 items-center gap-0.5">
              <ToolbarTip label="제보 · 오류 및 개선사항 전달" align="left" className="inline-flex">
                <button
                  type="button"
                  onClick={() => setShowFeedbackModal(true)}
                  aria-label="버그 및 개선사항 제보"
                  className="inline-flex items-center justify-center rounded-md p-1.5 text-[#52525b] transition hover:bg-black/[0.05] hover:text-[#18181b]"
                >
                  <Flag className="h-4 w-4" />
                </button>
              </ToolbarTip>
            </div>
          )}

          {workspace === 'qa' && notebooks.length > 1 && (
            <select
              aria-label="노트북 선택"
              title="검색할 노트북 선택"
              value={activeNbId}
              onChange={(e) => void handleNotebookSwitch(e.target.value)}
              className="block min-w-0 max-w-[120px] truncate rounded-md border border-transparent bg-transparent px-1.5 py-1 text-[12px] font-semibold text-[#3f3f46] outline-none transition hover:bg-black/[0.045] focus:border-black/[0.12] focus:bg-[#f7f7f5] sm:max-w-[155px] xl:max-w-[190px]"
            >
              {notebooks.map((nb) => (
                <option key={nb.id} value={nb.id}>
                  {nb.id === 'mokpo-sarang-church' ? 'LEXIA (렉시아)' : nb.name}
                </option>
              ))}
            </select>
          )}
        </div>

        {/* Center (Desktop): Refined 4-Mode Segmented Control with Hover Explanation Cards */}
        <div className="hidden items-center justify-center lg:flex">
          {workspace === 'qa' ? (
            <div className="inline-flex rounded-lg bg-[#f7f6f3] p-0.5 ring-1 ring-[#eceae4]">
              {ANSWER_MODES.map((opt) => (
                <div key={opt.id} className="group/mode relative">
                  <button
                    type="button"
                    title={`${opt.label} — ${opt.desc}`}
                    onClick={() => {
                      setMode(opt.id);
                      setInstantMode(false);
                    }}
                    className={`chip-nowrap rounded-[6px] px-2.5 py-1 text-[11.5px] transition ${
                      mode === opt.id && !instantMode
                        ? 'bg-white font-semibold text-[#18181b] shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                        : 'font-medium text-[#71717a] hover:text-[#18181b]'
                    }`}
                  >
                    {opt.label}
                  </button>
                  {/* Hover Popover Card explaining each mode's specialty */}
                  <div
                    role="tooltip"
                    className="pointer-events-none invisible absolute top-full left-1/2 z-50 mt-2 w-64 -translate-x-1/2 rounded-xl border border-black/[0.09] bg-white p-3 text-left opacity-0 shadow-[0_10px_28px_rgba(0,0,0,0.12)] transition duration-150 group-hover/mode:visible group-hover/mode:opacity-100 group-focus-within/mode:visible group-focus-within/mode:opacity-100"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[12px] font-semibold text-[#18181b]">{opt.label}</span>
                      <span className="chip-nowrap rounded bg-[#0f4c81]/10 px-1.5 py-0.5 text-[10px] font-semibold text-[#0f4c81]">
                        {opt.badge}
                      </span>
                    </div>
                    <p className="mt-1.5 text-[11.5px] leading-relaxed text-[#52525b]">{opt.desc}</p>
                  </div>
                </div>
              ))}
            </div>
          ) : workspace === 'lecture' ? (
            <span className="hidden truncate text-[12px] font-medium text-[#787774] xl:inline">
              원문↔편집기 공동 집필 · 시리즈 · 출력물
            </span>
          ) : (
            <span className="text-[12.5px] font-medium text-[#787774]">
              행정 표준화실 · 파일 수집 · 투표 합의 · 정규 PDF 편찬
            </span>
          )}
        </div>

        {/* Right: Quiet Studio Toolbar Actions (Icon-only, crisp hover name tooltip) */}
        <div className="flex shrink-0 items-center justify-end gap-0.5 sm:gap-1 lg:flex-1">
          {showUpdateBadge && updateInfo?.latest && (
            <ToolbarTip label={`업데이트 v${updateInfo.latest.version} · 새 버전 내용 보기`} align="right">
              <button
                type="button"
                onClick={() => setShowUpdateModal(true)}
                aria-label={`새 버전 v${updateInfo.latest.version} 업데이트`}
                className="relative inline-flex items-center justify-center rounded-md bg-[#0f4c81]/10 p-1.5 text-[#0f4c81] transition hover:bg-[#0f4c81]/18"
              >
                <ArrowUpCircle className="h-4 w-4 shrink-0" />
                <span className="absolute top-1 right-1 h-1.5 w-1.5 rounded-full bg-[#0f4c81]" aria-hidden="true" />
              </button>
            </ToolbarTip>
          )}

          {isOfflineMode && (
            <ToolbarTip label="오프라인 모드 · 눌러서 서버 재연결 시도" align="right">
              <button
                type="button"
                onClick={() => void checkAuth()}
                aria-label="오프라인 모드 재연결"
                className="inline-flex items-center justify-center rounded-md bg-amber-100 p-1.5 text-amber-800 ring-1 ring-amber-300/80 transition hover:bg-amber-200"
              >
                <WifiOff className="h-4 w-4 shrink-0" />
              </button>
            </ToolbarTip>
          )}

          {androidBridge?.openServerSettings && (
            <ToolbarTip label="서버 주소 변경" align="right">
              <button
                type="button"
                onClick={() => androidBridge.openServerSettings?.()}
                aria-label="서버 주소 변경"
                className="rounded-md p-1.5 text-[#0f4c81] transition hover:bg-black/[0.05]"
              >
                <Server className="h-4 w-4" />
              </button>
            </ToolbarTip>
          )}

          {!isOfflineMode && (
            <>
              <ToolbarTip label="빠른 검색 (Ctrl+K)" align="right">
                <button
                  type="button"
                  onClick={() => setShowCommandPalette(true)}
                  aria-label="전체 빠른 검색"
                  className="inline-flex items-center justify-center rounded-md p-1.5 text-[#52525b] transition hover:bg-black/[0.05] hover:text-[#18181b] xl:gap-1.5 xl:border xl:border-[#e6e3dc] xl:bg-[#f7f6f3] xl:px-2 xl:py-1 xl:text-[11px] xl:text-[#787774] xl:hover:border-[#d5d1c8] dark:xl:border-white/12 dark:xl:bg-[#242429] dark:xl:text-[#9f9e9a] dark:xl:hover:border-white/25"
                >
                  <Search className="h-3.5 w-3.5 xl:h-3 xl:w-3" />
                  <kbd className="hidden font-sans text-[10px] font-semibold tracking-wide text-[#787774] xl:inline">
                    Ctrl K
                  </kbd>
                </button>
              </ToolbarTip>

              <ToolbarTip label="행정 OS · 회의록 · 규정 비교 · 교회 프로필 · OCR 정제" align="right">
                <button
                  type="button"
                  onClick={() => setShowAdminOsModal(true)}
                  aria-label="행정 OS 회의록 및 교회 프로필"
                  className="inline-flex items-center justify-center rounded-md p-1.5 text-[#52525b] transition hover:bg-black/[0.05] hover:text-[#18181b]"
                >
                  <Scale className="h-4 w-4" />
                </button>
              </ToolbarTip>

              <ToolbarTip
                label={profileName ? `내 기본 정보 (${profileName})` : '내 기본 정보 · 서식 자동 기입'}
                align="right"
              >
                <button
                  type="button"
                  onClick={() => setAdminModalTab('profile')}
                  aria-label="내 기본 정보"
                  className="inline-flex items-center justify-center rounded-md p-1.5 text-[#0f4c81] transition hover:bg-black/[0.05]"
                >
                  <UserCheck className="h-4 w-4" />
                </button>
              </ToolbarTip>
            </>
          )}

          <ToolbarTip label={isDark ? '라이트 모드로 전환' : '다크 모드로 전환'} align="right">
            <button
              type="button"
              onClick={toggleQuickDarkMode}
              aria-label="다크 모드 전환"
              className="rounded-md p-1.5 text-[#52525b] transition hover:bg-black/[0.05] hover:text-[#18181b]"
            >
              {isDark ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4" />}
            </button>
          </ToolbarTip>

          {!isOfflineMode && (
            <>
              <ToolbarTip label="모바일 QR 연결 · 앱 설치" align="right">
                <button
                  type="button"
                  onClick={() => setAdminModalTab('connect')}
                  aria-label="모바일 QR 연결 및 APK"
                  className="inline-flex items-center justify-center rounded-md p-1.5 text-[#52525b] transition hover:bg-black/[0.05] hover:text-[#18181b]"
                >
                  <QrCode className="h-4 w-4" />
                </button>
              </ToolbarTip>

              <ToolbarTip
                label={isAdmin && auth.is_default_pin ? '환경 설정 (기본 PIN 변경 권장)' : '환경 설정'}
                align="right"
              >
                <button
                  type="button"
                  onClick={() => setAdminModalTab(isAdmin && auth.is_default_pin ? 'security' : 'cli')}
                  aria-label="환경 설정"
                  className="relative inline-flex items-center justify-center rounded-md p-1.5 text-[#52525b] transition hover:bg-black/[0.05] hover:text-[#18181b]"
                >
                  <SlidersHorizontal className="h-4 w-4" />
                  {isAdmin && auth.is_default_pin && (
                    <span className="absolute top-1 right-1 h-1.5 w-1.5 rounded-full bg-amber-500" aria-hidden="true" />
                  )}
                </button>
              </ToolbarTip>
            </>
          )}

          {workspace === 'qa' && !disableFormsPanel && (
            <ToolbarTip
              label={inspectorVisible ? '오른쪽 서식·표 창 접기' : '오른쪽 서식·표 창 열기'}
              align="right"
            >
              <button
                type="button"
                onClick={toggleInspector}
                aria-label={inspectorVisible ? '오른쪽 서식 창 접기' : '오른쪽 서식 창 열기'}
                className={`inline-flex rounded-md p-1.5 transition ${
                  inspectorVisible ? 'text-[#191919] hover:bg-black/[0.05]' : 'text-[#787774] hover:bg-black/[0.05] hover:text-[#191919]'
                }`}
              >
                {inspectorVisible ? <PanelRightClose className="h-[18px] w-[18px]" /> : <PanelRight className="h-[18px] w-[18px]" />}
              </button>
            </ToolbarTip>
          )}

          <ToolbarTip label={auth.local_auto_login ? '화면 잠금 (PIN)' : '로그아웃'} align="right">
            <button
              type="button"
              onClick={() => {
                setIsOfflineMode(false);
                void api.logout().then(() => setAuth({ authenticated: false }));
              }}
              aria-label="로그아웃"
              className="rounded-md p-1.5 text-[#8a8a8e] transition hover:bg-red-50 hover:text-red-600"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </ToolbarTip>
        </div>
      </header>

      {/* Subtle iOS Safari Home-Screen Install Tip (shown ONLY on non-standalone iOS) */}
      {showIosInstallBanner && (
        <div className="flex items-center justify-between gap-2 border-b border-black/[0.07] bg-[#f7f7f5] px-3.5 py-1.5 text-[11.5px] text-[#3f3f46]">
          <div className="flex min-w-0 items-center gap-1.5">
            <Share className="h-3.5 w-3.5 shrink-0 text-[#0f4c81]" />
            <span className="truncate">
              Safari 하단 <strong>공유</strong> →{' '}
              <PlusSquare className="inline h-3 w-3 align-text-bottom text-[#0f4c81]" />{' '}
              <strong>홈 화면에 추가</strong>로 오프라인 앱 설치
            </span>
          </div>
          <button
            type="button"
            onClick={() => {
              setDismissIosBanner(true);
              try {
                localStorage.setItem('church_search_dismiss_ios_tip', '1');
              } catch {
                // ignore
              }
            }}
            aria-label="안내 닫기"
            className="shrink-0 rounded p-0.5 text-[#71717a] hover:bg-black/[0.06]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {globalNotice && (
        <div className="flex items-center justify-between gap-2 border-b border-[#0f4c81]/20 bg-[#0f4c81]/[0.06] px-4 py-1.5 text-xs font-medium text-[#0f4c81]">
          <span className="truncate">{globalNotice}</span>
          <button
            type="button"
            onClick={() => setGlobalNotice('')}
            aria-label="알림 닫기"
            className="shrink-0 rounded p-0.5 hover:bg-black/[0.06]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Main Workspace: Q&A 3-Surface Studio | Administrative Standardization Studio | Lecture Preparation Studio */}
      {workspace === 'std' ? (
        <Suspense
          fallback={
            <div className="flex flex-1 items-center justify-center bg-white text-xs text-[#71717a]">
              행정 표준화실 불러오는 중...
            </div>
          }
        >
          <StandardizationWorkspace
            isAdmin={isAdmin}
            currentOwnerId={auth.owner_id || ''}
            qaDocuments={documents}
            activeNotebookId={activeNbId}
            groups={groups}
            refreshTick={stdRefreshTick}
            initialBoardId={stdInitialBoardId}
            onOpenGroups={() => setShowGroupsModal(true)}
            onQaDocumentsUpdated={() => void loadNotebooks(activeNbId, false)}
          />
        </Suspense>
      ) : workspace === 'lecture' ? (
        <Suspense
          fallback={
            <div className="flex flex-1 items-center justify-center bg-white text-xs text-[#71717a]">
              강의 준비실 v5.0 불러오는 중...
            </div>
          }
        >
          <LectureWorkspace
            notebookId={activeNbId}
            auth={auth}
            groups={groups}
            refreshTick={lectureRefreshTick}
            onOpenViewer={(docId, pageNo, highlightText) =>
              setViewerTarget({ docId, pageNo, highlightText })
            }
            onUploadBookFile={
              isAdmin
                ? async (file: File) => {
                    const job = await api.uploadDocuments(activeNbId, [file], '강의 교재·도서', 60);
                    for (let i = 0; i < 60; i++) {
                      await new Promise((r) => window.setTimeout(r, 1200));
                      const st = await api.getJob(job.job_id);
                      if (st.status === 'done') break;
                      if (st.status === 'error') throw new Error(st.error || '색인 실패');
                    }
                    await loadNotebooks(activeNbId, false);
                    setLectureRefreshTick((t) => t + 1);
                  }
                : undefined
            }
          />
        </Suspense>
      ) : (
        <>
      <main className="relative flex min-h-0 flex-1 overflow-hidden">
        {!isDesktopLg && mobileDrawer !== 'none' && (
          <div
            aria-hidden="true"
            onClick={() => setMobileDrawer('none')}
            className="absolute inset-0 z-30 bg-black/25 backdrop-blur-[1px] lg:hidden"
          />
        )}

        <aside
          data-panel="sidebar"
          className={`${
            mobileTab === 'sources' && !isDesktopLg
              ? 'flex w-full'
              : !isDesktopLg && mobileDrawer === 'sidebar'
                ? 'absolute inset-y-0 left-0 z-40 flex w-[296px] max-w-[86vw] bg-[#f7f6f3] shadow-2xl'
                : showSidebar
                  ? 'hidden lg:flex lg:w-[264px] xl:w-[280px]'
                  : 'hidden'
          } min-h-0 min-w-0 shrink-0 flex-col border-r border-[#eceae4]`}
        >
          <SourcesPanel
            notebookId={activeNbId}
            allDocumentCount={documents.length}
            pinnedDocs={pinnedDocs}
            loadedDocs={loadedDocs}
            userPinnedIds={userPinnedIds}
            selectedDocIds={selectedDocIds}
            sessions={sessions}
            groups={groups}
            activeSessionId={sessionId}
            currentOwnerId={auth.owner_id || ''}
            isAdmin={isAdmin}
            onToggleDoc={handleToggleDoc}
            onSelectAll={handleSelectAllDocs}
            onToggleUserPin={handleToggleUserPin}
            onUnloadFromShelf={handleUnloadFromShelf}
            onOpenLibrary={(tab) => {
              setMobileDrawer('none');
              setLibraryModal({ open: true, tab: tab || 'library', autoRunPending: false });
            }}
            onOpenGroups={() => {
              setMobileDrawer('none');
              setShowGroupsModal(true);
            }}
            onOpenViewer={(docId, pageNo) => {
              setMobileDrawer('none');
              setViewerTarget({ docId, pageNo });
            }}
            onSelectSession={(sid) => {
              chatAbortRef.current?.abort();
              setMobileDrawer('none');
              void loadSessionMessages(sid, activeNbId);
            }}
            onNewChat={() => {
              setMobileDrawer('none');
              handleNewChat();
            }}
            onRenameSession={handleRenameSession}
            onSetSessionScope={handleSetSessionScope}
            onDeleteSession={handleDeleteSession}
            onRefresh={() => void loadNotebooks(activeNbId, false)}
          />
        </aside>

        <section
          className={`${
            mobileTab === 'chat' ? 'flex w-full' : 'hidden'
          } min-h-0 min-w-0 flex-1 flex-col lg:flex`}
        >
          <ChatPanel
            notebook={activeNotebook}
            activeSession={activeSession}
            messages={messages}
            mode={mode}
            instantMode={instantMode || isOfflineMode}
            tokenSaverMode={tokenSaverMode}
            isOfflineMode={isOfflineMode}
            doubleVerify={doubleVerify}
            selectedDocCount={selectedDocIds.length}
            totalDocCount={allShelfDocs.length}
            citationDisplayMode={citationDisplayMode}
            busy={busy}
            onModeChange={(m) => {
              setMode(m);
              if (!isOfflineMode) setInstantMode(false);
            }}
            onInstantToggle={(v) => {
              if (!isOfflineMode) setInstantMode(v);
            }}
            onTokenSaverToggle={handleTokenSaverMode}
            onDoubleVerifyToggle={setDoubleVerify}
            onSend={(q) => void handleSend(q)}
            onStopStream={() => chatAbortRef.current?.abort()}
            onUpgradeWithAi={(msgId, q) => void handleUpgradeMessageWithAi(msgId, q)}
            onOpenAiSettings={() => setAdminModalTab('cli')}
            onOpenPackDownload={() =>
              setLibraryModal({ open: true, tab: 'download', autoRunPending: false })
            }
            onOpenViewer={(docId, pageNo, highlightText) =>
              setViewerTarget({ docId, pageNo, highlightText })
            }
            onOpenAutofill={(form) => setAutofillTarget(form)}
          />
        </section>

        {!disableFormsPanel && (
          <aside
            data-panel="inspector"
            className={`${
              mobileTab === 'forms' && !isDesktopLg
                ? 'flex w-full'
                : !isDesktopLg && mobileDrawer === 'inspector'
                  ? 'absolute inset-y-0 right-0 z-40 flex w-[308px] max-w-[86vw] bg-[#fbfbf9] shadow-2xl'
                  : showInspector
                    ? 'hidden lg:flex lg:w-[296px] xl:w-[320px]'
                    : 'hidden'
            } min-h-0 min-w-0 shrink-0 flex-col border-l border-[#eceae4]`}
          >
            <FormsVault
              forms={forms}
              onOpenViewer={(docId, pageNo) => {
                setMobileDrawer('none');
                setViewerTarget({ docId, pageNo });
              }}
              onOpenAutofill={(form) => {
                setMobileDrawer('none');
                setAutofillTarget(form);
              }}
            />
          </aside>
        )}
      </main>

      {/* Mobile Bottom Tab Bar (< lg) */}
      <nav
        className={`safe-bottom relative z-10 grid min-h-14 shrink-0 ${
          disableFormsPanel ? 'grid-cols-2' : 'grid-cols-3'
        } border-t border-black/[0.075] bg-white lg:hidden`}
      >
        <button
          type="button"
          onClick={() => {
            setMobileDrawer('none');
            setMobileTab('chat');
          }}
          className={`chip-nowrap flex flex-col items-center justify-center gap-0.5 py-1.5 text-[11px] font-semibold ${
            mobileTab === 'chat' ? 'text-[#18181b]' : 'text-[#8a8a8e]'
          }`}
        >
          <MessageSquareText className="h-5 w-5" strokeWidth={1.85} />
          <span>질문</span>
        </button>
        <button
          type="button"
          onClick={() => {
            setMobileDrawer('none');
            setMobileTab('sources');
          }}
          className={`chip-nowrap flex flex-col items-center justify-center gap-0.5 py-1.5 text-[11px] font-semibold ${
            mobileTab === 'sources' ? 'text-[#18181b]' : 'text-[#8a8a8e]'
          }`}
        >
          <FolderOpen className="h-5 w-5" strokeWidth={1.85} />
          <span>자료·대화</span>
        </button>
        {!disableFormsPanel && (
          <button
            type="button"
            onClick={() => {
              setMobileDrawer('none');
              setMobileTab('forms');
            }}
            className={`chip-nowrap flex flex-col items-center justify-center gap-0.5 py-1.5 text-[11px] font-semibold ${
              mobileTab === 'forms' ? 'text-[#18181b]' : 'text-[#8a8a8e]'
            }`}
          >
            <FileStack className="h-5 w-5" strokeWidth={1.85} />
            <span>서식함</span>
          </button>
        )}
      </nav>
        </>
      )}

      <Suspense
        fallback={
          <div className="pointer-events-none fixed inset-x-0 top-14 z-50 flex justify-center">
            <div className="rounded-full bg-[#18181b]/90 px-3 py-1 text-xs font-medium text-white shadow">
              화면 불러오는 중...
            </div>
          </div>
        }
      >
        {viewerTarget && (
          <PageViewerModal
            docId={viewerTarget.docId}
            initialPage={viewerTarget.pageNo}
            highlightText={viewerTarget.highlightText}
            offlineBundle={offlineBundle}
            isOfflineMode={isOfflineMode}
            onClose={() => setViewerTarget(null)}
          />
        )}

        {libraryModal.open && (
          <LibraryModal
            notebookId={activeNbId}
            documents={documents}
            shelf={shelf}
            shelfDocIds={shelfDocIds}
            isAdmin={isAdmin}
            initialTab={libraryModal.tab}
            autoRunPending={libraryModal.autoRunPending}
            onToggleUserPin={handleToggleUserPin}
            onToggleShelfLoad={handleToggleShelfLoad}
            onBatchLoadToShelf={handleBatchLoadToShelf}
            onOpenViewer={(docId, pageNo) => setViewerTarget({ docId, pageNo })}
            onRefresh={() => void loadNotebooks(activeNbId, false)}
            onClose={() => setLibraryModal({ open: false, tab: 'library', autoRunPending: false })}
          />
        )}

        {showGroupsModal && (
          <GroupsModal
            isAdmin={isAdmin}
            currentOwnerId={auth.owner_id || ''}
            onGroupsChanged={() => {
              void loadGroups();
              void refreshSessions(activeNbId);
              setStdRefreshTick((t) => t + 1);
            }}
            onIdentityRecovered={() => {
              void checkAuth();
              void loadGroups();
              void refreshSessions(activeNbId);
              setStdRefreshTick((t) => t + 1);
            }}
            onClose={() => setShowGroupsModal(false)}
          />
        )}

        {showCommandPalette && (
          <CommandPaletteModal
            notebookId={activeNbId}
            onSelectDocument={(doc) => {
              if (!shelfDocIds.has(doc.id)) {
                handleToggleShelfLoad(doc.id);
              } else if (!selectedDocIds.includes(doc.id)) {
                setSelectedDocIds((prev) => [...prev, doc.id]);
              }
              setWorkspace('qa');
              setViewerTarget({ docId: doc.id, pageNo: 1 });
            }}
            onSelectForm={(form) => {
              setWorkspace('qa');
              setAutofillTarget(form);
            }}
            onSelectSession={(sess) => {
              setWorkspace('qa');
              void loadSessionMessages(sess.id, activeNbId);
            }}
            onSelectBoard={(board) => {
              setStdInitialBoardId(board.id);
              setWorkspace('std');
            }}
            onQuickAction={(action) => {
              if (action === 'new_chat') {
                setWorkspace('qa');
                handleNewChat();
              } else if (action === 'library') {
                setWorkspace('qa');
                setLibraryModal({ open: true, tab: 'library', autoRunPending: false });
              } else if (action === 'groups') {
                setShowGroupsModal(true);
              } else if (action === 'std') {
                setWorkspace('std');
              } else if (action === 'lecture') {
                setWorkspace('lecture');
              } else if (action === 'admin_os') {
                setShowAdminOsModal(true);
              } else if (action === 'settings') {
                setAdminModalTab(isAdmin ? 'cli' : 'profile');
              } else if (action === 'toggle_dark') {
                const nextMode: ThemeMode = isDark ? 'light' : 'dark';
                setThemeMode(nextMode);
                setIsDark(applyThemeMode(nextMode));
              }
            }}
            onClose={() => setShowCommandPalette(false)}
          />
        )}

        {autofillTarget && (
          <AutofillModal
            form={autofillTarget}
            churchName={churchProfile?.church_name}
            onClose={() => {
              setAutofillTarget(null);
              setProfileName(loadUserProfile().name || '');
            }}
          />
        )}

        {showAdminOsModal && (
          <AdminOsModal
            notebookId={activeNbId}
            isAdmin={isAdmin}
            documents={documents}
            churchProfile={churchProfile}
            onProfileUpdated={(p) => {
              setChurchProfile(p);
              if (p.app_title) document.title = p.app_title;
              void loadNotebooks(activeNbId, false);
            }}
            onDocumentsUpdated={() => {
              void loadNotebooks(activeNbId, false);
              setLectureRefreshTick((t) => t + 1);
            }}
            onClose={() => setShowAdminOsModal(false)}
          />
        )}

        {showFeedbackModal && (
          <FeedbackModal
            contextInfo={`노트북:${activeNbId} | 모드:${mode} | 선택문서:${selectedDocIds.length}/${documents.length}`}
            isOfflineMode={isOfflineMode}
            onClose={() => setShowFeedbackModal(false)}
          />
        )}

        {showUpdateModal && updateInfo && (
          <UpdateModal
            info={updateInfo}
            isAdmin={isAdmin}
            onSkipped={(ver) => {
              setLocalSkippedVer(ver);
              try {
                localStorage.setItem('church_search_skipped_ver', ver);
              } catch {
                // ignore
              }
            }}
            onClose={() => setShowUpdateModal(false)}
          />
        )}

        {adminModalTab && (
          <AdminModal
            isAdmin={isAdmin}
            initialTab={adminModalTab}
            activeNotebook={activeNotebook}
            notebooks={notebooks}
            forms={forms}
            offlineSyncedAt={offlineSyncedAt}
            onOfflineSynced={setOfflineSyncedAt}
            disableFormsPanel={disableFormsPanel}
            onDisableFormsPanelChange={handleDisableFormsPanel}
            citationDisplayMode={citationDisplayMode}
            onCitationDisplayModeChange={handleCitationDisplayMode}
            tokenSaverMode={tokenSaverMode}
            onTokenSaverModeChange={handleTokenSaverMode}
            themeMode={themeMode}
            onThemeModeChange={handleThemeModeChange}
            onNotebooksChanged={(sel) => void loadNotebooks(sel, false)}
            onPinSecurityChanged={(isDef) =>
              setAuth((prev) => (prev ? { ...prev, is_default_pin: isDef } : prev))
            }
            onClose={() => {
              setAdminModalTab(null);
              setProfileName(loadUserProfile().name || '');
            }}
          />
        )}
      </Suspense>
    </div>
  );
}
export default App;
