import React, { useRef, useState } from 'react';
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  Copy,
  Folder,
  Lock,
  Plus,
  ScanText,
  Settings2,
  Trash2,
  Upload,
} from 'lucide-react';
import type {
  BookBlueprint,
  LectureBookSummary,
  LectureBoundDoc,
  LectureCourse,
  LecturePlan,
  LibraryFolder,
} from '../../types';
import { STATUS_META } from './constants';

interface LectureLeftRailProps {
  open: boolean;
  tab: 'lectures' | 'toc';
  onTabChange: (t: 'lectures' | 'toc') => void;
  courses: LectureCourse[];
  plans: LecturePlan[];
  ownerId: string;
  activePlanId: string | null;
  activeCourseId: string | null;
  onSelectPlan: (planId: string) => void;
  onSelectCourse: (courseId: string) => void;
  onOpenNewLecture: () => void;
  onOpenNewSeries: () => void;
  onForkPlan: (planId: string) => void;
  onDeletePlan: (planId: string) => void;
  onForkCourse: (courseId: string) => void;
  onDeleteCourse: (courseId: string) => void;
  folders: LibraryFolder[];
  selectedFolderId: string;
  onSelectFolderId: (id: string) => void;
  books: LectureBookSummary[];
  totalBookCount: number;
  boundDocs: LectureBoundDoc[];
  activeBookId: string;
  onSelectBook: (docId: string) => void;
  onToggleBindBook: (doc: LectureBookSummary) => void;
  blueprint: BookBlueprint | null;
  activePage: number;
  onJumpToChapter: (pageStart: number, docId: string) => void;
  onOpenTocEditor: () => void;
  onOpenBlueprint: () => void;
  onUploadBookFile?: (file: File) => Promise<void>;
}

