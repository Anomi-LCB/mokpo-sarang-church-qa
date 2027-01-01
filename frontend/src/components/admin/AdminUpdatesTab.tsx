import React from 'react';
import {
  Download,
  ExternalLink,
  Loader2,
  RefreshCw,
  Save,
  ShieldCheck,
  SkipForward,
  Upload,
} from 'lucide-react';
import { api } from '../../api';
import type { UpdateCheckResponse } from '../../types';
import { LexiaLogo } from '../LexiaLogo';
import { MarkdownView } from '../MarkdownView';

interface AdminUpdatesTabProps {
  isAdmin: boolean;
  updateInfo: UpdateCheckResponse | null;
  churchTagline?: string;
  checkingUpdate: boolean;
  updateRestarting: boolean;
  busyAction: boolean;
  updateAutoCheck: boolean;
  setUpdateAutoCheck: (v: boolean) => void;
  updateChannel: 'github' | 'custom';
  setUpdateChannel: (v: 'github' | 'custom') => void;
  updateRepo: string;
  setUpdateRepo: (v: string) => void;
  updateCustomUrl: string;
  setUpdateCustomUrl: (v: string) => void;
  handleCheckUpdatesNow: () => Promise<void>;
  handleApplyStagedUpdate: () => void | Promise<void>;
  handleStartUpdateDownload: () => Promise<void>;
  handleUploadOfflinePatch: (file: File) => Promise<void>;
  handleSaveUpdateSettings: () => Promise<void>;
}

