import type { StdBoardStatus, StdSubmission } from '../../types';

export const STD_ACCEPT_ATTR =
  '.pdf,.docx,.hwpx,.xlsx,.pptx,.txt,.md,.png,.jpg,.jpeg,.webp,.bmp,.gif,.tif,.tiff,.zip';
export const IMAGE_EXTS = new Set(['png', 'jpg', 'jpeg', 'webp', 'bmp', 'gif', 'tif', 'tiff']);
export const STD_MAX_BULK_FILES = 0; // 0 = unlimited (guarded by disk headroom)
export const STD_MAX_FILE_MB = 512;
export const STD_UPLOAD_CHUNK_SIZE = 150;
export const STD_PAGE_SIZE = 30;

export function isZipFile(name?: string): boolean {
  return (name || '').toLowerCase().endsWith('.zip');
}

export function isImageSubmission(s: StdSubmission): boolean {
  return Boolean(s.meta?.is_image) || IMAGE_EXTS.has((s.file_type || '').toLowerCase());
}

export function formatFileSize(bytes?: number): string {
  if (!bytes || bytes <= 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function computeDeadlineInfo(
  deadline?: string
): { label: string; expired: boolean; urgent: boolean } | null {
  const raw = (deadline || '').trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(raw)) return null;
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const [y, m, d] = raw.split('-').map(Number);
  const target = new Date(y, m - 1, d).getTime();
  const diffDays = Math.round((target - today) / 86_400_000);
  if (diffDays < 0) return { label: `마감됨 (${raw})`, expired: true, urgent: false };
  if (diffDays === 0) return { label: '오늘 마감 (D-Day)', expired: false, urgent: true };
  if (diffDays <= 3) return { label: `마감 D-${diffDays}`, expired: false, urgent: true };
  return { label: `마감 D-${diffDays} (${raw})`, expired: false, urgent: false };
}

export const DEFAULT_CATEGORY_NAMES = [
  '예배선교부',
  '교육선교부',
  '목양사역선교부',
  '장학선교부',
  '세계선교부',
  '사회봉사부',
  '재단관리부',
  '차량관리부',
  '주방관리부',
  '재정부',
  '당회·제직회·공동의회',
  '교역자·유급직원·인사',
];

export const DEFAULT_WORK_TYPE_NAMES = [
  '규정·서식 표준화',
  '시행세칙 개정안',
  '부서 업무 매뉴얼',
  '결재·공문 양식 통일',
  '위임전결·절차 점검표',
];

export const STATUS_META: Record<StdBoardStatus, { label: string; dot: string; pill: string }> = {
  collecting: { label: '수집 중', dot: 'bg-lx-accent', pill: 'bg-lx-accent-soft text-lx-accent' },
  voting: { label: '투표·개선', dot: 'bg-amber-500', pill: 'bg-amber-50 text-amber-800' },
  published: { label: '편찬 완료', dot: 'bg-emerald-600', pill: 'bg-emerald-50 text-emerald-800' },
};
