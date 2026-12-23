export interface UserProfileExtra {
  label: string;
  value: string;
}

export interface YearlyDepartmentEntry {
  id: string;
  year: string;
  department: string;
  role?: string;
  checked: boolean;
}

export interface UserProfile {
  name: string;
  position: string;
  department: string;
  birthDate: string;
  hireDate: string;
  phone: string;
  address: string;
  email: string;
  recipient: string;
  autoApply: boolean;
  yearlyDepartments: YearlyDepartmentEntry[];
  extras: UserProfileExtra[];
}

const STORAGE_KEY = 'mokpo_sarang_user_profile_v1';

export const DEFAULT_PROFILE: UserProfile = {
  name: '',
  position: '',
  department: '',
  birthDate: '',
  hireDate: '',
  phone: '',
  address: '',
  email: '',
  recipient: '',
  autoApply: true,
  yearlyDepartments: [],
  extras: [],
};

export function createYearlyDepartmentEntry(year?: string): YearlyDepartmentEntry {
  const yr = year || String(new Date().getFullYear());
  return {
    id: `yd_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    year: yr,
    department: '',
    role: '',
    checked: true,
  };
}

export function loadUserProfile(): UserProfile {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_PROFILE };
    const parsed = JSON.parse(raw) as Partial<UserProfile>;
    const rawYearly = Array.isArray(parsed.yearlyDepartments) ? parsed.yearlyDepartments : [];
    const normalizedYearly: YearlyDepartmentEntry[] = rawYearly.map((item, idx) => ({
      id: typeof item?.id === 'string' && item.id ? item.id : `yd_migrated_${idx}`,
      year: typeof item?.year === 'string' ? item.year : String(item?.year ?? ''),
      department: typeof item?.department === 'string' ? item.department : '',
      role: typeof item?.role === 'string' ? item.role : '',
      checked: item?.checked !== false,
    }));
    return {
      ...DEFAULT_PROFILE,
      ...parsed,
      hireDate: typeof parsed.hireDate === 'string' ? parsed.hireDate : '',
      yearlyDepartments: normalizedYearly,
      extras: Array.isArray(parsed.extras) ? parsed.extras : [],
    };
  } catch {
    return { ...DEFAULT_PROFILE };
  }
}

export function saveUserProfile(profile: UserProfile): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(profile));
  } catch {
    // ignore storage quota errors
  }
}

export function getCheckedYearlyDepartments(profile: UserProfile): YearlyDepartmentEntry[] {
  return (profile.yearlyDepartments || [])
    .filter((item) => item.checked && (item.year.trim() || item.department.trim()))
    .sort((a, b) => b.year.localeCompare(a.year, 'ko', { numeric: true }));
}

export function formatYearlyDepartmentsSummary(profile: UserProfile): string {
  const checked = getCheckedYearlyDepartments(profile);
  if (checked.length === 0) return '';
  return checked
    .map((item) => {
      const yr = item.year.trim() ? `${item.year.trim()}년` : '';
      const dept = item.department.trim();
      const role = (item.role || '').trim();
      const body = role ? `${dept}(${role})` : dept;
      return [yr, body].filter(Boolean).join(' ');
    })
    .filter(Boolean)
    .join(', ');
}

export function hasSavedProfile(profile: UserProfile): boolean {
  return Boolean(
    profile.name.trim() ||
      profile.position.trim() ||
      profile.department.trim() ||
      profile.phone.trim() ||
      profile.birthDate.trim() ||
      profile.hireDate.trim() ||
      profile.address.trim() ||
      (profile.yearlyDepartments || []).some((y) => y.checked && y.department.trim()) ||
      profile.extras.some((e) => e.label.trim() && e.value.trim())
  );
}

export function profileToFlatMap(profile: UserProfile): Record<string, string> {
  const out: Record<string, string> = {};
  if (profile.name.trim()) out['성명'] = profile.name.trim();
  if (profile.position.trim()) out['직분'] = profile.position.trim();
  const checkedYears = getCheckedYearlyDepartments(profile);
  const effectiveDept = profile.department.trim() || checkedYears[0]?.department.trim() || '';
  if (effectiveDept) out['소속'] = effectiveDept;
  if (profile.birthDate.trim()) out['생년월일'] = profile.birthDate.trim();
  if (profile.hireDate.trim()) out['입사년월일'] = profile.hireDate.trim();
  if (profile.phone.trim()) out['연락처'] = profile.phone.trim();
  if (profile.address.trim()) out['주소'] = profile.address.trim();
  if (profile.email.trim()) out['이메일'] = profile.email.trim();
  if (profile.recipient.trim()) out['수신'] = profile.recipient.trim();
  const yearlySummary = formatYearlyDepartmentsSummary(profile);
  if (yearlySummary) {
    out['연도별 담당 부서'] = yearlySummary;
  }
  for (const item of checkedYears) {
    if (item.year.trim() && item.department.trim()) {
      const role = (item.role || '').trim();
      out[`${item.year.trim()}년 담당 부서`] = role ? `${item.department.trim()} (${role})` : item.department.trim();
    }
  }
  for (const ex of profile.extras) {
    if (ex.label.trim() && ex.value.trim()) {
      out[ex.label.trim()] = ex.value.trim();
    }
  }
  return out;
}

const RE_HIRE = /입사|임용|부임|근무시작|재직시작|사역시작/;
const RE_YEARLY = /연도별|사역이력|부서이력|담당이력|경력/;
const RE_NAME = /성명|이름|신청인|청원인|제출자|지원자|대상자|작성자|보고자/;
const RE_POS = /직분|직책|직위|직함/;
const RE_DEPT = /소속|부서|교구|셀|기관|위원회/;
const RE_BIRTH = /생년월일|출생|생일/;
const RE_PHONE = /연락처|전화|휴대|핸드폰|폰/;
const RE_ADDR = /주소|거주지/;
const RE_EMAIL = /이메일|메일|email/;

export function createProfileMatcher(profile: UserProfile): (label: string) => string {
  const normExtras = (profile.extras || [])
    .filter((ex) => ex.value.trim())
    .map((ex) => ({ key: ex.label.replace(/\s+/g, '').toLowerCase(), val: ex.value.trim() }))
    .filter((x) => x.key);
  const checkedYears = getCheckedYearlyDepartments(profile);
  const effectiveDept = profile.department.trim() || checkedYears[0]?.department.trim() || '';
  const yearlySummary = checkedYears.length > 0 ? formatYearlyDepartmentsSummary(profile) : '';

  return (label: string): string => {
    const compact = label.replace(/\s+/g, '').toLowerCase();
    for (const ex of normExtras) {
      if (compact === ex.key || compact.includes(ex.key) || ex.key.includes(compact)) {
        return ex.val;
      }
    }
    if (RE_HIRE.test(compact)) return profile.hireDate.trim();
    if (RE_YEARLY.test(compact)) return yearlySummary;
    if (RE_NAME.test(compact)) return profile.name.trim();
    if (RE_POS.test(compact)) return profile.position.trim();
    if (RE_DEPT.test(compact)) return effectiveDept;
    if (RE_BIRTH.test(compact)) return profile.birthDate.trim();
    if (RE_PHONE.test(compact)) return profile.phone.trim();
    if (RE_ADDR.test(compact)) return profile.address.trim();
    if (RE_EMAIL.test(compact)) return profile.email.trim();
    return '';
  };
}

export function matchProfileToFieldLabel(label: string, profile: UserProfile): string {
  return createProfileMatcher(profile)(label);
}

export function todayKoreanDate(): string {
  const d = new Date();
  return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일`;
}
