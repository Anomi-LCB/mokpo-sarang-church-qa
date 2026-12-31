import React, { useCallback, useEffect, useState } from 'react';
import { Calendar, Check, Cloud, Copy, Download, Gauge, RefreshCw, Save } from 'lucide-react';
import { api } from '../../api';

interface SyncBridgeState {
  mirror: {
    enabled: boolean;
    target_dir: string;
    keep_last: number;
    include_markdown: boolean;
    last_mirror_at: string;
    last_mirror_file: string;
    last_mirror_sha256: string;
    last_mirror_bytes: number;
    last_error: string;
  };
  ical: { token: string; feed_path: string };
  ai_budget: {
    month: string;
    monthly_token_limit: number;
    warn_threshold_pct: number;
    enforce_hard_cap: boolean;
    usage_pct: number;
    is_warning: boolean;
    is_exceeded: boolean;
    usage: {
      total_tokens: number;
      call_count: number;
      by_provider: Record<string, number>;
    };
  };
}

export const SyncBridgeCard: React.FC = () => {
  const [data, setData] = useState<SyncBridgeState | null>(null);
  const [mirrorDir, setMirrorDir] = useState('');
  const [keepLast, setKeepLast] = useState(7);
  const [includeMd, setIncludeMd] = useState(true);
  const [tokenLimit, setTokenLimit] = useState(0);
  const [hardCap, setHardCap] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [copiedIcal, setCopiedIcal] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api.getSyncBridgeStatus();
      setData(res);
      setMirrorDir(res.mirror.target_dir || '');
      setKeepLast(res.mirror.keep_last || 7);
      setIncludeMd(Boolean(res.mirror.include_markdown));
      setTokenLimit(res.ai_budget.monthly_token_limit || 0);
      setHardCap(Boolean(res.ai_budget.enforce_hard_cap));
    } catch {
      /* ignore silent load errors on older backends */
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleSaveMirror = async () => {
    setBusy(true);
    setMsg('');
    try {
      await api.saveMirrorConfig({
        enabled: Boolean(mirrorDir.trim()),
        target_dir: mirrorDir.trim(),
        keep_last: keepLast,
        include_markdown: includeMd,
      });
      await load();
      setMsg('미러 백업 설정 저장됨');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '설정 저장 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleRunMirror = async () => {
    setBusy(true);
    setMsg('');
    try {
      const res = await api.runMirrorBackup({
        target_dir: mirrorDir.trim() || undefined,
        keep_last: keepLast,
        include_markdown: includeMd,
      });
      await load();
      setMsg(`미러 완료: ${res.name} (${(res.bytes / 1024 / 1024).toFixed(2)} MB)`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '미러 백업 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleCopyIcal = async () => {
    if (!data?.ical.feed_path) return;
    const absUrl = `${window.location.origin}${data.ical.feed_path}`;
    try {
      await navigator.clipboard.writeText(absUrl);
      setCopiedIcal(true);
      window.setTimeout(() => setCopiedIcal(false), 1800);
    } catch {
      setMsg(absUrl);
    }
  };

  const handleRotateIcal = async () => {
    setBusy(true);
    try {
      await api.rotateIcalToken();
      await load();
      setMsg('캘린더 토큰 재발급됨');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '토큰 재발급 실패');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveBudget = async () => {
    setBusy(true);
    setMsg('');
    try {
      await api.saveAiBudget({
        monthly_token_limit: Math.max(0, Number(tokenLimit) || 0),
        enforce_hard_cap: hardCap,
      });
      await load();
      setMsg('AI 월간 한도 저장됨');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '한도 저장 실패');
    } finally {
      setBusy(false);
    }
  };

  const usedTok = data?.ai_budget.usage.total_tokens || 0;
  const pct = data?.ai_budget.usage_pct || 0;
  const barWidth = Math.min(100, Math.max(0, pct));

  return (
    <div className="space-y-4 rounded-xl border border-black/[0.08] bg-lx-surface p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-lx-ink">
          <Cloud className="h-4 w-4 text-lx-accent" />
          <span>동기화 · 캘린더 · AI 한도</span>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={() => void load()}
          title="새로고침"
          className="rounded-md p-1 text-lx-muted hover:bg-lx-hover hover:text-lx-ink disabled:opacity-45"
        >
          <RefreshCw className="h-3.5 w-3.5" />
        </button>
      </div>

      {msg && (
        <p className="rounded-lg bg-lx-accent-soft px-3 py-1.5 text-[11.5px] font-medium text-lx-accent">
          {msg}
        </p>
      )}

      {/* 1. Cloud Folder Mirror Backup */}
      <div className="space-y-2 rounded-lg bg-lx-subtle p-3">
        <div className="flex items-center justify-between text-[11.5px] font-semibold text-lx-ink">
          <span>클라우드 폴더 미러 백업 (OneDrive · Google Drive · NAS)</span>
          {data?.mirror.last_mirror_at && (
            <span className="text-[11.5px] font-normal text-lx-muted">
              최근 {data.mirror.last_mirror_at.replace('T', ' ').slice(0, 16)}
            </span>
          )}
        </div>
        <input
          type="text"
          value={mirrorDir}
          onChange={(e) => setMirrorDir(e.target.value)}
          placeholder="예: C:\Users\사용자\OneDrive\LEXIA-Backup"
          className="lx-focus-ring w-full rounded-lg border border-black/[0.12] bg-lx-surface px-3 py-1.5 text-xs text-lx-ink"
        />
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-1.5 text-lx-ink-2">
              <span>보관</span>
              <input
                type="number"
                min={1}
                max={50}
                value={keepLast}
                onChange={(e) => setKeepLast(Math.max(1, Math.min(50, Number(e.target.value) || 7)))}
                className="w-14 rounded border border-black/[0.12] bg-lx-surface px-1.5 py-0.5 text-center text-[11.5px]"
              />
              <span>건</span>
            </label>
            <label className="inline-flex items-center gap-1.5 text-lx-ink-2">
              <input
                type="checkbox"
                checked={includeMd}
                onChange={(e) => setIncludeMd(e.target.checked)}
              />
              <span>MD 포함</span>
            </label>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleSaveMirror()}
              className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink ring-1 ring-black/[0.1] hover:bg-lx-hover"
            >
              <Save className="h-3 w-3" />
              <span>저장</span>
            </button>
            <button
              type="button"
              disabled={busy || !mirrorDir.trim()}
              onClick={() => void handleRunMirror()}
              className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-accent px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent-ink disabled:opacity-45"
            >
              <Cloud className="h-3 w-3" />
              <span>지금 미러 백업</span>
            </button>
          </div>
        </div>
      </div>

      {/* 2. Unified iCal Feed */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-lx-subtle p-3">
        <div className="flex items-center gap-1.5 text-[11.5px] font-semibold text-lx-ink">
          <Calendar className="h-3.5 w-3.5 text-lx-accent" />
          <span>통합 일정 캘린더 (.ics 구독)</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={!data?.ical.feed_path}
            onClick={() => void handleCopyIcal()}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink ring-1 ring-black/[0.1] hover:bg-lx-hover"
          >
            {copiedIcal ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
            <span>{copiedIcal ? '복사됨' : '구독 주소 복사'}</span>
          </button>
          {data?.ical.feed_path && (
            <a
              href={data.ical.feed_path}
              download="lexia-church-calendar.ics"
              className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-surface px-2.5 py-1 text-[11.5px] font-semibold text-lx-ink ring-1 ring-black/[0.1] hover:bg-lx-hover"
            >
              <Download className="h-3 w-3" />
              <span>.ics</span>
            </a>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleRotateIcal()}
            className="chip-nowrap rounded-lg px-2 py-1 text-[11.5px] font-medium text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
          >
            재발급
          </button>
        </div>
      </div>

      {/* 3. AI Monthly Token Budget Guard */}
      <div className="space-y-2 rounded-lg bg-lx-subtle p-3">
        <div className="flex items-center justify-between gap-2 text-[11.5px]">
          <span className="inline-flex items-center gap-1.5 font-semibold text-lx-ink">
            <Gauge className="h-3.5 w-3.5 text-lx-accent" />
            <span>AI 월간 토큰 한도 ({data?.ai_budget.month || '-'})</span>
          </span>
          <span className="tabular-nums text-lx-ink-2">
            {usedTok.toLocaleString()} / {tokenLimit > 0 ? tokenLimit.toLocaleString() : '무제한'}
          </span>
        </div>
        {tokenLimit > 0 && (
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-black/[0.08]">
            <div
              className={`h-full rounded-full transition-all ${
                data?.ai_budget.is_exceeded
                  ? 'bg-red-600'
                  : data?.ai_budget.is_warning
                    ? 'bg-amber-500'
                    : 'bg-lx-accent'
              }`}
              style={{ width: `${barWidth}%` }}
            />
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-1.5 text-lx-ink-2">
              <span>상한</span>
              <input
                type="number"
                min={0}
                step={50000}
                value={tokenLimit}
                onChange={(e) => setTokenLimit(Math.max(0, Number(e.target.value) || 0))}
                className="w-28 rounded border border-black/[0.12] bg-lx-surface px-2 py-0.5 text-right text-[11.5px] tabular-nums"
              />
              <span>토큰</span>
            </label>
            <label className="inline-flex items-center gap-1.5 text-lx-ink-2">
              <input
                type="checkbox"
                checked={hardCap}
                onChange={(e) => setHardCap(e.target.checked)}
              />
              <span>초과 시 오프라인 전환</span>
            </label>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSaveBudget()}
            className="chip-nowrap inline-flex items-center gap-1 rounded-lg bg-lx-ink px-2.5 py-1 text-[11.5px] font-semibold text-lx-surface"
          >
            <Save className="h-3 w-3" />
            <span>저장</span>
          </button>
        </div>
      </div>
    </div>
  );
};
