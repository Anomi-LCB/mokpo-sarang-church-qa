import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  FileDown,
  Loader2,
  Pause,
  Play,
  Plus,
  Printer,
  RotateCcw,
  Trash2,
  Upload,
} from 'lucide-react';
import { api } from '../api';
import type {
  AuthState,
  BookBlueprint,
  CollabGroup,
  LectureBookSummary,
  LectureCourse,
  LectureHymnRec,
  LectureMetaResponse,
  LecturePlan,
} from '../types';

interface LectureWorkspaceProps {
  notebookId: string;
  auth: AuthState;
  groups: CollabGroup[];
  refreshTick: number;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onUploadBookFile?: (file: File) => Promise<void>;
}

type CenterView =
  | 'document'
  | 'teleprompter'
  | 'worksheet'
  | 'infographic'
  | 'worship'
  | 'blueprint'
  | 'builder'
  | 'courses';

export const LectureWorkspace: React.FC<LectureWorkspaceProps> = ({
  notebookId,
  auth,
  groups,
  refreshTick,
  onOpenViewer,
  onUploadBookFile,
}) => {
  const [meta, setMeta] = useState<LectureMetaResponse | null>(null);
  const [books, setBooks] = useState<LectureBookSummary[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>('');
  const [blueprint, setBlueprint] = useState<BookBlueprint | null>(null);
  const [courses, setCourses] = useState<LectureCourse[]>([]);
  const [plans, setPlans] = useState<LecturePlan[]>([]);
  const [activePlan, setActivePlan] = useState<LecturePlan | null>(null);

  const [centerView, setCenterView] = useState<CenterView>('document');
  const [mobilePane, setMobilePane] = useState<'tree' | 'doc' | 'actions'>('doc');

  // Craft-style Collapsible Segment State (expand segment index 1 or 0 by default)
  const [expandedSegs, setExpandedSegs] = useState<Record<number, boolean>>({ 0: true, 1: true });
  const [qaExpanded, setQaExpanded] = useState<boolean>(false);

  // Book Analyzer Controls
  const [selectedChapters, setSelectedChapters] = useState<number[]>([]);
  const [quickStart, setQuickStart] = useState<number>(1);
  const [quickEnd, setQuickEnd] = useState<number>(15);
  const [analyzing, setAnalyzing] = useState(false);

  // Lecture Builder Controls
  const [prepMode, setPrepMode] = useState<'sos_5min' | 'standard' | 'deep'>('standard');
  const [audiencePreset, setAudiencePreset] = useState<string>('discipleship');
  const [durationMinutes, setDurationMinutes] = useState<number>(50);
  const [builderChapterIdx, setBuilderChapterIdx] = useState<number | ''>('');
  const [builderPageStart, setBuilderPageStart] = useState<number>(1);
  const [builderPageEnd, setBuilderPageEnd] = useState<number>(15);
  const [customFocus, setCustomFocus] = useState<string>('');
  const [shareGroupId, setShareGroupId] = useState<string>('');
  const [shareAll, setShareAll] = useState<boolean>(false);
  const [useAi, setUseAi] = useState<boolean>(true);
  const [generatingPlan, setGeneratingPlan] = useState(false);

  // Series Course Builder
  const [courseTitle, setCourseTitle] = useState('');
  const [courseWeeks, setCourseWeeks] = useState<number>(8);
  const [generatingCourse, setGeneratingCourse] = useState(false);
  const [activeCourseId, setActiveCourseId] = useState<string>('');

  // Worksheet & Infographic
  const [showAnswerKey, setShowAnswerKey] = useState(false);
  const [igTemplate, setIgTemplate] = useState<string>('flow');
  const [igPalette, setIgPalette] = useState<string>('navy');
  const [igHtml, setIgHtml] = useState<string>('');
  const [igLoading, setIgLoading] = useState(false);
  const [illustLoading, setIllustLoading] = useState(false);

  // Live Teleprompter
  const [tpSegIdx, setTpSegIdx] = useState(0);
  const [tpSecondsLeft, setTpSecondsLeft] = useState(0);
  const [tpRunning, setTpRunning] = useState(false);

  // Custom Hymns
  const [customHymns, setCustomHymns] = useState<LectureHymnRec[]>([]);
  const [newHymnKind, setNewHymnKind] = useState<'hymnal' | 'ccm'>('ccm');
  const [newHymnNum, setNewHymnNum] = useState('');
  const [newHymnTitle, setNewHymnTitle] = useState('');
  const [newHymnThemes, setNewHymnThemes] = useState('');
  const [showAddHymn, setShowAddHymn] = useState(false);

  // Feedback / Toast
  const [toast, setToast] = useState<string>('');
  const [errorMsg, setErrorMsg] = useState<string>('');
  const [busyExport, setBusyExport] = useState<string>('');
  const [copiedKey, setCopiedKey] = useState<string>('');
  const [uploadingBook, setUploadingBook] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 3200);
  }, []);

  const loadWorkspace = useCallback(async () => {
    try {
      const [metaRes, booksRes, coursesRes, plansRes, hymnsRes] = await Promise.all([
        api.lectureGetMeta(),
        api.lectureListBooks(notebookId),
        api.lectureListCourses(),
        api.lectureListPlans({ scope: 'all' }),
        api.lectureSearchHymns('', audiencePreset),
      ]);
      setMeta(metaRes);
      setBooks(booksRes.books);
      setCourses(coursesRes.courses);
      setPlans(plansRes.plans);
      setCustomHymns(hymnsRes.custom_hymns || []);

      if (!selectedDocId && booksRes.books.length > 0) {
        setSelectedDocId(booksRes.books[0].doc_id);
      }
      if (!activeCourseId && coursesRes.courses.length > 0) {
        setActiveCourseId(coursesRes.courses[0].id);
      }
      if (activePlan) {
        const refreshed = plansRes.plans.find((p) => p.id === activePlan.id);
        if (refreshed) setActivePlan(refreshed);
      } else if (plansRes.plans.length > 0) {
        setActivePlan(plansRes.plans[0]);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '강의 준비실 데이터를 불러오지 못했습니다.');
    }
  }, [notebookId, audiencePreset, selectedDocId, activeCourseId, activePlan]);

  useEffect(() => {
    void loadWorkspace();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [notebookId, refreshTick]);

  const loadBlueprint = useCallback(async (docId: string) => {
    if (!docId) {
      setBlueprint(null);
      return;
    }
    try {
      const res = await api.lectureGetBlueprint(docId);
      setBlueprint(res.blueprint);
      const firstCh = res.blueprint.chapters?.[0];
      if (firstCh) {
        setBuilderChapterIdx(firstCh.index);
        setBuilderPageStart(firstCh.page_start);
        setBuilderPageEnd(firstCh.page_end);
        setQuickStart(firstCh.page_start);
        setQuickEnd(firstCh.page_end);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '책 구조를 불러오지 못했습니다.');
    }
  }, []);

  useEffect(() => {
    if (selectedDocId) void loadBlueprint(selectedDocId);
  }, [selectedDocId, loadBlueprint]);

  const loadInfographicPreview = useCallback(async (planId: string, tmpl: string, pal: string) => {
    setIgLoading(true);
    try {
      const res = await api.lectureGetInfographicHtml(planId, tmpl, pal);
      setIgHtml(res.html);
    } catch {
      setIgHtml('');
    } finally {
      setIgLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activePlan) {
      setIgTemplate(activePlan.infographic?.template || 'flow');
      setExpandedSegs({ 0: false, 1: true });
    }
  }, [activePlan?.id]);

  useEffect(() => {
    if (activePlan && centerView === 'infographic') {
      void loadInfographicPreview(activePlan.id, igTemplate, igPalette);
    }
  }, [activePlan, centerView, igTemplate, igPalette, loadInfographicPreview]);

  useEffect(() => {
    if (!tpRunning) return;
    const id = window.setInterval(() => {
      setTpSecondsLeft((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, [tpRunning]);

  const startTeleprompterAt = (idx: number) => {
    const seg = activePlan?.segments?.[idx];
    setTpSegIdx(idx);
    setTpSecondsLeft(Math.max(60, (seg?.minutes || 10) * 60));
    setTpRunning(true);
    setCenterView('teleprompter');
    setMobilePane('doc');
  };

  const handleAnalyzeBook = async (mode: 'quick' | 'chapter' | 'full') => {
    if (!selectedDocId) return;
    setAnalyzing(true);
    setErrorMsg('');
    try {
      const res = await api.lectureAnalyzeBook(selectedDocId, {
        mode,
        chapter_indices: mode === 'chapter' ? selectedChapters : undefined,
        page_start: mode === 'quick' ? quickStart : undefined,
        page_end: mode === 'quick' ? quickEnd : undefined,
        use_ai: useAi,
      });
      setBlueprint(res.blueprint);
      showToast(
        mode === 'full'
          ? '책 전체 저자 의도 지도를 완성했습니다.'
          : mode === 'chapter'
            ? '선택 단원 저자 의도를 해부했습니다.'
            : '지정 구간 빠른 분석을 완료했습니다.'
      );
      await loadWorkspace();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '책 분석 중 오류가 발생했습니다.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleGeneratePlan = async (override?: {
    doc_id?: string;
    chapter_index?: number;
    page_start?: number;
    page_end?: number;
    course_id?: string;
    week_no?: number;
    prep_mode?: 'sos_5min' | 'standard' | 'deep';
  }) => {
    const docId = override?.doc_id || selectedDocId;
    if (!docId) {
      setErrorMsg('먼저 책(PDF/문서)을 선택하거나 업로드해 주세요.');
      return;
    }
    setGeneratingPlan(true);
    setErrorMsg('');
    try {
      const res = await api.lectureGeneratePlan({
        doc_id: docId,
        chapter_index: override?.chapter_index ?? (builderChapterIdx === '' ? undefined : Number(builderChapterIdx)),
        page_start: override?.page_start ?? builderPageStart,
        page_end: override?.page_end ?? builderPageEnd,
        prep_mode: override?.prep_mode ?? prepMode,
        audience_preset: audiencePreset,
        duration_minutes: durationMinutes,
        custom_focus: customFocus.trim(),
        course_id: override?.course_id || '',
        week_no: override?.week_no || 1,
        group_id: shareGroupId,
        is_shared: shareAll,
        use_ai: useAi,
      });
      setActivePlan(res.plan);
      setCenterView('document');
      setMobilePane('doc');
      showToast(
        res.plan.prep_mode === 'sos_5min'
          ? '5분 SOS 강의 블록이 생성되었습니다.'
          : '강의안 · 학습지 · 생활숙제 · 인포그래픽이 준비되었습니다.'
      );
      await loadWorkspace();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '강의안 생성 중 오류가 발생했습니다.');
    } finally {
      setGeneratingPlan(false);
    }
  };

  const handleGenerateCourse = async () => {
    if (!selectedDocId) return;
    setGeneratingCourse(true);
    setErrorMsg('');
    try {
      const res = await api.lectureGenerateCourse({
        doc_id: selectedDocId,
        title: courseTitle.trim(),
        total_weeks: courseWeeks,
        audience_preset: audiencePreset,
        duration_minutes: durationMinutes,
        group_id: shareGroupId,
        is_shared: shareAll,
        use_ai: useAi,
      });
      setActiveCourseId(res.course.id);
      setCourseTitle('');
      showToast(`${res.course.total_weeks}주 과정 커리큘럼을 편성했습니다.`);
      await loadWorkspace();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '과정 편성에 실패했습니다.');
    } finally {
      setGeneratingCourse(false);
    }
  };

  const handleExport = async (format: string, variant = 'teacher') => {
    if (!activePlan) return;
    const key = `${format}_${variant}`;
    setBusyExport(key);
    try {
      await api.lectureDownloadExport(activePlan.id, {
        format,
        variant,
        template: igTemplate,
        palette: igPalette,
      });
      showToast('파일 다운로드를 시작했습니다.');
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '파일 내보내기에 실패했습니다.');
    } finally {
      setBusyExport('');
    }
  };

  const handlePrintHandout = async (variant: string) => {
    if (!activePlan) return;
    try {
      const res = await api.lectureGetHandoutHtml(activePlan.id, variant);
      const win = window.open('', '_blank', 'width=920,height=1020');
      if (win) {
        win.document.write(res.html);
        win.document.close();
        win.focus();
        window.setTimeout(() => win.print(), 350);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '인쇄 미리보기를 열지 못했습니다.');
    }
  };

  const handleCopyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      showToast('복사했습니다. 카카오톡에 바로 붙여넣으세요.');
      window.setTimeout(() => setCopiedKey(''), 2000);
    } catch {
      setErrorMsg('복사에 실패했습니다.');
    }
  };

  const handleToggleShareBank = async () => {
    if (!activePlan) return;
    try {
      const nextShared = !activePlan.is_shared;
      const res = await api.lectureUpdatePlan(activePlan.id, { is_shared: nextShared, bump_version: true });
      setActivePlan(res.plan);
      showToast(nextShared ? '전체 교역자 강의 은행에 공유했습니다.' : '내 개인 문서로 전환했습니다.');
      await loadWorkspace();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '공유 설정 변경에 실패했습니다.');
    }
  };

  const handleAddCustomHymn = async () => {
    if (!newHymnTitle.trim()) return;
    try {
      await api.lectureAddCustomHymn({
        kind: newHymnKind,
        number: newHymnKind === 'hymnal' ? newHymnNum.trim() : '',
        title: newHymnTitle.trim(),
        themes: newHymnThemes.split(/[,\s]+/).filter(Boolean),
        timing: '여는 찬양',
      });
      setNewHymnTitle('');
      setNewHymnNum('');
      setNewHymnThemes('');
      setShowAddHymn(false);
      showToast('우리 교회 애창곡을 등록했습니다.');
      await loadWorkspace();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '찬양 등록에 실패했습니다.');
    }
  };

  const handleBookUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !onUploadBookFile) return;
    setUploadingBook(true);
    setErrorMsg('');
    try {
      await onUploadBookFile(file);
      showToast(`'${file.name}' 도서를 서고에 등록했습니다.`);
      await loadWorkspace();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '책 파일 업로드에 실패했습니다.');
    } finally {
      setUploadingBook(false);
      e.target.value = '';
    }
  };

  const activeCourse = useMemo(
    () => courses.find((c) => c.id === activeCourseId) || courses[0] || null,
    [courses, activeCourseId]
  );

  const audienceLabelMap = useMemo(() => {
    const m: Record<string, string> = {};
    for (const a of meta?.audience_presets || []) m[a.id] = a.label;
    return m;
  }, [meta]);

  const allExpanded = useMemo(() => {
    const segs = activePlan?.segments || [];
    return segs.length > 0 && segs.every((_, i) => Boolean(expandedSegs[i]));
  }, [activePlan, expandedSegs]);

  const toggleAllSegments = () => {
    const segs = activePlan?.segments || [];
    const next: Record<number, boolean> = {};
    segs.forEach((_, i) => {
      next[i] = !allExpanded;
    });
    setExpandedSegs(next);
  };

  const formatTimer = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  };

  const fillBlankPreview = (prompt: string, ans: string) => {
    if (/\(\s*\)/.test(prompt)) return prompt.replace(/\(\s*\)/, `[ ${ans} ]`);
    if (/_{3,}/.test(prompt)) return prompt.replace(/_{3,}/, `[ ${ans} ]`);
    return `${prompt} → [ ${ans} ]`;
  };

  const topHymnSummary = useMemo(() => {
    const hs = (activePlan?.hymns || []).slice(0, 2);
    if (!hs.length) return '추천 찬양 준비됨';
    return hs
      .map((h) => (h.kind === 'hymnal' && h.number ? `새찬송가 ${h.number}장` : h.title))
      .join(' · ');
  }, [activePlan]);

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-white lg:flex-row">
      {/* Compact Mobile Switcher (<1024px) */}
      <div className="grid shrink-0 grid-cols-3 border-b border-[#eceae4] bg-[#f7f6f3] p-1 lg:hidden">
        {(
          [
            { id: 'tree', label: '목차 · 은행' },
            { id: 'doc', label: '문서 보기' },
            { id: 'actions', label: '빠른 실행' },
          ] as const
        ).map((m) => (
          <button
            key={m.id}
            type="button"
            onClick={() => setMobilePane(m.id)}
            className={`rounded-md py-1.5 text-[12.5px] font-semibold transition ${
              mobilePane === m.id ? 'bg-white text-[#191919] shadow-2xs' : 'text-[#787774]'
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>

      {/* ═══════════════════════════════════════════════════════════════════════
          LEFT PANE: Notion Tree Sidebar (#F7F6F3)
          ═══════════════════════════════════════════════════════════════════════ */}
      <aside
        className={`${
          mobilePane === 'tree' ? 'flex min-h-0 flex-1' : 'hidden'
        } w-full shrink-0 flex-col border-r border-[#eceae4] bg-[#f7f6f3] lg:flex lg:w-[264px] lg:flex-none`}
      >
        <div className="border-b border-[#eceae4] p-3.5">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[11.5px] font-bold text-[#9b9a97]">교재 선택</span>
            {onUploadBookFile && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.docx,.hwpx,.txt,.md,.zip"
                  className="hidden"
                  onChange={(e) => void handleBookUpload(e)}
                />
                <button
                  type="button"
                  disabled={uploadingBook}
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11.5px] font-semibold text-[#52514e] hover:bg-[#37352f]/[0.08] hover:text-[#191919]"
                >
                  {uploadingBook ? <Loader2 className="h-3 w-3 animate-spin" /> : <Upload className="h-3 w-3" />}
                  <span>책 추가</span>
                </button>
              </>
            )}
          </div>
          <select
            aria-label="강의 도서 선택"
            value={selectedDocId}
            onChange={(e) => setSelectedDocId(e.target.value)}
            className="w-full rounded-md border border-[#e5e3dc] bg-white px-2.5 py-1.5 text-[13px] font-semibold text-[#191919] outline-none focus:border-[#2f3437]"
          >
            {books.length === 0 && <option value="">등록된 도서 없음</option>}
            {books.map((b) => (
              <option key={b.doc_id} value={b.doc_id}>
                {b.title} ({b.page_count}쪽)
              </option>
            ))}
          </select>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-2.5 py-3 space-y-5">
          {/* Studio Views Tree */}
          <div>
            <div className="px-2.5 pb-1 text-[11.5px] font-bold text-[#9b9a97]">작업 공간</div>
            <div className="space-y-0.5">
              {(
                [
                  { id: 'document', label: '강의안 문서' },
                  { id: 'blueprint', label: '저자 의도 지도' },
                  { id: 'builder', label: '새 강의 상세 설계' },
                  { id: 'courses', label: 'N주 시리즈 과정' },
                  { id: 'worship', label: '찬양 · 애창곡' },
                ] as const
              ).map((nav) => (
                <button
                  key={nav.id}
                  type="button"
                  onClick={() => {
                    setCenterView(nav.id);
                    setMobilePane('doc');
                  }}
                  className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-[13.5px] transition ${
                    centerView === nav.id
                      ? 'bg-[#37352f]/[0.08] font-bold text-[#191919]'
                      : 'font-medium text-[#52514e] hover:bg-[#37352f]/[0.05] hover:text-[#191919]'
                  }`}
                >
                  <span>{nav.label}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Book Chapter Outline Tree */}
          {blueprint && (
            <div>
              <div className="flex items-center justify-between px-2.5 pb-1">
                <span className="truncate text-[11.5px] font-bold text-[#9b9a97]">
                  단원 목차 ({blueprint.chapters.length})
                </span>
                <span className="text-[11px] text-[#9b9a97]">클릭: 5분 SOS</span>
              </div>
              <div className="max-h-[270px] space-y-0.5 overflow-y-auto pr-0.5">
                {blueprint.chapters.map((ch) => {
                  const isCurrent = activePlan?.chapter_title === ch.title && activePlan?.doc_id === blueprint.doc_id;
                  return (
                    <button
                      key={ch.index}
                      type="button"
                      disabled={generatingPlan}
                      onClick={() => {
                        setBuilderChapterIdx(ch.index);
                        setBuilderPageStart(ch.page_start);
                        setBuilderPageEnd(ch.page_end);
                        void handleGeneratePlan({
                          chapter_index: ch.index,
                          page_start: ch.page_start,
                          page_end: ch.page_end,
                          prep_mode: 'sos_5min',
                        });
                      }}
                      className={`group flex w-full items-center justify-between gap-2 rounded-md py-1.5 pr-2 pl-4 text-left text-[13px] transition ${
                        isCurrent
                          ? 'bg-[#37352f]/[0.08] font-bold text-[#191919]'
                          : 'text-[#6b6a66] hover:bg-[#37352f]/[0.05] hover:text-[#191919]'
                      }`}
                    >
                      <span className="truncate">{ch.title}</span>
                      <span className="shrink-0 text-[11px] text-[#9b9a97]">p.{ch.page_start}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Lecture Bank Saved Plans Tree */}
          <div>
            <div className="px-2.5 pb-1 text-[11.5px] font-bold text-[#9b9a97]">
              교역자 강의 은행 ({plans.length})
            </div>
            {plans.length === 0 ? (
              <div className="px-2.5 py-2 text-[12px] text-[#9b9a97]">저장된 강의안이 없습니다.</div>
            ) : (
              <div className="space-y-0.5">
                {plans.map((p) => (
                  <div
                    key={p.id}
                    onClick={() => {
                      setActivePlan(p);
                      setCenterView('document');
                      setMobilePane('doc');
                    }}
                    className={`group flex cursor-pointer items-center justify-between gap-1.5 rounded-md px-2.5 py-1.5 text-[13px] transition ${
                      activePlan?.id === p.id && centerView === 'document'
                        ? 'bg-[#37352f]/[0.08] font-bold text-[#191919]'
                        : 'text-[#52514e] hover:bg-[#37352f]/[0.05] hover:text-[#191919]'
                    }`}
                  >
                    <span className="truncate">{p.title}</span>
                    <div className="hidden shrink-0 items-center gap-0.5 group-hover:flex" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        title="복제"
                        onClick={async () => {
                          const res = await api.lectureClonePlan(p.id);
                          setActivePlan(res.plan);
                          setCenterView('document');
                          showToast('강의안을 복제했습니다.');
                          await loadWorkspace();
                        }}
                        className="rounded p-0.5 text-[#787774] hover:bg-black/[0.08] hover:text-[#191919]"
                      >
                        <Copy className="h-3 w-3" />
                      </button>
                      {(auth.role === 'admin' || !p.owner_id || p.owner_id === auth.owner_id) && (
                        <button
                          type="button"
                          title="삭제"
                          onClick={async () => {
                            await api.lectureDeletePlan(p.id);
                            if (activePlan?.id === p.id) setActivePlan(null);
                            showToast('강의안을 삭제했습니다.');
                            await loadWorkspace();
                          }}
                          className="rounded p-0.5 text-[#787774] hover:bg-black/[0.08] hover:text-[#191919]"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* ═══════════════════════════════════════════════════════════════════════
          CENTER PANE: Pure Focus Notion Document Canvas (#FFFFFF)
          ═══════════════════════════════════════════════════════════════════════ */}
      <main
        className={`${
          mobilePane === 'doc' ? 'flex' : 'hidden'
        } min-h-0 flex-1 flex-col overflow-hidden bg-white lg:flex`}
      >
        {/* Single Minimal Breadcrumb Bar (44px) */}
        <div className="flex h-11 shrink-0 items-center justify-between border-b border-[#f1f0ec] px-5 sm:px-8">
          <div className="flex min-w-0 items-center gap-1.5 text-[13px] text-[#787774]">
            <button
              type="button"
              onClick={() => setCenterView('document')}
              className="shrink-0 hover:text-[#191919]"
            >
              강의 준비실
            </button>
            <span className="text-[#c5c4bf]">/</span>
            <span className="hidden truncate sm:inline">{activePlan?.doc_title || blueprint?.book_title || '도서'}</span>
            <span className="hidden text-[#c5c4bf] sm:inline">/</span>
            <strong className="truncate font-semibold text-[#191919]">
              {centerView === 'blueprint'
                ? '저자 의도 지도'
                : centerView === 'builder'
                  ? '새 강의 상세 설계'
                  : centerView === 'courses'
                    ? 'N주 시리즈 과정'
                    : centerView === 'teleprompter'
                      ? '강단 타임키퍼'
                      : centerView === 'worksheet'
                        ? '수강생 학습지'
                        : centerView === 'infographic'
                          ? '인포그래픽'
                          : centerView === 'worship'
                            ? '찬양 · 애창곡'
                            : activePlan?.chapter_title || activePlan?.title || '시작하기'}
            </strong>
          </div>

          <div className="flex shrink-0 items-center gap-3 text-[12.5px] text-[#787774]">
            {activePlan && centerView === 'document' && (
              <>
                <button
                  type="button"
                  onClick={toggleAllSegments}
                  className="hover:text-[#191919]"
                >
                  {allExpanded ? '모두 접기' : '모두 펼치기'}
                </button>
                <span className="text-[#e5e3dc]">|</span>
                <button
                  type="button"
                  onClick={() => void handleToggleShareBank()}
                  className="hover:text-[#191919]"
                >
                  v{activePlan.version} · {activePlan.is_shared ? '팀 공유 중' : '비공개'}
                </button>
              </>
            )}
            {centerView !== 'document' && activePlan && (
              <button
                type="button"
                onClick={() => setCenterView('document')}
                className="font-semibold text-[#191919] underline underline-offset-4"
              >
                강의안으로 돌아가기
              </button>
            )}
          </div>
        </div>

        {/* Quiet Inline Toast / Error */}
        {(toast || errorMsg || generatingPlan) && (
          <div className="shrink-0 border-b border-[#f1f0ec] bg-[#f7f6f3] px-6 py-2 text-[13px]">
            {generatingPlan && (
              <div className="flex items-center gap-2 font-medium text-[#191919]">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>원문과 저자 의도를 바탕으로 강의 블록을 생성하고 있습니다...</span>
              </div>
            )}
            {!generatingPlan && toast && <div className="font-medium text-[#191919]">{toast}</div>}
            {!generatingPlan && errorMsg && (
              <div className="flex items-center justify-between font-medium text-[#b91c1c]">
                <span>{errorMsg}</span>
                <button type="button" onClick={() => setErrorMsg('')} className="underline">
                  닫기
                </button>
              </div>
            )}
          </div>
        )}

        {/* Scrollable Document Area */}
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-8 sm:px-14">
          {/* 1. MAIN NOTION/CRAFT LECTURE DOCUMENT VIEW */}
          {centerView === 'document' && (
            !activePlan ? (
              <div className="mx-auto max-w-[680px] py-16 text-center">
                <div className="inline-block rounded-md bg-[#f1efea] px-3 py-1 text-[12.5px] font-semibold text-[#52514e]">
                  Notion · Craft Block Studio
                </div>
                <h1 className="mt-4 text-[28px] font-extrabold tracking-tight text-[#191919]">
                  책 한 권으로 완성하는 강의 준비실
                </h1>
                <p className="mt-3 text-[15px] leading-[1.8] text-[#6b6a66]">
                  왼쪽 목차에서 단원을 클릭해 5분 만에 강의를 시작하거나,
                  <br />
                  상세 설계에서 대상·시간·활동에 맞춘 풀 패키지를 만들어 보세요.
                </p>
                <div className="mt-6 flex flex-wrap justify-center gap-2.5">
                  <button
                    type="button"
                    disabled={!selectedDocId || generatingPlan}
                    onClick={() => void handleGeneratePlan({ prep_mode: 'sos_5min' })}
                    className="rounded-lg bg-[#191919] px-5 py-2.5 text-[13.5px] font-semibold text-white hover:bg-[#2f3437] disabled:opacity-45"
                  >
                    5분 SOS 빠른 시작
                  </button>
                  <button
                    type="button"
                    onClick={() => setCenterView('builder')}
                    className="rounded-lg border border-[#e5e3dc] bg-white px-5 py-2.5 text-[13.5px] font-semibold text-[#191919] hover:bg-[#f7f6f3]"
                  >
                    새 강의 상세 설계
                  </button>
                </div>
              </div>
            ) : (
              <article className="mx-auto max-w-[720px] pb-16">
                {/* Audience Badge */}
                <div className="inline-block rounded-md bg-[#f1efea] px-2.5 py-1 text-[12.5px] font-semibold text-[#52514e]">
                  {audienceLabelMap[activePlan.audience_preset] || activePlan.audience_preset} · {activePlan.duration_minutes}분
                  {activePlan.prep_mode === 'sos_5min' ? ' · 5분 SOS' : ''}
                </div>

                {/* Big Notion Page Title */}
                <h1 className="mt-3 text-[26px] font-extrabold tracking-[-0.025em] text-[#191919] leading-[1.3] sm:text-[31px]">
                  {activePlan.title}
                </h1>

                {/* Notion 2x2 Property Table */}
                <div className="my-5 grid grid-cols-[90px_1fr] gap-y-2 border-y border-[#f1f0ec] py-3.5 text-[13px] sm:grid-cols-[92px_1fr_92px_1fr] sm:gap-x-4">
                  <span className="font-semibold text-[#9b9a97]">원문 범위</span>
                  <button
                    type="button"
                    onClick={() => onOpenViewer(activePlan.doc_id, activePlan.page_start)}
                    className="truncate text-left font-semibold text-[#2f3437] hover:underline"
                  >
                    {activePlan.doc_title} p.{activePlan.page_start}~{activePlan.page_end}
                  </button>
                  <span className="font-semibold text-[#9b9a97]">핵심 말씀</span>
                  <span className="truncate font-semibold text-[#2f3437]">
                    {activePlan.homework?.memory_verse || '본문 말씀 참조'}
                  </span>
                  <span className="font-semibold text-[#9b9a97]">추천 찬양</span>
                  <button
                    type="button"
                    onClick={() => setCenterView('worship')}
                    className="truncate text-left font-semibold text-[#2f3437] hover:underline"
                  >
                    {topHymnSummary}
                  </button>
                  <span className="font-semibold text-[#9b9a97]">준비 상태</span>
                  <span className="truncate font-semibold text-[#2f3437]">학습지 · 인포그래픽 · PPT · 한글 완료</span>
                </div>

                {/* Notion Warm Stone Callout: Author Intent + 3 Core Points */}
                <div className="mb-6 rounded-xl bg-[#f7f6f3] px-5 py-4">
                  <div className="text-[13px] font-bold text-[#191919]">저자의 집필 의도 &amp; 핵심 요약</div>
                  <p className="mt-1.5 text-[14.5px] leading-[1.78] text-[#2f3437]">{activePlan.author_intent_note}</p>
                  {activePlan.core_summary_3lines?.length > 0 && (
                    <ol className="mt-3 space-y-1.5 border-t border-[#eceae4] pt-3 text-[14px] leading-[1.7] text-[#37352f]">
                      {activePlan.core_summary_3lines.map((line, i) => (
                        <li key={i}>
                          <strong className="mr-1.5 text-[#787774]">{i + 1}.</strong>
                          {line}
                        </li>
                      ))}
                    </ol>
                  )}
                </div>

                {/* Craft-style Collapsible Segment Blocks */}
                <div className="space-y-3">
                  {(activePlan.segments || []).map((seg, idx) => {
                    const isOpen = Boolean(expandedSegs[idx]);
                    const firstPage = seg.book_evidence?.[0]?.page || activePlan.page_start;
                    return (
                      <section
                        key={idx}
                        className={`rounded-xl border border-[#eceae4] transition ${
                          isOpen ? 'bg-white shadow-[0_1px_4px_rgba(0,0,0,0.03)]' : 'bg-[#fcfcfb] hover:bg-[#f7f6f3]'
                        }`}
                      >
                        {/* Block Header (Click to Expand/Collapse) */}
                        <button
                          type="button"
                          onClick={() => setExpandedSegs((prev) => ({ ...prev, [idx]: !prev[idx] }))}
                          className="flex w-full items-center justify-between gap-3 px-5 py-3.5 text-left"
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            {isOpen ? (
                              <ChevronDown className="h-4 w-4 shrink-0 text-[#787774]" />
                            ) : (
                              <ChevronRight className="h-4 w-4 shrink-0 text-[#787774]" />
                            )}
                            <span className={`truncate ${isOpen ? 'text-[16px] font-bold text-[#191919]' : 'text-[14.5px] font-semibold text-[#37352f]'}`}>
                              {String(seg.order).padStart(2, '0')}. {seg.stage} — {seg.title}
                            </span>
                          </div>
                          <span className="shrink-0 text-[12.5px] font-semibold text-[#9b9a97]">
                            {isOpen ? `${seg.minutes}분 · p.${firstPage}` : `${seg.minutes}분 · 접힘`}
                          </span>
                        </button>

                        {/* Expanded Block Content */}
                        {isOpen && (
                          <div className="space-y-4 border-t border-[#f1f0ec] px-6 pt-4 pb-5">
                            {/* Original Book Evidence Blockquote */}
                            {seg.book_evidence?.map((ev, eIdx) => (
                              <blockquote key={eIdx} className="border-l-[3px] border-[#2f3437] py-1 pl-4">
                                <p className="text-[14.5px] leading-[1.78] text-[#191919]">
                                  “{ev.quote}”{' '}
                                  <button
                                    type="button"
                                    onClick={() => onOpenViewer(activePlan.doc_id, ev.page, ev.quote.slice(0, 40))}
                                    className="ml-1 text-[12.5px] font-semibold text-[#787774] underline underline-offset-4 hover:text-[#191919]"
                                  >
                                    (원문 p.{ev.page} ↗)
                                  </button>
                                </p>
                              </blockquote>
                            ))}

                            {/* Teaching Script */}
                            {seg.teaching_script && (
                              <p className="text-[14.5px] leading-[1.82] text-[#4a4946]">{seg.teaching_script}</p>
                            )}

                            {/* Aha Insight */}
                            {seg.insight_aha && (
                              <div className="rounded-lg bg-[#f7f6f3] px-4 py-3 text-[14px] leading-[1.75] text-[#2f3437]">
                                <strong className="mr-1.5 text-[#191919]">핵심 깨달음:</strong>
                                {seg.insight_aha}
                              </div>
                            )}

                            {/* Segment Special Activity */}
                            {seg.activity?.title && (
                              <div className="rounded-lg border border-[#eceae4] bg-[#fbfbf9] px-4 py-3.5">
                                <div className="flex items-baseline justify-between gap-2">
                                  <span className="text-[14px] font-bold text-[#191919]">
                                    활동 · {seg.activity.title}
                                  </span>
                                  <span className="text-[12px] font-semibold text-[#9b9a97]">
                                    {seg.activity.type} · {seg.activity.minutes}분
                                  </span>
                                </div>
                                <ol className="mt-2 list-decimal space-y-1 pl-5 text-[14px] leading-[1.7] text-[#4a4946]">
                                  {(seg.activity.steps || []).map((st, sIdx) => (
                                    <li key={sIdx}>{st}</li>
                                  ))}
                                </ol>
                                {seg.activity.facilitator_tip && (
                                  <div className="mt-2 text-[12.5px] text-[#787774]">
                                    인도자 팁: {seg.activity.facilitator_tip}
                                  </div>
                                )}
                              </div>
                            )}

                            <div className="flex justify-end pt-1">
                              <button
                                type="button"
                                onClick={() => startTeleprompterAt(idx)}
                                className="text-[12.5px] font-semibold text-[#787774] hover:text-[#191919]"
                              >
                                이 단락부터 타임키퍼 시작 →
                              </button>
                            </div>
                          </div>
                        )}
                      </section>
                    );
                  })}

                  {/* Collapsible Anticipated Q&A Block */}
                  {activePlan.anticipated_qa?.length > 0 && (
                    <section className="rounded-xl border border-[#eceae4] bg-[#fcfcfb]">
                      <button
                        type="button"
                        onClick={() => setQaExpanded((v) => !v)}
                        className="flex w-full items-center justify-between px-5 py-3.5 text-left"
                      >
                        <span className="flex items-center gap-2 text-[14.5px] font-semibold text-[#37352f]">
                          {qaExpanded ? <ChevronDown className="h-4 w-4 text-[#787774]" /> : <ChevronRight className="h-4 w-4 text-[#787774]" />}
                          예상 질문 · 반론 답변 가이드 ({activePlan.anticipated_qa.length})
                        </span>
                        <span className="text-[12.5px] font-semibold text-[#9b9a97]">
                          {qaExpanded ? '펼침' : '접힘'}
                        </span>
                      </button>
                      {qaExpanded && (
                        <div className="space-y-4 border-t border-[#f1f0ec] bg-white px-6 py-4">
                          {activePlan.anticipated_qa.map((qa, i) => (
                            <div key={i}>
                              <div className="text-[14.5px] font-bold text-[#191919]">Q. {qa.question}</div>
                              <p className="mt-1 text-[14px] leading-[1.75] text-[#4a4946]">
                                {qa.answer}{' '}
                                <button
                                  type="button"
                                  onClick={() => onOpenViewer(activePlan.doc_id, qa.page_ref)}
                                  className="ml-1 text-[12.5px] font-semibold text-[#787774] underline"
                                >
                                  (p.{qa.page_ref})
                                </button>
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </section>
                  )}
                </div>
              </article>
            )
          )}

          {/* 2. TELEPROMPTER / LIVE TIMEKEEPER VIEW */}
          {centerView === 'teleprompter' && activePlan && (
            <div className="mx-auto max-w-[700px]">
              {(() => {
                const segs = activePlan.segments || [];
                const cur = segs[tpSegIdx] || segs[0];
                if (!cur) return null;
                const totalSec = Math.max(60, (cur.minutes || 10) * 60);
                const pct = Math.max(0, Math.min(100, ((totalSec - tpSecondsLeft) / totalSec) * 100));
                return (
                  <div className="space-y-6">
                    <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#f1f0ec] pb-5">
                      <div>
                        <div className="text-[13px] font-semibold text-[#9b9a97]">
                          {tpSegIdx + 1} / {segs.length} 단락 · {cur.stage}
                        </div>
                        <h2 className="mt-1 text-[24px] font-extrabold text-[#191919]">{cur.title}</h2>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[30px] font-extrabold text-[#191919]">
                          {formatTimer(tpSecondsLeft || totalSec)}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            if (!tpRunning && tpSecondsLeft === 0) setTpSecondsLeft(totalSec);
                            setTpRunning((r) => !r);
                          }}
                          className="inline-flex h-10 w-10 items-center justify-center rounded-lg bg-[#191919] text-white"
                        >
                          {tpRunning ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setTpRunning(false);
                            setTpSecondsLeft(totalSec);
                          }}
                          className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-[#e5e3dc] text-[#52514e]"
                        >
                          <RotateCcw className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#f1efea]">
                      <div className="h-full bg-[#191919] transition-all" style={{ width: `${pct}%` }} />
                    </div>
                    <p className="text-[19px] leading-[1.85] font-medium text-[#191919]">{cur.teaching_script}</p>
                    {cur.book_evidence?.[0] && (
                      <blockquote className="border-l-[3px] border-[#2f3437] bg-[#f7f6f3] py-4 pr-5 pl-5">
                        <p className="text-[17px] leading-[1.8] text-[#191919]">“{cur.book_evidence[0].quote}”</p>
                        <button
                          type="button"
                          onClick={() => onOpenViewer(activePlan.doc_id, cur.book_evidence[0].page)}
                          className="mt-2 text-[13px] font-semibold text-[#52514e] underline"
                        >
                          원본 스캔 p.{cur.book_evidence[0].page} 열기 ↗
                        </button>
                      </blockquote>
                    )}
                    {cur.activity?.title && (
                      <div className="rounded-xl border border-[#eceae4] bg-[#fbfbf9] p-5">
                        <div className="text-[15px] font-bold text-[#191919]">
                          지금 활동: {cur.activity.title} ({cur.activity.minutes}분)
                        </div>
                        <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-[15.5px] text-[#4a4946]">
                          {(cur.activity.steps || []).map((s, i) => (
                            <li key={i}>{s}</li>
                          ))}
                        </ol>
                      </div>
                    )}
                    <div className="flex items-center justify-between border-t border-[#f1f0ec] pt-5">
                      <button
                        type="button"
                        disabled={tpSegIdx <= 0}
                        onClick={() => startTeleprompterAt(tpSegIdx - 1)}
                        className="rounded-lg border border-[#e5e3dc] px-4 py-2 text-[13px] font-semibold disabled:opacity-35"
                      >
                        이전 단락
                      </button>
                      <button
                        type="button"
                        disabled={tpSegIdx >= segs.length - 1}
                        onClick={() => startTeleprompterAt(tpSegIdx + 1)}
                        className="rounded-lg bg-[#191919] px-4 py-2 text-[13px] font-semibold text-white disabled:opacity-35"
                      >
                        다음 단락
                      </button>
                    </div>
                  </div>
                );
              })()}
            </div>
          )}

          {/* 3. WORKSHEET VIEW */}
          {centerView === 'worksheet' && activePlan && (
            <div className="mx-auto max-w-[720px] space-y-8 pb-12">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#f1f0ec] pb-4">
                <div>
                  <h2 className="text-[22px] font-extrabold text-[#191919]">
                    {activePlan.worksheet?.title || '수강생용 빈칸 학습지'}
                  </h2>
                  <p className="mt-1 text-[13.5px] text-[#787774]">
                    수강생 빈칸과 강사용 정답지가 1:1 자동 동기화됩니다.
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setShowAnswerKey((v) => !v)}
                    className={`rounded-lg border px-3 py-1.5 text-[13px] font-semibold ${
                      showAnswerKey ? 'border-[#191919] bg-[#191919] text-white' : 'border-[#e5e3dc] bg-white text-[#191919]'
                    }`}
                  >
                    {showAnswerKey ? '정답지 보는 중' : '정답 보기'}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handlePrintHandout(showAnswerKey ? 'teacher_answer_key' : 'student_worksheet')}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#e5e3dc] px-3 py-1.5 text-[13px] font-semibold text-[#191919]"
                  >
                    <Printer className="h-3.5 w-3.5" /> 인쇄
                  </button>
                </div>
              </div>
              <ol className="space-y-4">
                {(activePlan.worksheet?.items || []).map((it) => (
                  <li key={it.no} className="rounded-xl border border-[#eceae4] bg-white p-4 text-[15px] leading-[1.8] text-[#191919]">
                    <span className="mr-2 font-bold text-[#9b9a97]">{it.no}.</span>
                    {showAnswerKey ? (
                      <strong>{fillBlankPreview(it.prompt_with_blank, it.answer)}</strong>
                    ) : (
                      <span>{it.prompt_with_blank}</span>
                    )}
                    <button
                      type="button"
                      onClick={() => onOpenViewer(activePlan.doc_id, it.page_ref)}
                      className="ml-2 text-[12.5px] text-[#787774] underline"
                    >
                      p.{it.page_ref}
                    </button>
                  </li>
                ))}
              </ol>
              <div className="rounded-xl bg-[#f7f6f3] p-5 space-y-2.5">
                <div className="text-[13px] font-bold text-[#191919]">마음 열기 · 적용 나눔 질문</div>
                {(activePlan.worksheet?.reflection_questions || []).map((q, i) => (
                  <p key={i} className="text-[14.5px] leading-[1.75] text-[#2f3437]">
                    Q{i + 1}. {q}
                  </p>
                ))}
              </div>
            </div>
          )}

          {/* 4. INFOGRAPHIC STUDIO VIEW */}
          {centerView === 'infographic' && activePlan && (
            <div className="mx-auto max-w-[820px] space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#f1f0ec] pb-4">
                <div className="flex flex-wrap gap-1.5">
                  {(meta?.infographic_templates || []).map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setIgTemplate(t.id)}
                      className={`rounded-md border px-2.5 py-1 text-[12.5px] font-semibold ${
                        igTemplate === t.id ? 'border-[#191919] bg-[#191919] text-white' : 'border-[#e5e3dc] bg-white text-[#52514e]'
                      }`}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-2">
                  {(meta?.palettes || []).map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setIgPalette(p.id)}
                      className={`h-5 w-5 rounded-full border-2 ${igPalette === p.id ? 'scale-115 border-[#191919]' : 'border-white'}`}
                      style={{ backgroundColor: p.primary }}
                    />
                  ))}
                  <button
                    type="button"
                    disabled={illustLoading}
                    onClick={async () => {
                      setIllustLoading(true);
                      try {
                        const r = await api.lectureGenerateIllustration(activePlan.id);
                        showToast(r.message);
                        if (r.ok) await loadInfographicPreview(activePlan.id, igTemplate, igPalette);
                      } finally {
                        setIllustLoading(false);
                      }
                    }}
                    className="rounded-md border border-[#e5e3dc] px-2.5 py-1 text-[12.5px] font-semibold text-[#191919]"
                  >
                    {illustLoading ? '생성 중...' : '삽화 보강'}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleExport('png')}
                    className="inline-flex items-center gap-1 rounded-md bg-[#191919] px-3 py-1 text-[12.5px] font-semibold text-white"
                  >
                    <Download className="h-3.5 w-3.5" /> PNG
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleExport('infographic_pdf')}
                    className="inline-flex items-center gap-1 rounded-md border border-[#e5e3dc] px-3 py-1 text-[12.5px] font-semibold text-[#191919]"
                  >
                    <FileDown className="h-3.5 w-3.5" /> PDF
                  </button>
                </div>
              </div>
              <div className="overflow-hidden rounded-xl border border-[#eceae4]">
                {igLoading ? (
                  <div className="flex h-[540px] items-center justify-center text-[13.5px] text-[#787774]">
                    인포그래픽 불러오는 중...
                  </div>
                ) : (
                  <iframe title="인포그래픽 미리보기" srcDoc={igHtml} className="h-[680px] w-full border-0 bg-white" />
                )}
              </div>
            </div>
          )}

          {/* 5. VERIFIED WORSHIP & HYMNS VIEW */}
          {centerView === 'worship' && (
            <div className="mx-auto max-w-[720px] space-y-6 pb-12">
              <div className="flex items-center justify-between border-b border-[#f1f0ec] pb-4">
                <div>
                  <h2 className="text-[22px] font-extrabold text-[#191919]">검증 추천 찬양 · 우리 교회 애창곡</h2>
                  <p className="mt-1 text-[13.5px] text-[#787774]">21세기 새찬송가·대표 CCM 인덱스 검증으로 장수 오답을 차단합니다.</p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowAddHymn((v) => !v)}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#e5e3dc] px-3 py-1.5 text-[13px] font-semibold text-[#191919]"
                >
                  <Plus className="h-3.5 w-3.5" /> 애창곡 등록
                </button>
              </div>
              {showAddHymn && (
                <div className="grid gap-2 rounded-xl border border-[#eceae4] bg-[#f7f6f3] p-4 sm:grid-cols-4">
                  <select value={newHymnKind} onChange={(e) => setNewHymnKind(e.target.value as 'hymnal' | 'ccm')} className="rounded-md border border-[#e5e3dc] bg-white px-2.5 py-1.5 text-[13px]">
                    <option value="ccm">CCM</option>
                    <option value="hymnal">새찬송가</option>
                  </select>
                  {newHymnKind === 'hymnal' && (
                    <input type="text" placeholder="장수" value={newHymnNum} onChange={(e) => setNewHymnNum(e.target.value)} className="rounded-md border border-[#e5e3dc] bg-white px-2.5 py-1.5 text-[13px]" />
                  )}
                  <input type="text" placeholder="곡명" value={newHymnTitle} onChange={(e) => setNewHymnTitle(e.target.value)} className="rounded-md border border-[#e5e3dc] bg-white px-2.5 py-1.5 text-[13px]" />
                  <input type="text" placeholder="주제 (예: 은혜, 제자)" value={newHymnThemes} onChange={(e) => setNewHymnThemes(e.target.value)} className="rounded-md border border-[#e5e3dc] bg-white px-2.5 py-1.5 text-[13px]" />
                  <button type="button" onClick={() => void handleAddCustomHymn()} className="rounded-md bg-[#191919] px-3 py-1.5 text-[13px] font-semibold text-white">저장</button>
                </div>
              )}
              <div className="divide-y divide-[#f1f0ec]">
                {(activePlan?.hymns || []).map((h, i) => (
                  <div key={i} className="flex flex-wrap items-start justify-between gap-3 py-4">
                    <div>
                      <div className="text-[12px] font-semibold text-[#9b9a97]">{h.timing} · 인덱스 검증 완료</div>
                      <div className="mt-1 text-[15.5px] font-bold text-[#191919]">
                        {h.kind === 'hymnal' && h.number ? `새찬송가 ${h.number}장 · ${h.title}` : h.title}
                      </div>
                      <p className="mt-1 text-[14px] text-[#4a4946]">{h.reason}</p>
                    </div>
                    <div className="flex gap-3 text-[13px]">
                      {h.youtube_search_url && (
                        <a href={h.youtube_search_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold text-[#2f3437] underline">
                          유튜브 <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                      {h.sheet_search_url && (
                        <a href={h.sheet_search_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold text-[#2f3437] underline">
                          악보 <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
              {customHymns.length > 0 && (
                <div className="rounded-xl bg-[#f7f6f3] p-4 text-[13px] text-[#52514e]">
                  <strong className="text-[#191919]">등록된 애창곡: </strong>
                  {customHymns.map((c) => (
                    <span key={c.id} className="mr-3">
                      {c.number ? `${c.number}장 ` : ''}{c.title}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* 6. BOOK BLUEPRINT DISSECTION VIEW */}
          {centerView === 'blueprint' && blueprint && (
            <div className="mx-auto max-w-[720px] space-y-6 pb-12">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#f1f0ec] pb-4">
                <div>
                  <div className="text-[12.5px] font-semibold text-[#9b9a97]">3단 저서 의도 해부</div>
                  <h2 className="mt-1 text-[24px] font-extrabold text-[#191919]">{blueprint.book_title}</h2>
                </div>
                <label className="inline-flex items-center gap-1.5 text-[13px] font-medium text-[#52514e]">
                  <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} className="accent-[#191919]" />
                  AI 정밀 해부 사용
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" disabled={analyzing} onClick={() => void handleAnalyzeBook('full')} className="rounded-lg bg-[#191919] px-4 py-2 text-[13px] font-semibold text-white disabled:opacity-45">
                  {analyzing ? '해부 중...' : '전체 책 완전 해부'}
                </button>
                <button type="button" disabled={analyzing || selectedChapters.length === 0} onClick={() => void handleAnalyzeBook('chapter')} className="rounded-lg border border-[#e5e3dc] px-4 py-2 text-[13px] font-semibold text-[#191919] disabled:opacity-40">
                  선택 단원 해부 ({selectedChapters.length})
                </button>
                <div className="flex items-center gap-1.5 ml-auto">
                  <input type="number" min={1} value={quickStart} onChange={(e) => setQuickStart(Math.max(1, Number(e.target.value) || 1))} className="w-16 rounded-md border border-[#e5e3dc] px-2 py-1.5 text-[13px]" />
                  <span>~</span>
                  <input type="number" min={quickStart} value={quickEnd} onChange={(e) => setQuickEnd(Math.max(quickStart, Number(e.target.value) || quickStart))} className="w-16 rounded-md border border-[#e5e3dc] px-2 py-1.5 text-[13px]" />
                  <button type="button" disabled={analyzing} onClick={() => void handleAnalyzeBook('quick')} className="rounded-md border border-[#e5e3dc] px-3 py-1.5 text-[13px] font-semibold text-[#191919]">
                    30초 구간 해부
                  </button>
                </div>
              </div>
              <div className="rounded-xl bg-[#f7f6f3] p-5 space-y-3">
                <div className="text-[13px] font-bold text-[#191919]">저자의 집필 목적 · 핵심 테제</div>
                <p className="text-[14.5px] leading-[1.8] text-[#2f3437]">{blueprint.author_intent}</p>
                {blueprint.common_misconceptions?.length > 0 && (
                  <div className="border-t border-[#eceae4] pt-3 text-[13.5px] text-[#52514e]">
                    <strong className="text-[#191919]">저자가 경계하는 오해:</strong>
                    <ul className="mt-1 list-disc pl-5 space-y-1">
                      {blueprint.common_misconceptions.map((m, i) => <li key={i}>{m}</li>)}
                    </ul>
                  </div>
                )}
              </div>
              <div className="space-y-2">
                {blueprint.chapters.map((ch) => (
                  <div key={ch.index} className="flex items-start gap-3 rounded-xl border border-[#eceae4] p-4">
                    <input
                      type="checkbox"
                      checked={selectedChapters.includes(ch.index)}
                      onChange={(e) => setSelectedChapters((prev) => e.target.checked ? [...prev, ch.index] : prev.filter((x) => x !== ch.index))}
                      className="mt-1 accent-[#191919]"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="text-[15px] font-bold text-[#191919]">{ch.title}</span>
                        <span className="text-[12px] text-[#9b9a97]">p.{ch.page_start}~{ch.page_end}</span>
                      </div>
                      <p className="mt-1 text-[13.5px] leading-[1.65] text-[#52514e]">{ch.author_purpose || ch.summary}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 7. DETAILED LECTURE BUILDER VIEW */}
          {centerView === 'builder' && (
            <div className="mx-auto max-w-[660px] space-y-5 pb-12">
              <div className="border-b border-[#f1f0ec] pb-4">
                <h2 className="text-[24px] font-extrabold text-[#191919]">새 강의 상세 설계</h2>
                <p className="mt-1 text-[13.5px] text-[#787774]">대상·시간·준비 모드를 설정하면 7종 출력물까지 한 번에 생성됩니다.</p>
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                {(
                  [
                    { id: 'sos_5min', title: '5분 SOS', desc: '핵심 3줄 · 즉시 멘트' },
                    { id: 'standard', title: '표준 풀 패키지', desc: '활동 · 숙제 · 학습지' },
                    { id: 'deep', title: '심층 세미나', desc: '논지 · 오해 교정' },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setPrepMode(m.id)}
                    className={`rounded-xl border p-3.5 text-left ${
                      prepMode === m.id ? 'border-[#191919] bg-[#f7f6f3]' : 'border-[#eceae4] bg-white'
                    }`}
                  >
                    <div className="text-[14px] font-bold text-[#191919]">{m.title}</div>
                    <div className="mt-0.5 text-[12px] text-[#787774]">{m.desc}</div>
                  </button>
                ))}
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="text-[13px] font-semibold text-[#52514e]">
                  강의 단원
                  <select
                    value={builderChapterIdx}
                    onChange={(e) => {
                      const val = e.target.value;
                      setBuilderChapterIdx(val === '' ? '' : Number(val));
                      const ch = blueprint?.chapters.find((c) => c.index === Number(val));
                      if (ch) {
                        setBuilderPageStart(ch.page_start);
                        setBuilderPageEnd(ch.page_end);
                      }
                    }}
                    className="mt-1 w-full rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13.5px]"
                  >
                    <option value="">페이지 직접 지정</option>
                    {(blueprint?.chapters || []).map((c) => (
                      <option key={c.index} value={c.index}>{c.title} (p.{c.page_start}~{c.page_end})</option>
                    ))}
                  </select>
                </label>
                <label className="text-[13px] font-semibold text-[#52514e]">
                  청중 대상
                  <select value={audiencePreset} onChange={(e) => setAudiencePreset(e.target.value)} className="mt-1 w-full rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13.5px]">
                    {(meta?.audience_presets || []).map((a) => (
                      <option key={a.id} value={a.id}>{a.label}</option>
                    ))}
                  </select>
                </label>
                <label className="text-[13px] font-semibold text-[#52514e]">
                  페이지 범위
                  <div className="mt-1 flex items-center gap-2">
                    <input type="number" min={1} value={builderPageStart} onChange={(e) => setBuilderPageStart(Math.max(1, Number(e.target.value) || 1))} className="w-full rounded-lg border border-[#e5e3dc] px-3 py-2 text-[13.5px]" />
                    <span>~</span>
                    <input type="number" min={builderPageStart} value={builderPageEnd} onChange={(e) => setBuilderPageEnd(Math.max(builderPageStart, Number(e.target.value) || builderPageStart))} className="w-full rounded-lg border border-[#e5e3dc] px-3 py-2 text-[13.5px]" />
                  </div>
                </label>
                <label className="text-[13px] font-semibold text-[#52514e]">
                  강의 시간 ({durationMinutes}분)
                  <div className="mt-1 grid grid-cols-5 gap-1">
                    {[20, 40, 50, 60, 90].map((m) => (
                      <button key={m} type="button" onClick={() => setDurationMinutes(m)} className={`rounded-md border py-2 text-[12.5px] font-semibold ${durationMinutes === m ? 'border-[#191919] bg-[#191919] text-white' : 'border-[#e5e3dc] bg-white text-[#52514e]'}`}>
                        {m}분
                      </button>
                    ))}
                  </div>
                </label>
              </div>
              <label className="block text-[13px] font-semibold text-[#52514e]">
                강사 추가 지침 (선택)
                <textarea rows={3} value={customFocus} onChange={(e) => setCustomFocus(e.target.value)} placeholder="예: 신혼부부 대화 갈등 사례 포함, 소그룹 활동 10분 이내" className="mt-1 w-full rounded-lg border border-[#e5e3dc] px-3 py-2 text-[14px]" />
              </label>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-4 text-[13px] text-[#52514e]">
                  <label className="inline-flex items-center gap-1.5">
                    <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} className="accent-[#191919]" /> AI 정밀 생성
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <input type="checkbox" checked={shareAll} onChange={(e) => setShareAll(e.target.checked)} className="accent-[#191919]" /> 강의 은행 공유
                  </label>
                </div>
                {groups.length > 0 && (
                  <select value={shareGroupId} onChange={(e) => setShareGroupId(e.target.value)} className="rounded-md border border-[#e5e3dc] px-2.5 py-1.5 text-[12.5px]">
                    <option value="">그룹 미지정</option>
                    {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
                  </select>
                )}
              </div>
              <button type="button" disabled={generatingPlan || !selectedDocId} onClick={() => void handleGeneratePlan()} className="w-full rounded-xl bg-[#191919] py-3 text-[14px] font-bold text-white hover:bg-[#2f3437] disabled:opacity-45">
                {generatingPlan ? '강의 패키지 생성 중...' : '강의안 · 학습지 · 인포그래픽 생성'}
              </button>
            </div>
          )}

          {/* 8. N-WEEK SERIES CURRICULUM VIEW */}
          {centerView === 'courses' && (
            <div className="mx-auto max-w-[720px] space-y-6 pb-12">
              <div className="border-b border-[#f1f0ec] pb-4">
                <h2 className="text-[24px] font-extrabold text-[#191919]">N주 시리즈 커리큘럼</h2>
                <p className="mt-1 text-[13.5px] text-[#787774]">책 한 권을 4·6·8·12주 양육 과정으로 자동 분배하고 주차별 강의안을 연결합니다.</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <input type="text" value={courseTitle} onChange={(e) => setCourseTitle(e.target.value)} placeholder="과정명 (예: 2026 봄 행복아카데미 8주)" className="flex-1 rounded-lg border border-[#e5e3dc] px-3 py-2 text-[13.5px]" />
                {[4, 6, 8, 12].map((w) => (
                  <button key={w} type="button" onClick={() => setCourseWeeks(w)} className={`rounded-lg border px-3 py-2 text-[13px] font-semibold ${courseWeeks === w ? 'border-[#191919] bg-[#191919] text-white' : 'border-[#e5e3dc] bg-white text-[#52514e]'}`}>
                    {w}주
                  </button>
                ))}
                <button type="button" disabled={generatingCourse || !selectedDocId} onClick={() => void handleGenerateCourse()} className="rounded-lg bg-[#191919] px-4 py-2 text-[13px] font-semibold text-white disabled:opacity-45">
                  {generatingCourse ? '편성 중...' : '과정 생성'}
                </button>
              </div>
              {activeCourse && (
                <div className="space-y-3">
                  <div className="rounded-xl bg-[#f7f6f3] p-4 text-[14px] text-[#2f3437]">
                    <strong className="text-[#191919]">{activeCourse.title}</strong> — {activeCourse.description}
                  </div>
                  {activeCourse.curriculum.map((wk) => {
                    const linked = plans.find((p) => p.id === wk.plan_id);
                    return (
                      <div key={wk.week_no} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#eceae4] p-4">
                        <div className="min-w-0 flex-1">
                          <div className="text-[14.5px] font-bold text-[#191919]">{wk.title} <span className="ml-2 text-[12px] font-normal text-[#9b9a97]">p.{wk.page_start}~{wk.page_end}</span></div>
                          <p className="mt-1 text-[13.5px] text-[#52514e]">{wk.core_goal}</p>
                        </div>
                        {linked ? (
                          <button type="button" onClick={() => { setActivePlan(linked); setCenterView('document'); }} className="rounded-lg border border-[#e5e3dc] px-3 py-1.5 text-[12.5px] font-semibold text-[#191919]">
                            강의안 열기
                          </button>
                        ) : (
                          <button type="button" disabled={generatingPlan} onClick={() => void handleGeneratePlan({ doc_id: activeCourse.doc_id, chapter_index: wk.chapter_indices?.[0], page_start: wk.page_start, page_end: wk.page_end, course_id: activeCourse.id, week_no: wk.week_no, prep_mode: 'standard' })} className="rounded-lg bg-[#191919] px-3 py-1.5 text-[12.5px] font-semibold text-white">
                            주차 강의 생성
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      </main>

      {/* ═══════════════════════════════════════════════════════════════════════
          RIGHT PANE: Craft Contextual Inspector (#FBFBF9)
          ═══════════════════════════════════════════════════════════════════════ */}
      <aside
        className={`${
          mobilePane === 'actions' ? 'flex min-h-0 flex-1' : 'hidden'
        } w-full shrink-0 flex-col gap-4 overflow-y-auto border-l border-[#eceae4] bg-[#fbfbf9] p-4 lg:flex lg:w-[280px] lg:flex-none`}
      >
        {/* Card 1: Quick Execution & Multi-Format Exports */}
        <div className="rounded-xl border border-[#eceae4] bg-white p-4">
          <div className="mb-2.5 text-[11.5px] font-bold text-[#9b9a97]">빠른 실행 · 출력</div>
          <div className="space-y-1.5">
            <button
              type="button"
              disabled={!activePlan}
              onClick={() => startTeleprompterAt(0)}
              className="flex w-full items-center justify-between rounded-lg bg-[#191919] px-3 py-2 text-[13px] font-semibold text-white transition hover:bg-[#2f3437] disabled:opacity-40"
            >
              <span>강단 타임키퍼 시작</span>
              <span className="font-mono text-[12px] opacity-80">{activePlan ? `${activePlan.duration_minutes}:00` : '--'}</span>
            </button>
            <button
              type="button"
              disabled={!selectedDocId || generatingPlan}
              onClick={() => void handleGeneratePlan({ prep_mode: 'sos_5min' })}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>5분 SOS 빠른 생성</span>
              <span className="text-[#9b9a97]">→</span>
            </button>
            <button
              type="button"
              disabled={!activePlan}
              onClick={() => {
                setCenterView('worksheet');
                setMobilePane('doc');
              }}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>수강생 빈칸 학습지</span>
              <span className="text-[11.5px] text-[#787774]">인쇄·정답</span>
            </button>
            <button
              type="button"
              disabled={!activePlan}
              onClick={() => {
                setCenterView('infographic');
                setMobilePane('doc');
              }}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>1장 인포그래픽 포스터</span>
              <span className="text-[11.5px] text-[#787774]">PNG·PDF</span>
            </button>
            <button
              type="button"
              disabled={!activePlan || busyExport === 'pptx_teacher'}
              onClick={() => void handleExport('pptx')}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>강의 슬라이드</span>
              <span className="text-[11.5px] text-[#787774]">PPTX</span>
            </button>
            <button
              type="button"
              disabled={!activePlan}
              onClick={() => void handleExport('hwpx', 'teacher')}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>한글 편집본</span>
              <span className="text-[11.5px] text-[#787774]">HWPX</span>
            </button>
            <button
              type="button"
              disabled={!activePlan}
              onClick={() => void handleExport('docx', 'teacher')}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>워드 강의안</span>
              <span className="text-[11.5px] text-[#787774]">DOCX</span>
            </button>
          </div>
        </div>

        {/* Card 2: Weekly 7-Day Homework */}
        <div className="rounded-xl border border-[#eceae4] bg-white p-4">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[11.5px] font-bold text-[#9b9a97]">이번 주 생활 숙제</span>
            {activePlan && (
              <button
                type="button"
                onClick={() => void handlePrintHandout('homework_card')}
                className="text-[11.5px] font-semibold text-[#787774] hover:text-[#191919]"
              >
                카드 인쇄
              </button>
            )}
          </div>
          {activePlan?.homework?.daily_missions?.length ? (
            <ul className="space-y-2 text-[13px] leading-[1.6] text-[#4a4946]">
              {activePlan.homework.daily_missions.slice(0, 4).map((m, i) => (
                <li key={i} className="flex items-start gap-2">
                  <span className="mt-1 inline-block h-3.5 w-3.5 shrink-0 rounded border border-[#c5c4bf]" />
                  <span>{m}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[12.5px] text-[#9b9a97]">강의안을 생성하면 7일 생활 숙제가 자동으로 표시됩니다.</p>
          )}
        </div>

        {/* Card 3: KakaoTalk One-Click Copy */}
        <div className="rounded-xl border border-[#eceae4] bg-white p-4">
          <div className="mb-2.5 text-[11.5px] font-bold text-[#9b9a97]">카톡 공지 1클릭 복사</div>
          <div className="space-y-1.5">
            <button
              type="button"
              disabled={!activePlan?.kakao_cards?.pre_notice}
              onClick={() => void handleCopyText('pre', activePlan?.kakao_cards?.pre_notice || '')}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>강의 전 예습 공지</span>
              <span className="text-[11.5px] text-[#787774]">
                {copiedKey === 'pre' ? <Check className="h-3.5 w-3.5 text-[#191919]" /> : '복사'}
              </span>
            </button>
            <button
              type="button"
              disabled={!activePlan?.kakao_cards?.post_review}
              onClick={() => void handleCopyText('post', activePlan?.kakao_cards?.post_review || '')}
              className="flex w-full items-center justify-between rounded-lg border border-[#e5e3dc] bg-white px-3 py-2 text-[13px] font-semibold text-[#191919] transition hover:bg-[#f7f6f3] disabled:opacity-40"
            >
              <span>강의 후 복습 · 숙제</span>
              <span className="text-[11.5px] text-[#787774]">
                {copiedKey === 'post' ? <Check className="h-3.5 w-3.5 text-[#191919]" /> : '복사'}
              </span>
            </button>
          </div>
        </div>
      </aside>
    </div>
  );
};
