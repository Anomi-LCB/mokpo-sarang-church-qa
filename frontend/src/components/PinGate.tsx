import React, { useState } from 'react';
import { Delete, Eye, EyeOff, KeyRound, Lock, QrCode, Server, User, WifiOff } from 'lucide-react';
import { api } from '../api';
import { LexiaLogo } from './LexiaLogo';

interface Props {
  hasOfflineCache?: boolean;
  onEnterOffline?: () => void;
  onSuccess: (role: 'member' | 'admin', label: string, ownerId: string, isDefaultPin: boolean) => void;
}

export const PinGate: React.FC<Props> = ({ hasOfflineCache = false, onEnterOffline, onSuccess }) => {
  const [authMode, setAuthMode] = useState<'pin' | 'qr'>('pin');
  const [pin, setPin] = useState('');
  const [label, setLabel] = useState('');
  const [pairCode, setPairCode] = useState('');
  const [deviceName, setDeviceName] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [showPin, setShowPin] = useState(false);

  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (loading) return;
    if (authMode === 'qr') {
      if (!pairCode.trim()) return;
      setLoading(true);
      setError('');
      try {
        const res = await api.redeemQrPair(pairCode.trim(), deviceName.trim() || label.trim());
        onSuccess(res.role, res.label, res.owner_id, Boolean(res.is_default_pin));
      } catch (err) {
        setError(err instanceof Error ? err.message : '1회용 페어링 코드가 만료되었거나 올바르지 않습니다.');
      } finally {
        setLoading(false);
      }
      return;
    }

    if (!pin.trim()) return;
    setLoading(true);
    setError('');
    try {
      const res = await api.login(pin.trim(), label.trim());
      onSuccess(res.role, res.label, res.owner_id, res.is_default_pin);
    } catch (err) {
      const msg = err instanceof Error ? err.message : '로그인에 실패했습니다.';
      setError(msg);
      if (msg.includes('PIN') || msg.includes('비밀번호') || msg.includes('일치') || msg.includes('401')) {
        setPin('');
      }
    } finally {
      setLoading(false);
    }
  };

  const pushDigit = (d: string) => {
    if (pin.length < 32) {
      setPin((p) => p + d);
      setError('');
    }
  };

  return (
    <div className="flex min-h-dvh w-full items-center justify-center bg-lx-canvas px-4 py-8">
      <div className="modal-enter w-full max-w-[380px] rounded-2xl border border-lx-border bg-lx-elevated p-7 shadow-[var(--lx-shadow-popover)]">
        <div className="mb-5 flex flex-col items-center text-center">
          <LexiaLogo variant="hero" showKorean />
          <p className="mt-2.5 text-[12px] text-lx-muted">
            문서와 책에서 지혜를 길어 올리는 지능형 작업실
          </p>
        </div>

        <div className="mb-4 grid grid-cols-2 gap-1 rounded-xl border border-lx-border bg-lx-rail p-1 text-xs">
          <button
            type="button"
            onClick={() => {
              setAuthMode('pin');
              setError('');
            }}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 font-semibold transition ${
              authMode === 'pin' ? 'bg-lx-elevated text-lx-ink shadow-2xs' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            <span>PIN 입장</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setAuthMode('qr');
              setError('');
            }}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 font-semibold transition ${
              authMode === 'qr' ? 'bg-lx-elevated text-lx-ink shadow-2xs' : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            <QrCode className="h-3.5 w-3.5" />
            <span>1회용 페어링</span>
          </button>
        </div>

        <form onSubmit={submit} className="space-y-3.5">
          {authMode === 'qr' ? (
            <>
              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-[11.5px] font-medium text-lx-muted">
                  <QrCode className="h-3.5 w-3.5 text-lx-faint" />
                  <span>관리자가 발급한 1회용 페어링 코드</span>
                </label>
                <input
                  type="text"
                  value={pairCode}
                  onChange={(e) => {
                    setPairCode(e.target.value);
                    setError('');
                  }}
                  placeholder="예: LX-9428-AB"
                  autoFocus
                  className="lx-focus-ring w-full rounded-xl border border-lx-border-strong bg-lx-surface px-3.5 py-2.5 text-center font-mono text-base font-semibold tracking-[0.14em] text-lx-ink"
                />
              </div>
              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-[11.5px] font-medium text-lx-muted">
                  <User className="h-3.5 w-3.5 text-lx-faint" />
                  <span>기기 별칭 (선택)</span>
                </label>
                <input
                  type="text"
                  value={deviceName}
                  onChange={(e) => setDeviceName(e.target.value)}
                  placeholder="예: 당회서기 아이패드"
                  className="lx-focus-ring w-full rounded-xl border border-lx-border bg-lx-rail px-3.5 py-2 text-[16px] text-lx-ink lg:text-sm"
                />
              </div>
            </>
          ) : (
            <>
              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-[11.5px] font-medium text-lx-muted">
                  <User className="h-3.5 w-3.5 text-lx-faint" />
                  <span>사용자 이름 (선택)</span>
                </label>
                <input
                  type="text"
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  placeholder="예: 김목사, 행정실"
                  className="lx-focus-ring w-full rounded-xl border border-lx-border bg-lx-rail px-3.5 py-2 text-[16px] text-lx-ink focus:border-lx-accent-border focus:bg-lx-surface lg:text-sm"
                />
              </div>

              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-[11.5px] font-medium text-lx-muted">
                  <KeyRound className="h-3.5 w-3.5 text-lx-faint" />
                  <span>PIN 또는 비밀번호</span>
                </label>
                <div className="relative">
                  <input
                    type={showPin ? 'text' : 'password'}
                    value={pin}
                    onChange={(e) => {
                      setPin(e.target.value);
                      setError('');
                    }}
                    placeholder="PIN / 비밀번호 입력"
                    autoFocus
                    className="lx-focus-ring w-full rounded-xl border border-lx-border-strong bg-lx-surface px-10 py-2.5 text-center text-base font-semibold tracking-[0.25em] text-lx-ink focus:border-lx-accent-border"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPin((v) => !v)}
                    aria-label={showPin ? '비밀번호 숨기기' : '비밀번호 보기'}
                    className="lx-focus-ring absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-lx-muted hover:text-lx-ink"
                  >
                    {showPin ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-1.5 pt-0.5">
                {['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => pushDigit(d)}
                    className="chip-nowrap rounded-lg border border-lx-border bg-lx-rail py-2.5 text-[15px] font-medium text-lx-ink transition hover:bg-lx-hover active:scale-[0.98]"
                  >
                    {d}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setPin('')}
                  className="chip-nowrap rounded-lg border border-lx-border bg-lx-rail py-2.5 text-xs font-medium text-lx-muted transition hover:bg-lx-hover"
                >
                  초기화
                </button>
                <button
                  type="button"
                  onClick={() => pushDigit('0')}
                  className="chip-nowrap rounded-lg border border-lx-border bg-lx-rail py-2.5 text-[15px] font-medium text-lx-ink transition hover:bg-lx-hover active:scale-[0.98]"
                >
                  0
                </button>
                <button
                  type="button"
                  onClick={() => setPin((p) => p.slice(0, -1))}
                  aria-label="지우기"
                  className="flex items-center justify-center rounded-lg border border-lx-border bg-lx-rail py-2.5 text-lx-muted transition hover:bg-lx-hover"
                >
                  <Delete className="h-4 w-4" />
                </button>
              </div>
            </>
          )}

          {error && (
            <div className="rounded-lg border border-lx-border bg-lx-danger-bg px-3 py-2 text-xs font-medium text-lx-danger-ink">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={(authMode === 'pin' ? !pin.trim() : !pairCode.trim()) || loading}
            className="chip-nowrap flex w-full items-center justify-center gap-2 rounded-xl bg-lx-accent py-2.5 text-sm font-semibold text-lx-accent-ink transition hover:opacity-90 disabled:opacity-40"
          >
            <Lock className="h-4 w-4" />
            <span>{loading ? '확인 중...' : authMode === 'qr' ? '페어링 코드로 입장' : '입장하기'}</span>
          </button>

          {hasOfflineCache && onEnterOffline && (
            <button
              type="button"
              onClick={onEnterOffline}
              className="chip-nowrap flex w-full items-center justify-center gap-1.5 rounded-xl border border-lx-border bg-lx-rail py-2 text-xs font-semibold text-lx-ink transition hover:bg-lx-hover"
            >
              <WifiOff className="h-3.5 w-3.5 text-lx-accent" />
              <span>저장된 오프라인 자료로 바로 검색</span>
            </button>
          )}

          {typeof window !== 'undefined' &&
            Boolean((window as unknown as { AndroidApp?: { openServerSettings?: () => void } }).AndroidApp?.openServerSettings) && (
              <button
                type="button"
                onClick={() =>
                  (window as unknown as { AndroidApp?: { openServerSettings?: () => void } }).AndroidApp?.openServerSettings?.()
                }
                className="chip-nowrap flex w-full items-center justify-center gap-1.5 rounded-xl border border-lx-border bg-transparent py-2 text-xs font-medium text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
              >
                <Server className="h-3.5 w-3.5" />
                <span>서버 주소 변경</span>
              </button>
            )}
        </form>
      </div>
    </div>
  );
};