export const AdminUpdatesTab: React.FC<AdminUpdatesTabProps> = ({
  isAdmin,
  updateInfo,
  churchTagline,
  checkingUpdate,
  updateRestarting,
  busyAction,
  updateAutoCheck,
  setUpdateAutoCheck,
  updateChannel,
  setUpdateChannel,
  updateRepo,
  setUpdateRepo,
  updateCustomUrl,
  setUpdateCustomUrl,
  handleCheckUpdatesNow,
  handleApplyStagedUpdate,
  handleStartUpdateDownload,
  handleUploadOfflinePatch,
  handleSaveUpdateSettings,
}) => {
  const [localErr, setLocalErr] = React.useState('');
  const [skipping, setSkipping] = React.useState(false);

  const progress = updateInfo?.progress;
  const showProgressCard = Boolean(
    progress &&
      (progress.status === 'downloading' ||
        progress.status === 'verifying' ||
        progress.status === 'ready' ||
        progress.status === 'applying' ||
        progress.status === 'error' ||
        updateRestarting)
  );
  const showStagedApply = Boolean(isAdmin && progress?.staged_ready);

  const handleSaveSettingsValidated = async () => {
    setLocalErr('');
    if (updateChannel === 'github') {
      const repo = updateRepo.trim();
      if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo)) {
        setLocalErr('GitHub 저장소는 owner/repo 형식이어야 합니다.');
        return;
      }
    } else {
      const url = updateCustomUrl.trim();
      if (!/^https?:\/\/.+/i.test(url)) {
        setLocalErr('커스텀 매니페스트 URL은 http:// 또는 https:// 로 시작해야 합니다.');
        return;
      }
    }
    await handleSaveUpdateSettings();
  };

  return (
    <div className="space-y-4">
      {/* LEXIA Brand & Philosophy Card */}
      <div className="rounded-xl border border-lx-border bg-lx-subtle p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2.5">
              <LexiaLogo variant="card" showKorean />
              <span className="rounded bg-lx-ink px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-surface">
                v{updateInfo?.current_version || '12.1.0'}
              </span>
            </div>
            <p className="text-[13px] font-semibold text-lx-ink-2">
              {churchTagline || '말씀·텍스트(Lexis) + 공간(-ia) — 문서와 책에서 지혜를 길어 올리는 지능형 작업실'}
            </p>
            <p className="text-[12px] leading-relaxed text-lx-muted">
              방대한 교회 규정집·회의록·양육 교재를 다단계 폴더와 재귀 규칙으로 정리하고, 원문 근거 100% 기반의 행정 Q&amp;A·공문 서식·부서 표준화·도서 해부 강의안까지 한 공간에서 완성합니다.
            </p>
          </div>
        </div>
        <div className="mt-3 grid gap-2 border-t border-lx-border pt-3 text-[11.5px] text-lx-ink-2 sm:grid-cols-3">
          <div className="rounded-lg bg-lx-elevated/80 px-3 py-2">
            <div className="font-semibold text-lx-ink">행정 Q&amp;A · 서식함</div>
            <div className="mt-0.5 text-lx-muted">헌법·정관·시행세칙 원문 근거 답변과 공문 자동 작성</div>
          </div>
          <div className="rounded-lg bg-lx-elevated/80 px-3 py-2">
            <div className="font-semibold text-lx-ink">행정 표준화실</div>
            <div className="mt-0.5 text-lx-muted">부서 자료 수집 · 투표 합의 · 정규 PDF 편찬</div>
          </div>
          <div className="rounded-lg bg-lx-elevated/80 px-3 py-2">
            <div className="font-semibold text-lx-ink">강의 준비실</div>
            <div className="mt-0.5 text-lx-muted">저자 의도 해부 · 블록 강의안 · 학습지 · 인포그래픽</div>
          </div>
        </div>
      </div>

      {/* Current Version & Manual Check Card */}
      <div className="rounded-xl border border-lx-border bg-lx-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-lx-ink">
              LEXIA (렉시아){' '}
              <span className="rounded-md bg-lx-ink px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-surface">
                v{updateInfo?.current_version || '12.1.0'}
              </span>
            </p>
            <p className="mt-1 text-[11.5px] text-lx-muted">
              실행 환경:{' '}
              {updateInfo?.install_mode === 'frozen_installed'
                ? 'Windows 공식 설치본'
                : updateInfo?.install_mode === 'frozen_portable'
                  ? 'Windows 포터블 EXE'
                  : '개발 소스 실행'}
              {updateInfo?.last_checked_at
                ? ` · 최근 확인: ${updateInfo.last_checked_at.slice(0, 16).replace('T', ' ')}`
                : ''}
            </p>
          </div>
          <button
            type="button"
            disabled={checkingUpdate}
            onClick={() => void handleCheckUpdatesNow()}
            className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3.5 py-2 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-50"
          >
            {checkingUpdate ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            <span>지금 업데이트 확인</span>
          </button>
        </div>
      </div>

      {/* Hoisted Progress & Staged Apply (works for BOTH online releases AND offline .zip patches!) */}
      {(showProgressCard || showStagedApply) && (
        <div className="space-y-2.5 rounded-xl border border-lx-accent-border bg-lx-surface p-4">
          {showProgressCard && progress && (
            <div
              className={`space-y-1.5 rounded-lg border p-3 ${
                progress.status === 'error'
                  ? 'border-lx-danger-ink/30 bg-lx-danger-bg'
                  : 'border-lx-accent-border bg-lx-accent-soft/50'
              }`}
            >
              <div className="flex items-center justify-between text-xs font-semibold text-lx-ink">
                <span className={progress.status === 'error' ? 'text-lx-danger-ink' : ''}>
                  {updateRestarting
                    ? '새 버전 적용 후 자동 재시작 대기 중...'
                    : progress.status === 'error'
                      ? progress.error || progress.message || '업데이트 준비 중 오류가 발생했습니다.'
                      : progress.message}
                </span>
                {progress.status !== 'error' && (
                  <span className="tabular-nums text-lx-accent">{progress.progress_pct}%</span>
                )}
              </div>
              {progress.status !== 'error' && (
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-lx-pill">
                  <div
                    className="h-full rounded-full bg-lx-accent transition-all"
                    style={{ width: `${Math.max(4, progress.progress_pct)}%` }}
                  />
                </div>
              )}
            </div>
          )}

          {showStagedApply && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={busyAction || updateRestarting}
                onClick={() => void handleApplyStagedUpdate()}
                className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-2 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>DB 백업 후 적용 · 재시작</span>
              </button>
            </div>
          )}
        </div>
      )}

      {/* Release Notes & Optional Update Action */}
      {updateInfo?.latest ? (
        <div className="space-y-3 rounded-xl border border-lx-border bg-lx-elevated p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                className={`chip-nowrap rounded-full px-2.5 py-0.5 text-[11.5px] font-semibold ${
                  updateInfo.update_available
                    ? 'bg-lx-accent text-lx-accent-ink'
                    : 'bg-lx-positive-bg text-lx-positive-ink'
                }`}
              >
                {updateInfo.update_available
                  ? `새 버전 v${updateInfo.latest.version} 출시됨`
                  : `최신 버전 (v${updateInfo.latest.version})`}
              </span>
              {updateInfo.latest.published_at && (
                <span className="text-[11.5px] text-lx-muted">
                  {updateInfo.latest.published_at.slice(0, 10)}
                </span>
              )}
            </div>
            {updateInfo.latest.release_url && (
              <a
                href={updateInfo.latest.release_url}
                target="_blank"
                rel="noopener noreferrer"
                className="chip-nowrap inline-flex items-center gap-1 text-[11.5px] font-medium text-lx-accent hover:underline"
              >
                <span>GitHub 릴리즈 보기</span>
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>

          <div className="max-h-52 overflow-y-auto rounded-lg border border-lx-border bg-lx-surface p-3.5 text-xs leading-relaxed text-lx-ink">
            <MarkdownView content={updateInfo.latest.notes_md || ''} />
          </div>

          {isAdmin && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {!updateInfo.progress.staged_ready && updateInfo.update_available && updateInfo.latest.assets?.win_patch_zip?.url ? (
                <button
                  type="button"
                  disabled={
                    busyAction ||
                    updateInfo.progress.status === 'downloading' ||
                    updateInfo.progress.status === 'verifying'
                  }
                  onClick={() => void handleStartUpdateDownload()}
                  className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-2 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-50"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>이 버전 선택 업데이트 다운로드</span>
                </button>
              ) : null}

              {updateInfo.update_available && (
                <button
                  type="button"
                  disabled={busyAction || skipping}
                  onClick={async () => {
                    setSkipping(true);
                    setLocalErr('');
                    try {
                      await api.skipUpdateVersion(updateInfo.latest!.version);
                      await handleCheckUpdatesNow();
                    } catch (err) {
                      setLocalErr(err instanceof Error ? err.message : '버전 건너뛰기 실패');
                    } finally {
                      setSkipping(false);
                    }
                  }}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs font-medium text-lx-ink-2 hover:bg-lx-hover disabled:opacity-45"
                >
                  <SkipForward className="h-3.5 w-3.5" />
                  <span>이 버전 건너뛰기</span>
                </button>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-xl border border-dashed border-lx-border-strong p-5 text-center text-xs text-lx-muted">
          {updateInfo?.error || '상단의 [지금 업데이트 확인] 버튼을 눌러 최신 릴리즈를 확인할 수 있습니다.'}
        </div>
      )}

      {localErr && (
        <div className="rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-xs text-lx-danger-ink">
          {localErr}
        </div>
      )}

      {/* Safety Guarantee & Offline Patch Upload */}
      {isAdmin && (
        <div className="space-y-3 rounded-xl border border-lx-border p-4">
          <div className="flex items-start gap-2 text-[11.5px] text-lx-ink-2">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-lx-accent" />
            <span>
              모든 업데이트는 <strong>사용자 선택형</strong>이며, 적용 직전 <code>church_search.db</code>를 자동 백업하고 <code>data/</code> 폴더는 절대 건드리지 않습니다. 적용 실패 시 이전 버전으로 자동 롤백됩니다.
            </span>
          </div>

          {/* Offline Patch ZIP Upload */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-lx-border pt-3">
            <div>
              <p className="text-xs font-semibold text-lx-ink">오프라인 업데이트 파일(.zip) 직접 적용</p>
              <p className="text-[11.5px] text-lx-muted">인터넷이 없는 PC에서는 전달받은 패치 ZIP을 직접 올려 업데이트할 수 있습니다</p>
            </div>
            <label
              className={`chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-semibold text-lx-ink ${
                busyAction || updateRestarting ? 'cursor-not-allowed opacity-45' : 'cursor-pointer hover:bg-lx-hover'
              }`}
            >
              <Upload className="h-3.5 w-3.5" />
              <span>패치 ZIP 선택</span>
              <input
                type="file"
                accept=".zip"
                disabled={busyAction || updateRestarting}
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleUploadOfflinePatch(f);
                  e.target.value = '';
                }}
              />
            </label>
          </div>

          {/* Update Channel Configuration */}
          <div className="space-y-2.5 border-t border-lx-border pt-3">
            <label className="flex cursor-pointer items-center justify-between gap-3">
              <div>
                <p className="text-xs font-semibold text-lx-ink">앱 시작 시 새 버전 알림 자동 확인</p>
                <p className="text-[11.5px] text-lx-muted">끄면 수동으로 [지금 업데이트 확인]을 누를 때만 확인합니다</p>
              </div>
              <input
                type="checkbox"
                checked={updateAutoCheck}
                onChange={(e) => setUpdateAutoCheck(e.target.checked)}
                className="h-4 w-4 accent-lx-accent"
              />
            </label>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink">업데이트 수신 채널</label>
                <select
                  value={updateChannel}
                  onChange={(e) => setUpdateChannel(e.target.value as 'github' | 'custom')}
                  className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs text-lx-ink"
                >
                  <option value="github">GitHub 공식 릴리즈 (어디서든 배포 · 권장)</option>
                  <option value="custom">사용자 지정 피드 URL (Tailscale/교회 서버)</option>
                </select>
              </div>
              {updateChannel === 'github' ? (
                <div>
                  <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink">GitHub 저장소</label>
                  <input
                    type="text"
                    value={updateRepo}
                    onChange={(e) => setUpdateRepo(e.target.value)}
                    placeholder="Anomi-LCB/mokpo-sarang-church-qa"
                    className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs text-lx-ink"
                  />
                </div>
              ) : (
                <div>
                  <label className="mb-1 block text-[11.5px] font-semibold text-lx-ink">커스텀 매니페스트 URL</label>
                  <input
                    type="url"
                    value={updateCustomUrl}
                    onChange={(e) => setUpdateCustomUrl(e.target.value)}
                    placeholder="https://.../api/updates/local-manifest.json"
                    className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs text-lx-ink"
                  />
                </div>
              )}
            </div>

            <button
              type="button"
              disabled={busyAction}
              onClick={() => void handleSaveSettingsValidated()}
              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-3.5 py-1.5 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-45"
            >
              <Save className="h-3.5 w-3.5" />
              <span>업데이트 채널 설정 저장</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
