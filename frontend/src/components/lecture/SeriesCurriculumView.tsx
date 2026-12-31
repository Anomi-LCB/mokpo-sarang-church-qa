import React, { useState } from 'react';
import { ArrowDown, ArrowUp, Copy, Loader2, Merge, Plus, Split, Trash2, X } from 'lucide-react';
import { ConfirmModal } from '../ConfirmModal';
import type { CollabGroup, LectureCourse, LectureCourseWeek, LecturePlanStatus } from '../../types';
import { STATUS_META } from './constants';

interface SeriesCurriculumViewProps {
  course: LectureCourse;
  groups: CollabGroup[];
  isReadOnly?: boolean;
  generatingWeekNo?: number | null;
  onClose?: () => void;
  onUpdateCurriculum: (next: LectureCourseWeek[], extra?: Record<string, unknown>) => void;
  onOpenWeekPlan: (week: LectureCourseWeek) => void;
  onGenerateWeekPlan: (week: LectureCourseWeek) => void;
  onForkCourse: () => void;
}

export const SeriesCurriculumView: React.FC<SeriesCurriculumViewProps> = ({
  course,
  groups,
  isReadOnly = false,
  generatingWeekNo = null,
  onClose,
  onUpdateCurriculum,
  onOpenWeekPlan,
  onGenerateWeekPlan,
  onForkCourse,
}) => {
  const [deleteWeekIdx, setDeleteWeekIdx] = useState<number | null>(null);
  const weeks = course.curriculum || [];
  const completedCount = weeks.filter((w) => w.status === 'completed').length;
  const pct = weeks.length ? Math.round((completedCount / weeks.length) * 100) : 0;

  const renumber = (list: LectureCourseWeek[]) => list.map((w, i) => ({ ...w, week_no: i + 1 }));

  const applyStartDate = (dateStr: string) => {
    if (!dateStr) {
      onUpdateCurriculum(weeks, { start_date: '' });
      return;
    }
    const base = new Date(`${dateStr}T00:00:00`);
    const next = weeks.map((w, i) => {
      const d = new Date(base);
      d.setDate(base.getDate() + i * 7);
      const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
      return { ...w, scheduled_date: iso };
    });
    onUpdateCurriculum(next, { start_date: dateStr });
  };

  const mergeWithNext = (idx: number) => {
    if (idx >= weeks.length - 1) return;
    const a = weeks[idx];
    const b = weeks[idx + 1];
    const merged: LectureCourseWeek = {
      ...a,
      title: `${a.title} + ${b.title.replace(/^\d+주차:\s*/, '')}`,
      chapter_refs: [...(a.chapter_refs || []), ...(b.chapter_refs || [])],
      page_end: Math.max(a.page_end, b.page_end),
    };
    const next = [...weeks.slice(0, idx), merged, ...weeks.slice(idx + 2)];
    onUpdateCurriculum(renumber(next));
  };

  const splitWeek = (idx: number) => {
    const a = weeks[idx];
    const mid = Math.floor((a.page_start + a.page_end) / 2);
    const w1: LectureCourseWeek = { ...a, title: `${a.title} (1)`, page_end: Math.max(a.page_start, mid) };
    const w2: LectureCourseWeek = {
      ...a,
      title: `${a.title} (2)`,
      page_start: Math.min(a.page_end, mid + 1),
      plan_id: '',
      status: 'unwritten',
    };
    const next = [...weeks.slice(0, idx), w1, w2, ...weeks.slice(idx + 1)];
    onUpdateCurriculum(renumber(next));
  };

  const moveWeek = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= weeks.length) return;
    const next = [...weeks];
    const [item] = next.splice(idx, 1);
    next.splice(target, 0, item);
    onUpdateCurriculum(renumber(next));
  };

  const cycleStatus = (idx: number) => {
    const cur = (weeks[idx].status || 'unwritten') as LecturePlanStatus;
    const next = weeks.map((w, i) => (i === idx ? { ...w, status: STATUS_META[cur].next } : w));
    onUpdateCurriculum(next);
  };

  const addWeek = () => {
    const last = weeks[weeks.length - 1];
    const nextStart = last ? Math.max(1, last.page_end + 1) : 1;
    const nw: LectureCourseWeek = {
      week_no: weeks.length + 1,
      title: `${weeks.length + 1}주차 강의`,
      scheduled_date: '',
      core_goal: '',
      prev_recap: '',
      next_preview: '',
      page_start: nextStart,
      page_end: nextStart + 10,
      chapter_refs: [],
      plan_id: '',
      status: 'unwritten',
    };
    onUpdateCurriculum(renumber([...weeks, nw]));
  };

  return (
    <div className="h-full flex-1 overflow-y-auto bg-lx-subtle px-8 py-7 pb-24">
      <div className="mx-auto max-w-[920px]">
        <div className="mb-6 flex flex-wrap items-start justify-between gap-4 border-b border-lx-border pb-5">
          <div>
            <div className="mb-1 text-[11.5px] font-semibold text-lx-muted">
              시리즈 과정 · 연결 교재 {(course.bound_docs || []).map((b) => b.title).join(', ') || course.doc_title}
            </div>
            <h1 className="text-[24px] font-bold tracking-[-0.02em] text-lx-ink">
              {course.title}
            </h1>
            <p className="mt-1 text-[13px] text-lx-muted">{course.description}</p>
            <div className="mt-3 flex flex-wrap items-center gap-3 text-[12px]">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-lx-ink">
                  진도 {completedCount} / {weeks.length}주 ({pct}%)
                </span>
                <span className="inline-block h-1.5 w-28 overflow-hidden rounded-full bg-lx-subtle bg-lx-pill">
                  <span className="block h-full rounded-full bg-lx-ink bg-lx-ink" style={{ width: `${pct}%` }} />
                </span>
              </div>
              <label className="flex items-center gap-1.5 text-lx-muted">
                개강일 (+7일 자동 배치):
                <input
                  type="date"
                  disabled={isReadOnly}
                  value={course.start_date || ''}
                  onChange={(e) => { if (!isReadOnly) applyStartDate(e.target.value); }}
                  className="rounded border border-lx-border bg-lx-rail px-2 py-0.5 text-[12px] lx-focus-ring disabled:opacity-50"
                />
              </label>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {isReadOnly && (
              <span className="rounded-md bg-lx-warn-bg px-2.5 py-1 text-[11.5px] font-semibold text-lx-warn-ink">
                읽기 전용 (복제 후 편집)
              </span>
            )}
            <select
              disabled={isReadOnly}
              value={course.group_id ? `group:${course.group_id}` : course.is_shared ? 'team' : 'private'}
              onChange={(e) => {
                if (isReadOnly) return;
                const v = e.target.value;
                if (v === 'private') onUpdateCurriculum(weeks, { is_shared: false, group_id: '' });
                else if (v === 'team') onUpdateCurriculum(weeks, { is_shared: true, group_id: '' });
                else if (v.startsWith('group:')) onUpdateCurriculum(weeks, { is_shared: false, group_id: v.slice(6) });
              }}
              className="rounded-[7px] border border-lx-border bg-lx-surface px-2.5 py-1.5 text-[12px] font-medium text-lx-ink lx-focus-ring disabled:opacity-50"
              title="시리즈 공유 범위"
            >
              <option value="private">비공개 (나만)</option>
              {groups.map((g) => (
                <option key={g.id} value={`group:${g.id}`}>
                  그룹: {g.name}
                </option>
              ))}
              <option value="team">팀 전체 공유</option>
            </select>
            <button
              type="button"
              onClick={onForkCourse}
              className="inline-flex items-center gap-1.5 rounded-[7px] border border-lx-border bg-lx-surface px-3 py-1.5 text-[12px] font-semibold text-lx-ink hover:bg-lx-hover"
            >
              <Copy className="h-3.5 w-3.5" /> 내 작업실로 복제
            </button>
            {onClose && (
              <button
                type="button"
                onClick={onClose}
                className="inline-flex items-center gap-1 rounded-[7px] border border-lx-border bg-lx-surface px-2.5 py-1.5 text-[12px] font-medium text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
              >
                <X className="h-3.5 w-3.5" /> 닫기
              </button>
            )}
          </div>
        </div>

        <div className="space-y-2">
          {weeks.map((wk, idx) => {
            const sm = STATUS_META[wk.status || 'unwritten'] || STATUS_META.unwritten;
            return (
              <div
                key={`${wk.week_no}-${idx}`}
                className="group flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-lx-border bg-lx-surface px-4 py-3 transition hover:bg-lx-hover hover:shadow-sm"
              >
                <div className="min-w-[240px] flex-1">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-lx-ink px-1.5 py-0.5 text-[11.5px] font-bold text-lx-surface bg-lx-ink ">
                      {wk.week_no}주차
                    </span>
                    <button
                      type="button"
                      disabled={isReadOnly}
                      onClick={() => { if (!isReadOnly) cycleStatus(idx); }}
                      className={`rounded-full border px-2 py-0.5 text-[11.5px] font-semibold disabled:opacity-60 ${sm.cls}`}
                      title="클릭하여 상태 변경"
                    >
                      {sm.label}
                    </button>
                    <input
                      type="date"
                      disabled={isReadOnly}
                      value={wk.scheduled_date || ''}
                      onChange={(e) => {
                        if (isReadOnly) return;
                        const next = weeks.map((x, i) => (i === idx ? { ...x, scheduled_date: e.target.value } : x));
                        onUpdateCurriculum(next);
                      }}
                      className="rounded border border-transparent bg-transparent px-1 py-0.5 text-[11.5px] text-lx-muted hover:border-lx-border focus:border-lx-border-strong disabled:opacity-50"
                    />
                  </div>
                  <div className="mt-1 text-[14px] font-bold text-lx-ink">{wk.title}</div>
                  <div className="mt-0.5 text-[11.5px] text-lx-muted">
                    p.{wk.page_start}~{wk.page_end}
                    {wk.chapter_refs?.[0]?.book_title ? ` · ${wk.chapter_refs[0].book_title}` : ''}
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  {!isReadOnly && (
                    <div className="mac-hover-reveal flex items-center gap-1">
                      <button type="button" onClick={() => moveWeek(idx, -1)} className="rounded border border-lx-border bg-lx-surface p-1 hover:bg-lx-hover" title="위로" aria-label="주차 위로 이동">
                        <ArrowUp className="h-3.5 w-3.5" />
                      </button>
                      <button type="button" onClick={() => moveWeek(idx, 1)} className="rounded border border-lx-border bg-lx-surface p-1 hover:bg-lx-hover" title="아래로" aria-label="주차 아래로 이동">
                        <ArrowDown className="h-3.5 w-3.5" />
                      </button>
                      <button type="button" onClick={() => mergeWithNext(idx)} disabled={idx >= weeks.length - 1} className="rounded border border-lx-border bg-lx-surface p-1 hover:bg-lx-hover disabled:opacity-30" title="다음 주차와 병합" aria-label="다음 주차와 병합">
                        <Merge className="h-3.5 w-3.5" />
                      </button>
                      <button type="button" onClick={() => splitWeek(idx)} className="rounded border border-lx-border bg-lx-surface p-1 hover:bg-lx-hover" title="2주로 분할" aria-label="2주로 분할">
                        <Split className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteWeekIdx(idx)}
                        className="rounded border border-lx-border bg-lx-surface p-1 text-lx-muted hover:text-lx-danger-ink"
                        title="주차 삭제"
                        aria-label="주차 삭제"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}

                  {wk.plan_id ? (
                    <button
                      type="button"
                      onClick={() => onOpenWeekPlan(wk)}
                      className="rounded-[6px] bg-lx-ink px-3 py-1.5 text-[12px] font-semibold text-lx-surface hover:opacity-90"
                    >
                      강의안 열기
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={isReadOnly || generatingWeekNo !== null}
                      onClick={() => { if (!isReadOnly && generatingWeekNo === null) onGenerateWeekPlan(wk); }}
                      className="inline-flex items-center gap-1 rounded-[6px] border border-lx-accent-border bg-lx-accent-soft px-3 py-1.5 text-[12px] font-semibold text-lx-accent hover:opacity-90 disabled:opacity-45"
                    >
                      {generatingWeekNo === wk.week_no && <Loader2 className="h-3 w-3 animate-spin" />}
                      <span>{generatingWeekNo === wk.week_no ? '생성 중…' : '초안 생성'}</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {!isReadOnly && (
          <button
            type="button"
            onClick={addWeek}
            className="mt-3 flex w-full items-center justify-center gap-1.5 rounded-[10px] border border-dashed border-lx-border-strong py-2.5 text-[12px] font-semibold text-lx-muted transition hover:border-lx-accent-border hover:bg-lx-hover hover:text-lx-accent"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>주차 추가</span>
          </button>
        )}
      </div>

      <ConfirmModal
        open={deleteWeekIdx !== null}
        title="주차 삭제"
        description={
          deleteWeekIdx !== null && weeks[deleteWeekIdx]
            ? `${weeks[deleteWeekIdx].week_no}주차('${weeks[deleteWeekIdx].title}') 항목을 커리큘럼에서 삭제하시겠습니까?`
            : ''
        }
        confirmLabel="삭제"
        tone="danger"
        onCancel={() => setDeleteWeekIdx(null)}
        onConfirm={() => {
          if (deleteWeekIdx !== null) {
            onUpdateCurriculum(renumber(weeks.filter((_, i) => i !== deleteWeekIdx)));
          }
          setDeleteWeekIdx(null);
        }}
      />
    </div>
  );
};
