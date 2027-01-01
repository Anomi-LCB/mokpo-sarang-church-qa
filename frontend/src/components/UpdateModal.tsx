import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowUpCircle,
  CheckCircle2,
  Download,
  ExternalLink,
  Loader2,
  RefreshCw,
  ShieldCheck,
  SkipForward,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { UpdateCheckResponse, UpdateProgress } from '../types';
import { MarkdownView } from './MarkdownView';

interface Props {
  info: UpdateCheckResponse;
  isAdmin: boolean;
  onSkipped: (version: string) => void;
  onClose: () => void;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.round(bytes / 1024)} KB`;
}

export const UpdateModal: React.FC<Props> = ({ info, isAdmin, onSkipped, onClose }) => {
  const [progress, setProgress] = useState<UpdateProgress>(info.progress);
  const [busy, setBusy] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const [restartStalled, setRestartStalled] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [errMsg, setErrMsg] = useState('');

  const latest = info.latest;
  const patchAsset = latest?.assets?.win_patch_zip || null;
  const installerAsset = latest?.assets?.win_installer_exe || null;

  useEffect(() => {
    setProgress(info.progress);
  }, [info.progress]);

  useEffect(() => {
    if (progress.status !== 'downloading' && progress.status !== 'verifying') return;
    let fails = 0;
    const timer = window.setInterval(() => {
      void api
        .getUpdateStatus()
        .then((res) => {
          fails = 0;
          setProgress(res.progress);
          if (res.progress.status === 'error' && res.progress.error) {
            setErrMsg(res.progress.error);
          }
        })
        .catch(() => {
          fails += 1;
          if (fails >= 3) {
            window.clearInterval(timer);
            setErrMsg('업데이트 상태를 불러오지 못했습니다. 네트워크 연결을 확인 후 다시 시도해 주세요.');
          }
        });
    }, 650);
    return () => window.clearInterval(timer);
  }, [progress.status]);

  useEffect(() => {
    if (!restarting) return;
    setRestartStalled(false);
    let sawOffline = false;
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      void fetch('/api/health', { cache: 'no-store' })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (data && data.status === 'ok' && data.version) {
            if (data.version !== info.current_version || sawOffline) {
              window.location.reload();
            }
          }
        })
        .catch(() => {
          sawOffline = true;
        });
      if (Date.now() - startedAt > 35000) {
        setRestartStalled(true);
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [restarting, info.current_version]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        if (!busy && (!restarting || restartStalled)) onClose();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [busy, restarting, restartStalled, onClose]);

  if (!latest) return null;

  const handleStartDownload = async () => {
    setBusy(true);
    setErrMsg('');
    setStatusMsg('');
    try {
      const res = await api.downloadUpdate();
      setProgress(res.progress);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : '업데이트 다운로드 시작 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleApply = async () => {
    setBusy(true);
    setErrMsg('');
    try {
      const res = await api.applyUpdate();
      setStatusMsg(res.message);
      if (res.restarting) {
        setRestarting(true);
      }
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : '업데이트 적용 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleSkip = async () => {
    if (busy || restarting) return;
    setBusy(true);
    try {
      await api.skipUpdateVersion(latest.version);
    } catch {
      // still save local skip
    } finally {
      setBusy(false);
    }
    onSkipped(latest.version);
    onClose();
  };

  const canAutoApply = Boolean(patchAsset?.url);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-3 backdrop-blur-xs sm:p-5"
      onClick={() => {
        if (!busy && (!restarting || restartStalled)) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="새 버전 업데이트 안내"
        className="modal-enter flex max-h-[90dvh] w-full max-w-xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-2 border-b border-lx-border bg-lx-surface px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-2">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-lx-accent-soft text-lx-accent">
              <ArrowUpCircle className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h3 className="truncate text-sm font-semibold text-lx-ink">새 버전 업데이트 안내</h3>
              <p className="text-[11.5px] text-lx-muted">
                현재 v{info.current_version} → 새 버전{' '}
                <span className="font-semibold text-lx-accent">v{latest.version}</span>
                {latest.published_at ? ` · ${latest.published_at.slice(0, 10)}` : ''}
                {patchAsset?.size_bytes ? ` · ${formatBytes(patchAsset.size_bytes)}` : ''}
              </p>
            </div>
          </div>
          {(!restarting || restartStalled) && (
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-lx-muted hover:bg-black/[0.06]"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <div className="flex items-start gap-2 rounded-xl border border-lx-accent-border bg-lx-accent/[0.04] px-3.5 py-2.5 text-[11.5px] text-lx-ink">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-lx-accent" />
            <span>
              <strong>선택형 안전 업데이트:</strong> 업데이트 전 기존 DB를 자동 백업하며, 저장된 문서·대화·설정·표준화실 자료는 100% 그대로 유지됩니다. 원하지 않으시면 나중에 하거나 건너뛸 수 있습니다.
            </span>
          </div>

          {/* Release Notes */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-semibold text-lx-ink">
                {latest.title || `v${latest.version} 업데이트 내용`}
              </h4>
              {latest.release_url && (
                <a
                  href={latest.release_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="chip-nowrap inline-flex items-center gap-1 text-[11.5px] font-medium text-lx-accent hover:underline"
                >
                  <span>릴리즈 상세</span>
                  <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
            <div className="max-h-60 overflow-y-auto rounded-xl border border-lx-border bg-lx-surface p-3.5 leading-relaxed text-lx-ink">
              <MarkdownView content={latest.notes_md || ''} size="compact" />
            </div>
          </div>

          {/* Live Download / Verification Progress */}
          {(progress.status === 'downloading' ||
            progress.status === 'verifying' ||
            progress.status === 'ready' ||
            progress.status === 'applying' ||
            restarting) && (
            <div className="space-y-2 rounded-xl border border-lx-border bg-lx-surface p-3.5">
              <div className="flex items-center justify-between text-xs font-semibold text-lx-ink">
                <span className="inline-flex items-center gap-1.5">
                  {progress.status === 'ready' && !restarting ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  ) : (
                    <span className="h-2.5 w-2.5 rounded-full bg-lx-accent" />
                  )}
                  <span>
                    {restarting
                      ? '새 버전 적용 후 프로그램을 재시작하고 있습니다...'
                      : progress.message || '업데이트 준비 중...'}
                  </span>
                </span>
                <span className="tabular-nums text-lx-accent">{progress.progress_pct}%</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-lx-pill">
                <div
                  className="h-full rounded-full bg-lx-accent transition-all duration-300"
                  style={{ width: `${Math.max(4, progress.progress_pct)}%` }}
                />
              </div>
              {progress.total_bytes > 0 && progress.status === 'downloading' && (
                <p className="text-[11.5px] text-lx-muted">
                  {formatBytes(progress.downloaded_bytes)} / {formatBytes(progress.total_bytes)}
                </p>
              )}
            </div>
          )}

          {statusMsg && (
            <div className="rounded-xl border border-lx-positive-ink/25 bg-lx-positive-bg px-3.5 py-2 text-xs text-lx-positive-ink">
              {statusMsg}
            </div>
          )}

          {restartStalled && (
            <div className="space-y-2 rounded-xl border border-lx-warn-ink/25 bg-lx-warn-bg px-3.5 py-2.5 text-xs text-lx-warn-ink">
              <p className="font-semibold">자동 재시작이 지연되고 있습니다.</p>
              <p className="text-[11.5px] leading-relaxed">
                Windows 권한 확인(UAC) 창이 뒤편에 숨어 있거나 취소된 경우일 수 있습니다. 작업표시줄의 방패 아이콘을 확인하시거나, 바탕화면의 <strong>LEXIA (렉시아)</strong> 아이콘을 다시 실행해 주세요. (기존 문서·DB는 자동 백업되어 안전합니다.)
              </p>
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-ink px-3 py-1.5 text-[11.5px] font-semibold text-lx-surface hover:opacity-90"
              >
                <RefreshCw className="h-3 w-3" />
                <span>지금 다시 연결 확인</span>
              </button>
            </div>
          )}

          {errMsg && (
            <div className="flex items-start gap-2 rounded-xl border border-lx-danger-ink/25 bg-lx-danger-bg px-3.5 py-2 text-xs text-lx-danger-ink">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errMsg}</span>
            </div>
          )}
        </div>

        {/* Footer — User-Optional Choices */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-lx-border bg-lx-surface px-5 py-3">
          <div className="flex items-center gap-1.5">
            {!restarting && (
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSkip()}
                  className="chip-nowrap inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-lx-muted hover:bg-lx-hover hover:text-lx-ink disabled:opacity-40"
                >
                  <SkipForward className="h-3.5 w-3.5" />
                  <span>이 버전 건너뛰기</span>
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={onClose}
                  className="chip-nowrap rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-xs font-medium text-lx-ink-2 hover:bg-lx-hover disabled:opacity-40"
                >
                  나중에
                </button>
              </>
            )}
          </div>

          <div className="flex items-center gap-2">
            {!isAdmin ? (
              <span className="text-[11.5px] font-medium text-lx-muted">
                관리자 PIN으로 로그인하면 바로 업데이트할 수 있습니다
              </span>
            ) : restarting ? (
              <span className="chip-nowrap inline-flex items-center gap-1.5 text-xs font-semibold text-lx-accent">
                <span className="h-2 w-2 rounded-full bg-lx-accent" />
                <span>재연결 대기 중...</span>
              </span>
            ) : progress.status === 'ready' && progress.staged_ready ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleApply()}
                className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-4 py-2 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>백업 후 적용 · 재시작</span>
              </button>
            ) : canAutoApply ? (
              <button
                type="button"
                disabled={busy || progress.status === 'downloading' || progress.status === 'verifying'}
                onClick={() => void handleStartDownload()}
                className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-4 py-2 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-50"
              >
                {progress.status === 'downloading' || progress.status === 'verifying' ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Download className="h-3.5 w-3.5" />
                )}
                <span>지금 업데이트</span>
              </button>
            ) : installerAsset?.url ? (
              <a
                href={installerAsset.url}
                target="_blank"
                rel="noopener noreferrer"
                className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-4 py-2 text-xs font-semibold text-lx-surface hover:opacity-90"
              >
                <Download className="h-3.5 w-3.5" />
                <span>설치파일 다운로드</span>
              </a>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
};
