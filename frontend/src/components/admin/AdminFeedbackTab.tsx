import React from 'react';
import { Bug, Check, Copy, Download, Lock, RefreshCw, Save, Trash2 } from 'lucide-react';
import type { FeedbackInboxResponse, FeedbackStatus } from '../../types';

interface AdminFeedbackTabProps {
  feedbackInbox: FeedbackInboxResponse | null;
  creatorPinInput: string;
  setCreatorPinInput: (v: string) => void;
  creatorErr: string;
  setCreatorErr: (v: string) => void;
  busyAction: boolean;
  unlockedCreatorPin: string;
  feedbackFilter: '' | FeedbackStatus;
  setFeedbackFilter: (v: '' | FeedbackStatus) => void;
  feedbackNotes: Record<number, string>;
  setFeedbackNotes: React.Dispatch<React.SetStateAction<Record<number, string>>>;
  newCreatorPin: string;
  setNewCreatorPin: (v: string) => void;
  relayUrl: string;
  setRelayUrl: (v: string) => void;
  relayTokenOut: string;
  setRelayTokenOut: (v: string) => void;
  copiedKey: string;
  copyText: (key: string, value: string) => void;
  handleUnlockCreatorInbox: (pinOverride?: string, statusOverride?: '' | FeedbackStatus) => Promise<void>;
  handleExportFeedbackJson: () => void;
  handleUpdateFeedbackItem: (id: number, status?: FeedbackStatus, note?: string) => Promise<void>;
  handleDeleteFeedbackItem: (id: number) => Promise<void>;
  handleSaveCreatorSettings: () => Promise<void>;
}

