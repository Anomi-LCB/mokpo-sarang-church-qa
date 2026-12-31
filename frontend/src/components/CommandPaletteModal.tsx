import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  FileEdit,
  FileText,
  FolderKanban,
  GraduationCap,
  Library,
  Loader2,
  MessageSquare,
  Moon,
  Search,
  Settings,
  Shield,
  SquarePen,
  Sun,
  Users,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { ChatSession, DocumentItem, FormItem, QuickSearchResult, StdBoard } from '../types';
import { LxEmptyState, LxSkeleton } from './ui/LxPrimitives';

export type CommandQuickAction =
  | 'new_chat'
  | 'library'
  | 'groups'
  | 'std'
  | 'lecture'
  | 'admin_os'
  | 'settings'
  | 'toggle_dark';

interface Props {
  notebookId: string;
  isDark?: boolean;
  onSelectDocument: (doc: DocumentItem) => void;
  onSelectForm: (form: FormItem) => void;
  onSelectSession: (session: ChatSession) => void;
  onSelectBoard: (board: StdBoard) => void;
  onQuickAction: (action: CommandQuickAction) => void;
  onClose: () => void;
}

type FlatItem =
  | { kind: 'doc'; key: string; item: DocumentItem }
  | { kind: 'form'; key: string; item: FormItem }
  | { kind: 'session'; key: string; item: ChatSession }
  | { kind: 'board'; key: string; item: StdBoard };

