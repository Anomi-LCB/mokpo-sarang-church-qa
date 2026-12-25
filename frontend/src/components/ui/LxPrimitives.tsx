import React from 'react';
import { BookOpen } from 'lucide-react';

/**
 * Reflow broken mid-word Korean PDF wraps (e.g. "공동의회 날\n짜(2월...)\n나\n이)이하로")
 * into crisp editorial paragraphs while keeping real structural breaks (articles, bullets, tables).
 */
export function reflowKoreanPdfText(raw: string): string {
  if (!raw) return '';
  const normalized = raw.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  const lines = normalized.split('\n');
  const out: string[] = [];

  const isStructuralStart = (line: string) => {
    const t = line.trim();
    if (!t) return true;
    return (
      /^(제\s*\d+\s*[편장절조]|부칙|별표|\d+[.)]\s|[①②③④⑤⑥⑦⑧⑨⑩•·\-*▪■□►▸|#>])/.test(t) ||
      /^\[.*\]$/.test(t) ||
      /^\|.*\|$/.test(t)
    );
  };

  for (let i = 0; i < lines.length; i++) {
    const cur = lines[i].trim();
    if (!cur) {
      if (out.length > 0 && out[out.length - 1] !== '') out.push('');
      continue;
    }
    if (out.length === 0 || out[out.length - 1] === '' || isStructuralStart(cur)) {
      out.push(cur);
      continue;
    }
    const prev = out[out.length - 1];
    // Preserve markdown table rows & heading lines
    if (prev.startsWith('|') || prev.startsWith('#')) {
      out.push(cur);
      continue;
    }
    // Check if previous line ended mid-word/clause (no sentence-ending punctuation)
    const prevEndsSentence = /[.?!:」』)\]"'다요음함임]\s*$/.test(prev) && !/[가-힣A-Za-z0-9][다요]$/.test(prev)
      ? true
      : /[.?!。]\s*$/.test(prev);
    if (prevEndsSentence || prev.endsWith('다.') || prev.endsWith('함.') || prev.endsWith('임.')) {
      out.push(cur);
      continue;
    }
    // If Hangul syllable breaks right into Hangul syllable/closing paren, join cleanly without space if short fragment
    const lastChar = prev.slice(-1);
    const firstChar = cur.slice(0, 1);
    const isShortWrapTail =
      /^[가-힣]{1,2}[)）,.]?(\s|$)/.test(cur) &&
      /[가-힣]$/.test(lastChar) &&
      !/[을를이가은는에의로과와도만]\s*$/.test(prev);
    if (isShortWrapTail || (/^[)）,.\]]/.test(firstChar))) {
      out[out.length - 1] = `${prev}${cur}`;
    } else {
      out[out.length - 1] = `${prev} ${cur}`;
    }
  }

  return out.join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

/**
 * Safely highlight query tokens in prose using React <mark> nodes (zero dangerouslySetInnerHTML).
 */
export function renderHighlightedText(text: string, query: string): React.ReactNode {
  const cleanQ = (query || '').trim();
  if (!cleanQ || !text) return text;
  const rawTerms = cleanQ
    .split(/[\s,·/()]+/)
    .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').trim())
    .filter((t) => t.length >= 2);
  const terms = Array.from(new Set(rawTerms)).slice(0, 8);
  if (terms.length === 0) return text;
  const re = new RegExp(`(${terms.join('|')})`, 'gi');
  const parts = text.split(re);
  if (parts.length <= 1) return text;
  const termSet = new Set(rawTerms.map((t) => t.replace(/\\/g, '').toLowerCase()));
  return parts.map((part, idx) =>
    termSet.has(part.toLowerCase()) ? (
      <mark
        key={idx}
        className="rounded-[3px] bg-lx-scripture-bg px-0.5 text-lx-scripture-ink ring-1 ring-lx-scripture-rule/30"
      >
        {part}
      </mark>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    )
  );
}

/** Restrained editorial shimmer skeleton placeholder */
export const LxSkeleton: React.FC<{ className?: string }> = ({ className = 'h-4 w-full' }) => (
  <div aria-hidden="true" className={`lx-skeleton ${className}`} />
);

/** Crisp monochrome editorial empty state with optional action */
export const LxEmptyState: React.FC<{
  icon?: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  title: string;
  hint?: string;
  action?: React.ReactNode;
  compact?: boolean;
}> = ({ icon: Icon = BookOpen, title, hint, action, compact = false }) => (
  <div
    className={`flex flex-col items-center justify-center text-center ${
      compact ? 'px-3 py-6' : 'px-6 py-10'
    }`}
  >
    <div
      className={`mb-2.5 flex items-center justify-center rounded-xl border border-lx-border bg-lx-subtle text-lx-faint ${
        compact ? 'h-9 w-9' : 'h-11 w-11'
      }`}
    >
      <Icon className={compact ? 'h-4 w-4' : 'h-5 w-5'} strokeWidth={1.65} />
    </div>
    <p className={`font-medium text-lx-ink-2 ${compact ? 'text-[12px]' : 'text-[13px]'}`}>{title}</p>
    {hint && (
      <p className={`mt-1 max-w-[260px] leading-relaxed text-lx-muted ${compact ? 'text-[11px]' : 'text-[12px]'}`}>
        {hint}
      </p>
    )}
    {action && <div className="mt-3">{action}</div>}
  </div>
);

/** Hairline confidence gauge for grounded answers */
export const LxConfidenceBar: React.FC<{ confidence?: number }> = ({ confidence }) => {
  if (typeof confidence !== 'number' || Number.isNaN(confidence) || confidence <= 0) return null;
  const pct = Math.max(12, Math.min(99, Math.round(confidence * 100)));
  const tone =
    pct >= 75
      ? 'bg-lx-positive-ink'
      : pct >= 50
        ? 'bg-lx-accent'
        : 'bg-lx-warn-ink';
  return (
    <span
      className="chip-nowrap inline-flex items-center gap-1.5 text-[11px] font-medium tabular-nums-safe text-lx-muted"
      title={`원문 근거 적합도 ${pct}%`}
    >
      <span className="h-1.5 w-10 overflow-hidden rounded-full bg-lx-pill">
        <span className={`block h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
      </span>
      <span>적합도 {pct}%</span>
    </span>
  );
};
