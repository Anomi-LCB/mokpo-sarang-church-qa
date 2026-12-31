import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  ArrowUpCircle,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Cpu,
  Database,
  Download,
  ExternalLink,
  Globe,
  HardDrive,
  Inbox,
  KeyRound,
  Loader2,
  Lock,
  LogOut,
  Monitor,
  Moon,
  PackageCheck,
  PlugZap,
  Plus,
  Printer,
  QrCode,
  RefreshCw,
  RotateCcw,
  Save,
  Share,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Sun,
  Terminal,
  Trash2,
  Upload,
  UserCheck,
  Wifi,
  WifiOff,
  X,
  Zap,
} from 'lucide-react';
import { api, authHeaders, copyTextSafe, triggerTicketDownload } from '../api';
import { cacheFormPdfBlob, countCachedFormPdfs, saveOfflineBundle } from '../offlineStore';
import {
  loadUserProfile,
  type UserProfile,
} from '../profileStore';
import { THEME_META, type ThemeMode } from '../themeStore';
import type {
  AiConnectionMode,
  AiTestResult,
  AuditLogItem,
  BackupItem,
  CliSettings,
  DeviceSessionInfo,
  EngineStatus,
  FeedbackInboxResponse,
  FeedbackStatus,
  FormItem,
  NetworkReachability,
  NetworkSummary,
  Notebook,
  OllamaStatus,
  ThemeId,
  UpdateCheckResponse,
  WatchtowerStatus,
} from '../types';
import { AdminPinConfirmModal } from './AdminPinConfirmModal';
import { ConfirmModal } from './ConfirmModal';
import { AdminFeedbackTab } from './admin/AdminFeedbackTab';
import { AdminNotebooksTab } from './admin/AdminNotebooksTab';
import { AdminProfileTab } from './admin/AdminProfileTab';
import { AdminUpdatesTab } from './admin/AdminUpdatesTab';
import { LexiaLogo } from './LexiaLogo';
import { LxEmptyState, LxSkeleton } from './ui/LxPrimitives';

export type AdminTab = 'connect' | 'profile' | 'cli' | 'updates' | 'security' | 'notebooks' | 'feedback';

const AUDIT_EVENT_LABELS: Record<string, string> = {
  doc_library_updated: '문서 고정 변경',
  doc_upload: '문서 추가',
  doc_updated: '문서 정보 수정',
  doc_replaced: '문서 파일 교체',
  doc_deleted: '문서 삭제',
  settings_updated: '설정 변경',
  query_ai: 'AI 답변',
  query_instant: '즉시 원문 검색',
  query_cache_hit: '빠른 캐시 응답',
  query_blocked: '근거 없음 안내',
  pin_updated: 'PIN 암호 변경',
  sessions_revoked: '전체 기기 로그아웃',
  backup_created: '백업 생성',
  backup_restored: '백업 복원',
  engine_reindex_v4: '문서 다시 색인',
  neural_pack_install: '고급 검색 설치',
  neural_pack_removed: '고급 검색 제거',
  engine_cache_cleared: '캐시 비우기',
  feedback_submitted: '제보 접수',
  creator_settings: '제보함 설정 변경',
  update_settings: '업데이트 설정',
  update_download: '업데이트 다운로드',
  update_upload_patch: '오프라인 패치 검증',
  update_apply: '업데이트 적용',
  notebook_created: '노트북 생성',
  notebook_updated: '노트북 수정',
  notebook_deleted: '노트북 삭제',
  login_ok: '로그인',
  login_fail: '로그인 실패',
};

function formatAuditEventLabel(code: string): string {
  return AUDIT_EVENT_LABELS[code] || code.replace(/_/g, ' ');
}

interface Props {
  isAdmin: boolean;
  initialTab?: AdminTab;
  activeNotebook: Notebook | null;
  notebooks: Notebook[];
  forms?: FormItem[];
  offlineSyncedAt?: string;
  onOfflineSynced?: (syncedAt: string) => void;
  disableFormsPanel: boolean;
  onDisableFormsPanelChange: (disabled: boolean) => void;
  citationDisplayMode?: 'inline' | 'popup';
  onCitationDisplayModeChange?: (mode: 'inline' | 'popup') => void;
  tokenSaverMode?: boolean;
  onTokenSaverModeChange?: (enabled: boolean) => void;
  themeMode: ThemeMode;
  onThemeModeChange: (mode: ThemeMode) => void;
  themeId?: ThemeId;
  onThemeIdChange?: (id: ThemeId) => void;
  churchTagline?: string;
  onNotebooksChanged: (selectId?: string) => void;
  onPinSecurityChanged?: (isDefaultPin: boolean) => void;
  onClose: () => void;
}