export const LectureLeftRail: React.FC<LectureLeftRailProps> = ({
  open,
  tab,
  onTabChange,
  courses,
  plans,
  ownerId,
  activePlanId,
  activeCourseId,
  onSelectPlan,
  onSelectCourse,
  onOpenNewLecture,
  onOpenNewSeries,
  onForkPlan,
  onDeletePlan,
  onForkCourse,
  onDeleteCourse,
  folders,
  selectedFolderId,
  onSelectFolderId,
  books,
  totalBookCount,
  boundDocs,
  activeBookId,
  onSelectBook,
  onToggleBindBook,
  blueprint,
  activePage,
  onJumpToChapter,
  onOpenTocEditor,
  onOpenBlueprint,
  onUploadBookFile,
}) => {
  const [secOpen, setSecOpen] = useState({ series: true, single: true, bank: true });
  const [bookListOpen, setBookListOpen] = useState(true);
  const [boundOnly, setBoundOnly] = useState(false);
  const [uploading, setUploading] = useState(false);
  const uploadInputRef = useRef<HTMLInputElement>(null);

  if (!open) return null;

  const isMine = (p: { owner_id?: string }) => !p.owner_id || !ownerId || p.owner_id === ownerId;
  const myCourses = courses.filter((c) => isMine(c));
  const mySinglePlans = plans.filter((p) => isMine(p) && !p.course_id);
  const bankPlans = plans.filter((p) => !isMine(p) && (p.is_shared || !!p.group_id));
  const bankCourses = courses.filter((c) => !isMine(c) && (c.is_shared || !!c.group_id));
  const boundSet = new Set(boundDocs.map((d) => d.doc_id));
  const folderBookIds = new Set(books.map((b) => b.doc_id));
  const folderBookMap = new Map(books.map((b) => [b.doc_id, b]));
  const toFallbackSummary = (bd: LectureBoundDoc): LectureBookSummary => ({
    doc_id: bd.doc_id,
    title: bd.title,
    category: '',
    folder_id: '',
    page_count: 0,
    file_type: '',
    has_blueprint: false,
    blueprint_status: '',
    chapter_count: 0,
    analyzed_chapters: 0,
    toc_source: '',
    toc_locked: false,
    ai_engine: '',
    updated_at: '',
  });
  const crossFolderBound = boundDocs
    .filter((bd) => !folderBookIds.has(bd.doc_id))
    .map((bd) => ({ book: toFallbackSummary(bd), isOtherFolder: true }));
  const visibleBooks: Array<{ book: LectureBookSummary; isOtherFolder: boolean }> = boundOnly
    ? boundDocs.map((bd) => {
        const match = folderBookMap.get(bd.doc_id);
        return { book: match || toFallbackSummary(bd), isOtherFolder: !match };
      })
    : [
        ...crossFolderBound,
        ...books
          .filter((b) => boundSet.has(b.doc_id))
          .map((book) => ({ book, isOtherFolder: false })),
        ...books
          .filter((b) => !boundSet.has(b.doc_id))
          .map((book) => ({ book, isOtherFolder: false })),
      ];

  return (
    <aside className="fixed inset-y-0 left-0 z-40 flex h-full w-[264px] max-w-[85vw] shrink-0 flex-col border-r border-lx-border bg-lx-rail shadow-xl lg:static lg:z-auto lg:w-[264px] xl:w-[280px] lg:shadow-none">
      {/* Segmented Rail Switch */}
      <div className="shrink-0 border-b border-lx-border p-2.5">
        <div className="flex rounded-[7px] border border-lx-border bg-lx-pill p-0.5">
          <button
            type="button"
            onClick={() => onTabChange('lectures')}
            className={`flex-1 rounded-[5px] py-1 text-[12px] font-semibold transition ${
              tab === 'lectures'
                ? 'bg-lx-elevated text-lx-ink shadow-[var(--lx-shadow-xs)]'
                : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            내 강의
          </button>
          <button
            type="button"
            onClick={() => onTabChange('toc')}
            className={`flex-1 rounded-[5px] py-1 text-[12px] font-semibold transition ${
              tab === 'toc'
                ? 'bg-lx-elevated text-lx-ink shadow-[var(--lx-shadow-xs)]'
                : 'text-lx-muted hover:text-lx-ink'
            }`}
          >
            교재 · 목차
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2.5">
        {tab === 'lectures' ? (
          <div className="space-y-3">
            {/* Quick Create Row */}
            <div className="flex gap-1.5 px-0.5">
              <button
                type="button"
                onClick={onOpenNewLecture}
                className="flex flex-1 items-center justify-center gap-1 rounded-[6px] bg-lx-ink px-2 py-1.5 text-[11.5px] font-semibold text-lx-surface hover:opacity-90 bg-lx-ink "
              >
                <Plus className="h-3.5 w-3.5" /> 새 강의
              </button>
              <button
                type="button"
                onClick={onOpenNewSeries}
                className="flex flex-1 items-center justify-center gap-1 rounded-[6px] border border-lx-border bg-lx-surface px-2 py-1.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
              >
                <Plus className="h-3.5 w-3.5" /> 새 시리즈
              </button>
            </div>

            {/* Section 1: 시리즈 과정 */}
            <div>
              <button
                type="button"
                onClick={() => setSecOpen((s) => ({ ...s, series: !s.series }))}
                className="flex w-full items-center gap-1 px-1.5 py-1 text-[11.5px] font-semibold tracking-wide text-lx-muted"
              >
                {secOpen.series ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                시리즈 과정 ({myCourses.length})
              </button>
              {secOpen.series && (
                <div className="mt-0.5 space-y-0.5">
                  {myCourses.length === 0 ? (
                    <div className="px-2 py-1.5 text-[11.5px] text-lx-faint">등록된 시리즈가 없습니다.</div>
                  ) : (
                    myCourses.map((c) => {
                      const done = c.curriculum.filter((w) => w.status === 'completed').length;
                      return (
                        <div
                          key={c.id}
                          onClick={() => onSelectCourse(c.id)}
                          className={`group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 transition ${
                            activeCourseId === c.id
                              ? 'bg-lx-surface shadow-sm ring-1 ring-lx-border'
                              : 'hover:bg-lx-hover'
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12.5px] font-semibold text-lx-ink">
                              {c.title}
                            </div>
                            <div className="text-[11.5px] text-lx-muted">
                              {c.total_weeks}주 · {done}/{c.curriculum.length} 완료
                            </div>
                          </div>
                          <button
                            type="button"
                            title="과정 삭제"
                            onClick={(e) => {
                              e.stopPropagation();
                              onDeleteCourse(c.id);
                            }}
                            className="mac-hover-reveal inline-flex shrink-0 rounded p-1 text-lx-faint hover:bg-lx-danger-bg hover:text-lx-danger-ink"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              )}
            </div>

            {/* Section 2: 단회 강의·설교 */}
            <div>
              <button
                type="button"
                onClick={() => setSecOpen((s) => ({ ...s, single: !s.single }))}
                className="flex w-full items-center gap-1 px-1.5 py-1 text-[11.5px] font-semibold tracking-wide text-lx-muted"
              >
                {secOpen.single ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                단회 강의 · 설교 ({mySinglePlans.length})
              </button>
              {secOpen.single && (
                <div className="mt-0.5 space-y-0.5">
                  {mySinglePlans.length === 0 ? (
                    <div className="px-2 py-1.5 text-[11.5px] text-lx-faint">아직 작성된 강의가 없습니다.</div>
                  ) : (
                    mySinglePlans.map((p) => {
                      const sm = STATUS_META[p.status] || STATUS_META.draft;
                      return (
                        <div
                          key={p.id}
                          onClick={() => onSelectPlan(p.id)}
                          className={`group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 transition ${
                            activePlanId === p.id && !activeCourseId
                              ? 'bg-lx-surface shadow-sm ring-1 ring-lx-border'
                              : 'hover:bg-lx-hover'
                          }`}
                        >
                          <div className="min-w-0 flex-1 pr-1">
                            <div className="truncate text-[12.5px] font-medium text-lx-ink">
                              {p.title}
                            </div>
                            <div className="mt-0.5 flex items-center gap-1.5 text-[11.5px] text-lx-faint">
                              <span className={`rounded border px-1 py-0 text-[11.5px] font-semibold ${sm.cls}`}>
                                {sm.label}
                              </span>
                              <span className="truncate">{p.doc_title}</span>
                            </div>
                          </div>
                          <button
                            type="button"
                            title="삭제"
                            onClick={(e) => {
                              e.stopPropagation();
                              onDeletePlan(p.id);
                            }}
                            className="mac-hover-reveal inline-flex shrink-0 rounded p-1 text-lx-faint hover:bg-lx-danger-bg hover:text-lx-danger-ink"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              )}
            </div>

            {/* Section 3: 팀 강의 은행 */}
            <div>
              <button
                type="button"
                onClick={() => setSecOpen((s) => ({ ...s, bank: !s.bank }))}
                className="flex w-full items-center gap-1 px-1.5 py-1 text-[11.5px] font-semibold tracking-wide text-lx-muted"
              >
                {secOpen.bank ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                팀 강의 은행 ({bankPlans.length + bankCourses.length})
              </button>
              {secOpen.bank && (
                <div className="mt-0.5 space-y-0.5">
                  {bankPlans.length === 0 && bankCourses.length === 0 ? (
                    <div className="px-2 py-1.5 text-[11.5px] text-lx-faint">공유된 강의가 없습니다.</div>
                  ) : (
                    <>
                      {bankCourses.map((c) => (
                        <div
                          key={c.id}
                          onClick={() => onSelectCourse(c.id)}
                          className="group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 hover:bg-lx-hover dark:hover:bg-white/6"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12px] font-medium text-lx-ink">
                              [시리즈] {c.title}
                            </div>
                            <div className="text-[11.5px] text-lx-faint">{c.owner_label}</div>
                          </div>
                          <button
                            type="button"
                            title="내 작업실로 복제"
                            onClick={(e) => {
                              e.stopPropagation();
                              onForkCourse(c.id);
                            }}
                            className="mac-hover-reveal inline-flex shrink-0 rounded p-1 text-lx-accent hover:bg-lx-accent-soft"
                          >
                            <Copy className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ))}
                      {bankPlans.map((p) => (
                        <div
                          key={p.id}
                          onClick={() => onSelectPlan(p.id)}
                          className="group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 hover:bg-lx-hover dark:hover:bg-white/6"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12px] font-medium text-lx-ink">
                              {p.title}
                            </div>
                            <div className="text-[11.5px] text-lx-faint">{p.owner_label}</div>
                          </div>
                          <button
                            type="button"
                            title="내 작업실로 복제"
                            onClick={(e) => {
                              e.stopPropagation();
                              onForkPlan(p.id);
                            }}
                            className="mac-hover-reveal inline-flex shrink-0 rounded p-1 text-lx-accent hover:bg-lx-accent-soft"
                          >
                            <Copy className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ))}
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            {/* Library Folder Filter */}
            <div className="px-0.5">
              <div className="mb-1 flex items-center justify-between">
                <label className="flex items-center gap-1 text-[11.5px] font-semibold text-lx-muted">
                  <Folder className="h-3 w-3" /> 서고 폴더
                </label>
                {onUploadBookFile && (
                  <>
                    <input
                      ref={uploadInputRef}
                      type="file"
                      accept=".pdf,.txt,.md,.docx,.hwpx"
                      className="hidden"
                      onChange={async (e) => {
                        const f = e.target.files?.[0];
                        e.target.value = '';
                        if (!f) return;
                        setUploading(true);
                        try {
                          await onUploadBookFile(f);
                        } finally {
                          setUploading(false);
                        }
                      }}
                    />
                    <button
                      type="button"
                      disabled={uploading}
                      onClick={() => uploadInputRef.current?.click()}
                      className="inline-flex items-center gap-0.5 text-[11.5px] font-semibold text-lx-accent hover:underline disabled:opacity-50"
                    >
                      <Upload className="h-3 w-3" /> {uploading ? '업로드 중…' : '교재 추가'}
                    </button>
                  </>
                )}
              </div>
              <select
                value={selectedFolderId}
                onChange={(e) => onSelectFolderId(e.target.value)}
                className="w-full rounded-[6px] border border-lx-border bg-lx-surface px-2 py-1 text-[12px] text-lx-ink lx-focus-ring"
              >
                <option value="">전체 서고 ({totalBookCount}권)</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </div>

            {/* Unified Bound-Book Checklist (checked & cross-folder items float to top; no redundant chip cloud) */}
            <div>
              <div className="mb-1 flex items-center justify-between gap-1 px-0.5">
                <button
                  type="button"
                  onClick={() => setBookListOpen((v) => !v)}
                  className="lx-focus-ring flex items-center gap-1 rounded px-0.5 text-[11.5px] font-semibold text-lx-muted hover:text-lx-ink"
                >
                  {bookListOpen ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                  <span>연결 교재 ({boundDocs.length}권)</span>
                </button>
                {boundDocs.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setBoundOnly((v) => !v);
                      setBookListOpen(true);
                    }}
                    className={`lx-focus-ring rounded-full px-2 py-0.5 text-[11.5px] font-semibold transition ${
                      boundOnly
                        ? 'bg-lx-accent-soft text-lx-accent ring-1 ring-lx-accent-border'
                        : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                    }`}
                  >
                    연결만
                  </button>
                )}
              </div>
              {bookListOpen && (
                <div className="max-h-52 space-y-0.5 overflow-y-auto rounded-[6px] border border-lx-border bg-lx-subtle p-1">
                  {visibleBooks.length === 0 ? (
                    <div className="px-2 py-2 text-center text-[11.5px] text-lx-faint">
                      표시할 교재가 없습니다.
                    </div>
                  ) : (
                    visibleBooks.map(({ book: b, isOtherFolder }) => {
                      const isBound = boundSet.has(b.doc_id);
                      const isActive = b.doc_id === activeBookId;
                      return (
                        <div
                          key={b.doc_id}
                          className={`flex items-center gap-1.5 rounded-[5px] px-1.5 py-1 transition ${
                            isActive
                              ? 'bg-lx-elevated font-semibold text-lx-ink ring-1 ring-lx-accent-border'
                              : 'text-lx-ink-2 hover:bg-lx-hover'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={isBound}
                            onChange={() => onToggleBindBook(b)}
                            aria-label={`${b.title} 교재 연결`}
                            className="h-3.5 w-3.5 shrink-0 cursor-pointer accent-lx-accent"
                          />
                          <button
                            type="button"
                            onClick={() => onSelectBook(b.doc_id)}
                            title={b.title}
                            className="lx-focus-ring flex min-w-0 flex-1 items-center justify-between gap-1.5 rounded text-left text-[11.5px]"
                          >
                            <span className="truncate">{b.title}</span>
                            {isOtherFolder && (
                              <span className="shrink-0 rounded bg-lx-pill px-1.5 py-0.5 text-[11.5px] font-normal text-lx-muted">
                                다른 폴더
                              </span>
                            )}
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              )}
            </div>

            {/* Book Chapters / TOC */}
            <div>
              <div className="mb-1 flex items-center justify-between px-0.5">
                <span className="flex items-center gap-1 text-[11.5px] font-semibold text-lx-muted">
                  <BookOpen className="h-3 w-3" /> 목차 ({blueprint?.chapters?.length || 0})
                  {blueprint?.toc_locked && <Lock className="h-2.5 w-2.5 text-lx-accent" />}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={onOpenBlueprint}
                    disabled={!activeBookId}
                    className="inline-flex items-center gap-0.5 text-[11.5px] font-semibold text-lx-accent hover:underline disabled:opacity-40"
                    title="저자 의도 해부 지도 보기 · AI 정밀 해부"
                  >
                    <ScanText className="h-3 w-3" /> 해부
                  </button>
                  <button
                    type="button"
                    disabled={!blueprint}
                    onClick={onOpenTocEditor}
                    className="inline-flex items-center gap-0.5 text-[11.5px] font-semibold text-lx-muted hover:underline disabled:opacity-40"
                  >
                    <Settings2 className="h-3 w-3" /> 보정
                  </button>
                </div>
              </div>
              <div className="space-y-0.5">
                {(blueprint?.chapters || []).map((ch) => {
                  const isActive = activePage >= ch.page_start && activePage <= ch.page_end;
                  return (
                    <button
                      key={`${ch.index}-${ch.page_start}`}
                      type="button"
                      onClick={() => onJumpToChapter(ch.page_start, activeBookId)}
                      className={`flex w-full items-center justify-between gap-2 rounded-[6px] px-2 py-1.5 text-left text-[12px] transition ${
                        isActive
                          ? 'bg-lx-surface font-semibold text-lx-ink shadow-sm'
                          : 'text-lx-muted hover:bg-lx-hover hover:text-lx-ink'
                      }`}
                    >
                      <span className="truncate">
                        {ch.part && <span className="mr-1 text-[11.5px] text-lx-faint">[{ch.part}]</span>}
                        {ch.title}
                      </span>
                      <span className="shrink-0 text-[11.5px] text-lx-faint">p.{ch.page_start}</span>
                    </button>
                  );
                })}
                {(!blueprint || blueprint.chapters.length === 0) && (
                  <div className="px-2 py-2 text-[11.5px] text-lx-faint">교재를 선택하면 목차가 표시됩니다.</div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
};
