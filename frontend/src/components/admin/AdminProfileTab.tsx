import React from 'react';
import { CalendarDays, Plus, Save, Trash2 } from 'lucide-react';
import {
  createYearlyDepartmentEntry,
  saveUserProfile,
  type UserProfile,
} from '../../profileStore';

interface AdminProfileTabProps {
  userProfile: UserProfile;
  setUserProfile: React.Dispatch<React.SetStateAction<UserProfile>>;
  onSavedMessage: (msg: string) => void;
}

export const AdminProfileTab: React.FC<AdminProfileTabProps> = ({
  userProfile,
  setUserProfile,
  onSavedMessage,
}) => {
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-black/[0.08] bg-lx-surface p-4 space-y-3">
        <div>
          <h4 className="text-xs font-semibold text-lx-ink">서식 자동 작성용 내 기본 정보 (이 기기 전용 보관)</h4>
          <p className="mt-0.5 text-[11.5px] text-lx-muted">
            등록한 개인정보는 서버에 저장되지 않고 현재 기기에만 보관되며, 모든 청원서·신청서 작성 시 1클릭으로 자동 입력됩니다.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <div>
            <label htmlFor="prof-name" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">성명</label>
            <input
              id="prof-name"
              type="text"
              value={userProfile.name}
              onChange={(e) => setUserProfile({ ...userProfile, name: e.target.value })}
              placeholder="예: 홍길동"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div>
            <label htmlFor="prof-pos" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">직분 · 직책</label>
            <input
              id="prof-pos"
              type="text"
              value={userProfile.position}
              onChange={(e) => setUserProfile({ ...userProfile, position: e.target.value })}
              placeholder="예: 부목사, 장로, 안수집사, 권사, 행정간사"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div>
            <label htmlFor="prof-dept" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">소속 부서 · 교구 · 셀</label>
            <input
              id="prof-dept"
              type="text"
              value={userProfile.department}
              onChange={(e) => setUserProfile({ ...userProfile, department: e.target.value })}
              placeholder="예: 행정실, 교육선교국, 1교구"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div>
            <label htmlFor="prof-birth" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">생년월일</label>
            <input
              id="prof-birth"
              type="text"
              value={userProfile.birthDate}
              onChange={(e) => setUserProfile({ ...userProfile, birthDate: e.target.value })}
              placeholder="예: 1985-05-12"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div>
            <label htmlFor="prof-hire" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">입사년월일</label>
            <input
              id="prof-hire"
              type="text"
              value={userProfile.hireDate}
              onChange={(e) => setUserProfile({ ...userProfile, hireDate: e.target.value })}
              placeholder="예: 2021-03-01"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div>
            <label htmlFor="prof-phone" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">연락처</label>
            <input
              id="prof-phone"
              type="text"
              value={userProfile.phone}
              onChange={(e) => setUserProfile({ ...userProfile, phone: e.target.value })}
              placeholder="예: 010-1234-5678"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div>
            <label htmlFor="prof-email" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">이메일 (선택)</label>
            <input
              id="prof-email"
              type="text"
              value={userProfile.email}
              onChange={(e) => setUserProfile({ ...userProfile, email: e.target.value })}
              placeholder="example@church.org"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div>
            <label htmlFor="prof-recipient" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">기본 수신처</label>
            <input
              id="prof-recipient"
              type="text"
              value={userProfile.recipient}
              onChange={(e) => setUserProfile({ ...userProfile, recipient: e.target.value })}
              placeholder="예: ○○교회 당회장 귀하"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
          <div className="sm:col-span-2">
            <label htmlFor="prof-address" className="mb-1 block text-[11.5px] font-medium text-lx-ink-2">주소 (선택)</label>
            <input
              id="prof-address"
              type="text"
              value={userProfile.address}
              onChange={(e) => setUserProfile({ ...userProfile, address: e.target.value })}
              placeholder="주소 입력 (선택)"
              className="w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-xs text-lx-ink"
            />
          </div>
        </div>

        {/* Yearly Department History (Checkable per year, editable & addable) */}
        <div className="space-y-2 border-t border-black/[0.06] pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <CalendarDays className="h-3.5 w-3.5 text-lx-accent" />
              <span className="text-[11.5px] font-semibold text-lx-ink">
                연도별 담당 부서 (매년 체크 · 변경 · 추가)
              </span>
              {userProfile.yearlyDepartments.length > 0 && (
                <span className="chip-nowrap rounded-full bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
                  체크 {userProfile.yearlyDepartments.filter((y) => y.checked).length}건
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => {
                const curYear = new Date().getFullYear();
                const numericYears = userProfile.yearlyDepartments
                  .map((y) => parseInt(y.year, 10))
                  .filter((n) => !Number.isNaN(n));
                const nextYear =
                  numericYears.length === 0 ? String(curYear) : String(Math.min(...numericYears) - 1);
                setUserProfile({
                  ...userProfile,
                  yearlyDepartments: [
                    ...userProfile.yearlyDepartments,
                    createYearlyDepartmentEntry(nextYear),
                  ],
                });
              }}
              className="chip-nowrap inline-flex items-center gap-1 rounded-md border border-lx-accent-border bg-white px-2.5 py-1 text-[11.5px] font-semibold text-lx-accent hover:bg-lx-accent/[0.06]"
            >
              <Plus className="h-3 w-3" />
              <span>연도 추가</span>
            </button>
          </div>

          {userProfile.yearlyDepartments.length === 0 ? (
            <p className="rounded-lg border border-dashed border-black/[0.1] bg-white px-3 py-2.5 text-[11.5px] text-lx-muted">
              매년 맡은 부서를 연도별로 추가하고 체크해 두면 사역 이력과 서식 작성에 자동 반영됩니다. (예: 2026년 청년부, 2025년 행정실)
            </p>
          ) : (
            <div className="space-y-1.5">
              {userProfile.yearlyDepartments.map((entry) => (
                <div
                  key={entry.id}
                  className={`flex flex-wrap items-center gap-1.5 rounded-lg border px-2.5 py-1.5 transition sm:flex-nowrap ${
                    entry.checked
                      ? 'border-lx-accent-border bg-white'
                      : 'border-black/[0.06] bg-lx-subtle opacity-70'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={entry.checked}
                    aria-label={`${entry.year || '연도'} 담당 부서 포함 체크`}
                    title="체크 시 서식 자동 기입과 이력 요약에 포함됩니다"
                    onChange={(e) =>
                      setUserProfile({
                        ...userProfile,
                        yearlyDepartments: userProfile.yearlyDepartments.map((item) =>
                          item.id === entry.id ? { ...item, checked: e.target.checked } : item
                        ),
                      })
                    }
                    className="h-3.5 w-3.5 shrink-0 accent-[#0f4c81]"
                  />
                  <input
                    type="text"
                    value={entry.year}
                    onChange={(e) =>
                      setUserProfile({
                        ...userProfile,
                        yearlyDepartments: userProfile.yearlyDepartments.map((item) =>
                          item.id === entry.id ? { ...item, year: e.target.value } : item
                        ),
                      })
                    }
                    placeholder="연도 (2026)"
                    aria-label="담당 연도"
                    className="w-20 shrink-0 rounded-md border border-black/[0.1] bg-white px-2 py-1.5 text-xs font-semibold"
                  />
                  <input
                    type="text"
                    value={entry.department}
                    onChange={(e) =>
                      setUserProfile({
                        ...userProfile,
                        yearlyDepartments: userProfile.yearlyDepartments.map((item) =>
                          item.id === entry.id ? { ...item, department: e.target.value } : item
                        ),
                      })
                    }
                    placeholder="맡은 부서 (예: 청년부, 행정실, 1교구)"
                    aria-label="연도별 담당 부서"
                    className="min-w-0 flex-1 rounded-md border border-black/[0.1] bg-white px-2.5 py-1.5 text-xs"
                  />
                  <input
                    type="text"
                    value={entry.role || ''}
                    onChange={(e) =>
                      setUserProfile({
                        ...userProfile,
                        yearlyDepartments: userProfile.yearlyDepartments.map((item) =>
                          item.id === entry.id ? { ...item, role: e.target.value } : item
                        ),
                      })
                    }
                    placeholder="역할 (선택)"
                    aria-label="연도별 역할"
                    className="w-24 shrink-0 rounded-md border border-black/[0.1] bg-white px-2 py-1.5 text-xs sm:w-28"
                  />
                  <button
                    type="button"
                    aria-label="연도별 부서 삭제"
                    onClick={() =>
                      setUserProfile({
                        ...userProfile,
                        yearlyDepartments: userProfile.yearlyDepartments.filter(
                          (item) => item.id !== entry.id
                        ),
                      })
                    }
                    className="rounded p-1 text-lx-faint hover:bg-red-50 hover:text-red-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Custom extra profile fields */}
        <div className="space-y-1.5 border-t border-black/[0.06] pt-3">
          <div className="flex items-center justify-between">
            <span className="text-[11.5px] font-semibold text-lx-ink-2">추가 항목 (세례일 · 임직일 · 계좌 등)</span>
            <button
              type="button"
              onClick={() =>
                setUserProfile({
                  ...userProfile,
                  extras: [...userProfile.extras, { label: '', value: '' }],
                })
              }
              className="chip-nowrap inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11.5px] font-medium text-lx-accent hover:bg-black/[0.04]"
            >
              <Plus className="h-3 w-3" />
              <span>항목 추가</span>
            </button>
          </div>
          {userProfile.extras.map((ex, i) => (
            <div key={i} className="flex flex-wrap items-center gap-1.5 sm:flex-nowrap">
              <input
                type="text"
                aria-label="추가 항목명"
                value={ex.label}
                onChange={(e) =>
                  setUserProfile({
                    ...userProfile,
                    extras: userProfile.extras.map((item, idx) => (idx === i ? { ...item, label: e.target.value } : item)),
                  })
                }
                placeholder="항목명 (예: 임직일)"
                className="w-32 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-xs text-lx-ink"
              />
              <input
                type="text"
                aria-label="추가 항목 값"
                value={ex.value}
                onChange={(e) =>
                  setUserProfile({
                    ...userProfile,
                    extras: userProfile.extras.map((item, idx) => (idx === i ? { ...item, value: e.target.value } : item)),
                  })
                }
                placeholder="값"
                className="min-w-0 flex-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1.5 text-xs text-lx-ink"
              />
              <button
                type="button"
                aria-label="추가 항목 삭제"
                onClick={() =>
                  setUserProfile({
                    ...userProfile,
                    extras: userProfile.extras.filter((_, idx) => idx !== i),
                  })
                }
                className="rounded p-1 text-lx-faint hover:bg-lx-danger-bg hover:text-lx-danger-ink"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>

        <label className="flex cursor-pointer items-center gap-2 pt-1 text-xs text-lx-ink-2">
          <input
            type="checkbox"
            checked={userProfile.autoApply}
            onChange={(e) => setUserProfile({ ...userProfile, autoApply: e.target.checked })}
            className="accent-lx-accent"
          />
          <span>서식 작성 창을 열 때 내 기본 정보 자동으로 채워 넣기</span>
        </label>

        <button
          type="button"
          onClick={() => {
            saveUserProfile(userProfile);
            onSavedMessage('내 기본 정보가 기기에 안전하게 저장되었습니다. 이제 서식 작성에서 바로 적용됩니다.');
          }}
          className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg bg-lx-ink px-4 py-2 text-xs font-semibold text-lx-surface hover:opacity-90"
        >
          <Save className="h-3.5 w-3.5" />
          <span>내 기본 정보 저장</span>
        </button>
      </div>
    </div>
  );
};
