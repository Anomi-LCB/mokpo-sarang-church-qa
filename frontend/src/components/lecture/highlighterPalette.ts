export type HighlighterColorId = 'amber' | 'emerald' | 'sky' | 'rose' | 'violet';

export interface HighlighterColorMeta {
  id: HighlighterColorId;
  label: string;
  dotClass: string;
  markClass: string;
  cardClass: string;
  pdfFillClass: string;
}

export const HIGHLIGHTER_COLORS: HighlighterColorMeta[] = [
  {
    id: 'amber',
    label: '노랑',
    dotClass: 'bg-amber-400',
    markClass: 'bg-amber-200/85 text-slate-900 dark:bg-amber-400/30 dark:text-amber-50',
    cardClass: 'border-amber-300/80 bg-amber-100/55 dark:border-amber-500/40 dark:bg-amber-500/15',
    pdfFillClass: 'bg-amber-300/45 border-amber-500/70',
  },
  {
    id: 'emerald',
    label: '초록',
    dotClass: 'bg-emerald-400',
    markClass: 'bg-emerald-200/85 text-slate-900 dark:bg-emerald-400/30 dark:text-emerald-50',
    cardClass: 'border-emerald-300/80 bg-emerald-100/55 dark:border-emerald-500/40 dark:bg-emerald-500/15',
    pdfFillClass: 'bg-emerald-300/45 border-emerald-500/70',
  },
  {
    id: 'sky',
    label: '파랑',
    dotClass: 'bg-sky-400',
    markClass: 'bg-sky-200/85 text-slate-900 dark:bg-sky-400/30 dark:text-sky-50',
    cardClass: 'border-sky-300/80 bg-sky-100/55 dark:border-sky-500/40 dark:bg-sky-500/15',
    pdfFillClass: 'bg-sky-300/45 border-sky-500/70',
  },
  {
    id: 'rose',
    label: '분홍',
    dotClass: 'bg-rose-400',
    markClass: 'bg-rose-200/85 text-slate-900 dark:bg-rose-400/30 dark:text-rose-50',
    cardClass: 'border-rose-300/80 bg-rose-100/55 dark:border-rose-500/40 dark:bg-rose-500/15',
    pdfFillClass: 'bg-rose-300/45 border-rose-500/70',
  },
  {
    id: 'violet',
    label: '보라',
    dotClass: 'bg-violet-400',
    markClass: 'bg-violet-200/85 text-slate-900 dark:bg-violet-400/30 dark:text-violet-50',
    cardClass: 'border-violet-300/80 bg-violet-100/55 dark:border-violet-500/40 dark:bg-violet-500/15',
    pdfFillClass: 'bg-violet-300/45 border-violet-500/70',
  },
];

export const HIGHLIGHTER_COLOR_MAP: Record<string, HighlighterColorMeta> = Object.fromEntries(
  HIGHLIGHTER_COLORS.map((c) => [c.id, c])
);

export function getHighlighterMeta(color?: string): HighlighterColorMeta {
  return HIGHLIGHTER_COLOR_MAP[color || 'amber'] || HIGHLIGHTER_COLORS[0];
}

export interface PdfHighlightRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

const PDF_RECT_PREFIX = '__pdf_rect__:';

export function encodePdfRectNote(rect: PdfHighlightRect): string {
  const clamp = (v: number) => Math.max(0, Math.min(1, Number(v.toFixed(4))));
  return `${PDF_RECT_PREFIX}${JSON.stringify({
    x: clamp(rect.x),
    y: clamp(rect.y),
    w: clamp(rect.w),
    h: clamp(rect.h),
  })}`;
}

export function parsePdfRectNote(note?: string): PdfHighlightRect | null {
  if (!note || !note.startsWith(PDF_RECT_PREFIX)) return null;
  try {
    const parsed = JSON.parse(note.slice(PDF_RECT_PREFIX.length)) as Partial<PdfHighlightRect>;
    if (
      typeof parsed.x !== 'number' ||
      typeof parsed.y !== 'number' ||
      typeof parsed.w !== 'number' ||
      typeof parsed.h !== 'number'
    ) {
      return null;
    }
    if (parsed.w <= 0 || parsed.h <= 0) return null;
    return {
      x: Math.max(0, Math.min(1, parsed.x)),
      y: Math.max(0, Math.min(1, parsed.y)),
      w: Math.max(0, Math.min(1, parsed.w)),
      h: Math.max(0, Math.min(1, parsed.h)),
    };
  } catch {
    return null;
  }
}

export interface HighlightSegment {
  text: string;
  highlight?: { id: string; color: string };
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function splitTextByHighlights(
  text: string,
  highlights: Array<{ id: string; quote: string; color: string }>
): HighlightSegment[] {
  if (!text || highlights.length === 0) return [{ text }];

  const matches: Array<{ start: number; end: number; id: string; color: string; len: number }> = [];
  for (const hl of highlights) {
    const tokens = (hl.quote || '').trim().split(/\s+/).filter(Boolean);
    const joinedLen = tokens.join(' ').length;
    if (joinedLen < 2) continue;
    const pattern = tokens.map(escapeRegExp).join('\\s+');
    let rx: RegExp;
    try {
      rx = new RegExp(pattern, 'g');
    } catch {
      continue;
    }
    let m: RegExpExecArray | null;
    while ((m = rx.exec(text)) !== null) {
      if (m[0].length === 0) {
        rx.lastIndex += 1;
        continue;
      }
      matches.push({ start: m.index, end: m.index + m[0].length, id: hl.id, color: hl.color, len: m[0].length });
      if (matches.length > 200) break;
    }
  }

  if (matches.length === 0) return [{ text }];

  // Longest match first so partial substrings don't shadow fuller highlights
  matches.sort((a, b) => b.len - a.len || a.start - b.start);

  const chosen: Array<{ start: number; end: number; id: string; color: string }> = [];
  for (const m of matches) {
    const overlaps = chosen.some((c) => m.start < c.end && m.end > c.start);
    if (!overlaps) {
      chosen.push({ start: m.start, end: m.end, id: m.id, color: m.color });
    }
  }
  chosen.sort((a, b) => a.start - b.start);

  const segments: HighlightSegment[] = [];
  let cursor = 0;
  for (const c of chosen) {
    if (c.start > cursor) {
      segments.push({ text: text.slice(cursor, c.start) });
    }
    segments.push({
      text: text.slice(c.start, c.end),
      highlight: { id: c.id, color: c.color },
    });
    cursor = c.end;
  }
  if (cursor < text.length) {
    segments.push({ text: text.slice(cursor) });
  }
  return segments;
}
