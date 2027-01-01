import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpCircle,
  FileStack,
  Flag,
  FolderKanban,
  FolderOpen,
  GraduationCap,
  HelpCircle,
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
import { StudioPanel } from './components/StudioPanel';
import { LexiaAboutArtwork } from './components/LexiaAboutArtwork';
import { LexiaLogo } from './components/LexiaLogo';
import { OnboardingTourModal, ONBOARDING_STORAGE_KEY } from './components/OnboardingTourModal';
import { EvidenceReaderPane, type EvidenceRefItem } from './components/EvidenceReaderPane';
import { clearAuthImgCache } from './components/ui/AuthImg';
import { ShortcutCheatsheetModal } from './components/ui/ShortcutCheatsheetModal';
import { WorkspaceErrorBoundary } from './components/ui/WorkspaceErrorBoundary';
import { PinGate } from './components/PinGate';
import { SourcesPanel } from './components/SourcesPanel';
import { LxLiveRegion, announceLive } from './components/ui/LxPrimitives';
import {
  loadShelfState,
  resolveShelfDocuments,
  saveShelfState,
  type ShelfState,
} from './libraryStore';
import { loadUserProfile } from './profileStore';
import {
  applyThemeId,
  applyThemeMode,
  loadThemeId,
  loadThemeMode,
  resolveIsDark,
  THEME_META,
  type ThemeMode,
} from './themeStore';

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
const StageProjectionView = lazy(() =>
  import('./components/lecture/StageProjectionView').then((m) => ({ default: m.StageProjectionView }))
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
  ThemeId,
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
  const compact = label.length <= 28;
  return (
    <div className={`group/tip relative ${hasDisplayClass ? '' : 'inline-flex'} items-center ${className}`}>
      {children}
      <div
        role="tooltip"
        className={`pointer-events-none invisible absolute top-full z-50 mt-1.5 hidden rounded-lg border border-black/[0.08] bg-lx-ink px-2.5 py-1 text-[11.5px] leading-snug font-medium text-lx-surface opacity-0 shadow-[0_6px_18px_rgba(0,0,0,0.18)] transition duration-120 group-hover/tip:visible group-hover/tip:opacity-100 group-has-[:focus-visible]/tip:visible group-has-[:focus-visible]/tip:opacity-100 lg:block dark:border-white/12 dark:bg-lx-elevated dark:text-lx-ink ${
          compact ? 'whitespace-nowrap' : 'max-w-[300px] whitespace-normal'
        } ${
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
  const [showStdSidebar, setShowStdSidebar] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_show_std_sidebar') !== '0';
    } catch {
      return true;
    }
  });
  const [stdMobileRailOpen, setStdMobileRailOpen] = useState(false);
  const [showLectureSidebar, setShowLectureSidebar] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_show_lecture_sidebar') !== '0';
    } catch {
      return true;
    }
  });
  const [lectureMobileRailOpen, setLectureMobileRailOpen] = useState(false);
  const [lectureMobileRightOpen, setLectureMobileRightOpen] = useState(false);
  const [showLectureRightDrawer, setShowLectureRightDrawer] = useState<boolean>(() => {
    try {
      return localStorage.getItem('church_search_show_lecture_right') !== '0';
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
  const [inspectorTab, setInspectorTab] = useState<'studio' | 'forms' | 'evidence'>('studio');
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [sideEvidence, setSideEvidence] = useState<{ citations: EvidenceRefItem[]; activeIdx: number } | null>(null);
  const [themeId, setThemeId] = useState<ThemeId>(() => loadThemeId());
  const [isDark, setIsDark] = useState<boolean>(() => resolveIsDark(loadThemeMode()));
  const [showStudioMenu, setShowStudioMenu] = useState(false);
  const studioMenuRef = useRef<HTMLDivElement>(null);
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
      if (mq.matches) {
        setMobileDrawer('none');
        setStdMobileRailOpen(false);
        setLectureMobileRailOpen(false);
        setLectureMobileRightOpen(false);
      }
    };
    sync();
    mq.addEventListener?.('change', sync);
    return () => mq.removeEventListener?.('change', sync);
  }, []);

  useEffect(() => {
    if (mobileDrawer === 'none' && !stdMobileRailOpen && !lectureMobileRailOpen && !lectureMobileRightOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobileDrawer('none');
        setStdMobileRailOpen(false);
        setLectureMobileRailOpen(false);
        setLectureMobileRightOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mobileDrawer, stdMobileRailOpen, lectureMobileRailOpen, lectureMobileRightOpen]);

  const sidebarVisible = isDesktopLg
    ? showSidebar
    : mobileDrawer === 'sidebar' || mobileTab === 'sources';
  const inspectorVisible = isDesktopLg
    ? showInspector
    : mobileDrawer === 'inspector' || mobileTab === 'forms';

  useEffect(() => {
    setIsDark(applyThemeId(themeId));
    if (themeMode !== 'system' || typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => setIsDark(applyThemeMode('system'));
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, [themeId, themeMode]);

  useEffect(() => {
    if (!showStudioMenu) return;
    const onDown = (e: MouseEvent) => {
      if (studioMenuRef.current && !studioMenuRef.current.contains(e.target as Node)) {
        setShowStudioMenu(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setShowStudioMenu(false);
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [showStudioMenu]);

  const runViewTransition = useCallback((fn: () => void) => {
    const reduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const doc = typeof document !== 'undefined'
      ? (document as Document & { startViewTransition?: (cb: () => void) => void })
      : null;
    if (!reduced && doc && typeof doc.startViewTransition === 'function') {
      doc.startViewTransition(fn);
    } else {
      fn();
    }
  }, []);

  const switchWorkspace = useCallback(
    (next: 'qa' | 'std' | 'lecture') => {
      setLectureMobileRightOpen(false);
      setLectureMobileRailOpen(false);
      setStdMobileRailOpen(false);
      runViewTransition(() => setWorkspace(next));
    },
    [runViewTransition]
  );

  const handleThemeModeChange = useCallback((next: ThemeMode) => {
    runViewTransition(() => {
      setThemeMode(next);
      const dark = applyThemeMode(next);
      setIsDark(dark);
      setThemeId(loadThemeId());
      announceLive(dark ? '다크 테마로 변경되었습니다.' : '라이트 테마로 변경되었습니다.');
    });
  }, [runViewTransition]);

  const handleThemeIdChange = useCallback((nextId: ThemeId) => {
    runViewTransition(() => {
      setThemeId(nextId);
      const dark = applyThemeId(nextId);
      setIsDark(dark);
      setThemeMode(dark ? 'dark' : 'light');
      announceLive(`${THEME_META[nextId].label} 테마가 적용되었습니다.`);
    });
  }, [runViewTransition]);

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

  const toggleActiveLeftRail = () => {
    if (workspace === 'qa') {
      toggleSidebar();
      return;
    }
    if (workspace === 'std') {
      if (!isDesktopLg) {
        setStdMobileRailOpen((v) => !v);
        return;
      }
      setShowStdSidebar((prev) => {
        const next = !prev;
        try {
          localStorage.setItem('church_search_show_std_sidebar', next ? '1' : '0');
        } catch {
          // ignore
        }
        return next;
      });
      return;
    }
    if (!isDesktopLg) {
      setLectureMobileRailOpen((v) => {
        const next = !v;
        if (next) setLectureMobileRightOpen(false);
        return next;
      });
      return;
    }
    setShowLectureSidebar((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('church_search_show_lecture_sidebar', next ? '1' : '0');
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

  const handleTokenSaverMode = useCallback((enabled: boolean) => {
    setTokenSaverMode(enabled);
    try {
      localStorage.setItem('church_search_token_saver', enabled ? '1' : '0');
    } catch {
      // ignore
    }
  }, []);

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
  const [showAboutModal, setShowAboutModal] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [localSkippedVer, setLocalSkippedVer] = useState<string>(() => {
    try {
      return localStorage.getItem('church_search_skipped_ver') || '';
    } catch {
      return '';
    }
  });

  const activeNbIdRef = useRef(activeNbId);
  activeNbIdRef.current = activeNbId;

  useEffect(() => {
    if (!auth?.authenticated) return;
    try {
      if (!localStorage.getItem(ONBOARDING_STORAGE_KEY)) {
        setShowOnboarding(true);
      }
    } catch {
      /* ignore */
    }
  }, [auth?.authenticated]);

  useEffect(() => {
    if (!showAboutModal) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setShowAboutModal(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [showAboutModal]);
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
    announceLive(msg);
    if (globalNoticeTimerRef.current !== null) {
      window.clearTimeout(globalNoticeTimerRef.current);
    }
    globalNoticeTimerRef.current = window.setTimeout(() => {
      setGlobalNotice('');
      globalNoticeTimerRef.current = null;
    }, 4200);
  }, []);

  useEffect(() => {
    const onNotice = (e: Event) => {
      const detail = (e as CustomEvent<string>).detail;
      if (detail) flashGlobalNotice(String(detail));
    };
    window.addEventListener('lexia:notice', onNotice);
    return () => window.removeEventListener('lexia:notice', onNotice);
  }, [flashGlobalNotice]);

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

  // Global Keyboard-First Shortcuts (Linear/Notion standard)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (!auth?.authenticated) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName || '';
      const isTyping = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || Boolean(target?.isContentEditable);

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        if (isOfflineMode) return;
        e.preventDefault();
        setShowCommandPalette((prev) => !prev);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b' && !e.shiftKey) {
        e.preventDefault();
        toggleActiveLeftRail();
      } else if ((e.ctrlKey || e.metaKey) && e.key === '\\') {
        e.preventDefault();
        toggleInspector();
      } else if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'o') {
        e.preventDefault();
        setWorkspace('qa');
        handleNewChat();
      } else if (e.altKey && !e.ctrlKey && !e.metaKey) {
        if (e.key === '1') {
          e.preventDefault();
          setWorkspace('qa');
        } else if (e.key === '2' && !isOfflineMode) {
          e.preventDefault();
          setWorkspace('std');
        } else if (e.key === '3' && !isOfflineMode) {
          e.preventDefault();
          setWorkspace('lecture');
        }
      } else if (!isTyping && e.key === '?' && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        setShowShortcuts((prev) => !prev);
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
    setSideEvidence(null);
    if (isOfflineMode) {
      const b = await loadOfflineBundle(nbId);
      if (b) enterOfflineModeWithBundle(b);
      return;
    }
    await loadNotebookData(nbId, true);
  };

  const handleNewChat = useCallback(() => {
    chatAbortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    try {
      localStorage.removeItem(lastSessionKey(activeNbIdRef.current));
    } catch {
      // ignore
    }
    setMobileTab('chat');
  }, []);

  const handleRenameSession = useCallback(async (sid: string, title: string) => {
    await api.updateSession(sid, { title });
    await refreshSessions(activeNbIdRef.current);
  }, [refreshSessions]);

  const handleSetSessionScope = useCallback(async (
    sid: string,
    scope: { is_shared: boolean; group_id: string }
  ) => {
    await api.updateSession(sid, { is_shared: scope.is_shared, group_id: scope.group_id });
    await refreshSessions(activeNbIdRef.current);
  }, [refreshSessions]);

  const handleDeleteSession = useCallback(async (sid: string) => {
    await api.deleteSession(sid);
    if (sessionIdRef.current === sid) {
      handleNewChat();
    }
    await refreshSessions(activeNbIdRef.current);
  }, [handleNewChat, refreshSessions]);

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

  const handleToggleUserPin = useCallback((docId: string) => {
    let currentlyPinned = false;
    updateShelf((prev) => {
      currentlyPinned = prev.pinnedIds.includes(docId);
      return {
        pinnedIds: currentlyPinned
          ? prev.pinnedIds.filter((id) => id !== docId)
          : [...prev.pinnedIds, docId],
        loadedIds: currentlyPinned ? prev.loadedIds : prev.loadedIds.filter((id) => id !== docId),
        unloadedIds: prev.unloadedIds.filter((id) => id !== docId),
      };
    });
    if (!currentlyPinned) {
      setSelectedDocIds((prev) => (prev.includes(docId) ? prev : [...prev, docId]));
    }
  }, [updateShelf]);

  const handleUnloadFromShelf = useCallback((docId: string) => {
    updateShelf((prev) => ({
      pinnedIds: prev.pinnedIds.filter((id) => id !== docId),
      loadedIds: prev.loadedIds.filter((id) => id !== docId),
      unloadedIds: prev.unloadedIds.includes(docId) ? prev.unloadedIds : [...prev.unloadedIds, docId],
    }));
    setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
  }, [updateShelf]);

  const handleToggleShelfLoad = useCallback((docId: string) => {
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
  }, [shelfDocIds, handleUnloadFromShelf, updateShelf]);

  const handleBatchLoadToShelf = useCallback((docIds: string[], replaceLoaded = false) => {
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
  }, [documents, updateShelf, flashGlobalNotice]);

  const handleToggleDoc = useCallback((docId: string) => {
    setSelectedDocIds((prev) => (prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]));
  }, []);

  const handleSelectAllDocs = useCallback((all: boolean) => {
    setSelectedDocIds(all ? allShelfDocs.filter((d) => d.status === 'ready').map((d) => d.id) : []);
  }, [allShelfDocs]);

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

    if (isOfflineMode && offlineBundle) {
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
              const mergedEngine = payload.engine || typeof payload.confidence === 'number'
                ? { ...(payload.engine || {}), confidence: typeof payload.confidence === 'number' ? payload.confidence : payload.engine?.confidence }
                : undefined;
              updateAi({
                hasEvidence: payload.has_evidence,
                citations: payload.citations || [],
                forms: payload.forms || [],
                synthesis_matrix: payload.synthesis_matrix || null,
                engineMeta: mergedEngine,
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

  // P0-08: Stable ref-backed callbacks so streaming deltas & state updates never break React.memo on sidebars/panels
  const handleSendRef = useRef(handleSend);
  handleSendRef.current = handleSend;
  const handleUpgradeRef = useRef(handleUpgradeMessageWithAi);
  handleUpgradeRef.current = handleUpgradeMessageWithAi;

  const onStableSend = useCallback((q: string) => {
    void handleSendRef.current(q);
  }, []);
  const onStableStopStream = useCallback(() => {
    chatAbortRef.current?.abort();
  }, []);
  const onStableUpgradeWithAi = useCallback((msgId: string, q: string) => {
    void handleUpgradeRef.current(msgId, q);
  }, []);
  const onStableModeChange = useCallback((m: AnswerMode) => {
    setMode(m);
    if (!isOfflineMode) setInstantMode(false);
  }, [isOfflineMode]);
  const onStableInstantToggle = useCallback((v: boolean) => {
    if (!isOfflineMode) setInstantMode(v);
  }, [isOfflineMode]);
  const onStableOpenAiSettings = useCallback(() => setAdminModalTab('cli'), []);
  const onStableOpenPackDownload = useCallback(
    () => setLibraryModal({ open: true, tab: 'download', autoRunPending: false }),
    []
  );
  const onStableOpenLibrary = useCallback((tab?: 'library' | 'download' | 'publish') => {
    setMobileDrawer('none');
    setLibraryModal({ open: true, tab: tab || 'library', autoRunPending: false });
  }, []);
  const onStableOpenGroups = useCallback(() => {
    setMobileDrawer('none');
    setShowGroupsModal(true);
  }, []);
  const onStableOpenViewer = useCallback((docId: string, pageNo: number, highlightText?: string) => {
    setMobileDrawer('none');
    // On desktop widescreen (>= 1280px) inside online Q&A, open live side-by-side EvidenceReaderPane
    if (
      typeof window !== 'undefined' &&
      window.innerWidth >= 1280 &&
      !disableFormsPanel &&
      !isOfflineMode
    ) {
      const matched = documents.find((d) => d.id === docId);
      const ref: EvidenceRefItem = {
        doc_id: docId,
        doc_title: matched?.title || docId,
        page_start: pageNo,
        excerpt: highlightText,
      };
      setSideEvidence((prev) => {
        if (!prev) return { citations: [ref], activeIdx: 0 };
        const existIdx = prev.citations.findIndex((c) => c.doc_id === docId && c.page_start === pageNo);
        if (existIdx >= 0) return { citations: prev.citations, activeIdx: existIdx };
        const next = [...prev.citations.slice(-11), ref];
        return { citations: next, activeIdx: next.length - 1 };
      });
      setInspectorTab('evidence');
      setShowInspector(true);
      return;
    }
    setViewerTarget({ docId, pageNo, highlightText });
  }, [disableFormsPanel, documents, isOfflineMode]);
  const onStableOpenModalViewer = useCallback((docId: string, pageNo: number, highlightText?: string) => {
    setMobileDrawer('none');
    setViewerTarget({ docId, pageNo, highlightText });
  }, []);
  const onStableSelectSession = useCallback(
    (sid: string) => {
      chatAbortRef.current?.abort();
      setMobileDrawer('none');
      void loadSessionMessages(sid, activeNbIdRef.current);
    },
    [loadSessionMessages]
  );
  const onStableNewChat = useCallback(() => {
    setMobileDrawer('none');
    handleNewChat();
  }, [handleNewChat]);
  const onStableRefreshNotebooks = useCallback(() => {
    void loadNotebooks(activeNbIdRef.current, false);
  }, [loadNotebooks]);
  const onStableOpenAutofill = useCallback((form: FormItem) => {
    setMobileDrawer('none');
    setAutofillTarget(form);
  }, []);

  const effectiveLectureRightOpen = isDesktopLg ? showLectureRightDrawer : lectureMobileRightOpen;
  const toggleLectureRightDrawer = useCallback(() => {
    if (!isDesktopLg) {
      setLectureMobileRightOpen((v) => {
        const next = !v;
        if (next) setLectureMobileRailOpen(false);
        return next;
      });
      return;
    }
    setShowLectureRightDrawer((v) => {
      const next = !v;
      try {
        localStorage.setItem('church_search_show_lecture_right', next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  }, [isDesktopLg]);

  if (auth === null) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-lx-canvas px-4">
        <LexiaLogo variant="hero" showKorean />
        <div className="h-[2px] w-36 overflow-hidden rounded-full bg-lx-border">
          <div className="lx-skeleton h-full w-full rounded-full bg-lx-accent/70" />
        </div>
        <span className="font-mono text-[11.5px] tracking-[0.08em] text-lx-muted">
          ARCHIVE INITIALIZING
        </span>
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

  const stagePlanId = (() => {
    try {
      const sp = new URLSearchParams(window.location.search).get('stage');
      if (sp) return sp.trim();
      const m = window.location.pathname.match(/^\/stage\/([A-Za-z0-9_-]+)/);
      return m ? m[1] : '';
    } catch {
      return '';
    }
  })();

  if (stagePlanId) {
    return (
      <Suspense fallback={<div className="flex h-dvh items-center justify-center bg-lx-canvas text-lx-muted">강단 화면 불러오는 중…</div>}>
        <StageProjectionView planId={stagePlanId} />
      </Suspense>
    );
  }

  const isAdmin = auth.role === 'admin' && !isOfflineMode;
  const activeNotebook = notebooks.find((n) => n.id === activeNbId) || null;
  const activeSession = sessions.find((s) => s.id === sessionId) || null;
  const showIosInstallBanner = isIOS() && !isStandalonePWA() && !dismissIosBanner;
  const activeLeftRailOpen =
    workspace === 'qa'
      ? sidebarVisible
      : workspace === 'std'
        ? isDesktopLg
          ? showStdSidebar
          : stdMobileRailOpen
        : isDesktopLg
          ? showLectureSidebar
          : lectureMobileRailOpen;
  const leftRailTip =
    workspace === 'qa'
      ? activeLeftRailOpen
        ? '왼쪽 자료 패널 접기'
        : '왼쪽 자료 패널 열기'
      : workspace === 'std'
        ? activeLeftRailOpen
          ? '왼쪽 과제 목록 접기'
          : '왼쪽 과제 목록 열기'
        : activeLeftRailOpen
          ? '왼쪽 목차·강의 패널 접기'
          : '왼쪽 목차·강의 패널 열기';

  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden bg-lx-canvas">
      <LxLiveRegion />
      {/* LEXIA v12.0 Calm 4-Slot Monograph Header (48px) */}
      <header className="safe-top safe-x relative z-50 flex min-h-[48px] shrink-0 items-center justify-between gap-1 border-b border-lx-border bg-lx-canvas px-2 py-1 sm:gap-2 sm:px-4">
        {/* Left: Sidebar Toggle + L-Folio Brand + Sole Workspace Switcher (NO overflow-x-auto so tooltips never clip!) */}
        <div className="flex min-w-0 flex-1 items-center gap-1 sm:gap-2">
          <ToolbarTip label={leftRailTip} align="left">
            <button
              type="button"
              onClick={toggleActiveLeftRail}
              aria-label={leftRailTip}
              className={`inline-flex rounded-md p-1.5 transition ${
                activeLeftRailOpen ? 'text-lx-ink hover:bg-lx-hover' : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
              }`}
            >
              {activeLeftRailOpen ? <PanelLeftClose className="h-[18px] w-[18px]" /> : <PanelLeft className="h-[18px] w-[18px]" />}
            </button>
          </ToolbarTip>

          <ToolbarTip
            label="LEXIA 정보"
            align="left"
            className="hidden sm:inline-flex"
          >
            <button
              type="button"
              onClick={() => setShowAboutModal(true)}
              aria-label="LEXIA 정보 보기"
              className="lx-focus-ring inline-flex items-center rounded-lg px-1.5 py-1 transition hover:bg-lx-hover"
            >
              <LexiaLogo variant="header" />
            </button>
          </ToolbarTip>
          <span className="hidden h-3.5 w-px shrink-0 bg-lx-border-strong sm:inline-block" aria-hidden="true" />

          {/* Sole Primary 3-Workspace Switcher */}
          {!isOfflineMode && (
            <div className="inline-flex shrink-0 rounded-lg border border-lx-border bg-lx-rail p-0.5">
              <ToolbarTip label="법규·행정 원문 검색" align="left">
                <button
                  type="button"
                  onClick={() => switchWorkspace('qa')}
                  className={`chip-nowrap inline-flex items-center gap-1.5 rounded-[6px] px-1.5 py-1 text-[11.5px] transition sm:px-2.5 sm:text-[12px] ${
                    workspace === 'qa'
                      ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)]'
                      : 'font-medium text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  <MessageSquareText className="hidden h-3.5 w-3.5 sm:inline" />
                  <span>행정 Q&amp;A</span>
                </button>
              </ToolbarTip>
              <ToolbarTip label="자료 수집 · 투표 · PDF 편찬" align="left">
                <button
                  type="button"
                  onClick={() => switchWorkspace('std')}
                  className={`chip-nowrap inline-flex items-center gap-1.5 rounded-[6px] px-1.5 py-1 text-[11.5px] transition sm:px-2.5 sm:text-[12px] ${
                    workspace === 'std'
                      ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)]'
                      : 'font-medium text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  <FolderKanban className="hidden h-3.5 w-3.5 sm:inline" />
                  <span>표준화실</span>
                </button>
              </ToolbarTip>
              <ToolbarTip label="교재 원문 해부 · 강의안 집필" align="left">
                <button
                  type="button"
                  onClick={() => switchWorkspace('lecture')}
                  className={`chip-nowrap inline-flex items-center gap-1.5 rounded-[6px] px-1.5 py-1 text-[11.5px] transition sm:px-2.5 sm:text-[12px] ${
                    workspace === 'lecture'
                      ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)]'
                      : 'font-medium text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  <GraduationCap className="hidden h-3.5 w-3.5 sm:inline" />
                  <span>강의 준비실</span>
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
              className="lx-focus-ring hidden min-w-0 max-w-[160px] truncate rounded-md border border-transparent bg-transparent px-1.5 py-1 text-[12px] font-medium text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink focus:border-lx-border sm:block xl:max-w-[200px]"
            >
              {notebooks.map((nb) => (
                <option key={nb.id} value={nb.id}>
                  {nb.id === 'mokpo-sarang-church' ? '목포사랑의교회' : nb.name}
                </option>
              ))}
            </select>
          )}
        </div>

        {/* Right: Calm 4-Slot Monograph Toolbar (consolidates 11 icons cleanly) */}
        <div className="flex shrink-0 items-center justify-end gap-1 sm:gap-1.5">
          {isOfflineMode && (
            <ToolbarTip label="오프라인 모드 · 눌러서 서버 재연결 시도" align="right">
              <button
                type="button"
                onClick={() => void checkAuth()}
                aria-label="오프라인 모드 재연결"
                className="inline-flex items-center gap-1 rounded-lg bg-lx-warn-bg px-2 py-1 text-[11.5px] font-semibold text-lx-warn-ink transition hover:opacity-90"
              >
                <WifiOff className="h-3.5 w-3.5 shrink-0" />
                <span className="hidden sm:inline">오프라인</span>
              </button>
            </ToolbarTip>
          )}

          {/* Slot 1: Command Search Pill */}
          {!isOfflineMode && (
            <ToolbarTip label="빠른 검색 (Ctrl+K)" align="right">
              <button
                type="button"
                onClick={() => setShowCommandPalette(true)}
                aria-label="전체 빠른 검색"
                className="inline-flex items-center justify-center gap-2 rounded-lg border border-lx-border bg-lx-elevated p-1.5 text-lx-muted shadow-[var(--lx-shadow-xs)] transition hover:border-lx-border-strong hover:text-lx-ink md:px-2.5 md:py-1"
              >
                <Search className="h-3.5 w-3.5" />
                <span className="hidden text-[11.5px] font-medium md:inline">검색</span>
                <kbd className="hidden rounded bg-lx-pill px-1 py-0.5 font-mono text-[11px] font-medium text-lx-ink-2 md:inline">
                  Ctrl K
                </kbd>
              </button>
            </ToolbarTip>
          )}

          {/* Slot 1.5: Interactive Onboarding Guide (hidden on narrow mobile, available inside menu) */}
          <ToolbarTip label="사용 가이드" align="right" className="hidden sm:inline-flex">
            <button
              type="button"
              onClick={() => setShowOnboarding(true)}
              aria-label="사용 가이드"
              title="사용 가이드"
              className="lx-focus-ring inline-flex items-center justify-center rounded-lg p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
            >
              <HelpCircle className="h-4 w-4" />
            </button>
          </ToolbarTip>

          {/* Slot 2: Admin OS */}
          {!isOfflineMode && (
            <ToolbarTip label="행정 관리" align="right">
              <button
                type="button"
                onClick={() => setShowAdminOsModal(true)}
                aria-label="행정 관리"
                className="inline-flex items-center justify-center gap-1.5 rounded-lg p-1.5 text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink xl:px-2.5 xl:py-1"
              >
                <Scale className="h-4 w-4 shrink-0" />
                <span className="hidden xl:inline">행정 관리</span>
              </button>
            </ToolbarTip>
          )}

          {/* Slot 3: Unified Studio & Account Popover */}
          <div ref={studioMenuRef} className="relative">
            <button
              type="button"
              onClick={() => setShowStudioMenu((v) => !v)}
              aria-expanded={showStudioMenu}
              aria-haspopup="menu"
              aria-label="계정 및 설정 메뉴"
              className={`relative inline-flex items-center gap-1.5 rounded-full border py-0.5 pl-0.5 pr-2 text-[11.5px] font-medium shadow-[var(--lx-shadow-xs)] transition ${
                showStudioMenu
                  ? 'border-lx-accent-border bg-lx-elevated text-lx-ink'
                  : 'border-lx-border bg-lx-elevated text-lx-ink-2 hover:border-lx-border-strong hover:text-lx-ink'
              }`}
            >
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-lx-accent text-[11.5px] font-semibold text-lx-accent-ink">
                {(profileName || auth.label || 'L').trim().slice(0, 1).toUpperCase()}
              </span>
              <span className="hidden max-w-[72px] truncate sm:inline">
                {profileName || '메뉴'}
              </span>
              {(showUpdateBadge || (isAdmin && auth.is_default_pin)) && (
                <span
                  className={`absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full ring-2 ring-lx-canvas ${
                    showUpdateBadge ? 'bg-lx-accent' : 'bg-amber-500'
                  }`}
                  aria-hidden="true"
                />
              )}
            </button>

            {showStudioMenu && (
              <div
                role="menu"
                className="lx-popover-enter fixed right-3 top-[52px] z-[80] w-64 rounded-2xl border border-lx-border-strong bg-lx-elevated p-2 shadow-[var(--lx-shadow-popover)] sm:absolute sm:right-0 sm:top-[calc(100%+8px)]"
              >
                {/* 4-Theme Selector */}
                <div className="mb-2 px-1.5 pt-1">
                  <div className="mb-1.5 text-[11.5px] font-semibold text-lx-muted">테마</div>
                  <div className="grid grid-cols-2 gap-1 rounded-lg border border-lx-border bg-lx-rail p-1 text-[11.5px]">
                    {(
                      [
                        { id: 'ivory', label: '라이트', icon: <Sun className="h-3 w-3" /> },
                        { id: 'midnight', label: '다크', icon: <Moon className="h-3 w-3" /> },
                        { id: 'parchment', label: '양피지', icon: null },
                        { id: 'high-contrast', label: '고대비', icon: null },
                      ] as const
                    ).map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        title={THEME_META[opt.id].desc}
                        onClick={() => handleThemeIdChange(opt.id)}
                        className={`inline-flex items-center justify-center gap-1 rounded-[6px] px-1.5 py-1 font-medium transition ${
                          themeId === opt.id
                            ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)] ring-1 ring-lx-accent-border'
                            : 'text-lx-muted hover:text-lx-ink'
                        }`}
                      >
                        {opt.icon}
                        <span>{opt.label}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="my-1 border-t border-lx-border" />

                {showUpdateBadge && updateInfo?.latest && (
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setShowStudioMenu(false);
                      setShowUpdateModal(true);
                    }}
                    className="flex w-full items-center gap-2.5 rounded-lg bg-lx-accent-soft px-2.5 py-2 text-left text-[12px] font-semibold text-lx-accent transition hover:opacity-90"
                  >
                    <ArrowUpCircle className="h-4 w-4 shrink-0" />
                    <span className="truncate">새 업데이트 v{updateInfo.latest.version}</span>
                  </button>
                )}

                {!isOfflineMode && (
                  <>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setShowStudioMenu(false);
                        setAdminModalTab('profile');
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
                    >
                      <UserCheck className="h-4 w-4 shrink-0 text-lx-accent" />
                      <span className="truncate">
                        {profileName ? `내 정보 (${profileName})` : '내 정보'}
                      </span>
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setShowStudioMenu(false);
                        setAdminModalTab('connect');
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
                    >
                      <QrCode className="h-4 w-4 shrink-0 text-lx-muted" />
                      <span>모바일 연결</span>
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setShowStudioMenu(false);
                        setShowOnboarding(true);
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink sm:hidden"
                    >
                      <HelpCircle className="h-4 w-4 shrink-0 text-lx-muted" />
                      <span>사용 가이드</span>
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setShowStudioMenu(false);
                        setShowFeedbackModal(true);
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
                    >
                      <Flag className="h-4 w-4 shrink-0 text-lx-muted" />
                      <span>의견 제보</span>
                    </button>
                    {androidBridge?.openServerSettings && (
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setShowStudioMenu(false);
                          androidBridge.openServerSettings?.();
                        }}
                        className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
                      >
                        <Server className="h-4 w-4 shrink-0 text-lx-accent" />
                        <span>서버 주소 변경</span>
                      </button>
                    )}
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setShowStudioMenu(false);
                        setAdminModalTab(isAdmin && auth.is_default_pin ? 'security' : 'cli');
                      }}
                      className="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
                    >
                      <span className="flex items-center gap-2.5">
                        <SlidersHorizontal className="h-4 w-4 shrink-0 text-lx-muted" />
                        <span>설정</span>
                      </span>
                      {isAdmin && auth.is_default_pin && (
                        <span className="rounded bg-lx-warn-bg px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-warn-ink">
                          PIN 권장
                        </span>
                      )}
                    </button>
                  </>
                )}

                <div className="my-1 border-t border-lx-border" />

                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setShowStudioMenu(false);
                    setIsOfflineMode(false);
                    clearAuthImgCache();
                    void api.logout().then(() => setAuth({ authenticated: false }));
                  }}
                  className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium text-lx-danger-ink transition hover:bg-lx-danger-bg"
                >
                  <LogOut className="h-4 w-4 shrink-0" />
                  <span>{auth.local_auto_login ? '화면 잠금' : '로그아웃'}</span>
                </button>
              </div>
            )}
          </div>

          {/* Slot 4: Right Inspector Toggle (far right edge) */}
          {workspace === 'qa' && !disableFormsPanel && (
            <ToolbarTip
              label={inspectorVisible ? '스튜디오 · 서식 창 접기' : '스튜디오 · 서식 창 열기'}
              align="right"
            >
              <button
                type="button"
                onClick={toggleInspector}
                aria-label={inspectorVisible ? '스튜디오 · 서식 창 접기' : '스튜디오 · 서식 창 열기'}
                className={`inline-flex rounded-md p-1.5 transition ${
                  inspectorVisible ? 'text-lx-ink hover:bg-lx-hover' : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                }`}
              >
                {inspectorVisible ? <PanelRightClose className="h-[18px] w-[18px]" /> : <PanelRight className="h-[18px] w-[18px]" />}
              </button>
            </ToolbarTip>
          )}
          {workspace === 'lecture' && (
            <ToolbarTip
              label={effectiveLectureRightOpen ? '강의 스튜디오 · 교차검색 패널 접기' : '강의 스튜디오 · 교차검색 패널 열기'}
              align="right"
            >
              <button
                type="button"
                onClick={toggleLectureRightDrawer}
                aria-label={effectiveLectureRightOpen ? '강의 스튜디오 · 교차검색 패널 접기' : '강의 스튜디오 · 교차검색 패널 열기'}
                className={`inline-flex rounded-md p-1.5 transition ${
                  effectiveLectureRightOpen ? 'text-lx-ink hover:bg-lx-hover' : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                }`}
              >
                {effectiveLectureRightOpen ? <PanelRightClose className="h-[18px] w-[18px]" /> : <PanelRight className="h-[18px] w-[18px]" />}
              </button>
            </ToolbarTip>
          )}
        </div>
      </header>

      {/* Subtle iOS Safari Home-Screen Install Tip (shown ONLY on non-standalone iOS) */}
      {showIosInstallBanner && (
        <div className="flex items-center justify-between gap-2 border-b border-black/[0.07] bg-lx-subtle px-3.5 py-1.5 text-[11.5px] text-lx-ink-2">
          <div className="flex min-w-0 items-center gap-1.5">
            <Share className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
            <span className="truncate">
              Safari 하단 <strong>공유</strong> →{' '}
              <PlusSquare className="inline h-3 w-3 align-text-bottom text-lx-accent" />{' '}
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
            className="shrink-0 rounded p-0.5 text-lx-muted hover:bg-black/[0.06]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {globalNotice && (
        <div className="flex items-center justify-between gap-2 border-b border-lx-accent-border bg-lx-accent/[0.06] px-4 py-1.5 text-xs font-medium text-lx-accent">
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
            <div className="flex flex-1 flex-col items-center justify-center gap-3 bg-lx-surface px-6">
              <div className="lx-skeleton h-4 w-48" />
              <div className="lx-skeleton h-3 w-72" />
              <span className="mt-1 text-[11.5px] text-lx-muted">행정 표준화실 준비 중...</span>
            </div>
          }
        >
          <WorkspaceErrorBoundary label="표준화실" onReset={() => setWorkspace('qa')}>
          <StandardizationWorkspace
            isAdmin={isAdmin}
            currentOwnerId={auth.owner_id || ''}
            qaDocuments={documents}
            activeNotebookId={activeNbId}
            groups={groups}
            refreshTick={stdRefreshTick}
            initialBoardId={stdInitialBoardId}
            sidebarOpen={isDesktopLg ? showStdSidebar : stdMobileRailOpen}
            onCloseMobileSidebar={() => setStdMobileRailOpen(false)}
            onOpenGroups={() => setShowGroupsModal(true)}
            onQaDocumentsUpdated={() => void loadNotebooks(activeNbId, false)}
          />
          </WorkspaceErrorBoundary>
      </Suspense>
      ) : workspace === 'lecture' ? (
        <Suspense
          fallback={
            <div className="flex flex-1 flex-col items-center justify-center gap-3 bg-lx-surface px-6">
              <div className="lx-skeleton h-4 w-48" />
              <div className="lx-skeleton h-3 w-72" />
              <span className="mt-1 text-[11.5px] text-lx-muted">강의 준비실 준비 중...</span>
            </div>
          }
        >
          <WorkspaceErrorBoundary label="강의 준비실" onReset={() => setWorkspace('qa')}>
          <LectureWorkspace
            notebookId={activeNbId}
            auth={auth}
            groups={groups}
            refreshTick={lectureRefreshTick}
            sidebarOpen={isDesktopLg ? showLectureSidebar : lectureMobileRailOpen}
            onCloseMobileSidebar={() => setLectureMobileRailOpen(false)}
            rightDrawerOpen={effectiveLectureRightOpen}
            onToggleRightDrawer={toggleLectureRightDrawer}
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
          </WorkspaceErrorBoundary>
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
                ? 'absolute inset-y-0 left-0 z-40 flex w-[296px] max-w-[86vw] bg-lx-rail shadow-2xl'
                : showSidebar
                  ? 'hidden lg:flex lg:w-[264px] xl:w-[280px]'
                  : 'hidden'
          } min-h-0 min-w-0 shrink-0 flex-col border-r border-lx-border bg-lx-rail`}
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
            onOpenLibrary={onStableOpenLibrary}
            onOpenGroups={onStableOpenGroups}
            onOpenViewer={onStableOpenViewer}
            onSelectSession={onStableSelectSession}
            onNewChat={onStableNewChat}
            onRenameSession={handleRenameSession}
            onSetSessionScope={handleSetSessionScope}
            onDeleteSession={handleDeleteSession}
            onRefresh={onStableRefreshNotebooks}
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
            onModeChange={onStableModeChange}
            onInstantToggle={onStableInstantToggle}
            onTokenSaverToggle={handleTokenSaverMode}
            onDoubleVerifyToggle={setDoubleVerify}
            onSend={onStableSend}
            onStopStream={onStableStopStream}
            onUpgradeWithAi={onStableUpgradeWithAi}
            onOpenAiSettings={onStableOpenAiSettings}
            onOpenPackDownload={onStableOpenPackDownload}
            onOpenViewer={onStableOpenViewer}
            onOpenAutofill={onStableOpenAutofill}
          />
        </section>

        {!disableFormsPanel && (
          <aside
            data-panel="inspector"
            className={`${
              mobileTab === 'forms' && !isDesktopLg
                ? 'flex w-full'
                : !isDesktopLg && mobileDrawer === 'inspector'
                  ? 'absolute inset-y-0 right-0 z-40 flex w-[308px] max-w-[86vw] bg-lx-rail shadow-2xl'
                  : showInspector
                    ? 'hidden lg:flex lg:w-[296px] xl:w-[320px]'
                    : 'hidden'
            } min-h-0 min-w-0 shrink-0 flex-col border-l border-lx-border bg-lx-rail`}
          >
            <div className="flex shrink-0 items-center gap-1 border-b border-lx-border bg-lx-rail px-2.5 pt-2">
              <button
                type="button"
                onClick={() => setInspectorTab('studio')}
                className={`chip-nowrap flex-1 border-b-2 pb-2 text-[12px] font-semibold transition ${
                  inspectorTab === 'studio'
                    ? 'border-lx-accent text-lx-ink'
                    : 'border-transparent text-lx-muted hover:text-lx-ink'
                }`}
              >
                스튜디오
              </button>
              <button
                type="button"
                onClick={() => setInspectorTab('forms')}
                className={`chip-nowrap flex-1 border-b-2 pb-2 text-[12px] font-semibold transition ${
                  inspectorTab === 'forms'
                    ? 'border-lx-accent text-lx-ink'
                    : 'border-transparent text-lx-muted hover:text-lx-ink'
                }`}
              >
                서식 · 표 ({forms.length})
              </button>
              {sideEvidence && (
                <button
                  type="button"
                  onClick={() => setInspectorTab('evidence')}
                  className={`chip-nowrap border-b-2 px-2 pb-2 text-[12px] font-semibold transition ${
                    inspectorTab === 'evidence'
                      ? 'border-lx-accent text-lx-accent'
                      : 'border-transparent text-lx-muted hover:text-lx-ink'
                  }`}
                >
                  원문
                </button>
              )}
            </div>
            <div className="min-h-0 flex-1 overflow-hidden">
              {inspectorTab === 'evidence' && sideEvidence ? (
                <EvidenceReaderPane
                  citations={sideEvidence.citations}
                  activeIdx={sideEvidence.activeIdx}
                  onSelectIdx={(idx) =>
                    setSideEvidence((prev) => (prev ? { ...prev, activeIdx: idx } : null))
                  }
                  onPopOut={(docId, pageNo, highlightText) =>
                    setViewerTarget({ docId, pageNo, highlightText })
                  }
                  onClose={() => {
                    setSideEvidence(null);
                    setInspectorTab('studio');
                  }}
                />
              ) : inspectorTab === 'studio' ? (
                <StudioPanel
                  notebookId={activeNbId}
                  selectedDocIds={selectedDocIds}
                  totalDocCount={documents.length}
                  onOpenViewer={onStableOpenModalViewer}
                  onAskInChat={(q) => {
                    setMobileDrawer('none');
                    setMobileTab('chat');
                    onStableSend(q);
                  }}
                />
              ) : (
                <FormsVault
                  forms={forms}
                  onOpenViewer={onStableOpenViewer}
                  onOpenAutofill={onStableOpenAutofill}
                />
              )}
            </div>
          </aside>
        )}
      </main>

      {/* Mobile Bottom Tab Bar (< lg) */}
      <nav
        className={`safe-bottom relative z-10 grid min-h-14 shrink-0 ${
          disableFormsPanel ? 'grid-cols-2' : 'grid-cols-3'
        } border-t border-lx-border bg-lx-rail lg:hidden`}
      >
        <button
          type="button"
          onClick={() => {
            setMobileDrawer('none');
            setMobileTab('chat');
          }}
          className={`chip-nowrap relative flex flex-col items-center justify-center gap-0.5 py-1.5 text-[11.5px] font-semibold transition ${
            mobileTab === 'chat' ? 'text-lx-accent' : 'text-lx-muted'
          }`}
        >
          {mobileTab === 'chat' && <span aria-hidden="true" className="absolute top-0 inset-x-6 h-[2px] rounded-full bg-lx-accent" />}
          <MessageSquareText className="h-5 w-5" strokeWidth={1.75} />
          <span>질문</span>
        </button>
        <button
          type="button"
          onClick={() => {
            setMobileDrawer('none');
            setMobileTab('sources');
          }}
          className={`chip-nowrap relative flex flex-col items-center justify-center gap-0.5 py-1.5 text-[11.5px] font-semibold transition ${
            mobileTab === 'sources' ? 'text-lx-accent' : 'text-lx-muted'
          }`}
        >
          {mobileTab === 'sources' && <span aria-hidden="true" className="absolute top-0 inset-x-6 h-[2px] rounded-full bg-lx-accent" />}
          <FolderOpen className="h-5 w-5" strokeWidth={1.75} />
          <span>자료·대화</span>
        </button>
        {!disableFormsPanel && (
          <button
            type="button"
            onClick={() => {
              setMobileDrawer('none');
              setMobileTab('forms');
            }}
            className={`chip-nowrap relative flex flex-col items-center justify-center gap-0.5 py-1.5 text-[11.5px] font-semibold transition ${
              mobileTab === 'forms' ? 'text-lx-accent' : 'text-lx-muted'
            }`}
          >
            {mobileTab === 'forms' && <span aria-hidden="true" className="absolute top-0 inset-x-6 h-[2px] rounded-full bg-lx-accent" />}
            <FileStack className="h-5 w-5" strokeWidth={1.75} />
            <span>스튜디오·서식</span>
          </button>
        )}
      </nav>
        </>
      )}

      <Suspense
        fallback={
          <div className="pointer-events-none fixed inset-x-0 top-14 z-50 flex justify-center">
            <div className="rounded-full bg-lx-ink/90 px-3 py-1 text-xs font-medium text-lx-surface shadow">
              화면 불러오는 중...
            </div>
          </div>
        }
      >
        {viewerTarget && (
          <PageViewerModal
            docId={viewerTarget.docId}
            notebookId={activeNbId}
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
            isDark={isDark}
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
                handleThemeModeChange(isDark ? 'light' : 'dark');
              }
            }}
            onClose={() => setShowCommandPalette(false)}
          />
        )}

        <ShortcutCheatsheetModal open={showShortcuts} onClose={() => setShowShortcuts(false)} />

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
            themeId={themeId}
            onThemeIdChange={handleThemeIdChange}
            churchTagline={churchProfile?.tagline}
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
      {showAboutModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
          onClick={() => setShowAboutModal(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="LEXIA 정보"
            onClick={(e) => e.stopPropagation()}
            className="modal-enter w-full max-w-[420px] overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated text-lx-ink shadow-2xl"
          >
            <div className="flex items-center justify-between gap-2 px-5 pt-4 pb-3">
              <div className="flex min-w-0 items-center gap-2">
                <LexiaLogo variant="card" showKorean />
                <span className="shrink-0 rounded bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                  v{updateInfo?.current_version || '12.1.0'}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setShowAboutModal(false)}
                aria-label="닫기"
                className="lx-focus-ring rounded-lg p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3.5 px-5 pb-4">
              <LexiaAboutArtwork />
              <p className="text-center font-serif text-[13px] font-medium leading-relaxed text-lx-ink-2">
                {churchProfile?.tagline
                  ? churchProfile.tagline.replace(/^말씀·텍스트\(Lexis\)\s*\+\s*공간\(-ia\)\s*[—·\-]\s*/, '')
                  : '문서와 책에서 지혜를 길어 올리는 지능형 작업실'}
              </p>
              <div className="flex flex-wrap justify-center gap-1.5">
                {['행정 Q&A', '표준화실', '강의 준비실'].map((label) => (
                  <span
                    key={label}
                    className="rounded-md bg-lx-rail px-2.5 py-1 text-[11.5px] font-medium text-lx-ink-2"
                  >
                    {label}
                  </span>
                ))}
              </div>
            </div>
            <div className="flex items-center justify-between border-t border-lx-border bg-lx-rail/60 px-5 py-2.5">
              <button
                type="button"
                onClick={() => {
                  setShowAboutModal(false);
                  setAdminModalTab('updates');
                }}
                className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-[12px] font-semibold text-lx-accent transition hover:bg-lx-hover"
              >
                <span>업데이트 · 상세 정보</span>
                {showUpdateBadge && (
                  <span className="h-1.5 w-1.5 rounded-full bg-lx-accent" aria-hidden="true" />
                )}
              </button>
              <button
                type="button"
                onClick={() => setShowAboutModal(false)}
                className="lx-focus-ring rounded-lg border border-lx-border bg-lx-elevated px-3 py-1 text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
              >
                닫기
              </button>
            </div>
          </div>
        </div>
      )}

      <OnboardingTourModal
        open={showOnboarding}
        onClose={() => setShowOnboarding(false)}
        onNavigateWorkspace={(ws) => setWorkspace(ws)}
      />

      </Suspense>
    </div>
  );
}
export default App;
