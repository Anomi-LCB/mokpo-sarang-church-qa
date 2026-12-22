import React from 'react';
import { ArrowDown, ArrowUp, Copy, Merge, Split, Trash2 } from 'lucide-react';
import type { CollabGroup, LectureCourse, LectureCourseWeek, LecturePlanStatus } from '../../types';
import { STATUS_META } from './constants';

interface SeriesCurriculumViewProps {
  course: LectureCourse;
  groups: CollabGroup[];
  onUpdateCurriculum: (next: LectureCourseWeek[], extra?: Record<string, unknown>) => void;
  onOpenWeekPlan: (week: LectureCourseWeek) => void;
  onGenerateWeekPlan: (week: LectureCourseWeek) => void;
  onForkCourse: () => void;
}

export const SeriesCurriculumView: React.FC<SeriesCurriculumViewProps> = ({
  course,
  groups,
  onUpdateCurriculum,
  onOpenWeekPlan,
  onGenerateWeekPlan,
  onForkCourse,
}) => {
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

  return (
    <div className="h-full flex-1 overflow-y-auto bg-white px-8 py-7 pb-24 dark:bg-[#202020]">
      <div className="mx-auto max-w-[920px]">
        <div className="mb-6 flex flex-wrap items-start justify-between gap-4 border-b border-[#e6e3dc] pb-5 dark:border-[#333330]">
          <div>
            <div className="mb-1 text-[11.5px] font-semibold text-[#787774]">
              시리즈 과정 · 연결 교재 {(course.bound_docs || []).map((b) => b.title).join(', ') || course.doc_title}
            </div>
            <h1 className="text-[24px] font-bold tracking-[-0.02em] text-[#191919] dark:text-[#ecebe6]">
              {course.title}
            </h1>
            <p className="mt-1 text-[13px] text-[#6b6963] dark:text-[#a1a09a]">{course.description}</p>
            <div className="mt-3 flex flex-wrap items-center gap-3 text-[12px]">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-[#191919] dark:text-[#ecebe6]">
                  진도 {completedCount} / {weeks.length}주 ({pct}%)
                </span>
                <span className="inline-block h-1.5 w-28 overflow-hidden rounded-full bg-[#f1efea] dark:bg-[#2d2d29]">
                  <span className="block h-full rounded-full bg-[#191919] dark:bg-[#ecebe6]" style={{ width: `${pct}%` }} />
                </span>
              </div>
              <label className="flex items-center gap-1.5 text-[#6b6963]">
                개강일 (+7일 자동 배치):
                <input
                  type="date"
                  value={course.start_date || ''}
                  onChange={(e) => applyStartDate(e.target.value)}
                  className="rounded border border-[#e6e3dc] bg-[#f7f6f3] px-2 py-0.5 text-[12px] outline-none dark:border-[#3a3934] dark:bg-[#2a2a26]"
                />
              </label>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={course.group_id ? `group:${course.group_id}` : course.is_shared ? 'team' : 'private'}
              onChange={(e) => {
                const v = e.target.value;
                if (v === 'private') onUpdateCurriculum(weeks, { is_shared: false, group_id: '' });
                else if (v === 'team') onUpdateCurriculum(weeks, { is_shared: true, group_id: '' });
                else if (v.startsWith('group:')) onUpdateCurriculum(weeks, { is_shared: false, group_id: v.slice(6) });
              }}
              className="rounded-[7px] border border-[#d5d1c8] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#191919] outline-none dark:border-[#3f3e39] dark:bg-[#262623] dark:text-[#ecebe6]"
              title="시리즈 공유 범위"
            >
              <option value="private">🔒 나만 보기</option>
              {groups.map((g) => (
                <option key={g.id} value={`group:${g.id}`}>
                  👥 그룹: {g.name}
                </option>
              ))}
              <option value="team">🌐 전체 팀 공유</option>
            </select>
            <button
              type="button"
              onClick={onForkCourse}
              className="inline-flex items-center gap-1.5 rounded-[7px] border border-[#d5d1c8] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#191919] hover:bg-[#f7f6f3] dark:border-[#3f3e39] dark:bg-[#262623] dark:text-[#ecebe6]"
            >
              <Copy className="h-3.5 w-3.5" /> 내 작업실로 복제
            </button>
          </div>
        </div>

        <div className="space-y-2">
          {weeks.map((wk, idx) => {
            const sm = STATUS_META[wk.status || 'unwritten'] || STATUS_META.unwritten;
            return (
              <div
                key={`${wk.week_no}-${idx}`}
                className="group flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[#e6e3dc] bg-[#faf9f6] px-4 py-3 transition hover:bg-white hover:shadow-sm dark:border-[#333330] dark:bg-[#252522] dark:hover:bg-[#292925]"
              >
                <div className="min-w-[240px] flex-1">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-[#191919] px-1.5 py-0.5 text-[10.5px] font-bold text-white dark:bg-[#ecebe6] dark:text-[#191919]">
                      {wk.week_no}주차
                    </span>
                    <button
                      type="button"
                      onClick={() => cycleStatus(idx)}
                      className={`rounded-full border px-2 py-0.5 text-[10.5px] font-semibold ${sm.cls}`}
                      title="클릭하여 상태 변경"
                    >
                      {sm.label}
                    </button>
                    <input
                      type="date"
                      value={wk.scheduled_date || ''}
                      onChange={(e) => {
                        const next = weeks.map((x, i) => (i === idx ? { ...x, scheduled_date: e.target.value } : x));
                        onUpdateCurriculum(next);
                      }}
                      className="rounded border border-transparent bg-transparent px-1 py-0.5 text-[11px] text-[#787774] hover:border-[#e6e3dc] focus:border-[#d5d1c8]"
                    />
                  </div>
                  <div className="mt-1 text-[14px] font-bold text-[#191919] dark:text-[#ecebe6]">{wk.title}</div>
                  <div className="mt-0.5 text-[11.5px] text-[#787774]">
                    p.{wk.page_start}~{wk.page_end}
                    {wk.chapter_refs?.[0]?.book_title ? ` · ${wk.chapter_refs[0].book_title}` : ''}
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  <div className="hidden items-center gap-1 group-hover:flex">
                    <button type="button" onClick={() => moveWeek(idx, -1)} className="rounded border border-[#e6e3dc] bg-white p-1 hover:bg-[#f1efea] dark:border-[#3a3934] dark:bg-[#202020]" title="위로">
                      <ArrowUp className="h-3.5 w-3.5" />
                    </button>
                    <button type="button" onClick={() => moveWeek(idx, 1)} className="rounded border border-[#e6e3dc] bg-white p-1 hover:bg-[#f1efea] dark:border-[#3a3934] dark:bg-[#202020]" title="아래로">
                      <ArrowDown className="h-3.5 w-3.5" />
                    </button>
                    <button type="button" onClick={() => mergeWithNext(idx)} disabled={idx >= weeks.length - 1} className="rounded border border-[#e6e3dc] bg-white p-1 hover:bg-[#f1efea] disabled:opacity-30 dark:border-[#3a3934] dark:bg-[#202020]" title="다음 주차와 병합">
                      <Merge className="h-3.5 w-3.5" />
                    </button>
                    <button type="button" onClick={() => splitWeek(idx)} className="rounded border border-[#e6e3dc] bg-white p-1 hover:bg-[#f1efea] dark:border-[#3a3934] dark:bg-[#202020]" title="2주로 분할">
                      <Split className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onUpdateCurriculum(renumber(weeks.filter((_, i) => i !== idx)))}
                      className="rounded border border-[#e6e3dc] bg-white p-1 text-[#8c8982] hover:text-[#b42318] dark:border-[#3a3934] dark:bg-[#202020]"
                      title="주차 삭제"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  {wk.plan_id ? (
                    <button
                      type="button"
                      onClick={() => onOpenWeekPlan(wk)}
                      className="rounded-[6px] bg-[#191919] px-3 py-1.5 text-[12px] font-semibold text-white hover:opacity-90 dark:bg-[#ecebe6] dark:text-[#191919]"
                    >
                      강의안 열기
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onGenerateWeekPlan(wk)}
                      className="rounded-[6px] border border-[#2b5b84] bg-[#ebf1f6] px-3 py-1.5 text-[12px] font-semibold text-[#2b5b84] hover:opacity-90 dark:border-[#2c4154] dark:bg-[#1e2c38] dark:text-[#7cb3e0]"
                    >
                      초안 생성
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
