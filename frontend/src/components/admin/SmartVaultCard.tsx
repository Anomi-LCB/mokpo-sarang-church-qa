import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Cpu, RefreshCw, ShieldCheck, Zap } from 'lucide-react';
import { api } from '../../api';

type VaultStatus = Awaited<ReturnType<typeof api.getSmartVaultStatus>>;

const fmtBytes = (b?: number) => {
  const n = b || 0;
  if (n >= 1024 * 1024 * 1024) return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(2)} MB`;
  if (n >= 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${n} B`;
};

export const SmartVaultCard: React.FC = () => {
  const [status, setStatus] = useState<VaultStatus | null>(null);
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  const load = useCallback(async () => {
    setLoadError('');
    try {
      const res = await api.getSmartVaultStatus();
      setStatus(res);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : '스마트 볼트 상태를 불러오지 못했습니다.');
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const togglePolicy = async (key: string, val: boolean) => {
    setBusy(true);
    try {
      await api.updateStoragePolicyPatch({ [key]: val });
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '정책 저장 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleRunOptimize = async () => {
    setBusy(true);
    setMsg('');
    try {
      const res = await api.runSmartVaultOptimize();
      await load();
      setMsg(
        `무손실 최적화 완료: ${fmtBytes(res.total_saved_bytes)} 절감 · 중복 ${res.cas_dedup.deduped_files}건 정리 · 무결성 ${res.integrity.valid}/${res.integrity.checked} (${res.integrity.accelerator})`
      );
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '최적화 실행 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async () => {
    setBusy(true);
    setMsg('');
    try {
      const res = await api.verifySmartVaultIntegrity();
      await load();
      setMsg(
        res.ok
          ? `무결성 정상: ${res.valid}/${res.checked}건 (${res.accelerator} · ${res.elapsed_ms}ms)`
          : `주의: 변조 ${res.corrupted_count}건 · 누락 ${res.missing_count}건 발견`
      );
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '무결성 검증 실패');
    } finally {
      setBusy(false);
    }
  };

  const pol = status?.policy || {};
  const rustOn = Boolean(status?.rust_accelerator.available);
  const lastV = status?.last_verify;

  return (
    <div className="space-y-3 rounded-xl border border-black/[0.08] bg-lx-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-lx-ink">
          <ShieldCheck className="h-4 w-4 text-lx-accent" />
          <span>무손실 스마트 볼트 · 중복 제거</span>
          <span
            className={`chip-nowrap inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-semibold ${
              rustOn
                ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200/70'
                : 'bg-lx-subtle text-lx-muted ring-1 ring-black/[0.08]'
            }`}
          >
            <Cpu className="h-3 w-3" />
            {rustOn ? 'Rust 네이티브 가속' : 'Python 해시 엔진'}
          </span>
          <span className="chip-nowrap rounded-full bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
            100% 무손실 보호
          </span>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={() => void load()}
          title="상태 새로고침"
          className="lx-focus-ring rounded-md p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-ink disabled:opacity-45"
        >
          <RefreshCw className="h-3.5 w-3.5" />
        </button>
      </div>

      {loadError && !status ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-lx-danger-ink/30 bg-lx-danger-bg px-3 py-2 text-[11.5px] text-lx-danger-ink">
          <span>{loadError}</span>
          <button
            type="button"
            onClick={() => void load()}
            className="chip-nowrap rounded border border-lx-danger-ink/30 bg-lx-surface px-2 py-0.5 font-semibold hover:bg-lx-hover"
          >
            다시 시도
          </button>
        </div>
      ) : status ? (
        <>
        <div className="grid grid-cols-2 gap-2 text-[11.5px]">
          <div className="rounded-lg bg-lx-subtle px-3 py-2">
            <span className="text-lx-muted">중복 파일 정리 절감</span>
            <p className="mt-0.5 font-semibold tabular-nums text-lx-ink">
              {fmtBytes(status.cas_saved_bytes)}{' '}
              <span className="font-normal text-lx-muted">({status.cas_blobs_count} 블롭)</span>
            </p>
          </div>
          <div className="rounded-lg bg-lx-subtle px-3 py-2">
            <span className="text-lx-muted">SHA-256 원장 관리</span>
            <p className="mt-0.5 font-semibold tabular-nums text-lx-ink">
              {status.ledger_files_count.toLocaleString()} 파일
            </p>
          </div>
          <div className="rounded-lg bg-lx-subtle px-3 py-2">
            <span className="text-lx-muted">최근 무결성 검증</span>
            <p className="mt-0.5 inline-flex items-center gap-1 font-semibold text-lx-ink">
              {lastV ? (
                <>
                  <CheckCircle2
                    className={`h-3.5 w-3.5 ${lastV.ok ? 'text-emerald-600' : 'text-red-600'}`}
                  />
                  <span>
                    {lastV.valid}/{lastV.checked} {lastV.ok ? '정상' : '점검 필요'}
                  </span>
                </>
              ) : (
                <span className="font-normal text-lx-muted">아직 미실행</span>
              )}
            </p>
          </div>
          <div className="rounded-lg bg-lx-subtle px-3 py-2">
            <span className="text-lx-muted">미디어 엔진 (ffmpeg)</span>
            <p className="mt-0.5 font-semibold text-lx-ink">
              {status.ffmpeg_available ? 'FLAC · faststart 활성' : '이미지 무손실 WebP만 활성'}
            </p>
          </div>
        </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1.5 border-t border-black/[0.06] pt-2.5 text-[11.5px] text-lx-ink-2">
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={Boolean(pol.strict_lossless)}
            disabled={busy}
            onChange={(e) => void togglePolicy('strict_lossless', e.target.checked)}
          />
          <span>100% 무손실 모드</span>
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={Boolean(pol.cas_dedup_enabled)}
            disabled={busy}
            onChange={(e) => void togglePolicy('cas_dedup_enabled', e.target.checked)}
          />
          <span>중복 파일 자동 제거</span>
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={Boolean(pol.auto_optimize_enabled)}
            disabled={busy}
            onChange={(e) => void togglePolicy('auto_optimize_enabled', e.target.checked)}
          />
          <span>24시간 자동 최적화</span>
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={Boolean(pol.auto_mirror_on_optimize)}
            disabled={busy}
            onChange={(e) => void togglePolicy('auto_mirror_on_optimize', e.target.checked)}
          />
          <span>최적화 후 클라우드 미러</span>
        </label>
      </div>
        </>
      ) : (
        <p className="text-[11.5px] text-lx-muted">볼트 상태를 불러오는 중...</p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleRunOptimize()}
          className="lx-focus-ring chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[11.5px] font-semibold text-lx-accent-ink hover:bg-lx-accent-hover disabled:opacity-45"
        >
          <Zap className="h-3.5 w-3.5" />
          <span>무손실 전체 최적화 실행</span>
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleVerify()}
          className="lx-focus-ring chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-elevated px-3 py-1.5 text-[11.5px] font-semibold text-lx-ink ring-1 ring-black/[0.12] hover:bg-lx-hover disabled:opacity-45"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          <span>SHA-256 무결성 검증</span>
        </button>
      </div>

      {msg && (
        <p className="rounded-lg bg-lx-accent-soft px-3 py-1.5 text-[11.5px] font-medium text-lx-accent">
          {msg}
        </p>
      )}
    </div>
  );
};