export const AdminModal: React.FC<Props> = ({
  isAdmin,
  initialTab = 'connect',
  activeNotebook,
  notebooks,
  forms = [],
  offlineSyncedAt = '',
  onOfflineSynced,
  disableFormsPanel,
  onDisableFormsPanelChange,
  citationDisplayMode = 'inline',
  onCitationDisplayModeChange,
  tokenSaverMode = false,
  onTokenSaverModeChange,
  themeMode,
  onThemeModeChange,
  themeId,
  onThemeIdChange,
  churchTagline,
  onNotebooksChanged,
  onPinSecurityChanged,
  onClose,
}) => {
  const [tab, setTab] = useState<AdminTab>(initialTab);
  const [network, setNetwork] = useState<NetworkSummary | null>(null);
  const [cli, setCli] = useState<CliSettings | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [backups, setBackups] = useState<BackupItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState('');
  const [copiedKey, setCopiedKey] = useState('');

  // Editable engine & security options
  const [connectionMode, setConnectionMode] = useState<AiConnectionMode>('auto');
  const [provider, setProvider] = useState('claude');
  const [model, setModel] = useState('');
  const [apiProvider, setApiProvider] = useState('anthropic');
  const [apiModel, setApiModel] = useState('');
  const [apiBaseUrl, setApiBaseUrl] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [aiTestResult, setAiTestResult] = useState<AiTestResult | null>(null);
  const [testingAi, setTestingAi] = useState(false);

  const [maxConcurrent, setMaxConcurrent] = useState(2);
  const [customPublicUrl, setCustomPublicUrl] = useState('');
  const [cliFailover, setCliFailover] = useState(true);
  const [defaultDoubleVerify, setDefaultDoubleVerify] = useState(false);
  const [defaultChatShared, setDefaultChatShared] = useState(false);
  const [auditLogEnabled, setAuditLogEnabled] = useState(true);
  const [localAutoLogin, setLocalAutoLogin] = useState(true);
  const [keepTrayOnClose, setKeepTrayOnClose] = useState(false);

  // Engine v4.0 & Local ONNX Neural Pack state
  const [engineStatus, setEngineStatus] = useState<EngineStatus | null>(null);
  const [reindexJob, setReindexJob] = useState<{ id: string; progress: number; message: string; status: string } | null>(null);

  // Free AI Quick-Connect Hub (Free Gemini + 1-Click Local Ollama)
  const [freeAiTab, setFreeAiTab] = useState<'gemini' | 'ollama'>('gemini');
  const [quickGeminiKey, setQuickGeminiKey] = useState('');
  const [connectingGemini, setConnectingGemini] = useState(false);
  const [ollamaStatus, setOllamaStatus] = useState<OllamaStatus | null>(null);
  const [selectedOllamaModel, setSelectedOllamaModel] = useState('gemma3:4b');
  const [ollamaBusy, setOllamaBusy] = useState(false);

  // Opt-In Auto-Update state
  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResponse | null>(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [updateChannel, setUpdateChannel] = useState<'github' | 'custom'>('github');
  const [updateRepo, setUpdateRepo] = useState('');
  const [updateCustomUrl, setUpdateCustomUrl] = useState('');
  const [updateAutoCheck, setUpdateAutoCheck] = useState(true);
  const [updateRestarting, setUpdateRestarting] = useState(false);

  const [memberPin, setMemberPin] = useState('');
  const [adminPin, setAdminPin] = useState('');
  const [revokeOnPinChange, setRevokeOnPinChange] = useState(true);

  const [nbRules, setNbRules] = useState(activeNotebook?.system_rules || '');
  const [newNbName, setNewNbName] = useState('');
  const [newNbDesc, setNewNbDesc] = useState('');
  const [newNbRules, setNewNbRules] = useState('');
  const [busyAction, setBusyAction] = useState(false);
  const [deleteNbTarget, setDeleteNbTarget] = useState<Notebook | null>(null);
  const [cachedPdfCount, setCachedPdfCount] = useState(0);
  const [pdfSyncProgress, setPdfSyncProgress] = useState('');

  // v12.0 Domain 7: Watchtower, QR 1-Time Pairing, Device Sessions & Church Vault Emergency Kit
  const [watchtower, setWatchtower] = useState<WatchtowerStatus | null>(null);
  const [deviceSessions, setDeviceSessions] = useState<DeviceSessionInfo[]>([]);
  const [qrPairResult, setQrPairResult] = useState<{ code: string; qr_data_uri?: string; expires_in?: number } | null>(null);
  const [emergencyPassphrase, setEmergencyPassphrase] = useState('');
  const [emergencyBusy, setEmergencyBusy] = useState(false);
  const [emergencyExportRes, setEmergencyExportRes] = useState<{
    bundle_download_url?: string;
    recovery_card_html?: string;
    sha256?: string;
    recovery_key?: string;
  } | null>(null);
  const [showRecoveryCardModal, setShowRecoveryCardModal] = useState(false);
  const [copiedRecoveryKey, setCopiedRecoveryKey] = useState(false);
  const emergencyFileRef = React.useRef<HTMLInputElement>(null);
  const recoveryCardIframeRef = React.useRef<HTMLIFrameElement>(null);

  // Personal Profile state (device-local)
  const [userProfile, setUserProfile] = useState<UserProfile>(() => loadUserProfile());

  // Creator-only Feedback Inbox state
  const [creatorPinInput, setCreatorPinInput] = useState('');
  const [unlockedCreatorPin, setUnlockedCreatorPin] = useState('');
  const [feedbackInbox, setFeedbackInbox] = useState<FeedbackInboxResponse | null>(null);
  const [feedbackFilter, setFeedbackFilter] = useState<'' | FeedbackStatus>('');
  const [feedbackNotes, setFeedbackNotes] = useState<Record<number, string>>({});
  const [newCreatorPin, setNewCreatorPin] = useState('');
  const [relayUrl, setRelayUrl] = useState('');
  const [relayTokenOut, setRelayTokenOut] = useState('');
  const [creatorErr, setCreatorErr] = useState('');

  const handleUnlockCreatorInbox = async (pinToUse = creatorPinInput, filterVal = feedbackFilter) => {
    if (!pinToUse.trim()) return;
    setBusyAction(true);
    setCreatorErr('');
    try {
      const data = await api.listCreatorFeedback(pinToUse.trim(), filterVal);
      setUnlockedCreatorPin(pinToUse.trim());
      setFeedbackInbox(data);
      setRelayUrl(data.creator_relay_url || '');
      setRelayTokenOut(data.creator_relay_token_out || '');
      const notesMap: Record<number, string> = {};
      data.items.forEach((it) => {
        notesMap[it.id] = it.creator_note || '';
      });
      setFeedbackNotes(notesMap);
    } catch (err) {
      setCreatorErr(err instanceof Error ? err.message : '제작자 암호 확인 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleUpdateFeedbackItem = async (id: number, status?: FeedbackStatus, creator_note?: string) => {
    if (!unlockedCreatorPin) return;
    setBusyAction(true);
    try {
      await api.updateCreatorFeedback(id, unlockedCreatorPin, { status, creator_note });
      await handleUnlockCreatorInbox(unlockedCreatorPin, feedbackFilter);
      setMsg(`제보 #${id} 상태가 저장되었습니다.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '제보 수정 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const [confirmState, setConfirmState] = useState<{
    title: string;
    description: string;
    confirmLabel: string;
    tone: 'danger' | 'warning' | 'info';
    action: () => Promise<void>;
  } | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !deleteNbTarget && !confirmState && !updateRestarting) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [deleteNbTarget, confirmState, updateRestarting, onClose]);

  const handleDeleteFeedbackItem = async (id: number) => {
    if (!unlockedCreatorPin) return;
    setConfirmState({
      title: '제보 항목 삭제',
      description: `제보 #${id} 항목을 영구 삭제하시겠습니까?`,
      confirmLabel: '삭제',
      tone: 'danger',
      action: async () => {
        setBusyAction(true);
        try {
          await api.deleteCreatorFeedback(id, unlockedCreatorPin);
          await handleUnlockCreatorInbox(unlockedCreatorPin, feedbackFilter);
          setMsg(`제보 #${id} 삭제됨`);
        } catch (err) {
          setMsg(err instanceof Error ? err.message : '삭제 실패');
        } finally {
          setBusyAction(false);
        }
      },
    });
  };

  const handleSaveCreatorSettings = async () => {
    if (!unlockedCreatorPin) return;
    setBusyAction(true);
    setMsg('');
    try {
      await api.updateCreatorSettings(unlockedCreatorPin, {
        new_creator_pin: newCreatorPin.trim() || undefined,
        creator_relay_url: relayUrl,
        creator_relay_token_out: relayTokenOut,
      });
      const nextPin = newCreatorPin.trim() || unlockedCreatorPin;
      setNewCreatorPin('');
      setUnlockedCreatorPin(nextPin);
      await handleUnlockCreatorInbox(nextPin, feedbackFilter);
      setMsg('제작자 전용 암호 및 원격 제보 전달 설정이 저장되었습니다.');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '제작자 설정 저장 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleExportFeedbackJson = () => {
    if (!feedbackInbox) return;
    const blob = new Blob([JSON.stringify(feedbackInbox.items, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `LEXIA_제보내역_${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };

  useEffect(() => {
    void countCachedFormPdfs().then(setCachedPdfCount);
  }, []);

  // Poll Ollama 1-click installation/pull progress while running
  useEffect(() => {
    const st = ollamaStatus?.setup_state?.status;
    if (st !== 'installing' && st !== 'starting' && st !== 'pulling') return;
    const timer = window.setInterval(() => {
      void api
        .getOllamaStatus()
        .then((next) => {
          setOllamaStatus(next);
          if (next.setup_state.status === 'ready') {
            setMsg(next.setup_state.message || '로컬 무료 AI 준비가 완료되었습니다!');
            void api.getCliSettings().then(setCli).catch(() => {});
          } else if (next.setup_state.status === 'error' && next.setup_state.error) {
            setMsg(next.setup_state.error);
          }
        })
        .catch(() => {});
    }, 1200);
    return () => window.clearInterval(timer);
  }, [ollamaStatus?.setup_state?.status]);

  const handleQuickConnectGemini = async () => {
    const cleanKey = quickGeminiKey.trim();
    if (!cleanKey || connectingGemini) return;
    setConnectingGemini(true);
    setMsg('');
    try {
      const res = await api.quickConnectGemini({ api_key: cleanKey, model: 'gemini-2.5-flash', connection_mode: 'api' });
      setMsg(res.message);
      if (res.ok) {
        setQuickGeminiKey('');
        await loadAll();
      }
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '무료 Gemini 연결 중 오류가 발생했습니다.');
    } finally {
      setConnectingGemini(false);
    }
  };

  const handleSwitchToGeminiCli = async () => {
    if (!cli || busyAction) return;
    setBusyAction(true);
    setMsg('');
    try {
      await api.updateCliSettings({
        connection_mode: 'cli',
        provider: 'gemini',
        model: '',
        api_provider: apiProvider,
        api_model: apiModel,
        api_base_url: apiBaseUrl,
        max_concurrent: maxConcurrent,
        custom_public_url: customPublicUrl,
        cli_failover_enabled: cliFailover,
        default_double_verify: defaultDoubleVerify,
        default_chat_shared: defaultChatShared,
        audit_log_enabled: auditLogEnabled,
        local_auto_login: localAutoLogin,
        keep_tray_on_close: keepTrayOnClose,
      });
      await loadAll();
      setMsg('무료 구글 로그인 기반 Gemini CLI로 전환되었습니다!');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Gemini CLI 전환 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleOllamaSetup = async () => {
    if (ollamaBusy) return;
    setOllamaBusy(true);
    setMsg('');
    try {
      const res = await api.setupOllama(selectedOllamaModel);
      setOllamaStatus((prev) => (prev ? { ...prev, setup_state: res.setup_state } : prev));
      setMsg(`로컬 무료 AI(${selectedOllamaModel}) 자동 설치·다운로드를 시작했습니다.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '로컬 AI 자동 준비 실패');
    } finally {
      setOllamaBusy(false);
    }
  };

  const handleOllamaActivate = async (targetModel = selectedOllamaModel) => {
    if (ollamaBusy) return;
    setOllamaBusy(true);
    setMsg('');
    try {
      const res = await api.activateOllama(targetModel);
      setMsg(res.message);
      await loadAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '로컬 AI 연결 실패');
    } finally {
      setOllamaBusy(false);
    }
  };

  const handleSyncOfflineIndex = async () => {
    if (!activeNotebook) return;
    setBusyAction(true);
    setMsg('');
    try {
      const raw = await api.getOfflineBundle(activeNotebook.id);
      const syncedAt = new Date().toISOString();
      await saveOfflineBundle({ ...raw, synced_at: syncedAt });
      onOfflineSynced?.(syncedAt);
      setMsg(`오프라인 색인 저장 완료 (${raw.documents.length}개 문서, ${raw.chunks.length}개 조항, 서식 ${raw.forms.length}종)`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '오프라인 동기화 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleSyncAllOfflinePdfs = async () => {
    if (!forms.length) return;
    setBusyAction(true);
    setMsg('');
    let saved = 0;
    try {
      for (let i = 0; i < forms.length; i++) {
        const f = forms[i];
        setPdfSyncProgress(`${i + 1} / ${forms.length} 서식 PDF 저장 중...`);
        const res = await fetch(`/api/forms/${encodeURIComponent(f.id)}/download/pdf`, {
          credentials: 'include',
          headers: authHeaders(),
        });
        if (res.ok) {
          const blob = await res.blob();
          await cacheFormPdfBlob(f.id, blob, `${f.title}.pdf`);
          saved += 1;
        }
      }
      const total = await countCachedFormPdfs();
      setCachedPdfCount(total);
      setMsg(`서식 원본 PDF ${saved}종을 기기에 오프라인 저장했습니다. 이제 인터넷 없이도 열 수 있습니다.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '서식 PDF 오프라인 저장 중 오류');
    } finally {
      setPdfSyncProgress('');
      setBusyAction(false);
    }
  };

  const loadAll = async () => {
    setLoading(true);
    try {
      const nbId = activeNotebook?.id || 'mokpo-sarang-church';
      const [net, cliCfg, upd, engSt, ollamaSt] = await Promise.all([
        api.getNetwork(),
        api.getCliSettings(),
        api.checkUpdates(false).catch(() => null),
        api.getEngineStatus(nbId).catch(() => null),
        api.getOllamaStatus().catch(() => null),
      ]);
      setNetwork(net);
      setCli(cliCfg);
      if (engSt) setEngineStatus(engSt);
      if (ollamaSt) {
        setOllamaStatus(ollamaSt);
        const installedNames = ollamaSt.installed_models.map((m) => m.name);
        setSelectedOllamaModel((prev) =>
          installedNames.includes(prev) || installedNames.includes(`${prev}:latest`)
            ? prev
            : ollamaSt.installed_models[0]?.name || prev || ollamaSt.recommended_default || 'gemma3:4b'
        );
      }
      setConnectionMode(cliCfg.connection_mode || 'auto');
      setProvider(cliCfg.provider);
      setModel(cliCfg.model || '');
      setApiProvider(cliCfg.api_provider || 'anthropic');
      setApiModel(cliCfg.api_model || '');
      setApiBaseUrl(cliCfg.api_base_url || '');
      setApiKeyInput('');
      setMaxConcurrent(cliCfg.max_concurrent);
      setCustomPublicUrl(cliCfg.custom_public_url || '');
      setCliFailover(cliCfg.cli_failover_enabled);
      setDefaultDoubleVerify(cliCfg.default_double_verify);
      setDefaultChatShared(cliCfg.default_chat_shared);
      setAuditLogEnabled(cliCfg.audit_log_enabled);
      setLocalAutoLogin(cliCfg.local_auto_login ?? true);
      setKeepTrayOnClose(cliCfg.keep_tray_on_close ?? false);

      if (upd) {
        setUpdateInfo(upd);
        setUpdateChannel(upd.settings.channel);
        setUpdateRepo(upd.settings.github_repo);
        setUpdateCustomUrl(upd.settings.custom_url);
        setUpdateAutoCheck(upd.settings.auto_check);
      }

      if (isAdmin) {
        const [logs, bks, wt, devs] = await Promise.all([
          api.listAuditLogs().catch(() => [] as AuditLogItem[]),
          api.listBackups().catch(() => [] as BackupItem[]),
          api.getWatchtowerStatus().catch(() => null),
          api.listDeviceSessions().catch(() => ({ devices: [] as DeviceSessionInfo[] })),
        ]);
        setAuditLogs(logs);
        setBackups(bks);
        if (wt) setWatchtower(wt);
        setDeviceSessions(devs?.devices || []);
      }
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '설정을 불러오지 못했습니다.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const st = updateInfo?.progress?.status;
    if (st !== 'downloading' && st !== 'verifying') return;
    const timer = window.setInterval(() => {
      void api
        .getUpdateStatus()
        .then((res) => {
          setUpdateInfo((prev) => (prev ? { ...prev, progress: res.progress } : prev));
        })
        .catch(() => {});
    }, 700);
    return () => window.clearInterval(timer);
  }, [updateInfo?.progress?.status]);

  useEffect(() => {
    if (!updateRestarting || !updateInfo) return;
    const curVer = updateInfo.current_version;
    let sawOffline = false;
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      void fetch('/api/health', { cache: 'no-store' })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d?.status === 'ok' && d.version && (d.version !== curVer || sawOffline)) {
            window.location.reload();
          }
        })
        .catch(() => {
          sawOffline = true;
        });
      if (Date.now() - startedAt > 35000) {
        setMsg(
          '자동 재시작이 지연되고 있습니다. Windows 권한 확인(UAC) 창을 확인하시거나 프로그램을 다시 실행해 주세요. (DB는 자동 백업됨)'
        );
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [updateRestarting, updateInfo]);

  useEffect(() => {
    const nst = engineStatus?.neural?.install_state?.status;
    if (nst !== 'downloading' && nst !== 'indexing') return;
    const nbId = activeNotebook?.id || 'mokpo-sarang-church';
    const timer = window.setInterval(() => {
      void api
        .getEngineStatus(nbId)
        .then((st) => {
          setEngineStatus(st);
          if (st.neural.install_state.status === 'ready') {
            setMsg(st.neural.install_state.message || '로컬 신경망 고정밀 검색 팩 설치가 완료되었습니다.');
          } else if (st.neural.install_state.status === 'error') {
            setMsg(st.neural.install_state.error || '신경망 팩 설치 중 오류가 발생했습니다.');
          }
        })
        .catch(() => {});
    }, 1200);
    return () => window.clearInterval(timer);
  }, [engineStatus?.neural?.install_state?.status, activeNotebook?.id]);

  useEffect(() => {
    if (!reindexJob || reindexJob.status !== 'running') return;
    const nbId = activeNotebook?.id || 'mokpo-sarang-church';
    const timer = window.setInterval(() => {
      void api
        .getJob(reindexJob.id)
        .then((job) => {
          setReindexJob(job);
          if (job.status === 'done') {
            setMsg(job.message || '엔진 v4.0 정밀 재색인이 완료되었습니다.');
            void api.getEngineStatus(nbId).then(setEngineStatus).catch(() => {});
          } else if (job.status === 'error') {
            setMsg(job.error || job.message || '재색인 중 오류가 발생했습니다.');
          }
        })
        .catch(() => {});
    }, 800);
    return () => window.clearInterval(timer);
  }, [reindexJob?.id, reindexJob?.status, activeNotebook?.id]);

  useEffect(() => {
    void loadAll();
  }, []);

  useEffect(() => {
    setNbRules(activeNotebook?.system_rules || '');
  }, [activeNotebook]);

  const copyText = (key: string, text: string) => {
    void copyTextSafe(text).then((ok) => {
      if (ok) {
        setCopiedKey(key);
        setTimeout(() => setCopiedKey(''), 1800);
      } else {
        setMsg('복사 실패: 브라우저 클립보드 권한을 확인하거나 직접 선택해 복사해 주세요.');
      }
    });
  };

  const handleSaveSettings = async (
    clearKey = false,
    overrides?: { local_auto_login?: boolean; keep_tray_on_close?: boolean }
  ) => {
    setBusyAction(true);
    setMsg('');
    const nextLocalAuto = overrides?.local_auto_login ?? localAutoLogin;
    const nextKeepTray = overrides?.keep_tray_on_close ?? keepTrayOnClose;
    try {
      await api.updateCliSettings({
        connection_mode: connectionMode,
        provider,
        model,
        api_provider: apiProvider,
        api_model: apiModel,
        api_base_url: apiBaseUrl,
        api_key: !clearKey && apiKeyInput.trim() ? apiKeyInput.trim() : undefined,
        clear_api_key: clearKey,
        max_concurrent: maxConcurrent,
        custom_public_url: customPublicUrl,
        cli_failover_enabled: cliFailover,
        default_double_verify: defaultDoubleVerify,
        default_chat_shared: defaultChatShared,
        audit_log_enabled: auditLogEnabled,
        local_auto_login: nextLocalAuto,
        keep_tray_on_close: nextKeepTray,
      });
      setApiKeyInput('');
      await loadAll();
      setMsg(
        clearKey
          ? '선택된 API 키가 안전하게 삭제되었습니다.'
          : overrides?.keep_tray_on_close !== undefined
            ? nextKeepTray
              ? '창을 닫아도 백그라운드 서버가 유지되도록 설정되었습니다 (스마트폰 연결용).'
              : '창을 닫으면 일반 PC 프로그램처럼 깔끔하게 종료되도록 설정되었습니다.'
            : overrides?.local_auto_login !== undefined
              ? nextLocalAuto
                ? '내 PC 실행 시 PIN 없이 바로 열리도록 설정되었습니다 (외부 기기는 PIN 유지).'
                : '내 PC 실행 시에도 PIN 로그인을 요구하도록 설정되었습니다.'
              : 'AI 연결(CLI/API) 및 실행 환경 설정이 암호화 저장되었습니다.'
      );
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '저장 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleTestAiConnection = async (testMode: 'cli' | 'api') => {
    setTestingAi(true);
    setAiTestResult(null);
    try {
      const res = await api.testAiConnection({
        mode: testMode,
        provider: testMode === 'api' ? apiProvider : provider,
        api_key: testMode === 'api' && apiKeyInput.trim() ? apiKeyInput.trim() : undefined,
        model: testMode === 'api' ? apiModel || undefined : model || undefined,
        base_url: testMode === 'api' ? apiBaseUrl || undefined : undefined,
      });
      setAiTestResult(res);
    } catch (err) {
      setAiTestResult({
        ok: false,
        mode: testMode,
        provider: testMode === 'api' ? apiProvider : provider,
        model: '',
        latency_ms: 0,
        reply_preview: '',
        message: err instanceof Error ? err.message : '연결 테스트 오류',
      });
    } finally {
      setTestingAi(false);
    }
  };

  const handleReindexV4 = () => {
    if (!activeNotebook) return;
    setConfirmState({
      title: '전체 문서 검색 색인 재정리',
      description: '현재 노트북의 전체 문서를 최신 검색 방식으로 다시 정리하시겠습니까?',
      confirmLabel: '재정리 시작',
      tone: 'info',
      action: async () => {
        setBusyAction(true);
        setMsg('');
        try {
          const res = await api.reindexEngineV4(activeNotebook.id);
          setReindexJob({ id: res.job_id, progress: 5, message: '문서 검색 색인을 다시 정리하는 중...', status: 'running' });
        } catch (err) {
          setMsg(err instanceof Error ? err.message : '문서 재정리 시작 실패');
        } finally {
          setBusyAction(false);
        }
      },
    });
  };

  const handleInstallNeuralPack = () => {
    const nbId = activeNotebook?.id || 'mokpo-sarang-church';
    setConfirmState({
      title: '고급 의미 검색 설치',
      description: '고급 의미 검색 기능(약 380MB, 무료)을 이 PC에 설치하시겠습니까? 설치 후에는 오프라인에서도 동작합니다.',
      confirmLabel: '설치 시작',
      tone: 'info',
      action: async () => {
        setBusyAction(true);
        setMsg('');
        try {
          const res = await api.installNeuralPack(nbId, true);
          setEngineStatus((prev) => (prev ? { ...prev, neural: res.neural } : prev));
          setMsg('고급 의미 검색 기능을 내려받고 있습니다. 완료될 때까지 잠시만 기다려 주세요.');
        } catch (err) {
          setMsg(err instanceof Error ? err.message : '고급 검색 설치 시작 실패');
        } finally {
          setBusyAction(false);
        }
      },
    });
  };

  const handleRemoveNeuralPack = () => {
    const nbId = activeNotebook?.id || 'mokpo-sarang-church';
    setConfirmState({
      title: '고급 의미 검색 삭제',
      description: '설치된 고급 의미 검색 기능을 삭제하시겠습니까? 기본 한글 정밀 검색은 그대로 유지됩니다.',
      confirmLabel: '삭제',
      tone: 'warning',
      action: async () => {
        setBusyAction(true);
        setMsg('');
        try {
          const res = await api.removeNeuralPack(nbId);
          setEngineStatus((prev) => (prev ? { ...prev, neural: res.neural } : prev));
          setMsg('고급 의미 검색 기능이 삭제되었습니다.');
        } catch (err) {
          setMsg(err instanceof Error ? err.message : '고급 검색 삭제 실패');
        } finally {
          setBusyAction(false);
        }
      },
    });
  };

  const handleClearEngineCache = async () => {
    setBusyAction(true);
    setMsg('');
    try {
      const res = await api.clearEngineCache();
      setEngineStatus((prev) => (prev ? { ...prev, cache: res.cache } : prev));
      setMsg('임시 저장된 빠른 답변 캐시를 비웠습니다.');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '캐시 비우기 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleCheckUpdatesNow = async () => {
    setCheckingUpdate(true);
    setMsg('');
    try {
      const res = await api.checkUpdates(true);
      setUpdateInfo(res);
      if (res.update_available && res.latest) {
        setMsg(`새 버전 v${res.latest.version}이 확인되었습니다. 아래 변경 내역을 확인하고 원하실 때 업데이트하세요.`);
      } else if (res.offline) {
        setMsg(res.error || '현재 오프라인 상태입니다.');
      } else if (res.error) {
        setMsg(res.error);
      } else {
        setMsg(`현재 최신 버전(v${res.current_version})을 사용 중입니다.`);
      }
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '업데이트 확인 실패');
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleSaveUpdateSettings = async () => {
    setBusyAction(true);
    setMsg('');
    try {
      await api.saveUpdateSettings({
        channel: updateChannel,
        github_repo: updateRepo,
        custom_url: updateCustomUrl,
        auto_check: updateAutoCheck,
      });
      const res = await api.checkUpdates(true);
      setUpdateInfo(res);
      setMsg('업데이트 채널 설정이 저장되었습니다.');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '업데이트 설정 저장 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleStartUpdateDownload = async () => {
    setBusyAction(true);
    setMsg('');
    try {
      const res = await api.downloadUpdate();
      setUpdateInfo((prev) => (prev ? { ...prev, progress: res.progress } : prev));
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '업데이트 다운로드 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleUploadOfflinePatch = async (file: File) => {
    setBusyAction(true);
    setMsg('');
    try {
      const res = await api.uploadOfflinePatch(file);
      setUpdateInfo((prev) => (prev ? { ...prev, progress: res.progress } : prev));
      setMsg(`오프라인 업데이트 패키지(${res.version}) 검증 완료! [백업 후 적용·재시작]을 눌러 반영하세요.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '로컬 업데이트 파일 검증 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleApplyStagedUpdate = () => {
    setConfirmState({
      title: '업데이트 적용 · 재시작',
      description: '현재 DB를 자동 백업한 뒤 새 버전을 적용하고 프로그램을 재시작하시겠습니까?',
      confirmLabel: '적용 및 재시작',
      tone: 'info',
      action: async () => {
        setBusyAction(true);
        setMsg('');
        try {
          const res = await api.applyUpdate();
          setMsg(res.message);
          if (res.restarting) {
            setUpdateRestarting(true);
          }
        } catch (err) {
          setMsg(err instanceof Error ? err.message : '업데이트 적용 실패');
        } finally {
          setBusyAction(false);
        }
      },
    });
  };

  const [tsApprovalUrl, setTsApprovalUrl] = useState('');
  const [testingReach, setTestingReach] = useState(false);
  const [reachResult, setReachResult] = useState<NetworkReachability | null>(null);
  const [tunnelBusyKind, setTunnelBusyKind] = useState<'tailscale' | 'cloudflare' | ''>('');
  const [installingTs, setInstallingTs] = useState(false);
  const [tsFallbackPage, setTsFallbackPage] = useState('');
  const [savingMobileHost, setSavingMobileHost] = useState(false);

  const handleInstallTailscale = async () => {
    setInstallingTs(true);
    setMsg('');
    setTsFallbackPage('');
    try {
      const res = await api.installTailscale();
      setMsg(res.message);
      if (!res.ok && res.download_page) {
        setTsFallbackPage(res.download_page);
      }
      await loadAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Tailscale 설치 파일 다운로드에 실패했습니다.');
      setTsFallbackPage(network?.tailscale_download_page || 'https://tailscale.com/download/windows');
    } finally {
      setInstallingTs(false);
    }
  };

  const handleToggleMobileHost = async (patch: { windows_startup?: boolean; keep_tray_on_close?: boolean }) => {
    setSavingMobileHost(true);
    setMsg('');
    try {
      const res = await api.updateMobileHostSettings(patch);
      setMsg(res.message);
      setKeepTrayOnClose(res.keep_tray_on_close);
      setNetwork((prev) =>
        prev
          ? {
              ...prev,
              windows_startup: res.windows_startup,
              keep_tray_on_close: res.keep_tray_on_close,
            }
          : prev
      );
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '모바일 연결 설정 변경에 실패했습니다.');
    } finally {
      setSavingMobileHost(false);
    }
  };

  const handleTunnel = async (action: 'start' | 'stop', kind: 'tailscale' | 'cloudflare') => {
    setBusyAction(true);
    setTunnelBusyKind(kind);
    setMsg('');
    setTsApprovalUrl('');
    try {
      const res = action === 'start' ? await api.startTunnel(kind) : await api.stopTunnel(kind);
      setMsg(res.message);
      if (action === 'start' && 'approval_url' in res && typeof res.approval_url === 'string' && res.approval_url) {
        setTsApprovalUrl(res.approval_url);
      }
      await loadAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '외부 연결 제어 오류');
    } finally {
      setTunnelBusyKind('');
      setBusyAction(false);
    }
  };

  const handleSelectLanIp = async (ip: string) => {
    setBusyAction(true);
    setMsg('');
    setReachResult(null);
    try {
      const updated = isAdmin ? await api.setPreferredLanIp(ip) : await api.getNetwork(ip);
      setNetwork(updated);
      setMsg(`QR 접속 주소를 ${updated.lan_url} 기준으로 변경했습니다.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Wi-Fi 주소 변경 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleTestReachability = async () => {
    setTestingReach(true);
    setMsg('');
    try {
      const res = await api.testNetworkReachability();
      setReachResult(res);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '접속 점검 실패');
    } finally {
      setTestingReach(false);
    }
  };

  const handleSavePins = async () => {
    if (!memberPin && !adminPin) return;
    setBusyAction(true);
    setMsg('');
    try {
      const res = await api.updatePins(memberPin || undefined, adminPin || undefined, revokeOnPinChange);
      setMemberPin('');
      setAdminPin('');
      onPinSecurityChanged?.(res.is_default_pin);
      await loadAll();
      setMsg(
        revokeOnPinChange
          ? 'PIN/비밀번호가 변경되었고 다른 기기의 기존 세션이 안전하게 로그아웃되었습니다.'
          : 'PIN/비밀번호가 변경되었습니다.'
      );
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'PIN 변경 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleRevokeAll = () => {
    setConfirmState({
      title: '외부 기기 세션 강제 종료',
      description: '현재 기기를 제외한 모든 스마트폰/PC의 로그인 세션을 즉시 종료하시겠습니까?',
      confirmLabel: '모두 종료',
      tone: 'warning',
      action: async () => {
        setBusyAction(true);
        setMsg('');
        try {
          await api.revokeAllSessions();
          await loadAll();
          setMsg('모든 외부 기기 세션이 강제 로그아웃되었습니다.');
        } catch (err) {
          setMsg(err instanceof Error ? err.message : '세션 정리 실패');
        } finally {
          setBusyAction(false);
        }
      },
    });
  };

  const handleCreateBackup = async () => {
    setBusyAction(true);
    setMsg('');
    try {
      const bk = await api.createBackup();
      await loadAll();
      setMsg(`새 DB 백업이 생성되었습니다: ${bk.name}`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '백업 생성 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleRestoreBackup = (name: string) => {
    setConfirmState({
      title: '데이터베이스 백업 복원',
      description: `"${name}" 백업으로 DB를 복원하시겠습니까? 복원 직전 현재 상태도 자동으로 안전 백업됩니다.`,
      confirmLabel: '복원 실행',
      tone: 'warning',
      action: async () => {
        setBusyAction(true);
        setMsg('');
        try {
          const res = await api.restoreBackup(name);
          onNotebooksChanged();
          await loadAll();
          setMsg(`복원 완료 (${res.restored}). 안전 백업: ${res.safety_backup}`);
        } catch (err) {
          setMsg(err instanceof Error ? err.message : '복원 실패');
        } finally {
          setBusyAction(false);
        }
      },
    });
  };

  const handleSaveNotebookRules = async () => {
    if (!activeNotebook) return;
    setBusyAction(true);
    setMsg('');
    try {
      await api.updateNotebook(activeNotebook.id, { system_rules: nbRules });
      onNotebooksChanged();
      setMsg('노트북 전용 답변 규칙이 저장되었습니다.');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '규칙 저장 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleCreateNotebook = async () => {
    if (!newNbName.trim()) return;
    setBusyAction(true);
    setMsg('');
    try {
      const created = await api.createNotebook(newNbName.trim(), newNbDesc.trim(), newNbRules.trim());
      setNewNbName('');
      setNewNbDesc('');
      setNewNbRules('');
      onNotebooksChanged(created.id);
      setMsg(`새 전용 노트북 "${created.name}"이 생성되었습니다.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '노트북 생성 실패');
    } finally {
      setBusyAction(false);
    }
  };

  const handleConfirmDeleteNotebook = async (adminPin: string) => {
    if (!deleteNbTarget) return;
    await api.deleteNotebook(deleteNbTarget.id, adminPin);
    onNotebooksChanged();
    await loadAll();
    setMsg(`"${deleteNbTarget.name}" 노트북을 삭제했습니다.`);
  };

  useEffect(() => {
    if (!showRecoveryCardModal) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopImmediatePropagation();
        setShowRecoveryCardModal(false);
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [showRecoveryCardModal]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={() => {
        if (!deleteNbTarget && !confirmState && !updateRestarting) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="LEXIA 설정"
        data-modal="settings"
        className="modal-enter flex h-[min(86dvh,780px)] w-full max-w-[960px] flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated text-lx-ink shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Fixed Clean Modal Header */}
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-lx-border bg-lx-surface px-5 py-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <LexiaLogo variant="header" />
            <span className="h-3.5 w-px bg-lx-border-strong" aria-hidden="true" />
            <h3 className="truncate text-[14.5px] font-bold tracking-[-0.02em] text-lx-ink">
              설정
            </h3>
            <span className="shrink-0 rounded bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
              v{updateInfo?.current_version || '12.1.0'}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            title="설정 창 닫기"
            className="lx-focus-ring rounded-lg p-1.5 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Mobile Compact Horizontal Category Strip */}
        <div className="scroll-fade-r flex shrink-0 items-center gap-1 overflow-x-auto border-b border-lx-border bg-lx-rail px-3 py-2 sm:hidden">
          {(
            [
              { id: 'cli' as AdminTab, label: '화면 · AI', Icon: Terminal },
              { id: 'profile' as AdminTab, label: '내 정보', Icon: UserCheck },
              { id: 'connect' as AdminTab, label: '연결', Icon: QrCode },
              ...(isAdmin
                ? [
                    { id: 'security' as AdminTab, label: '보안', Icon: Shield },
                    { id: 'notebooks' as AdminTab, label: '노트북', Icon: Database },
                    { id: 'feedback' as AdminTab, label: '제보함', Icon: Inbox },
                  ]
                : []),
              { id: 'updates' as AdminTab, label: '업데이트', Icon: ArrowUpCircle },
            ]
          ).map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`lx-focus-ring chip-nowrap inline-flex shrink-0 items-center gap-1 rounded-lg px-2.5 py-1.5 text-[12px] font-semibold transition ${
                tab === id
                  ? 'bg-lx-elevated text-lx-ink shadow-[var(--lx-shadow-xs)] ring-1 ring-lx-accent-border'
                  : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
              }`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" />
              <span>{label}</span>
              {id === 'updates' && updateInfo?.update_available && (
                <span className="h-1.5 w-1.5 rounded-full bg-lx-accent" aria-hidden="true" />
              )}
            </button>
          ))}
        </div>

        {/* Categorized Desktop Left Sidebar + Content Area */}
        <div className="flex min-h-0 flex-1 flex-col sm:flex-row">
          <aside
            data-role="settings-tabs"
            aria-label="설정 카테고리"
            className="hidden w-[212px] shrink-0 flex-col gap-4 overflow-y-auto border-r border-lx-border bg-lx-rail p-3 sm:flex"
          >
            {(
              [
                {
                  group: '일반',
                  items: [
                    { id: 'cli' as AdminTab, label: '화면 · AI', Icon: Terminal },
                    { id: 'profile' as AdminTab, label: '내 정보', Icon: UserCheck },
                  ],
                },
                {
                  group: '연결',
                  items: [
                    { id: 'connect' as AdminTab, label: '모바일 연결', Icon: QrCode },
                  ],
                },
                ...(isAdmin
                  ? [
                      {
                        group: '관리',
                        items: [
                          { id: 'security' as AdminTab, label: '보안', Icon: Shield },
                          { id: 'notebooks' as AdminTab, label: '노트북 · 백업', Icon: Database },
                          { id: 'feedback' as AdminTab, label: '제보함', Icon: Inbox },
                        ],
                      },
                    ]
                  : []),
                {
                  group: '정보',
                  items: [
                    { id: 'updates' as AdminTab, label: '업데이트', Icon: ArrowUpCircle },
                  ],
                },
              ]
            ).map(({ group, items }) => (
              <div key={group} className="space-y-1">
                <div className="px-2.5 pb-0.5 text-[11.5px] font-semibold text-lx-muted">
                  {group}
                </div>
                {items.map(({ id, label, Icon }) => {
                  const active = tab === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setTab(id)}
                      className={`lx-focus-ring flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] transition ${
                        active
                          ? 'bg-lx-elevated font-semibold text-lx-ink shadow-[var(--lx-shadow-xs)] ring-1 ring-lx-accent-border'
                          : 'font-medium text-lx-ink-2 hover:bg-lx-hover hover:text-lx-ink'
                      }`}
                    >
                      <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-lx-accent' : 'text-lx-muted'}`} />
                      <span className="truncate">{label}</span>
                      {id === 'updates' && updateInfo?.update_available && (
                        <span className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full bg-lx-accent" aria-hidden="true" />
                      )}
                    </button>
                  );
                })}
              </div>
            ))}
          </aside>

          {/* Fixed-Height Scrollable Body with Persistent Right Scrollbar */}
          <div className="settings-scroll min-h-0 min-w-0 flex-1 overflow-y-scroll bg-lx-surface px-5 py-4 sm:px-6 sm:py-5">
          {msg && (() => {
            const isErrMsg = /(실패|오류|불가|없습니다|못했|error|fail)/i.test(msg);
            return (
              <div
                className={`mb-4 flex items-start justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs font-medium ${
                  isErrMsg
                    ? 'border-lx-danger-ink/30 bg-lx-danger-bg text-lx-danger-ink'
                    : 'border-lx-accent-border bg-lx-accent/[0.06] text-lx-ink'
                }`}
              >
                <span className="min-w-0 flex-1">{msg}</span>
                <button type="button" onClick={() => setMsg('')} aria-label="알림 닫기" className="shrink-0 opacity-70 hover:opacity-100">
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            );
          })()}

          {loading ? (
            <div className="space-y-3 py-6" aria-label="설정 불러오는 중">
              <LxSkeleton className="h-14 w-full rounded-xl" />
              <LxSkeleton className="h-32 w-full rounded-xl" />
              <LxSkeleton className="h-24 w-full rounded-xl" />
            </div>
          ) : tab === 'connect' && network ? (
            <div className="space-y-4">
              {/* Clear Connection Mode Banner + Live Reachability Self-Check */}
              <div
                className={`flex flex-wrap items-center justify-between gap-2.5 rounded-xl border px-4 py-3 ${
                  network.has_public_https
                    ? 'border-emerald-200 bg-emerald-50/70'
                    : 'border-lx-accent-border bg-lx-accent/[0.05]'
                }`}
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`chip-nowrap inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11.5px] font-bold ${
                        network.has_public_https
                          ? 'bg-emerald-700 text-white'
                          : 'bg-lx-accent text-lx-accent-ink'
                      }`}
                    >
                      {network.has_public_https ? <Globe className="h-3 w-3" /> : <Wifi className="h-3 w-3" />}
                      <span>
                        {network.has_public_https ? '어디서나 접속 가능 (보안 HTTPS)' : '같은 Wi-Fi 내부망 연결 모드'}
                      </span>
                    </span>
                    {reachResult && (
                      <span
                        className={`chip-nowrap inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${
                          reachResult.ok ? 'bg-emerald-100 text-emerald-900' : 'bg-red-100 text-red-800'
                        }`}
                      >
                        {reachResult.ok ? <CheckCircle2 className="h-3 w-3" /> : <AlertCircle className="h-3 w-3" />}
                        <span>
                          {reachResult.public
                            ? reachResult.public.ok
                              ? `외부 HTTPS 응답 정상 (${reachResult.public.latency_ms}ms)`
                              : `외부 주소 응답 확인 필요`
                            : reachResult.lan.ok
                              ? `내부 Wi-Fi 응답 정상 (${reachResult.lan.latency_ms}ms)`
                              : `내부 Wi-Fi 응답 확인 필요`}
                        </span>
                      </span>
                    )}
                  </div>
                  <p className="text-[11.5px] leading-relaxed text-lx-ink-2">
                    {network.has_public_https
                      ? '교회 Wi-Fi, 집, 밖에서 5G/LTE 어디서나 스마트폰 기본 카메라로 왼쪽 QR 한 번만 찍으면 바로 열립니다.'
                      : '이 PC와 같은 교회 Wi-Fi에 연결된 폰에서 바로 열립니다. 교회 밖(5G·집)에서도 열려면 아래에서 외부 접속을 켜 주세요.'}
                  </p>
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={testingReach}
                    onClick={() => void handleTestReachability()}
                    className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.12] bg-white px-2.5 py-1.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-50"
                  >
                    {testingReach ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5 text-lx-accent" />}
                    <span>접속 점검</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void loadAll()}
                    title="네트워크 주소 새로고침"
                    className="rounded-lg border border-black/[0.12] bg-white p-1.5 text-lx-ink-2 hover:bg-lx-hover"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              {/* 2 Clean High-Contrast ISO-Standard QRs (Zero dead 100.x.x.x VPN IP!) */}
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                {/* QR 1: Primary Direct Open QR */}
                <div className="flex flex-col justify-between rounded-xl border border-black/[0.08] bg-white p-4">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-lx-accent">
                        {network.has_public_https ? (
                          <Globe className="h-4 w-4 shrink-0" />
                        ) : (
                          <Wifi className="h-4 w-4 shrink-0" />
                        )}
                        <span>
                          {network.has_public_https
                            ? '어디서나 바로 접속 QR (대표)'
                            : '같은 Wi-Fi 바로 접속 QR (대표)'}
                        </span>
                      </div>
                      <span className="chip-nowrap rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                        기본 카메라 스캔
                      </span>
                    </div>

                    <div className="mt-3 flex justify-center">
                      <div
                        className="rounded-xl border border-black/[0.08] p-2 shadow-xs"
                        style={{ backgroundColor: '#ffffff' }}
                      >
                        <img
                          src={network.primary_external_qr}
                          alt="외부 접속 QR"
                          className="h-40 w-40 object-contain"
                        />
                      </div>
                    </div>

                    <div className="mt-3 flex items-center gap-1.5 rounded-lg bg-lx-subtle px-2.5 py-1.5">
                      <code className="min-w-0 flex-1 truncate text-[11.5px] font-medium text-lx-ink">
                        {network.primary_external_url}
                      </code>
                      <button
                        type="button"
                        onClick={() => copyText('ext', network.primary_external_url)}
                        title="접속 주소 복사"
                        className="shrink-0 rounded p-1 text-lx-muted hover:bg-black/[0.06]"
                      >
                        {copiedKey === 'ext' ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                      </button>
                    </div>

                    {/* Multi-LAN Adapter Switcher when PC has 2+ physical NICs */}
                    {!network.has_public_https && (network.lan_options?.length || 0) > 1 && (
                      <div className="mt-2.5 space-y-1.5 rounded-lg border border-black/[0.06] bg-lx-surface p-2.5">
                        <p className="text-[11.5px] font-semibold text-lx-ink-2">
                          이 PC에 네트워크가 {network.lan_options?.length}개 있습니다 (안 열리면 다른 주소 선택)
                        </p>
                        <div className="flex flex-wrap gap-1">
                          {(network.lan_options || []).map((opt) => (
                            <button
                              key={opt.ip}
                              type="button"
                              disabled={busyAction}
                              onClick={() => void handleSelectLanIp(opt.ip)}
                              className={`chip-nowrap rounded-md px-2 py-1 text-[11.5px] font-semibold transition ${
                                opt.selected
                                  ? 'bg-lx-ink text-lx-surface'
                                  : 'border border-black/[0.1] bg-white text-lx-ink-2 hover:bg-black/[0.04]'
                              }`}
                            >
                              {opt.label} ({opt.ip})
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  <p className="mt-2.5 text-[11.5px] leading-relaxed text-lx-muted">
                    {network.has_public_https ? (
                      <>
                        아이폰 Safari에서 연 뒤 <strong>공유 → 홈 화면에 추가</strong>를 누르면 앱처럼 바로 실행됩니다.
                      </>
                    ) : (
                      <>
                        폰과 PC가 <strong>같은 교회 Wi-Fi</strong>에 연결된 상태에서 카메라로 스캔하면 즉시 열립니다.
                      </>
                    )}
                  </p>
                </div>

                {/* QR 2: Universal Camera-Safe Smart Connect & Android APK Card */}
                <div className="flex flex-col justify-between rounded-xl border border-emerald-200 bg-emerald-50/40 p-4">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-900">
                        <Smartphone className="h-4 w-4 shrink-0" />
                        <span>안드로이드 앱 설치 · 1스캔 자동 연결</span>
                      </div>
                      <span className="chip-nowrap rounded bg-emerald-100 px-1.5 py-0.5 text-[11.5px] font-semibold text-emerald-900">
                        오프라인 내장
                      </span>
                    </div>

                    <div className="mt-3 flex justify-center">
                      <div
                        className="rounded-xl border border-emerald-200 p-2 shadow-xs"
                        style={{ backgroundColor: '#ffffff' }}
                      >
                        <img
                          src={network.smart_connect_qr || network.apk_connect_qr || network.primary_external_qr}
                          alt="APK 자동 연결 QR"
                          className="h-40 w-40 object-contain"
                        />
                      </div>
                    </div>

                    <p className="mt-2.5 text-[11.5px] leading-relaxed text-emerald-900">
                      기본 카메라로 찍으면 전용 연결 페이지가 열려 <strong>APK 설치(919쪽 오프라인 내장)</strong>와 <strong>앱 자동 연결</strong>을 버튼 한 번으로 끝낼 수 있습니다.
                    </p>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {network.apk_available && (
                      <a
                        href="/downloads/mokpo-sarang-qa.apk"
                        className="chip-nowrap inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
                      >
                        <Download className="h-3.5 w-3.5" />
                        <span>APK 파일 직접 받기</span>
                      </a>
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        copyText('smart_conn', network.smart_connect_url || network.primary_external_url)
                      }
                      className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-emerald-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-emerald-900 hover:bg-emerald-50"
                    >
                      {copiedKey === 'smart_conn' ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                      <span>연결 링크 복사</span>
                    </button>
                  </div>
                </div>
              </div>

              {/* 1-Click External HTTPS Controls (Easiest 2 Ways for Church Admin) */}
              {isAdmin && (
                <div className="space-y-2.5 rounded-xl border border-black/[0.08] bg-white p-4">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <h4 className="text-xs font-semibold text-lx-ink">
                        밖에서도(5G · 집) 접속 열기 — 가장 쉬운 2가지 방법
                      </h4>
                      <p className="mt-0.5 text-[11.5px] text-lx-muted">
                        외부 보안 주소(HTTPS)를 켜면 위 QR 코드가 즉시 외부 접속 주소로 바뀌고 아이폰 오프라인 저장도 활성화됩니다.
                      </p>
                    </div>
                  </div>

                  {/* Method 1: Zero-login instant Cloudflare HTTPS */}
                  <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-black/[0.07] bg-lx-surface p-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="chip-nowrap rounded bg-lx-accent px-1.5 py-0.5 text-[11.5px] font-bold text-lx-accent-ink">
                          가장 쉬움 · 로그인 불필요
                        </span>
                        <p className="text-xs font-semibold text-lx-ink">
                          즉시 외부 주소 켜기 (Cloudflare 무료 HTTPS)
                        </p>
                      </div>
                      <p className="mt-0.5 truncate text-[11.5px] text-lx-muted">
                        {network.cloudflare.active
                          ? `활성 중: ${network.cloudflare.url}`
                          : '계정 없이 버튼 1번으로 5초 만에 외부 접속 QR 생성 (PC 재시작 시 새 주소 발급)'}
                      </p>
                    </div>
                    <div className="flex shrink-0 gap-1.5">
                      {!network.cloudflare.active ? (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void handleTunnel('start', 'cloudflare')}
                          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-50"
                        >
                          {tunnelBusyKind === 'cloudflare' && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                          <span>{tunnelBusyKind === 'cloudflare' ? '주소 여는 중...' : '바로 켜기'}</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void handleTunnel('stop', 'cloudflare')}
                          className="chip-nowrap rounded-lg border border-black/[0.12] bg-white px-3 py-1.5 text-xs font-semibold text-lx-ink"
                        >
                          끄기
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Method 2: Permanent fixed HTTPS domain via Tailscale Funnel */}
                  <div className="space-y-2 rounded-xl border border-black/[0.07] bg-lx-surface p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="chip-nowrap rounded bg-lx-ink px-1.5 py-0.5 text-[11.5px] font-bold text-lx-surface">
                            평생 고정 주소
                          </span>
                          <p className="text-xs font-semibold text-lx-ink">
                            Tailscale 고정 HTTPS {network.tailscale.funnel_active ? '(켜짐)' : '(꺼짐)'}
                          </p>
                        </div>
                        <p className="mt-0.5 truncate text-[11.5px] text-lx-muted">
                          {network.tailscale.installed
                            ? network.tailscale.suggested_funnel_url || 'Tailscale 로그인 후 평생 바뀌지 않는 고정 주소 사용'
                            : 'Tailscale 미설치 — 아래 버튼으로 공식 설치 파일을 바로 내려받아 설치할 수 있습니다'}
                        </p>
                      </div>
                      {network.tailscale.installed ? (
                        <div className="flex shrink-0 gap-1.5">
                          <button
                            type="button"
                            disabled={busyAction}
                            onClick={() => void handleTunnel('start', 'tailscale')}
                            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3 py-1.5 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-50"
                          >
                            {tunnelBusyKind === 'tailscale' && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                            <span>{network.tailscale.funnel_active ? '다시 적용' : '고정 주소 켜기'}</span>
                          </button>
                          {network.tailscale.funnel_active && (
                            <button
                              type="button"
                              disabled={busyAction}
                              onClick={() => void handleTunnel('stop', 'tailscale')}
                              className="chip-nowrap rounded-lg border border-black/[0.12] bg-white px-3 py-1.5 text-xs font-semibold text-lx-ink"
                            >
                              끄기
                            </button>
                          )}
                        </div>
                      ) : (
                        <div className="flex shrink-0 flex-wrap gap-1.5">
                          <button
                            type="button"
                            disabled={installingTs || busyAction}
                            onClick={() => void handleInstallTailscale()}
                            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3 py-1.5 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-50"
                          >
                            {installingTs ? (
                              <span className="h-2 w-2 rounded-full bg-current opacity-75" />
                            ) : (
                              <Download className="h-3.5 w-3.5" />
                            )}
                            <span>{installingTs ? '설치 파일 받는 중...' : 'Tailscale 다운로드 · 설치'}</span>
                          </button>
                          <button
                            type="button"
                            disabled={installingTs || busyAction}
                            onClick={() => void loadAll()}
                            className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.12] bg-white px-2.5 py-1.5 text-xs font-semibold text-lx-ink-2 hover:bg-black/[0.04]"
                          >
                            <RefreshCw className="h-3 w-3" />
                            <span>설치 확인</span>
                          </button>
                        </div>
                      )}
                    </div>

                    {tsFallbackPage && !network.tailscale.installed && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-black/[0.1] bg-white px-3 py-2 text-[11.5px] text-lx-ink-2">
                        <span>직접 다운로드가 차단된 경우 공식 홈페이지에서 설치 파일을 받으실 수 있습니다.</span>
                        <a
                          href={tsFallbackPage}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-lx-ink px-2.5 py-1 font-semibold text-lx-surface hover:opacity-90"
                        >
                          <span>공식 다운로드 열기</span>
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                    )}

                    {tsApprovalUrl && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-950">
                        <span>처음 1회만 Tailscale 페이지에서 허용 버튼을 눌러 주시면 바로 켜집니다.</span>
                        <a
                          href={tsApprovalUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="chip-nowrap inline-flex items-center gap-1 rounded-md bg-amber-700 px-2.5 py-1 font-semibold text-white hover:bg-amber-800"
                        >
                          <span>허용 페이지 열기</span>
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* PC Background Host Settings for Always-On Mobile Access (replaces needing installer checkbox!) */}
              {isAdmin && (
                <div className="space-y-3 rounded-xl border border-black/[0.08] bg-white p-4">
                  <div>
                    <h4 className="text-xs font-semibold text-lx-ink">
                      PC 상시 모바일 연결 설정 (설치 시 체크 안 했어도 여기서 언제든 켜고 끌 수 있음)
                    </h4>
                    <p className="mt-0.5 text-[11.5px] text-lx-muted">
                      <strong>개인 PC</strong>는 둘 다 끄고(기본값) 필요할 때만 실행하시는 편이 가볍습니다.{' '}
                      <strong>교회 사무실 공용 PC</strong>처럼 스마트폰에서 언제든 접속해야 하는 PC만 켜 두세요.
                    </p>
                  </div>

                  {network.windows_startup?.supported && (
                    <label className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-black/[0.07] bg-lx-surface px-3.5 py-2.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-xs font-semibold text-lx-ink">
                            Windows 시작 시 백그라운드 자동 실행
                          </span>
                          <span className="chip-nowrap rounded-full bg-black/[0.06] px-2 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                            {network.windows_startup.enabled ? '자동 실행 켜짐' : '미사용 (개인 PC 권장)'}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11.5px] text-lx-muted">
                          PC 전원을 켜면 앱 창 없이 백그라운드 서버만 조용히 시작되어 스마트폰이 즉시 연결됩니다.
                        </p>
                      </div>
                      <input
                        type="checkbox"
                        checked={Boolean(network.windows_startup.enabled)}
                        disabled={savingMobileHost}
                        onChange={(e) => void handleToggleMobileHost({ windows_startup: e.target.checked })}
                        className="h-4 w-4 shrink-0 accent-[#0f4c81]"
                      />
                    </label>
                  )}

                  <label className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-black/[0.07] bg-lx-surface px-3.5 py-2.5">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-semibold text-lx-ink">
                          창을 닫아도(×) 백그라운드 서버 유지
                        </span>
                        <span className="chip-nowrap rounded-full bg-black/[0.06] px-2 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                          {keepTrayOnClose ? '트레이 유지 중' : '완전 종료 모드 (개인 PC 권장)'}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[11.5px] text-lx-muted">
                        켜면 프로그램 창을 닫아도 우측 하단 트레이에서 서버가 살아 있어 스마트폰 접속이 끊기지 않습니다.
                      </p>
                    </div>
                    <input
                      type="checkbox"
                      checked={keepTrayOnClose}
                      disabled={savingMobileHost}
                      onChange={(e) => void handleToggleMobileHost({ keep_tray_on_close: e.target.checked })}
                      className="h-4 w-4 shrink-0 accent-[#0f4c81]"
                    />
                  </label>
                </div>
              )}

              {/* Offline PWA Storage Card (iPhone / iPad / Browser) */}
              <div className="rounded-xl border border-black/[0.08] bg-white p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-lx-ink">
                    <WifiOff className="h-4 w-4 shrink-0 text-lx-accent" />
                    <span>기기 오프라인 저장 (아이폰 PWA · 브라우저)</span>
                  </div>
                  <span className="chip-nowrap rounded-full bg-black/[0.05] px-2 py-0.5 text-[11.5px] font-medium text-lx-muted">
                    {offlineSyncedAt ? '색인 동기화됨' : '대기 중'} · 서식 PDF {cachedPdfCount}건
                  </span>
                </div>
                <p className="text-[11.5px] leading-relaxed text-lx-muted">
                  아이폰 Safari에서 <Share className="inline h-3 w-3 align-text-bottom text-lx-accent" /> <strong>공유 → 홈 화면에 추가</strong> 후 아래 버튼으로 저장해 두면 비행기 모드·PC 꺼짐 상태에서도 919쪽 검색과 서식 PDF 열람이 가능합니다.
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={busyAction || !activeNotebook}
                    onClick={() => void handleSyncOfflineIndex()}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-45"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    <span>원문 색인 지금 동기화</span>
                  </button>
                  {forms.length > 0 && (
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() => void handleSyncAllOfflinePdfs()}
                      className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-black/[0.12] bg-white px-3 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-45"
                    >
                      <HardDrive className="h-3.5 w-3.5 text-lx-accent" />
                      <span>{pdfSyncProgress || `서식 PDF ${forms.length}종 오프라인 저장`}</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Subtle Secondary Addresses (Local Wi-Fi when HTTPS active, & Tailscale-app-only private IP) */}
              {(network.has_public_https || network.tailscale_url) && (
                <div className="rounded-xl border border-black/[0.06] bg-lx-subtle px-3.5 py-2.5 space-y-1.5 text-[11.5px] text-lx-muted">
                  {network.has_public_https && (
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate">
                        같은 Wi-Fi 직접 주소: <code className="text-lx-ink">{network.lan_url}</code>
                      </span>
                      <button
                        type="button"
                        onClick={() => copyText('lan_sub', network.lan_url)}
                        className="chip-nowrap rounded px-2 py-0.5 text-[11.5px] font-semibold text-lx-ink-2 hover:bg-black/[0.06]"
                      >
                        {copiedKey === 'lan_sub' ? '복사됨' : '복사'}
                      </button>
                    </div>
                  )}
                  {network.tailscale_url && (
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate">
                        Tailscale 앱 설치 기기 전용 IP: <code className="text-lx-ink">{network.tailscale_url}</code>
                      </span>
                      <button
                        type="button"
                        onClick={() => copyText('ts_sub', network.tailscale_url)}
                        className="chip-nowrap rounded px-2 py-0.5 text-[11.5px] font-semibold text-lx-ink-2 hover:bg-black/[0.06]"
                      >
                        {copiedKey === 'ts_sub' ? '복사됨' : '복사'}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : tab === 'profile' ? (
            <AdminProfileTab
              userProfile={userProfile}
              setUserProfile={setUserProfile}
              onSavedMessage={setMsg}
            />
          ) : tab === 'feedback' ? (
            <AdminFeedbackTab
              feedbackInbox={feedbackInbox}
              creatorPinInput={creatorPinInput}
              setCreatorPinInput={setCreatorPinInput}
              creatorErr={creatorErr}
              setCreatorErr={setCreatorErr}
              busyAction={busyAction}
              unlockedCreatorPin={unlockedCreatorPin}
              feedbackFilter={feedbackFilter}
              setFeedbackFilter={setFeedbackFilter}
              feedbackNotes={feedbackNotes}
              setFeedbackNotes={setFeedbackNotes}
              newCreatorPin={newCreatorPin}
              setNewCreatorPin={setNewCreatorPin}
              relayUrl={relayUrl}
              setRelayUrl={setRelayUrl}
              relayTokenOut={relayTokenOut}
              setRelayTokenOut={setRelayTokenOut}
              copiedKey={copiedKey}
              copyText={copyText}
              handleUnlockCreatorInbox={handleUnlockCreatorInbox}
              handleExportFeedbackJson={handleExportFeedbackJson}
              handleUpdateFeedbackItem={handleUpdateFeedbackItem}
              handleDeleteFeedbackItem={handleDeleteFeedbackItem}
              handleSaveCreatorSettings={handleSaveCreatorSettings}
            />
          ) : tab === 'cli' && cli ? (
            <div className="space-y-4">
              {/* Display Layout & Theme Options (Available for all users) */}
              <div className="space-y-3 rounded-xl border border-black/[0.08] bg-white p-4">
                <div className="space-y-2.5 border-b border-black/[0.06] pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="text-xs font-semibold text-lx-ink">테마</p>
                      <p className="text-[11.5px] text-lx-muted">
                        라이트 · 다크 · 양피지 · 고대비
                      </p>
                    </div>
                    <div className="inline-flex rounded-lg bg-lx-subtle p-0.5">
                      {(
                        [
                          { id: 'light', label: '라이트', Icon: Sun },
                          { id: 'dark', label: '다크', Icon: Moon },
                          { id: 'system', label: '시스템', Icon: Monitor },
                        ] as const
                      ).map(({ id, label, Icon }) => (
                        <button
                          key={id}
                          type="button"
                          onClick={() => onThemeModeChange(id)}
                          className={`lx-focus-ring chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                            themeMode === id
                              ? 'bg-lx-elevated text-lx-ink shadow-2xs ring-1 ring-lx-border'
                              : 'text-lx-muted hover:text-lx-ink'
                          }`}
                        >
                          <Icon className="h-3 w-3" />
                          <span>{label}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                  {themeId && onThemeIdChange && (
                    <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
                      {(
                        [
                          { id: 'ivory', label: '라이트' },
                          { id: 'midnight', label: '다크' },
                          { id: 'parchment', label: '양피지' },
                          { id: 'high-contrast', label: '고대비' },
                        ] as const
                      ).map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          title={THEME_META[opt.id].desc}
                          onClick={() => onThemeIdChange(opt.id)}
                          className={`lx-focus-ring rounded-lg border px-2.5 py-1.5 text-[11.5px] font-semibold transition ${
                            themeId === opt.id
                              ? 'border-lx-accent-border bg-lx-accent-soft text-lx-ink'
                              : 'border-lx-border bg-lx-subtle text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-black/[0.06] pb-3">
                  <div>
                    <p className="text-xs font-semibold text-lx-ink">원문 보기</p>
                    <p className="text-[11.5px] text-lx-muted">
                      답변의 근거 원문을 여는 방식
                    </p>
                  </div>
                  <div className="inline-flex rounded-lg bg-lx-subtle p-0.5">
                    {(
                      [
                        { id: 'inline', label: '하단 펼침', Icon: ChevronDown },
                        { id: 'popup', label: '팝업', Icon: ExternalLink },
                      ] as const
                    ).map(({ id, label, Icon }) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => onCitationDisplayModeChange?.(id)}
                        className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                          citationDisplayMode === id
                            ? 'bg-white text-lx-ink shadow-2xs'
                            : 'text-lx-muted hover:text-lx-ink'
                        }`}
                      >
                        <Icon className="h-3 w-3" />
                        <span>{label}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <label className="flex cursor-pointer items-center justify-between gap-3 border-b border-black/[0.06] pb-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <p className="text-xs font-semibold text-lx-ink">토큰 절약</p>
                      <span className="chip-nowrap rounded-full bg-emerald-100 px-2 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                        80~90% 절감
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11.5px] text-lx-muted">
                      원문을 먼저 찾고 필요할 때만 AI 정리 호출
                    </p>
                  </div>
                  <input
                    type="checkbox"
                    checked={tokenSaverMode}
                    onChange={(e) => onTokenSaverModeChange?.(e.target.checked)}
                    className="h-4 w-4 shrink-0 accent-[#0f4c81]"
                  />
                </label>

                <label className="flex cursor-pointer items-center justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold text-lx-ink">우측 패널 숨기기</p>
                    <p className="text-[11.5px] text-lx-muted">
                      우측 서식·스튜디오 패널을 숨깁니다
                    </p>
                  </div>
                  <input
                    type="checkbox"
                    checked={disableFormsPanel}
                    onChange={(e) => onDisableFormsPanelChange(e.target.checked)}
                    className="h-4 w-4 accent-[#18181b]"
                  />
                </label>

                {isAdmin && (
                  <label className="flex cursor-pointer items-center justify-between gap-3 border-t border-black/[0.06] pt-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <p className="text-xs font-semibold text-lx-ink">백그라운드 유지</p>
                        <span className="chip-nowrap rounded-full bg-lx-subtle px-2 py-0.5 text-[11.5px] font-semibold text-lx-ink-2">
                          {keepTrayOnClose ? '켜짐' : '꺼짐'}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[11.5px] text-lx-muted">
                        창을 닫아도 모바일 접속을 유지합니다
                      </p>
                    </div>
                    <input
                      type="checkbox"
                      checked={keepTrayOnClose}
                      disabled={busyAction}
                      onChange={(e) => {
                        const next = e.target.checked;
                        setKeepTrayOnClose(next);
                        void handleSaveSettings(false, { keep_tray_on_close: next });
                      }}
                      className="h-4 w-4 shrink-0 accent-[#0f4c81]"
                    />
                  </label>
                )}
              </div>

              {/* Active AI Engine Status Banner */}
              <div className="rounded-xl border border-black/[0.08] bg-lx-surface p-3.5 text-xs text-lx-ink">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2 font-semibold">
                    <Cpu className="h-4 w-4 shrink-0 text-lx-accent" />
                    <span className="truncate">{cli.active_engine_summary}</span>
                  </div>
                  <span className="chip-nowrap rounded-md bg-white px-2 py-0.5 text-[11.5px] text-lx-ink-2 ring-1 ring-black/[0.08]">
                    실행 {cli.queue.active} / 대기 {cli.queue.queued} (최대 {cli.queue.max_concurrent})
                  </span>
                </div>
              </div>

              {/* Free AI Quick-Connect Hub (0-Won Google Gemini & 100% Free Offline Local Ollama) */}
              <div className="space-y-3 rounded-xl border border-lx-accent-border bg-white p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <PlugZap className="h-3.5 w-3.5 text-lx-accent" />
                      <p className="text-xs font-semibold text-lx-ink">무료 AI 간편 연결 (0원으로 시작)</p>
                      <span className="chip-nowrap rounded-full bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                        유료 구독 불필요
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11.5px] text-lx-muted">
                      유료 AI 구독 없이도 구글 무료 Gemini 또는 PC 내장 무료 로컬 AI로 NotebookLM처럼 자연스러운 요약 답변을 받을 수 있습니다.
                    </p>
                  </div>
                  <div className="inline-flex rounded-lg bg-lx-subtle p-0.5">
                    <button
                      type="button"
                      onClick={() => setFreeAiTab('gemini')}
                      className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                        freeAiTab === 'gemini'
                          ? 'bg-white text-lx-accent shadow-2xs'
                          : 'text-lx-muted hover:text-lx-ink'
                      }`}
                    >
                      <Zap className="h-3 w-3" />
                      <span>무료 Google Gemini</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setFreeAiTab('ollama')}
                      className={`chip-nowrap inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                        freeAiTab === 'ollama'
                          ? 'bg-white text-lx-ink shadow-2xs'
                          : 'text-lx-muted hover:text-lx-ink'
                      }`}
                    >
                      <HardDrive className="h-3 w-3" />
                      <span>오프라인 로컬 AI (평생 0원)</span>
                    </button>
                  </div>
                </div>

                {freeAiTab === 'gemini' ? (
                  <div className="space-y-3 rounded-xl border border-black/[0.07] bg-lx-surface p-3.5">
                    <div className="grid grid-cols-1 gap-2 text-[11.5px] text-lx-ink-2 sm:grid-cols-3">
                      <div className="rounded-lg border border-black/[0.06] bg-white p-2.5">
                        <p className="font-semibold text-lx-ink">1단계 · 무료 키 페이지 열기</p>
                        <p className="mt-0.5 text-lx-muted">카드 등록 없이 구글 계정 로그인만 하면 됩니다.</p>
                        <a
                          href="https://aistudio.google.com/apikey"
                          target="_blank"
                          rel="noopener noreferrer"
                          className="chip-nowrap mt-2 inline-flex items-center gap-1 rounded-md bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink hover:bg-lx-accent-hover"
                        >
                          <ExternalLink className="h-3 w-3" />
                          <span>Google AI Studio 열기</span>
                        </a>
                      </div>
                      <div className="rounded-lg border border-black/[0.06] bg-white p-2.5">
                        <p className="font-semibold text-lx-ink">2단계 · API 키 만들기</p>
                        <p className="mt-0.5 text-lx-muted">
                          화면의 <strong>API 키 만들기(Create API key)</strong>를 눌러 생성된 키를 복사하세요.
                        </p>
                      </div>
                      <div className="rounded-lg border border-black/[0.06] bg-white p-2.5">
                        <p className="font-semibold text-lx-ink">3단계 · 붙여넣기 후 완료</p>
                        <p className="mt-0.5 text-lx-muted">
                          하루 수백 회 무료 · 행정실 PC 1대만 연결하면 팀원 전원 무료로 사용합니다.
                        </p>
                      </div>
                    </div>

                    {isAdmin && (
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="password"
                          value={quickGeminiKey}
                          onChange={(e) => setQuickGeminiKey(e.target.value)}
                          placeholder="복사한 무료 Gemini API 키 붙여넣기 (AIza...)"
                          aria-label="무료 Gemini API 키 입력"
                          className="min-w-[220px] flex-1 rounded-lg border border-black/[0.12] bg-white px-3 py-2 text-xs lx-focus-ring focus:border-lx-accent"
                        />
                        <button
                          type="button"
                          disabled={connectingGemini || quickGeminiKey.trim().length < 8}
                          onClick={() => void handleQuickConnectGemini()}
                          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3.5 py-2 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-45"
                        >
                          {connectingGemini ? (
                            <span className="h-2 w-2 rounded-full bg-current opacity-75" />
                          ) : (
                            <PlugZap className="h-3.5 w-3.5" />
                          )}
                          <span>무료 Gemini 바로 연결</span>
                        </button>
                      </div>
                    )}

                    {/* Optional Gemini CLI (Google Login ~1,000 free requests/day) */}
                    {(() => {
                      const gemCli = cli.providers.find((p) => p.id === 'gemini');
                      return (
                        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-black/[0.06] pt-2.5 text-[11.5px] text-lx-ink-2">
                          <div className="flex min-w-0 items-center gap-1.5">
                            <Terminal className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                            <span className="truncate">
                              <strong>구글 로그인 무료 CLI (일 ~1,000회):</strong>{' '}
                              {gemCli?.available ? '이 PC에 Gemini CLI가 설치되어 있습니다.' : '설치 시 키 없이 구글 로그인으로 무료 사용'}
                            </span>
                          </div>
                          {gemCli?.available && isAdmin ? (
                            <button
                              type="button"
                              disabled={busyAction}
                              onClick={() => void handleSwitchToGeminiCli()}
                              className="chip-nowrap rounded-md border border-lx-accent-border bg-white px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-accent/[0.06]"
                            >
                              Gemini CLI로 바로 전환
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => copyText('gem_cli_cmd', 'npm install -g @google/gemini-cli')}
                              className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-black/[0.1] bg-white px-2 py-1 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover"
                            >
                              {copiedKey === 'gem_cli_cmd' ? (
                                <Check className="h-3 w-3 text-emerald-600" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                              <span>{copiedKey === 'gem_cli_cmd' ? '명령어 복사됨' : '설치 명령어 복사'}</span>
                            </button>
                          )}
                        </div>
                      );
                    })()}
                  </div>
                ) : (
                  <div className="space-y-3 rounded-xl border border-black/[0.07] bg-lx-surface p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`chip-nowrap rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${
                            ollamaStatus?.running
                              ? 'bg-emerald-100 text-emerald-800'
                              : ollamaStatus?.installed
                                ? 'bg-amber-100 text-amber-900'
                                : 'bg-zinc-200 text-zinc-700'
                          }`}
                        >
                          {ollamaStatus?.running
                            ? '로컬 AI 엔진 실행 중'
                            : ollamaStatus?.installed
                              ? '엔진 설치됨 (대기)'
                              : '미설치 · 1클릭 자동 설치 지원'}
                        </span>
                        {ollamaStatus?.ram_gb ? (
                          <span className="text-lx-muted">내 PC 메모리 {ollamaStatus.ram_gb}GB</span>
                        ) : null}
                      </div>
                      <button
                        type="button"
                        onClick={() => void api.getOllamaStatus().then(setOllamaStatus).catch(() => {})}
                        className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-black/[0.09] bg-white px-2 py-1 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover"
                      >
                        <RefreshCw className="h-3 w-3" />
                        <span>상태 새로고침</span>
                      </button>
                    </div>

                    <p className="text-[11.5px] leading-relaxed text-lx-ink-2">
                      PC 안에 무료 오픈소스 한국어 AI를 설치하면 <strong>토큰 비용 0원 · 인터넷 불필요 · 교회 문서 외부 유출 0%</strong>로 평생 사용할 수 있습니다. (단, 그래픽카드 없는 사무용 PC에서는 답변에 5~15초 정도 걸릴 수 있습니다.)
                    </p>

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {(ollamaStatus?.recommended_models || []).map((m) => {
                        const isInstalled = (ollamaStatus?.installed_models || []).some(
                          (im) => im.name === m.id || im.name === `${m.id}:latest`
                        );
                        const selected = selectedOllamaModel === m.id;
                        return (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => setSelectedOllamaModel(m.id)}
                            className={`rounded-xl border p-2.5 text-left transition ${
                              selected
                                ? 'border-lx-accent bg-white ring-1 ring-lx-accent'
                                : 'border-black/[0.08] bg-white hover:bg-lx-hover'
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-1">
                              <span className="text-xs font-semibold text-lx-ink">{m.name}</span>
                              <div className="flex items-center gap-1">
                                <span className="chip-nowrap rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-medium text-lx-ink-2">
                                  {m.size_label}
                                </span>
                                {isInstalled && (
                                  <span className="chip-nowrap rounded-full bg-emerald-100 px-1.5 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                                    설치됨
                                  </span>
                                )}
                              </div>
                            </div>
                            <p className="mt-1 text-[11.5px] leading-snug text-lx-muted">{m.desc}</p>
                          </button>
                        );
                      })}
                    </div>

                    {ollamaStatus?.setup_state &&
                      (ollamaStatus.setup_state.status === 'installing' ||
                        ollamaStatus.setup_state.status === 'starting' ||
                        ollamaStatus.setup_state.status === 'pulling') && (
                        <div className="space-y-1 rounded-lg border border-lx-accent-border bg-white p-2.5">
                          <div className="flex items-center justify-between text-[11.5px] font-medium text-lx-accent">
                            <span className="truncate">{ollamaStatus.setup_state.message}</span>
                            <span className="tabular-nums">{ollamaStatus.setup_state.progress}%</span>
                          </div>
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-black/[0.08]">
                            <div
                              className="h-full rounded-full bg-lx-accent transition-all"
                              style={{ width: `${Math.max(4, ollamaStatus.setup_state.progress)}%` }}
                            />
                          </div>
                        </div>
                      )}

                    {ollamaStatus?.setup_state?.status === 'error' && ollamaStatus.setup_state.error && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11.5px] text-red-700">
                        {ollamaStatus.setup_state.error}
                      </div>
                    )}

                    {isAdmin && (() => {
                      const alreadyInstalled = (ollamaStatus?.installed_models || []).some(
                        (im) => im.name === selectedOllamaModel || im.name === `${selectedOllamaModel}:latest`
                      );
                      const isSettingUp =
                        ollamaStatus?.setup_state?.status === 'installing' ||
                        ollamaStatus?.setup_state?.status === 'starting' ||
                        ollamaStatus?.setup_state?.status === 'pulling';
                      return (
                        <div className="flex flex-wrap items-center gap-2 pt-0.5">
                          {alreadyInstalled ? (
                            <button
                              type="button"
                              disabled={ollamaBusy || isSettingUp}
                              onClick={() => void handleOllamaActivate(selectedOllamaModel)}
                              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3.5 py-2 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-50"
                            >
                              {ollamaBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <PlugZap className="h-3.5 w-3.5" />}
                              <span>{selectedOllamaModel} 무료 로컬 AI 바로 연결</span>
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={ollamaBusy || isSettingUp}
                              onClick={() => void handleOllamaSetup()}
                              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3.5 py-2 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-50"
                            >
                              {ollamaBusy || isSettingUp ? (
                                <span className="h-2 w-2 rounded-full bg-current opacity-75" />
                              ) : (
                                <Download className="h-3.5 w-3.5" />
                              )}
                              <span>{selectedOllamaModel} 1클릭 설치 · 무료 연결</span>
                            </button>
                          )}
                        </div>
                      );
                    })()}
                  </div>
                )}
              </div>

              {/* Smart Search Engine & Optional Meaning Search Add-on (Plain Korean UX) */}
              {engineStatus && (
                <div className="space-y-3 rounded-xl border border-black/[0.08] bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-xs font-semibold text-lx-ink">스마트 검색 엔진</p>
                      <span
                        className={`chip-nowrap rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${
                          engineStatus.kiwi_active
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-zinc-200 text-zinc-600'
                        }`}
                      >
                        {engineStatus.kiwi_active ? '한글 정밀 분석 켜짐' : '기본 검색'}
                      </span>
                      {engineStatus.neural.active && (
                        <span className="chip-nowrap rounded-full bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                          고급 의미 검색 켜짐
                        </span>
                      )}
                    </div>
                    <span className="chip-nowrap text-[11.5px] font-medium text-lx-faint">v{engineStatus.version}</span>
                  </div>

                  <p className="text-[11.5px] text-lx-muted">
                    문서 {engineStatus.stats.documents}권 · 조항 {engineStatus.stats.chunks.toLocaleString()}개 · 연결 조문 {engineStatus.stats.cross_refs.toLocaleString()}건 · 표 {engineStatus.stats.structured_tables}개
                    {engineStatus.cache.hits > 0 ? ` · 빠른 응답 ${engineStatus.cache.hits}회` : ''}
                  </p>

                  {/* Optional Meaning Search Pack in plain everyday language */}
                  <div className="space-y-2.5 rounded-lg border border-black/[0.07] bg-lx-surface p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <p className="text-[12px] font-semibold text-lx-ink">
                          고급 의미 검색 추가 <span className="font-normal text-lx-muted">(무료 · 선택)</span>
                        </p>
                        <p className="mt-0.5 text-[11.5px] leading-relaxed text-lx-muted">
                          설치해 두면 일상적인 말로 물어봐도 문서 뜻을 더 잘 찾아주며, 인터넷이 없어도 동작합니다.
                        </p>
                      </div>
                      {engineStatus.neural.embed_installed ? (
                        <span className="chip-nowrap rounded-md bg-emerald-100 px-2 py-1 text-[11.5px] font-semibold text-emerald-800">
                          설치됨 ({engineStatus.neural.disk_mb}MB)
                        </span>
                      ) : (
                        <span className="chip-nowrap rounded-md bg-white px-2 py-1 text-[11.5px] font-medium text-lx-muted ring-1 ring-black/[0.08]">
                          미설치 (약 380MB)
                        </span>
                      )}
                    </div>

                    {(engineStatus.neural.install_state.status === 'downloading' ||
                      engineStatus.neural.install_state.status === 'indexing') && (
                      <div className="space-y-1 pt-0.5">
                        <div className="flex items-center justify-between text-[11.5px] font-medium text-lx-accent">
                          <span className="truncate">{engineStatus.neural.install_state.message}</span>
                          <span className="tabular-nums">{engineStatus.neural.install_state.progress}%</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-black/[0.08]">
                          <div
                            className="h-full rounded-full bg-lx-accent transition-all"
                            style={{ width: `${Math.max(4, engineStatus.neural.install_state.progress)}%` }}
                          />
                        </div>
                      </div>
                    )}

                    {reindexJob && reindexJob.status === 'running' && (
                      <div className="space-y-1 pt-0.5">
                        <div className="flex items-center justify-between text-[11.5px] font-medium text-lx-accent">
                          <span className="truncate">{reindexJob.message}</span>
                          <span className="tabular-nums">{reindexJob.progress}%</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-black/[0.08]">
                          <div
                            className="h-full rounded-full bg-lx-accent transition-all"
                            style={{ width: `${Math.max(5, reindexJob.progress)}%` }}
                          />
                        </div>
                      </div>
                    )}

                    {isAdmin && (
                      <div className="flex flex-wrap items-center gap-2 pt-0.5">
                        {!engineStatus.neural.embed_installed ? (
                          <button
                            type="button"
                            disabled={
                              busyAction ||
                              engineStatus.neural.install_state.status === 'downloading' ||
                              engineStatus.neural.install_state.status === 'indexing'
                            }
                            onClick={() => void handleInstallNeuralPack()}
                            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink transition hover:bg-lx-accent-hover disabled:opacity-50"
                          >
                            <Download className="h-3.5 w-3.5" />
                            <span>고급 검색 설치</span>
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={busyAction}
                            onClick={() => void handleRemoveNeuralPack()}
                            className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-red-200 bg-white px-2.5 py-1.5 text-[11.5px] font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            <span>고급 검색 삭제</span>
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={busyAction || reindexJob?.status === 'running'}
                          onClick={() => void handleReindexV4()}
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.12] bg-white px-2.5 py-1.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-50"
                        >
                          <RefreshCw className={`h-3.5 w-3.5 ${reindexJob?.status === 'running' ? 'animate-spin' : ''}`} />
                          <span>문서 다시 색인</span>
                        </button>
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void handleClearEngineCache()}
                          className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.1] bg-white px-2.5 py-1.5 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover disabled:opacity-50"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          <span>캐시 비우기</span>
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Connection Mode Switcher: Auto | CLI | API */}
              <div className="space-y-2.5 rounded-xl border border-black/[0.08] bg-white p-4">
                <div>
                  <p className="text-xs font-semibold text-lx-ink">AI 연결 방식 선택 (선택 사항)</p>
                  <p className="text-[11.5px] text-lx-muted">
                    설치 PC 환경에 맞게 기존 구독 CLI, API 키 직접 연결, 또는 자동 전환을 선택하세요. 미연결 시에도 PC 내장 즉시 원문 검색이 100% 동작합니다.
                  </p>
                </div>

                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {(
                    [
                      {
                        id: 'auto',
                        title: '자동 전환 (CLI + API)',
                        desc: 'CLI 우선 시도 후 미설치·오류 시 API로 자동 연결',
                      },
                      {
                        id: 'cli',
                        title: '구독 CLI 연결',
                        desc: 'Claude · Codex · Gemini 구독 터미널 연동',
                      },
                      {
                        id: 'api',
                        title: 'API 키 직접 연결',
                        desc: 'Anthropic · OpenAI · Gemini · 로컬 Ollama',
                      },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      disabled={!isAdmin}
                      onClick={() => {
                        setConnectionMode(opt.id);
                        setAiTestResult(null);
                      }}
                      className={`rounded-xl border p-3 text-left transition ${
                        connectionMode === opt.id
                          ? 'border-lx-ink bg-lx-ink/[0.03] ring-1 ring-lx-ink'
                          : 'border-black/[0.08] bg-white hover:bg-lx-hover'
                      } disabled:opacity-60`}
                    >
                      <p className="text-xs font-semibold text-lx-ink">{opt.title}</p>
                      <p className="mt-0.5 text-[11.5px] leading-snug text-lx-muted">{opt.desc}</p>
                    </button>
                  ))}
                </div>
              </div>

              {/* CLI Provider Section (shown for cli or auto) */}
              {(connectionMode === 'cli' || connectionMode === 'auto') && (
                <div className="space-y-2.5 rounded-xl border border-black/[0.08] bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-lx-ink">구독 CLI 엔진 선택</p>
                    {isAdmin && (
                      <button
                        type="button"
                        disabled={testingAi}
                        onClick={() => void handleTestAiConnection('cli')}
                        className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-black/[0.12] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-50"
                      >
                        {testingAi ? <span className="h-2 w-2 rounded-full bg-current opacity-75" /> : <PlugZap className="h-3 w-3 text-lx-accent" />}
                        <span>CLI 연결 테스트</span>
                      </button>
                    )}
                  </div>
                  {cli.providers.map((p) => (
                    <label
                      key={p.id}
                      className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 transition ${
                        provider === p.id ? 'border-lx-accent bg-lx-accent/[0.04]' : 'border-black/[0.08] bg-white'
                      } ${!p.available ? 'opacity-60' : ''}`}
                    >
                      <input
                        type="radio"
                        name="cli_provider"
                        checked={provider === p.id}
                        disabled={!isAdmin}
                        onChange={() => setProvider(p.id)}
                        className="mt-1 accent-[#0f4c81]"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-semibold text-lx-ink">{p.name}</span>
                          <span
                            className={`chip-nowrap rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${
                              p.available ? 'bg-emerald-100 text-emerald-800' : 'bg-zinc-200 text-zinc-600'
                            }`}
                          >
                            {p.available ? '감지됨' : '미설치'}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11.5px] text-lx-muted">{p.description}</p>
                      </div>
                    </label>
                  ))}
                  {isAdmin && (
                    <div className="pt-1">
                      <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink-2">CLI 모델 지정 (선택)</label>
                      <input
                        type="text"
                        value={model}
                        onChange={(e) => setModel(e.target.value)}
                        placeholder="비우면 CLI 기본 모델 사용"
                        className="w-full rounded-lg border border-black/[0.12] px-3 py-1.5 text-xs"
                      />
                    </div>
                  )}
                </div>
              )}

              {/* Direct API Provider Section (shown for api or auto) */}
              {(connectionMode === 'api' || connectionMode === 'auto') && (
                <div className="space-y-3 rounded-xl border border-black/[0.08] bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold text-lx-ink">API 키 직접 연결 설정</p>
                      <p className="text-[11.5px] text-lx-muted">
                        입력한 API 키는 Windows DPAPI로 이 PC에만 로컬 암호화 저장되며 외부로 전송되지 않습니다.
                      </p>
                    </div>
                    {isAdmin && (
                      <button
                        type="button"
                        disabled={testingAi}
                        onClick={() => void handleTestAiConnection('api')}
                        className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-accent-border bg-lx-accent/[0.06] px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-accent/[0.12] disabled:opacity-50"
                      >
                        {testingAi ? <span className="h-2 w-2 rounded-full bg-current opacity-75" /> : <PlugZap className="h-3 w-3" />}
                        <span>API 연결 테스트</span>
                      </button>
                    )}
                  </div>

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {(cli.api_providers || []).map((ap) => (
                      <label
                        key={ap.id}
                        className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 transition ${
                          apiProvider === ap.id ? 'border-lx-accent bg-lx-accent/[0.04]' : 'border-black/[0.08] bg-white'
                        }`}
                      >
                        <input
                          type="radio"
                          name="api_provider"
                          checked={apiProvider === ap.id}
                          disabled={!isAdmin}
                          onChange={() => {
                            setApiProvider(ap.id);
                            setApiModel('');
                            setApiBaseUrl('');
                            setApiKeyInput('');
                            setAiTestResult(null);
                          }}
                          className="mt-1 accent-[#0f4c81]"
                        />
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-xs font-semibold text-lx-ink">{ap.name}</span>
                            {ap.has_key ? (
                              <span className="chip-nowrap rounded-full bg-emerald-100 px-1.5 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                                키 등록됨
                              </span>
                            ) : !ap.requires_key ? (
                              <span className="chip-nowrap rounded-full bg-zinc-100 px-1.5 py-0.5 text-[11.5px] font-semibold text-zinc-700">
                                키 선택
                              </span>
                            ) : (
                              <span className="chip-nowrap rounded-full bg-zinc-100 px-1.5 py-0.5 text-[11.5px] font-medium text-zinc-500">
                                미등록
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 text-[11.5px] leading-snug text-lx-muted">{ap.description}</p>
                        </div>
                      </label>
                    ))}
                  </div>

                  {isAdmin && (() => {
                    const activeApiMeta = (cli.api_providers || []).find((a) => a.id === apiProvider);
                    return (
                      <div className="space-y-2.5 rounded-xl border border-black/[0.07] bg-lx-surface p-3.5">
                        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                          <div className="sm:col-span-2">
                            <div className="mb-1 flex items-center justify-between gap-2">
                              <label className="text-[11.5px] font-semibold text-lx-ink">
                                {activeApiMeta?.name || 'API'} 키{' '}
                                {!activeApiMeta?.requires_key && <span className="font-normal text-lx-muted">(로컬 Ollama는 비워도 됨)</span>}
                              </label>
                              {activeApiMeta?.has_key && (
                                <div className="flex items-center gap-2">
                                  <span className="font-mono text-[11.5px] text-emerald-700">
                                    저장됨: {activeApiMeta.key_masked}
                                  </span>
                                  {activeApiMeta.key_source === 'saved' && (
                                    <button
                                      type="button"
                                      onClick={() => void handleSaveSettings(true)}
                                      className="text-[11.5px] font-medium text-red-600 hover:underline"
                                    >
                                      키 삭제
                                    </button>
                                  )}
                                </div>
                              )}
                            </div>
                            <input
                              type="password"
                              value={apiKeyInput}
                              onChange={(e) => setApiKeyInput(e.target.value)}
                              placeholder={
                                activeApiMeta?.has_key
                                  ? '새 키로 교체할 때만 입력 (비우면 기존 암호화 키 유지)'
                                  : activeApiMeta?.requires_key
                                    ? 'sk-... 또는 API 키 입력'
                                    : '필요한 경우에만 API 키 입력'
                              }
                              className="w-full rounded-lg border border-black/[0.12] bg-white px-3 py-2 text-xs"
                            />
                          </div>

                          <div>
                            <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink">모델 선택 · 직접 입력</label>
                            <input
                              type="text"
                              list={`presets_${apiProvider}`}
                              value={apiModel}
                              onChange={(e) => setApiModel(e.target.value)}
                              placeholder={activeApiMeta?.default_model || '기본 모델'}
                              className="w-full rounded-lg border border-black/[0.12] bg-white px-3 py-1.5 text-xs"
                            />
                            {activeApiMeta?.presets && (
                              <datalist id={`presets_${apiProvider}`}>
                                {activeApiMeta.presets.map((m) => (
                                  <option key={m} value={m} />
                                ))}
                              </datalist>
                            )}
                          </div>

                          <div>
                            <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink">
                              엔드포인트 Base URL (선택)
                            </label>
                            <input
                              type="url"
                              value={apiBaseUrl}
                              onChange={(e) => setApiBaseUrl(e.target.value)}
                              placeholder={activeApiMeta?.default_base_url || 'https://...'}
                              className="w-full rounded-lg border border-black/[0.12] bg-white px-3 py-1.5 text-xs"
                            />
                          </div>
                        </div>
                      </div>
                    );
                  })()}
                </div>
              )}

              {/* Live AI Connection Test Feedback */}
              {aiTestResult && (
                <div
                  className={`flex items-start gap-2 rounded-xl border px-3.5 py-2.5 text-xs ${
                    aiTestResult.ok
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                      : 'border-red-200 bg-red-50 text-red-800'
                  }`}
                >
                  {aiTestResult.ok ? (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  ) : (
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold">{aiTestResult.message}</p>
                    {aiTestResult.reply_preview && (
                      <p className="mt-0.5 text-[11.5px] opacity-80">응답 확인: {aiTestResult.reply_preview}</p>
                    )}
                  </div>
                </div>
              )}

              {isAdmin && (
                <div className="space-y-3 rounded-xl border border-black/[0.08] bg-white p-4">
                  <label className="flex cursor-pointer items-center justify-between gap-3">
                    <div>
                      <p className="text-xs font-semibold text-lx-ink">AI 자동 백업 전환</p>
                      <p className="text-[11.5px] text-lx-muted">사용 중인 AI가 한도에 걸리거나 오류가 나면 보조 AI로 자동 전환</p>
                    </div>
                    <input
                      type="checkbox"
                      checked={cliFailover}
                      onChange={(e) => setCliFailover(e.target.checked)}
                      className="h-4 w-4 accent-[#18181b]"
                    />
                  </label>

                  <label className="flex cursor-pointer items-center justify-between gap-3 border-t border-black/[0.06] pt-3">
                    <div>
                      <p className="text-xs font-semibold text-lx-ink">기본 이중 원문 재대조 활성화</p>
                      <p className="text-[11.5px] text-lx-muted">모든 질문에 대해 2차 원문 대조를 기본값으로 켭니다</p>
                    </div>
                    <input
                      type="checkbox"
                      checked={defaultDoubleVerify}
                      onChange={(e) => setDefaultDoubleVerify(e.target.checked)}
                      className="h-4 w-4 accent-[#18181b]"
                    />
                  </label>

                  <div className="grid grid-cols-1 gap-3 border-t border-black/[0.06] pt-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-lx-ink">동시 AI 처리 수</label>
                      <select
                        value={maxConcurrent}
                        onChange={(e) => setMaxConcurrent(Number(e.target.value))}
                        className="w-full rounded-lg border border-black/[0.12] bg-white px-3 py-2 text-xs"
                      >
                        {[1, 2, 3, 4].map((n) => (
                          <option key={n} value={n}>
                            동시 {n}명 처리
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-lx-ink">고정 외부 도메인 URL (선택)</label>
                      <input
                        type="url"
                        value={customPublicUrl}
                        onChange={(e) => setCustomPublicUrl(e.target.value)}
                        placeholder="예: https://search.mychurch.org"
                        className="w-full rounded-lg border border-black/[0.12] px-3 py-2 text-xs"
                      />
                    </div>
                  </div>

                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void handleSaveSettings(false)}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-xl bg-lx-ink px-4 py-2 text-xs font-semibold text-lx-surface hover:opacity-90"
                  >
                    <Save className="h-3.5 w-3.5" />
                    <span>AI 연결 · 안정성 설정 저장</span>
                  </button>
                </div>
              )}
            </div>
          ) : tab === 'updates' ? (
            <AdminUpdatesTab
              isAdmin={isAdmin}
              updateInfo={updateInfo}
              churchTagline={churchTagline}
              checkingUpdate={checkingUpdate}
              updateRestarting={updateRestarting}
              busyAction={busyAction}
              updateAutoCheck={updateAutoCheck}
              setUpdateAutoCheck={setUpdateAutoCheck}
              updateChannel={updateChannel}
              setUpdateChannel={setUpdateChannel}
              updateRepo={updateRepo}
              setUpdateRepo={setUpdateRepo}
              updateCustomUrl={updateCustomUrl}
              setUpdateCustomUrl={setUpdateCustomUrl}
              handleCheckUpdatesNow={handleCheckUpdatesNow}
              handleApplyStagedUpdate={handleApplyStagedUpdate}
              handleStartUpdateDownload={handleStartUpdateDownload}
              handleUploadOfflinePatch={handleUploadOfflinePatch}
              handleSaveUpdateSettings={handleSaveUpdateSettings}
            />
          ) : tab === 'security' ? (
            <div className="space-y-4">
              {/* v12.0 Watchtower 5-Light Security & Health Panel */}
              <div className="space-y-2.5 rounded-xl border border-lx-border bg-lx-surface p-4">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <Activity className="h-4 w-4 text-lx-accent" />
                    <h4 className="text-xs font-semibold text-lx-ink">LEXIA 워치타워 (5대 보안·무결성 신호등)</h4>
                  </div>
                  <button
                    type="button"
                    onClick={() => void api.getWatchtowerStatus().then(setWatchtower).catch(() => {})}
                    className="chip-nowrap rounded-md border border-lx-border bg-lx-rail px-2 py-1 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover"
                  >
                    점검
                  </button>
                </div>
                {watchtower && watchtower.lights?.length > 0 ? (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-5">
                    {watchtower.lights.map((lt) => (
                      <div key={lt.id} className="rounded-lg border border-lx-border bg-lx-rail p-2.5 text-xs">
                        <div className="flex items-center gap-1.5 font-semibold text-lx-ink">
                          <span
                            className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                              lt.status === 'green'
                                ? 'bg-emerald-500'
                                : lt.status === 'amber'
                                  ? 'bg-amber-500'
                                  : 'bg-red-500'
                            }`}
                          />
                          <span className="truncate">{lt.label}</span>
                        </div>
                        <p className="mt-1 text-[11.5px] text-lx-muted">{lt.detail}</p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11.5px] text-lx-muted">
                    기본 PIN 변경, 백업 검증, 업데이트 서명, LAN 방화벽, DB 무결성 상태를 실시간 감시합니다.
                  </p>
                )}
              </div>

              {/* v12.0 QR 1-Time Pairing & Device Sessions */}
              <div className="space-y-3 rounded-xl border border-lx-border bg-lx-surface p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-xs font-semibold text-lx-ink">1회용 QR 페어링 · 연결 기기 세션 관리</h4>
                    <p className="text-[11.5px] text-lx-muted">
                      PIN을 직접 공유하지 않고 5분간 유효한 1회용 페어링 코드로 태블릿·스마트폰을 승인합니다.
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={async () => {
                      setBusyAction(true);
                      try {
                        const res = await api.createQrPair({ role: 'member', label: '초대 기기' });
                        setQrPairResult({ code: res.code, qr_data_uri: res.qr_data_uri, expires_in: res.expires_in });
                      } catch (e) {
                        setMsg(e instanceof Error ? e.message : 'QR 페어링 발급 실패');
                      } finally {
                        setBusyAction(false);
                      }
                    }}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:opacity-90"
                  >
                    <QrCode className="h-3.5 w-3.5" />
                    <span>1회용 페어링 코드 발급</span>
                  </button>
                </div>

                {qrPairResult && (
                  <div className="flex flex-wrap items-center gap-4 rounded-xl border border-lx-accent-border bg-lx-accent-soft p-3">
                    {qrPairResult.qr_data_uri && (
                      <img src={qrPairResult.qr_data_uri} alt="1회용 페어링 QR" className="h-24 w-24 rounded-lg bg-white p-1" />
                    )}
                    <div className="space-y-1">
                      <p className="text-xs font-semibold text-lx-ink">
                        1회용 코드: <code className="rounded bg-lx-elevated px-2 py-0.5 font-mono text-sm text-lx-accent">{qrPairResult.code}</code>
                      </p>
                      <p className="text-[11.5px] text-lx-muted">
                        유효 시간: {Math.round((qrPairResult.expires_in || 300) / 60)}분 · 1회 사용 즉시 폐기됩니다.
                      </p>
                    </div>
                  </div>
                )}

                {deviceSessions.length > 0 && (
                  <div className="divide-y divide-lx-border rounded-lg border border-lx-border bg-lx-rail">
                    {deviceSessions.map((dev) => (
                      <div key={dev.session_id} className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
                        <div className="min-w-0">
                          <span className="font-semibold text-lx-ink">{dev.device_name || dev.device_id}</span>
                          <span className="ml-2 text-[11.5px] text-lx-muted">
                            {dev.role} · 최근 접속 {dev.last_seen_at.slice(5, 16).replace('T', ' ')}
                          </span>
                        </div>
                        {!dev.revoked_at ? (
                          <button
                            type="button"
                            onClick={() =>
                              setConfirmState({
                                title: '기기 접근 차단',
                                description: `"${dev.device_name || dev.device_id}" 기기의 세션을 즉시 폐기하고 접근을 차단하시겠습니까?`,
                                confirmLabel: '접근 차단',
                                tone: 'danger',
                                action: async () => {
                                  try {
                                    await api.revokeDeviceSession(dev.device_id);
                                    setDeviceSessions((prev) => prev.filter((x) => x.device_id !== dev.device_id));
                                    setMsg(`기기 "${dev.device_name || dev.device_id}" 세션을 폐기하고 오프라인 캐시 삭제 신호를 전송했습니다.`);
                                  } catch (err) {
                                    setMsg(err instanceof Error ? err.message : '기기 접근 차단 실패');
                                  }
                                },
                              })
                            }
                            className="chip-nowrap rounded-md border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-danger-ink hover:bg-lx-danger-bg"
                          >
                            접근 차단
                          </button>
                        ) : (
                          <span className="text-[11.5px] text-lx-muted">차단됨</span>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* v12.0 Church Vault Emergency Kit (.lexpack AES-256-GCM) */}
              <div className="space-y-3 rounded-xl border border-lx-border bg-lx-surface p-4">
                <div className="flex items-center gap-1.5">
                  <PackageCheck className="h-4 w-4 text-lx-accent" />
                  <h4 className="text-xs font-semibold text-lx-ink">교회 금고 비상 복구 키트 (AES-256-GCM .lexpack)</h4>
                </div>
                <p className="text-[11.5px] text-lx-muted">
                  전체 DB 스냅샷·원문 마크다운·표준화실 자료·교회 프로필을 암호화 묶음과 1쪽 인쇄용 복구 카드로 내보내거나 1클릭 복구합니다.
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="password"
                    value={emergencyPassphrase}
                    onChange={(e) => setEmergencyPassphrase(e.target.value)}
                    placeholder="비상 키트 암호 (선택 · 미입력 시 자동 복구 키 발급)"
                    className="lx-focus-ring min-w-[200px] flex-1 rounded-lg border border-lx-border bg-lx-rail px-3 py-1.5 text-xs text-lx-ink"
                  />
                  <button
                    type="button"
                    disabled={emergencyBusy}
                    onClick={async () => {
                      setEmergencyBusy(true);
                      try {
                        const res = await api.exportEmergencyKit(emergencyPassphrase);
                        setEmergencyExportRes(res);
                        setMsg('교회 금고 비상 복구 키트가 생성되었습니다.');
                      } catch (e) {
                        setMsg(e instanceof Error ? e.message : '비상 키트 생성 실패');
                      } finally {
                        setEmergencyBusy(false);
                      }
                    }}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3 py-1.5 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-45"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>비상 키트 내보내기</span>
                  </button>
                  <input
                    ref={emergencyFileRef}
                    type="file"
                    accept=".lexpack,.zip"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      e.target.value = '';
                      if (!f) return;
                      setConfirmState({
                        title: '비상 키트(.lexpack) 복원',
                        description: `"${f.name}" 파일로 교회 데이터를 복원하시겠습니까? 기존 자료가 덮어씌워질 수 있습니다.`,
                        confirmLabel: '복원 실행',
                        tone: 'danger',
                        action: async () => {
                          setEmergencyBusy(true);
                          try {
                            const res = await api.restoreEmergencyKit(f, emergencyPassphrase);
                            setMsg(res.message || '비상 키트 복원이 완료되었습니다.');
                            onNotebooksChanged();
                          } catch (err) {
                            setMsg(err instanceof Error ? err.message : '비상 키트 복원 실패');
                          } finally {
                            setEmergencyBusy(false);
                          }
                        },
                      });
                    }}
                  />
                  <button
                    type="button"
                    disabled={emergencyBusy}
                    onClick={() => emergencyFileRef.current?.click()}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-lx-border bg-lx-rail px-3 py-1.5 text-xs font-semibold text-lx-ink hover:bg-lx-hover disabled:opacity-45"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    <span>.lexpack 복원</span>
                  </button>
                </div>
                {emergencyExportRes && (
                  <div className="space-y-2 rounded-lg border border-lx-border bg-lx-positive-bg p-3 text-xs text-lx-positive-ink">
                    <p className="font-semibold">
                      비상 키트 준비 완료 {emergencyExportRes.sha256 ? `(SHA-256: ${emergencyExportRes.sha256.slice(0, 16)}...)` : ''}
                    </p>
                    {emergencyExportRes.recovery_key && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-lx-border bg-lx-surface px-2.5 py-2 text-lx-ink">
                        <div className="min-w-0 flex-1">
                          <div className="text-[11.5px] font-semibold text-lx-muted">자동 발급 복구 키 (안전한 곳에 별도 보관)</div>
                          <code className="block break-all font-mono text-xs font-bold text-lx-ink">
                            {emergencyExportRes.recovery_key}
                          </code>
                        </div>
                        <button
                          type="button"
                          onClick={async () => {
                            if (!emergencyExportRes.recovery_key) return;
                            const ok = await copyTextSafe(emergencyExportRes.recovery_key);
                            if (ok) {
                              setCopiedRecoveryKey(true);
                              setTimeout(() => setCopiedRecoveryKey(false), 1800);
                            } else {
                              setMsg('복사 실패: 복구 키를 직접 선택해 복사해 주세요.');
                            }
                          }}
                          className="chip-nowrap inline-flex items-center gap-1 rounded border border-lx-border bg-lx-rail px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                        >
                          {copiedRecoveryKey ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                          <span>{copiedRecoveryKey ? '복사됨' : '복구 키 복사'}</span>
                        </button>
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-3 pt-0.5">
                      {emergencyExportRes.bundle_download_url && (
                        <button
                          type="button"
                          onClick={() =>
                            void triggerTicketDownload(
                              emergencyExportRes.bundle_download_url!,
                              `lexia_emergency_kit_${new Date().toISOString().slice(0, 10)}.lexpack`
                            )
                          }
                          className="inline-flex items-center gap-1 font-semibold underline"
                        >
                          <Download className="h-3.5 w-3.5" /> .lexpack 파일 다운로드
                        </button>
                      )}
                      {emergencyExportRes.recovery_card_html && (
                        <button
                          type="button"
                          onClick={() => setShowRecoveryCardModal(true)}
                          className="chip-nowrap inline-flex items-center gap-1 rounded border border-lx-border bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
                        >
                          <Printer className="h-3.5 w-3.5" />
                          <span>1쪽 복구 카드 보기 · 인쇄</span>
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {cli?.is_default_pin && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <span>
                    현재 외부 접속용 기본 PIN(1234 / 0000)이 설정되어 있습니다. 외부 스마트폰·다른 PC 접속을 사용하실 경우 고유 PIN으로 변경하세요. (내 PC 단독 사용 시에는 그대로 두셔도 안전합니다.)
                  </span>
                </div>
              )}

              {/* PIN & Password Management */}
              <div className="space-y-3 rounded-xl border border-black/[0.08] p-4">
                <h4 className="text-xs font-semibold text-lx-ink">PIN · 비밀번호 변경 (숫자 또는 영문 조합 4~32자리)</h4>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <input
                    type="password"
                    value={memberPin}
                    onChange={(e) => setMemberPin(e.target.value)}
                    placeholder="새 팀원 PIN / 비밀번호"
                    className="rounded-lg border border-black/[0.12] px-3 py-2 text-xs"
                  />
                  <input
                    type="password"
                    value={adminPin}
                    onChange={(e) => setAdminPin(e.target.value)}
                    placeholder="새 관리자 PIN / 비밀번호"
                    className="rounded-lg border border-black/[0.12] px-3 py-2 text-xs"
                  />
                </div>
                <label className="flex items-center gap-2 text-xs text-lx-ink-2">
                  <input
                    type="checkbox"
                    checked={revokeOnPinChange}
                    onChange={(e) => setRevokeOnPinChange(e.target.checked)}
                    className="accent-[#0f4c81]"
                  />
                  <span>변경 즉시 기존에 로그인된 다른 기기 세션 모두 만료</span>
                </label>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busyAction || (!memberPin && !adminPin)}
                    onClick={() => void handleSavePins()}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3.5 py-2 text-xs font-semibold text-lx-accent-ink disabled:opacity-45"
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    <span>암호 변경 적용</span>
                  </button>
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void handleRevokeAll()}
                    className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-semibold text-red-700 hover:bg-red-100"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    <span>모든 기기 강제 로그아웃</span>
                  </button>
                </div>
              </div>

              {/* Privacy & Audit Policy toggles */}
              <div className="space-y-3 rounded-xl border border-black/[0.08] p-4">
                <label className="flex cursor-pointer items-center justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <p className="text-xs font-semibold text-lx-ink">로컬 PC 실행 시 PIN 없이 바로 열기 (개인용 권장)</p>
                      <span className="chip-nowrap rounded-full bg-emerald-100 px-2 py-0.5 text-[11.5px] font-semibold text-emerald-800">
                        외부 기기는 PIN 필수
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11.5px] text-lx-muted">
                      켜면 내 PC에서 앱을 열 때 로그인 창 없이 즉시 진입합니다. 스마트폰·다른 PC 접속 시에는 항상 PIN이 요구됩니다.
                    </p>
                  </div>
                  <input
                    type="checkbox"
                    checked={localAutoLogin}
                    disabled={busyAction}
                    onChange={(e) => {
                      const next = e.target.checked;
                      setLocalAutoLogin(next);
                      void handleSaveSettings(false, { local_auto_login: next });
                    }}
                    className="h-4 w-4 shrink-0 accent-[#0f4c81]"
                  />
                </label>

                <label className="flex cursor-pointer items-center justify-between gap-3 border-t border-black/[0.06] pt-3">
                  <div>
                    <p className="text-xs font-semibold text-lx-ink">새 대화 기본 공개 범위: 팀 전체 공유</p>
                    <p className="text-[11.5px] text-lx-muted">끄면(권장) 새 대화는 본인 기기에 비공개 저장되며 필요 시 개별 공유 가능</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={defaultChatShared}
                    onChange={(e) => setDefaultChatShared(e.target.checked)}
                    className="h-4 w-4 accent-[#0f4c81]"
                  />
                </label>

                <label className="flex cursor-pointer items-center justify-between gap-3 border-t border-black/[0.06] pt-3">
                  <div>
                    <p className="text-xs font-semibold text-lx-ink">보안 감사 로그 기록</p>
                    <p className="text-[11.5px] text-lx-muted">로그인·PIN 실패·문서 변경·질의 이력(메타데이터)을 기록합니다</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={auditLogEnabled}
                    onChange={(e) => setAuditLogEnabled(e.target.checked)}
                    className="h-4 w-4 accent-[#0f4c81]"
                  />
                </label>

                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => void handleSaveSettings(false)}
                  className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3.5 py-1.5 text-xs font-semibold text-lx-surface"
                >
                  <Save className="h-3.5 w-3.5" />
                  <span>보안 정책 저장</span>
                </button>
              </div>

              {/* Recent Audit Logs (Human-Readable Korean Event Labels) */}
              <div className="space-y-2.5 rounded-xl border border-black/[0.08] bg-white p-4">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold text-lx-ink">최근 사용 기록 ({auditLogs.length}건)</h4>
                  {auditLogs.length > 0 && (
                    <button
                      type="button"
                      onClick={() =>
                        setConfirmState({
                          title: '사용 기록 비우기',
                          description: `기록된 보안 감사 로그 ${auditLogs.length}건을 모두 삭제하시겠습니까?`,
                          confirmLabel: '모두 비우기',
                          tone: 'warning',
                          action: async () => {
                            try {
                              await api.clearAuditLogs();
                              setAuditLogs([]);
                              setMsg('감사 로그를 모두 비웠습니다.');
                            } catch (err) {
                              setMsg(err instanceof Error ? err.message : '감사 로그 삭제 실패');
                            }
                          },
                        })
                      }
                      className="chip-nowrap text-[11.5px] font-medium text-lx-muted hover:text-red-600"
                    >
                      기록 비우기
                    </button>
                  )}
                </div>
                <div className="max-h-48 overflow-y-auto rounded-lg border border-black/[0.06] bg-lx-surface">
                  {auditLogs.length === 0 ? (
                    <LxEmptyState compact title="기록된 활동 내역이 없습니다" />
                  ) : (
                    auditLogs.map((lg) => (
                      <div
                        key={lg.id}
                        className="flex flex-wrap items-center justify-between gap-2 border-b border-black/[0.05] px-3 py-2 text-[11.5px] last:border-b-0"
                      >
                        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
                          <span className="chip-nowrap rounded bg-lx-accent-soft px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                            {formatAuditEventLabel(lg.event_type)}
                          </span>
                          <span className="truncate text-lx-ink-2">{lg.detail}</span>
                        </div>
                        <span className="chip-nowrap text-[11.5px] text-lx-faint">
                          {lg.actor_label} · {lg.created_at.slice(5, 16).replace('T', ' ')}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          ) : tab === 'notebooks' && isAdmin ? (
            <AdminNotebooksTab
              activeNotebook={activeNotebook}
              notebooks={notebooks}
              backups={backups}
              busyAction={busyAction}
              nbRules={nbRules}
              setNbRules={setNbRules}
              newNbName={newNbName}
              setNewNbName={setNewNbName}
              newNbDesc={newNbDesc}
              setNewNbDesc={setNewNbDesc}
              newNbRules={newNbRules}
              setNewNbRules={setNewNbRules}
              handleSaveNotebookRules={handleSaveNotebookRules}
              handleCreateNotebook={handleCreateNotebook}
              setDeleteNbTarget={setDeleteNbTarget}
              handleCreateBackup={handleCreateBackup}
              handleRestoreBackup={handleRestoreBackup}
            />
          ) : (
            <div className="rounded-xl border border-lx-border bg-lx-rail p-6 text-center text-xs text-lx-muted">
              이 설정 항목을 표시할 수 없습니다. 잠시 후 다시 시도하거나 좌측 메뉴에서 다른 항목을 선택해 주세요.
            </div>
          )}
          </div>
        </div>
      </div>

      {deleteNbTarget && (
        <AdminPinConfirmModal
          title="노트북 삭제 확인"
          targetName={deleteNbTarget.name}
          onConfirm={handleConfirmDeleteNotebook}
          onClose={() => setDeleteNbTarget(null)}
        />
      )}

      <ConfirmModal
        open={Boolean(confirmState)}
        title={confirmState?.title || ''}
        description={confirmState?.description || ''}
        confirmLabel={confirmState?.confirmLabel || '확인'}
        tone={confirmState?.tone || 'warning'}
        onCancel={() => setConfirmState(null)}
        onConfirm={async () => {
          const act = confirmState?.action;
          setConfirmState(null);
          if (act) await act();
        }}
      />

      {showRecoveryCardModal && emergencyExportRes?.recovery_card_html && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="교회 금고 비상 복구 카드"
          className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
          onClick={(e) => {
            e.stopPropagation();
            setShowRecoveryCardModal(false);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.stopPropagation();
              setShowRecoveryCardModal(false);
            }
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex h-[85dvh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-surface shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-lx-border px-4 py-3">
              <div className="flex items-center gap-2 text-sm font-bold text-lx-ink">
                <Printer className="h-4 w-4 text-lx-accent" />
                <span>1쪽 비상 복구 카드 미리보기</span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    const win = recoveryCardIframeRef.current?.contentWindow;
                    if (win && typeof win.print === 'function') {
                      try {
                        win.focus();
                        win.print();
                        return;
                      } catch {
                        // fall through to HTML download
                      }
                    }
                    const blob = new Blob([emergencyExportRes.recovery_card_html || ''], { type: 'text/html;charset=utf-8' });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = 'lexia_recovery_card.html';
                    document.body.appendChild(a);
                    a.click();
                    a.remove();
                    window.setTimeout(() => URL.revokeObjectURL(url), 3000);
                  }}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3 py-1.5 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover"
                >
                  <Printer className="h-3.5 w-3.5" />
                  <span>인쇄하기</span>
                </button>
                <button
                  type="button"
                  aria-label="복구 카드 닫기"
                  onClick={(e) => {
            e.stopPropagation();
            setShowRecoveryCardModal(false);
          }}
                  className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
            <iframe
              ref={recoveryCardIframeRef}
              title="교회 금고 비상 복구 카드"
              sandbox="allow-same-origin allow-modals"
              srcDoc={emergencyExportRes.recovery_card_html}
              className="h-full w-full flex-1 border-0 bg-white"
            />
          </div>
        </div>
      )}
    </div>
  );
};
