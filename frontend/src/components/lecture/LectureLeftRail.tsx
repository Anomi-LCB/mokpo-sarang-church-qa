import React, { useRef, useState } from 'react';
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  Copy,
  Folder,
  Lock,
  Plus,
  Settings2,
  Sparkles,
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
  const [showBindPicker, setShowBindPicker] = useState(false);
  const [uploading, setUploading] = useState(false);
  const uploadInputRef = useRef<HTMLInputElement>(null);

  if (!open) return null;

  const isMine = (p: { owner_id?: string }) => !p.owner_id || !ownerId || p.owner_id === ownerId;
  const myCourses = courses.filter((c) => isMine(c));
  const mySinglePlans = plans.filter((p) => isMine(p) && !p.course_id);
  const bankPlans = plans.filter((p) => !isMine(p) && (p.is_shared || !!p.group_id));
  const bankCourses = courses.filter((c) => !isMine(c) && (c.is_shared || !!c.group_id));
  const boundSet = new Set(boundDocs.map((d) => d.doc_id));

  return (
    <aside className="flex h-full w-[252px] shrink-0 flex-col border-r border-[#dfe2dd] bg-[#f2f3f0] dark:border-white/10 dark:bg-[#10141a]">
      {/* Segmented Rail Switch */}
      <div className="shrink-0 border-b border-[#dfe2dd] p-2.5 dark:border-white/10">
        <div className="flex rounded-[7px] border border-[#dfe2dd] bg-[#e8eae6] p-0.5 dark:border-white/10 dark:bg-[#1c232d]">
          <button
            type="button"
            onClick={() => onTabChange('lectures')}
            className={`flex-1 rounded-[5px] py-1 text-[12px] font-semibold transition ${
              tab === 'lectures'
                ? 'bg-white text-[#191919] shadow-sm dark:bg-[#161b23] dark:text-[#ecebe6]'
                : 'text-[#6b6963] hover:text-[#191919] dark:text-[#a1a09a]'
            }`}
          >
            내 강의
          </button>
          <button
            type="button"
            onClick={() => onTabChange('toc')}
            className={`flex-1 rounded-[5px] py-1 text-[12px] font-semibold transition ${
              tab === 'toc'
                ? 'bg-white text-[#191919] shadow-sm dark:bg-[#161b23] dark:text-[#ecebe6]'
                : 'text-[#6b6963] hover:text-[#191919] dark:text-[#a1a09a]'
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
                className="flex flex-1 items-center justify-center gap-1 rounded-[6px] bg-[#191919] px-2 py-1.5 text-[11.5px] font-semibold text-white hover:opacity-90 dark:bg-[#ecebe6] dark:text-[#191919]"
              >
                <Plus className="h-3.5 w-3.5" /> 새 강의
              </button>
              <button
                type="button"
                onClick={onOpenNewSeries}
                className="flex flex-1 items-center justify-center gap-1 rounded-[6px] border border-[#cfd4cc] bg-white px-2 py-1.5 text-[11.5px] font-semibold text-[#191919] hover:bg-[#f7f6f3] dark:border-[#3c3c37] dark:bg-[#1f2632] dark:text-[#ecebe6]"
              >
                <Plus className="h-3.5 w-3.5" /> 새 시리즈
              </button>
            </div>

            {/* Section 1: 시리즈 과정 */}
            <div>
              <button
                type="button"
                onClick={() => setSecOpen((s) => ({ ...s, series: !s.series }))}
                className="flex w-full items-center gap-1 px-1.5 py-1 text-[11px] font-semibold tracking-wide text-[#787774]"
              >
                {secOpen.series ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                시리즈 과정 ({myCourses.length})
              </button>
              {secOpen.series && (
                <div className="mt-0.5 space-y-0.5">
                  {myCourses.length === 0 ? (
                    <div className="px-2 py-1.5 text-[11px] text-[#9b9a97]">등록된 시리즈가 없습니다.</div>
                  ) : (
                    myCourses.map((c) => {
                      const done = c.curriculum.filter((w) => w.status === 'completed').length;
                      return (
                        <div
                          key={c.id}
                          onClick={() => onSelectCourse(c.id)}
                          className={`group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 transition ${
                            activeCourseId === c.id
                              ? 'bg-white shadow-sm ring-1 ring-[#dfe2dd] dark:bg-[#1f2632] dark:ring-[#3a3934]'
                              : 'hover:bg-[#e8e5de] dark:hover:bg-white/6'
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12.5px] font-semibold text-[#191919] dark:text-[#ecebe6]">
                              {c.title}
                            </div>
                            <div className="text-[10.5px] text-[#787774]">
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
                className="flex w-full items-center gap-1 px-1.5 py-1 text-[11px] font-semibold tracking-wide text-[#787774]"
              >
                {secOpen.single ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                단회 강의 · 설교 ({mySinglePlans.length})
              </button>
              {secOpen.single && (
                <div className="mt-0.5 space-y-0.5">
                  {mySinglePlans.length === 0 ? (
                    <div className="px-2 py-1.5 text-[11px] text-[#9b9a97]">아직 작성된 강의가 없습니다.</div>
                  ) : (
                    mySinglePlans.map((p) => {
                      const sm = STATUS_META[p.status] || STATUS_META.draft;
                      return (
                        <div
                          key={p.id}
                          onClick={() => onSelectPlan(p.id)}
                          className={`group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 transition ${
                            activePlanId === p.id && !activeCourseId
                              ? 'bg-white shadow-sm ring-1 ring-[#dfe2dd] dark:bg-[#1f2632] dark:ring-[#3a3934]'
                              : 'hover:bg-[#e8e5de] dark:hover:bg-white/6'
                          }`}
                        >
                          <div className="min-w-0 flex-1 pr-1">
                            <div className="truncate text-[12.5px] font-medium text-[#191919] dark:text-[#ecebe6]">
                              {p.title}
                            </div>
                            <div className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-[#8c8982]">
                              <span className={`rounded border px-1 py-0 text-[9.5px] font-semibold ${sm.cls}`}>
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
                className="flex w-full items-center gap-1 px-1.5 py-1 text-[11px] font-semibold tracking-wide text-[#787774]"
              >
                {secOpen.bank ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                팀 강의 은행 ({bankPlans.length + bankCourses.length})
              </button>
              {secOpen.bank && (
                <div className="mt-0.5 space-y-0.5">
                  {bankPlans.length === 0 && bankCourses.length === 0 ? (
                    <div className="px-2 py-1.5 text-[11px] text-[#9b9a97]">공유된 강의가 없습니다.</div>
                  ) : (
                    <>
                      {bankCourses.map((c) => (
                        <div
                          key={c.id}
                          onClick={() => onSelectCourse(c.id)}
                          className="group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 hover:bg-[#e8e5de] dark:hover:bg-white/6"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12px] font-medium text-[#191919] dark:text-[#ecebe6]">
                              [시리즈] {c.title}
                            </div>
                            <div className="text-[10.5px] text-[#8c8982]">{c.owner_label}</div>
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
                          className="group flex cursor-pointer items-center justify-between rounded-[6px] px-2 py-1.5 hover:bg-[#e8e5de] dark:hover:bg-white/6"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12px] font-medium text-[#191919] dark:text-[#ecebe6]">
                              {p.title}
                            </div>
                            <div className="text-[10.5px] text-[#8c8982]">{p.owner_label}</div>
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
                <label className="flex items-center gap-1 text-[11px] font-semibold text-[#787774]">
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
                      className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-[#134b7a] hover:underline disabled:opacity-50 dark:text-[#66b2d8]"
                    >
                      <Upload className="h-3 w-3" /> {uploading ? '업로드 중…' : '교재 추가'}
                    </button>
                  </>
                )}
              </div>
              <select
                value={selectedFolderId}
                onChange={(e) => onSelectFolderId(e.target.value)}
                className="w-full rounded-[6px] border border-[#dfe2dd] bg-white px-2 py-1 text-[12px] text-[#191919] outline-none dark:border-white/12 dark:bg-[#1f2632] dark:text-[#ecebe6]"
              >
                <option value="">전체 서고 ({totalBookCount}권)</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </div>

            {/* Bound Multi-Book Chips */}
            <div>
              <div className="mb-1 flex items-center justify-between px-0.5">
                <span className="text-[11px] font-semibold text-[#787774]">연결 교재 ({boundDocs.length}권)</span>
                <button
                  type="button"
                  onClick={() => setShowBindPicker((v) => !v)}
                  className="text-[11px] font-semibold text-[#134b7a] hover:underline dark:text-[#66b2d8]"
                >
                  {showBindPicker ? '닫기' : '+ 교재 연결'}
                </button>
              </div>
              <div className="flex flex-wrap gap-1 px-0.5">
                {boundDocs.map((bd) => (
                  <button
                    key={bd.doc_id}
                    type="button"
                    onClick={() => onSelectBook(bd.doc_id)}
                    className={`max-w-full truncate rounded-full border px-2 py-0.5 text-[11px] font-medium transition ${
                      bd.doc_id === activeBookId
                        ? 'border-[#191919] bg-[#191919] text-white dark:border-[#ecebe6] dark:bg-[#ecebe6] dark:text-[#191919]'
                        : 'border-[#c5d8ea] bg-[#eaf1f6] text-[#134b7a] dark:border-[#66b2d8]/40 dark:bg-[#66b2d8]/15 dark:text-[#66b2d8]'
                    }`}
                    title={bd.title}
                  >
                    {bd.title}
                  </button>
                ))}
              </div>
              {showBindPicker && (
                <div className="mt-2 max-h-44 overflow-y-auto rounded-[6px] border border-[#dfe2dd] bg-white p-1.5 dark:border-white/12 dark:bg-[#161b23]">
                  {books.map((b) => (
                    <label
                      key={b.doc_id}
                      className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-[11.5px] hover:bg-[#f7f6f3] dark:hover:bg-white/6"
                    >
                      <input
                        type="checkbox"
                        checked={boundSet.has(b.doc_id)}
                        onChange={() => onToggleBindBook(b)}
                      />
                      <span className="truncate">{b.title}</span>
                    </label>
                  ))}
                </div>
              )}
            </div>

            {/* Book Chapters / TOC */}
            <div>
              <div className="mb-1 flex items-center justify-between px-0.5">
                <span className="flex items-center gap-1 text-[11px] font-semibold text-[#787774]">
                  <BookOpen className="h-3 w-3" /> 목차 ({blueprint?.chapters?.length || 0})
                  {blueprint?.toc_locked && <Lock className="h-2.5 w-2.5 text-[#134b7a]" />}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={onOpenBlueprint}
                    disabled={!activeBookId}
                    className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-[#134b7a] hover:underline disabled:opacity-40 dark:text-[#66b2d8]"
                    title="저자 의도 해부 지도 보기 · AI 정밀 해부"
                  >
                    <Sparkles className="h-3 w-3" /> 해부
                  </button>
                  <button
                    type="button"
                    onClick={onOpenTocEditor}
                    className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-[#6b6963] hover:underline dark:text-[#a1a09a]"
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
                          ? 'bg-white font-semibold text-[#191919] shadow-sm dark:bg-[#1f2632] dark:text-[#ecebe6]'
                          : 'text-[#5b5954] hover:bg-[#e8e5de] hover:text-[#191919] dark:text-[#a1a09a] dark:hover:bg-white/6'
                      }`}
                    >
                      <span className="truncate">
                        {ch.part && <span className="mr-1 text-[10px] text-[#9b9a97]">[{ch.part}]</span>}
                        {ch.title}
                      </span>
                      <span className="shrink-0 text-[10.5px] text-[#9b9a97]">p.{ch.page_start}</span>
                    </button>
                  );
                })}
                {(!blueprint || blueprint.chapters.length === 0) && (
                  <div className="px-2 py-2 text-[11.5px] text-[#9b9a97]">교재를 선택하면 목차가 표시됩니다.</div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
};
