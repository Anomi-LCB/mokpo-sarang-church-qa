import type { ThemeId } from './types';

export type ThemeMode = 'light' | 'dark' | 'system';

const THEME_KEY = 'church_search_theme_mode';
const THEME_ID_KEY = 'church_search_theme_id';

export const THEME_META: Record<ThemeId, { label: string; desc: string; isDark: boolean; metaColor: string }> = {
  ivory: {
    label: '라이트',
    desc: '밝은 기본 테마',
    isDark: false,
    metaColor: '#eceeeb',
  },
  midnight: {
    label: '다크',
    desc: '어두운 야간 테마',
    isDark: true,
    metaColor: '#0a0d11',
  },
  parchment: {
    label: '양피지',
    desc: '따뜻한 종이 톤',
    isDark: false,
    metaColor: '#f3ede0',
  },
  'high-contrast': {
    label: '고대비',
    desc: '선명한 고대비',
    isDark: false,
    metaColor: '#ffffff',
  },
};

export function loadThemeId(): ThemeId {
  try {
    const raw = localStorage.getItem(THEME_ID_KEY);
    if (raw === 'ivory' || raw === 'midnight' || raw === 'parchment' || raw === 'high-contrast') {
      return raw;
    }
    const legacy = localStorage.getItem(THEME_KEY);
    if (legacy === 'dark') return 'midnight';
    if (legacy === 'system' && typeof window !== 'undefined' && window.matchMedia) {
      return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'midnight' : 'ivory';
    }
  } catch {
    // ignore
  }
  return 'ivory';
}

export function applyThemeId(themeId: ThemeId): boolean {
  const metaInfo = THEME_META[themeId] || THEME_META.ivory;
  try {
    localStorage.setItem(THEME_ID_KEY, themeId);
    localStorage.setItem(THEME_KEY, metaInfo.isDark ? 'dark' : 'light');
  } catch {
    // ignore
  }
  if (typeof document !== 'undefined') {
    document.documentElement.setAttribute('data-theme', themeId);
    document.documentElement.classList.toggle('dark', metaInfo.isDark);
    document.documentElement.style.colorScheme = metaInfo.isDark ? 'dark' : 'light';
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', metaInfo.metaColor);
  }
  return metaInfo.isDark;
}

export function loadThemeMode(): ThemeMode {
  try {
    const tid = localStorage.getItem(THEME_ID_KEY);
    if (tid === 'midnight') return 'dark';
    if (tid === 'ivory' || tid === 'parchment' || tid === 'high-contrast') return 'light';
    const v = localStorage.getItem(THEME_KEY);
    if (v === 'light' || v === 'dark' || v === 'system') return v;
  } catch {
    // ignore
  }
  return 'light';
}

export function resolveIsDark(mode: ThemeMode): boolean {
  if (mode === 'dark') return true;
  if (mode === 'light') return false;
  if (typeof window !== 'undefined' && window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  }
  return false;
}

export function applyThemeMode(mode: ThemeMode): boolean {
  try {
    localStorage.setItem(THEME_KEY, mode);
  } catch {
    // ignore
  }
  const dark = resolveIsDark(mode);
  const currentId = loadThemeId();
  const resolvedId: ThemeId = dark
    ? 'midnight'
    : currentId === 'parchment' || currentId === 'high-contrast'
      ? currentId
      : 'ivory';
  try {
    localStorage.setItem(THEME_ID_KEY, resolvedId);
  } catch {
    // ignore
  }
  if (typeof document !== 'undefined') {
    document.documentElement.setAttribute('data-theme', resolvedId);
    document.documentElement.classList.toggle('dark', dark);
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light';
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', THEME_META[resolvedId].metaColor);
  }
  return dark;
}