export const AdminFeedbackTab: React.FC<AdminFeedbackTabProps> = ({
  feedbackInbox,
  creatorPinInput,
  setCreatorPinInput,
  creatorErr,
  setCreatorErr,
  busyAction,
  unlockedCreatorPin,
  feedbackFilter,
  setFeedbackFilter,
  feedbackNotes,
  setFeedbackNotes,
  newCreatorPin,
  setNewCreatorPin,
  relayUrl,
  setRelayUrl,
  relayTokenOut,
  setRelayTokenOut,
  copiedKey,
  copyText,
  handleUnlockCreatorInbox,
  handleExportFeedbackJson,
  handleUpdateFeedbackItem,
  handleDeleteFeedbackItem,
  handleSaveCreatorSettings,
}) => {
  return (
    <div className="space-y-4">
      {!feedbackInbox ? (
        <div className="mx-auto max-w-sm space-y-3 rounded-xl border border-black/[0.08] bg-lx-surface p-5 text-center">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-lx-ink text-lx-surface">
            <Lock className="h-5 w-5" />
          </div>
          <div className="space-y-1">
            <h4 className="text-sm font-semibold text-lx-ink">제작자 전용 비공개 제보함</h4>
            <p className="text-[11.5px] text-lx-muted">
              사용자가 보낸 버그·불편·개선사항은 제작자 본인만 열람할 수 있습니다. (초기 암호: 관리자 PIN)
            </p>
          </div>
          <input
            type="password"
            value={creatorPinInput}
            onChange={(e) => {
              setCreatorPinInput(e.target.value);
              setCreatorErr('');
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                void handleUnlockCreatorInbox();
              }
            }}
            placeholder="제작자 전용 암호 입력"
            className="w-full rounded-lg border border-black/[0.12] bg-white px-3 py-2 text-center text-sm tracking-widest lx-focus-ring focus:border-lx-ink"
          />
          {creatorErr && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700">
              {creatorErr}
            </div>
          )}
          <button
            type="button"
            disabled={!creatorPinInput.trim() || busyAction}
            onClick={() => void handleUnlockCreatorInbox()}
            className="chip-nowrap w-full rounded-lg bg-lx-ink py-2 text-xs font-semibold text-lx-surface hover:opacity-90 disabled:opacity-45"
          >
            제보함 열기
          </button>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              {(
                [
                  { id: '', label: '전체' },
                  { id: 'open', label: '접수됨' },
                  { id: 'reviewing', label: '검토 중' },
                  { id: 'resolved', label: '해결 완료' },
                ] as const
              ).map((st) => (
                <button
                  key={st.id || 'all'}
                  type="button"
                  onClick={() => {
                    setFeedbackFilter(st.id);
                    void handleUnlockCreatorInbox(unlockedCreatorPin, st.id);
                  }}
                  className={`chip-nowrap rounded-md px-2.5 py-1 text-[11.5px] font-semibold transition ${
                    feedbackFilter === st.id
                      ? 'bg-lx-ink text-lx-surface'
                      : 'bg-lx-subtle text-lx-ink-2 hover:bg-lx-hover'
                  }`}
                >
                  {st.label}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={feedbackInbox.items.length === 0}
                onClick={handleExportFeedbackJson}
                className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover disabled:opacity-45"
              >
                <Download className="h-3 w-3" />
                <span>JSON 내보내기</span>
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleUnlockCreatorInbox(unlockedCreatorPin, feedbackFilter)}
                className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-medium text-lx-ink-2 hover:bg-lx-hover disabled:opacity-45"
              >
                <RefreshCw className="h-3 w-3" />
                <span>새로고침</span>
              </button>
            </div>
          </div>

          {feedbackInbox.items.length === 0 ? (
            <div className="rounded-xl border border-dashed border-black/[0.12] p-8 text-center text-xs text-lx-faint">
              접수된 제보가 없습니다.
            </div>
          ) : (
            <div className="space-y-2.5">
              {feedbackInbox.items.map((item) => (
                <div key={item.id} className="space-y-2 rounded-xl border border-black/[0.08] bg-white p-3.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="chip-nowrap inline-flex items-center gap-1 rounded bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-ink">
                          <Bug className="h-3 w-3 text-lx-accent" />
                          {item.category === 'bug'
                            ? '버그'
                            : item.category === 'ux'
                              ? '불편'
                              : item.category === 'feature'
                                ? '개선'
                                : '자료'}
                        </span>
                        <span className="text-xs font-semibold text-lx-ink">#{item.id} {item.title}</span>
                        {Boolean(item.relayed_remote) && (
                          <span className="chip-nowrap rounded bg-lx-accent-soft px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                            원격 PC
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-[11.5px] text-lx-faint">
                        {item.reporter_label} · {item.client_ip} · {String(item.created_at || '').slice(0, 16).replace('T', ' ')}
                        {item.app_version ? ` · v${item.app_version}` : ''}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <select
                        aria-label="제보 처리 상태"
                        disabled={busyAction}
                        value={item.status}
                        onChange={(e) => void handleUpdateFeedbackItem(item.id, e.target.value as FeedbackStatus)}
                        className="rounded-md border border-lx-border bg-lx-surface px-2 py-1 text-[11.5px] font-medium text-lx-ink disabled:opacity-45"
                      >
                        <option value="open">접수됨</option>
                        <option value="reviewing">검토 중</option>
                        <option value="resolved">해결 완료</option>
                      </select>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void handleDeleteFeedbackItem(item.id)}
                        aria-label="제보 삭제"
                        className="rounded p-1 text-lx-faint hover:bg-lx-danger-bg hover:text-lx-danger-ink disabled:opacity-45"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  <p className="whitespace-pre-wrap rounded-lg bg-lx-surface p-2.5 text-xs leading-relaxed text-lx-ink">
                    {item.description}
                  </p>

                  {(item.context_info || item.device_info) && (
                    <p className="truncate text-[11.5px] text-lx-faint">
                      진단: {[item.context_info, item.device_info].filter(Boolean).join(' | ')}
                    </p>
                  )}

                  <div className="flex items-center gap-1.5 pt-1">
                    <input
                      type="text"
                      value={feedbackNotes[item.id] ?? ''}
                      onChange={(e) => setFeedbackNotes({ ...feedbackNotes, [item.id]: e.target.value })}
                      placeholder="제작자 비공개 메모 입력..."
                      className="min-w-0 flex-1 rounded-md border border-black/[0.09] px-2.5 py-1 text-xs lx-focus-ring focus:border-lx-ink"
                    />
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() => void handleUpdateFeedbackItem(item.id, undefined, feedbackNotes[item.id] ?? '')}
                      className="chip-nowrap rounded-md bg-lx-ink px-2.5 py-1 text-[11.5px] font-medium text-lx-surface hover:opacity-90 disabled:opacity-45"
                    >
                      메모 저장
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Creator Separate Password & Multi-PC Relay Config */}
          <div className="space-y-3 rounded-xl border border-black/[0.08] bg-lx-surface p-4">
            <h4 className="text-xs font-semibold text-lx-ink">제작자 전용 암호 · 다른 PC 원격 제보 수신 설정</h4>
            <div className="rounded-lg border border-black/[0.07] bg-white p-2.5 text-[11.5px] text-lx-ink-2">
              <p className="font-semibold text-lx-ink">내 PC 제보 수신 토큰 (다른 PC에 입력하면 제보가 내 PC로 전달됨)</p>
              <div className="mt-1 flex items-center gap-1.5">
                <code className="min-w-0 flex-1 truncate rounded bg-lx-subtle px-2 py-1 text-[11.5px]">
                  {feedbackInbox.creator_relay_token}
                </code>
                <button
                  type="button"
                  onClick={() => copyText('ctok', feedbackInbox.creator_relay_token)}
                  className="shrink-0 rounded p-1 text-lx-ink-2 hover:bg-black/[0.06]"
                >
                  {copiedKey === 'ctok' ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                type="password"
                value={newCreatorPin}
                onChange={(e) => setNewCreatorPin(e.target.value)}
                placeholder={
                  feedbackInbox.has_custom_creator_pin
                    ? '제작자 전용 암호 변경 (설정됨)'
                    : '별도 제작자 전용 암호 설정 (선택)'
                }
                className="rounded-lg border border-black/[0.1] bg-white px-3 py-1.5 text-xs"
              />
              <input
                type="url"
                value={relayUrl}
                onChange={(e) => setRelayUrl(e.target.value)}
                placeholder="원격 제작자 PC 수신 주소 (선택 · 예: https://...ts.net)"
                className="rounded-lg border border-black/[0.1] bg-white px-3 py-1.5 text-xs"
              />
              <input
                type="text"
                value={relayTokenOut}
                onChange={(e) => setRelayTokenOut(e.target.value)}
                placeholder="원격 제작자 PC 수신 토큰 (다른 PC 설치본에서 전송용)"
                className="rounded-lg border border-black/[0.1] bg-white px-3 py-1.5 text-xs sm:col-span-2"
              />
            </div>
            <button
              type="button"
              disabled={busyAction}
              onClick={() => void handleSaveCreatorSettings()}
              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3.5 py-1.5 text-xs font-semibold text-lx-accent-ink hover:bg-lx-accent-hover"
            >
              <Save className="h-3.5 w-3.5" />
              <span>제작자 설정 저장</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