export const CommandPaletteModal: React.FC<Props> = ({
  notebookId,
  isDark = false,
  onSelectDocument,
  onSelectForm,
  onSelectSession,
  onSelectBoard,
  onQuickAction,
  onClose,
}) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [res, setRes] = useState<QuickSearchResult | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    const timer = window.setTimeout(() => {
      void api
        .quickSearch(query, notebookId, controller.signal)
        .then((data) => {
          if (!controller.signal.aborted) {
            setRes(data);
            setActiveIndex(0);
          }
        })
        .catch((err) => {
          if (!controller.signal.aborted) {
            setError(err instanceof Error ? err.message : '검색을 불러오지 못했습니다.');
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
    }, 120);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [query, notebookId]);

  const quickActions = useMemo<Array<{ id: CommandQuickAction; label: string; icon: React.ComponentType<{ className?: string }> }>>(() => {
    const all: Array<{ id: CommandQuickAction; label: string; icon: React.ComponentType<{ className?: string }> }> = [
      { id: 'new_chat', label: '새 대화', icon: SquarePen },
      { id: 'library', label: '전체 자료', icon: Library },
      { id: 'groups', label: '그룹', icon: Users },
      { id: 'std', label: '표준화실', icon: FolderKanban },
      { id: 'lecture', label: '강의 준비실', icon: GraduationCap },
      { id: 'admin_os', label: '행정 관리', icon: Shield },
      isDark
        ? { id: 'toggle_dark', label: '라이트', icon: Sun }
        : { id: 'toggle_dark', label: '다크', icon: Moon },
      { id: 'settings', label: '설정', icon: Settings },
    ];
    const q = query.trim().toLowerCase();
    if (!q) return all;
    return all.filter((a) => a.label.toLowerCase().includes(q));
  }, [isDark, query]);

  const flatItems = useMemo<FlatItem[]>(() => {
    const out: FlatItem[] = [];
    if (res) {
      for (const d of res.documents) out.push({ kind: 'doc', key: `doc:${d.id}`, item: d });
      for (const f of res.forms) out.push({ kind: 'form', key: `form:${f.id}`, item: f });
      for (const s of res.sessions) out.push({ kind: 'session', key: `sess:${s.id}`, item: s });
      for (const b of res.boards) out.push({ kind: 'board', key: `board:${b.id}`, item: b });
    }
    return out;
  }, [res]);

  const triggerFlatItem = (entry: FlatItem) => {
    if (entry.kind === 'doc') onSelectDocument(entry.item);
    else if (entry.kind === 'form') onSelectForm(entry.item);
    else if (entry.kind === 'session') onSelectSession(entry.item);
    else onSelectBoard(entry.item);
    onClose();
  };

  useEffect(() => {
    itemRefs.current[activeIndex]?.scrollIntoView({ block: 'nearest' });
  }, [activeIndex]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
        return;
      }
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'ArrowDown') {
        if (flatItems.length === 0) return;
        e.preventDefault();
        setActiveIndex((idx) => (idx + 1) % flatItems.length);
      } else if (e.key === 'ArrowUp') {
        if (flatItems.length === 0) return;
        e.preventDefault();
        setActiveIndex((idx) => (idx - 1 + flatItems.length) % flatItems.length);
      } else if (e.key === 'Enter') {
        if (loading) return;
        const current = flatItems[activeIndex];
        if (current) {
          e.preventDefault();
          triggerFlatItem(current);
        } else if (quickActions.length > 0 && query.trim()) {
          e.preventDefault();
          onQuickAction(quickActions[0].id);
          onClose();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, flatItems, activeIndex, loading, quickActions, query, onQuickAction]);

  const hasAny = flatItems.length > 0;
  let runningIdx = 0;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="빠른 검색 및 명령 팔레트"
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/45 p-4 pt-[10vh] backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        data-modal="command-palette"
        className="modal-enter flex max-h-[min(74dvh,560px)] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-lx-border-strong bg-lx-elevated text-lx-ink shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-center gap-2.5 border-b border-lx-border px-4 py-3">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-lx-accent-soft text-lx-accent">
            <Search className="h-3.5 w-3.5" />
          </div>
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="문서 · 서식 · 대화 · 과제 검색..."
            className="min-w-0 flex-1 bg-transparent text-[16px] text-lx-ink placeholder-[#a1a1aa] lx-focus-ring sm:text-sm"
          />
          {loading && <Loader2 className="h-4 w-4 shrink-0 animate-spin text-lx-faint" />}
          <kbd className="hidden rounded border border-black/[0.1] bg-lx-subtle px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-muted sm:inline">
            ESC
          </kbd>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="rounded p-1 text-lx-faint hover:bg-black/[0.05]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Quick Actions Bar — searchable & keyboard-linked */}
        {quickActions.length > 0 && (
          <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-lx-border bg-lx-rail px-4 py-2">
            {quickActions.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  onClose();
                  onQuickAction(id);
                }}
                className="lx-focus-ring chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-medium text-lx-ink transition hover:border-lx-accent-border hover:bg-lx-hover"
              >
                <Icon className="h-3 w-3 text-lx-accent" />
                <span>{label}</span>
              </button>
            ))}
          </div>
        )}

        {/* Results */}
        <div className="settings-scroll flex-1 space-y-4 overflow-y-auto p-4">
          {error ? (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-center text-xs text-red-700">
              {error}
            </div>
          ) : !res ? (
            <div className="space-y-2.5 p-2" aria-label="검색 준비 중">
              <LxSkeleton className="h-9 w-full rounded-lg" />
              <LxSkeleton className="h-9 w-5/6 rounded-lg" />
              <LxSkeleton className="h-9 w-4/5 rounded-lg" />
            </div>
          ) : !hasAny ? (
            <LxEmptyState
              compact
              icon={Search}
              title="일치하는 항목이 없습니다"
              hint="문서 제목, 서식명, 대화 키워드로 다시 검색해 보세요."
            />
          ) : (
            <>
              {res.documents.length > 0 && (
                <div>
                  <p className="mb-1.5 px-2 text-[11.5px] font-semibold text-lx-muted">
                    문서
                  </p>
                  <div className="space-y-0.5">
                    {res.documents.map((d) => {
                      const idx = runningIdx++;
                      const isActive = idx === activeIndex;
                      return (
                        <button
                          key={d.id}
                          ref={(el) => {
                            itemRefs.current[idx] = el;
                          }}
                          type="button"
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={() => {
                            onSelectDocument(d);
                            onClose();
                          }}
                          className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                            isActive ? 'bg-lx-accent-soft ring-1 ring-[var(--lx-accent-border)]' : 'hover:bg-lx-hover'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <FileText className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                            <span className="truncate font-semibold text-lx-ink">{d.title}</span>
                          </div>
                          <span className="chip-nowrap text-[11.5px] text-lx-faint">
                            {d.category} · {d.page_count}쪽
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {res.forms.length > 0 && (
                <div>
                  <p className="mb-1.5 px-2 text-[11.5px] font-semibold text-lx-muted">행정 서식 · 표 (바로 작성)</p>
                  <div className="space-y-0.5">
                    {res.forms.map((f) => {
                      const idx = runningIdx++;
                      const isActive = idx === activeIndex;
                      return (
                        <button
                          key={f.id}
                          ref={(el) => {
                            itemRefs.current[idx] = el;
                          }}
                          type="button"
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={() => {
                            onSelectForm(f);
                            onClose();
                          }}
                          className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                            isActive ? 'bg-lx-accent-soft ring-1 ring-[var(--lx-accent-border)]' : 'hover:bg-lx-hover'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <FileEdit className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                            <span className="truncate font-medium text-lx-ink">{f.title}</span>
                          </div>
                          <span className="chip-nowrap text-[11.5px] text-lx-faint">
                            {f.doc_title} p.{f.page_start}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {res.sessions.length > 0 && (
                <div>
                  <p className="mb-1.5 px-2 text-[11.5px] font-semibold text-lx-muted">저장된 대화 · 그룹 채팅방</p>
                  <div className="space-y-0.5">
                    {res.sessions.map((s) => {
                      const idx = runningIdx++;
                      const isActive = idx === activeIndex;
                      return (
                        <button
                          key={s.id}
                          ref={(el) => {
                            itemRefs.current[idx] = el;
                          }}
                          type="button"
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={() => {
                            onSelectSession(s);
                            onClose();
                          }}
                          className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                            isActive ? 'bg-lx-accent-soft ring-1 ring-[var(--lx-accent-border)]' : 'hover:bg-lx-hover'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <MessageSquare className="h-3.5 w-3.5 shrink-0 text-lx-ink-2" />
                            <span className="truncate font-medium text-lx-ink">{s.title}</span>
                          </div>
                          <span className="chip-nowrap text-[11.5px] text-lx-faint">
                            {s.group_name ? `[${s.group_name}]` : s.is_shared ? '전체 공유' : '내 대화'}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {res.boards.length > 0 && (
                <div>
                  <p className="mb-1.5 px-2 text-[11.5px] font-semibold text-lx-muted">행정 표준화 과제</p>
                  <div className="space-y-0.5">
                    {res.boards.map((b) => {
                      const idx = runningIdx++;
                      const isActive = idx === activeIndex;
                      return (
                        <button
                          key={b.id}
                          ref={(el) => {
                            itemRefs.current[idx] = el;
                          }}
                          type="button"
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={() => {
                            onSelectBoard(b);
                            onClose();
                          }}
                          className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                            isActive ? 'bg-lx-accent-soft ring-1 ring-[var(--lx-accent-border)]' : 'hover:bg-lx-hover'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <FolderKanban className="h-3.5 w-3.5 shrink-0 text-lx-accent" />
                            <span className="truncate font-medium text-lx-ink">{b.title}</span>
                          </div>
                          <span className="chip-nowrap text-[11.5px] text-lx-faint">
                            {b.group_name ? `[${b.group_name}] · ` : ''}
                            {b.category}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <div className="hidden shrink-0 items-center justify-between border-t border-black/[0.06] bg-lx-surface px-4 py-1.5 text-[11.5px] text-lx-muted sm:flex">
          <span>↑↓ 항목 이동 · Enter 열기</span>
          <span>ESC 닫기</span>
        </div>
      </div>
    </div>
  );
};
