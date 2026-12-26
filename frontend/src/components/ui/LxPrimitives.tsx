import React, { useEffect, useState } from 'react';
import { BookOpen } from 'lucide-react';

/**
 * Global polite live-region announcer for screen readers & keyboard users.
 */
export function announceLive(message: string): void {
  if (typeof window === 'undefined' || !message) return;
  window.dispatchEvent(new CustomEvent('lexia:announce', { detail: message }));
}

export const LxLiveRegion: React.FC = () => {
  const [text, setText] = useState('');

  useEffect(() => {
    let timer: number | null = null;
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<string>).detail;
      if (!detail) return;
      setText('');
      window.setTimeout(() => setText(String(detail)), 20);
      if (timer !== null) window.clearTimeout(timer);
      timer = window.setTimeout(() => setText(''), 5000);
    };
    window.addEventListener('lexia:announce', handler);
    return () => {
      window.removeEventListener('lexia:announce', handler);
      if (timer !== null) window.clearTimeout(timer);
    };
  }, []);

  return (
    <div
      role="status"
      aria-live="polite"
      aria-atomic="true"
      className="sr-only"
    >
      {text}
    </div>
  );
};

/**
 * Epistemic 3-Axis Rubrication Badge ('원문 엄격' | '실무 정리' | '적용·제안')
 */
export const EpistemicBadge: React.FC<{ axis: 'strict' | 'practical' | 'advisory' }> = ({ axis }) => {
  if (axis === 'strict') {
    return (
      <span className="chip-nowrap inline-flex items-center gap-1 rounded border border-lx-scripture-rule/40 bg-lx-scripture-bg px-2 py-0.5 text-[11.5px] font-semibold text-lx-scripture-ink tabular-nums-safe">
        원문 엄격
      </span>
    );
  }
  if (axis === 'practical') {
    return (
      <span className="chip-nowrap inline-flex items-center gap-1 rounded border border-lx-accent-border bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
        실무 정리
      </span>
    );
  }
  return (
    <span className="chip-nowrap inline-flex items-center gap-1 rounded border border-dashed border-lx-border-strong bg-lx-subtle px-2 py-0.5 font-mono text-[11.5px] font-medium text-lx-muted">
      적용·제안
    </span>
  );
};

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
    if (prev.startsWith('|') || prev.startsWith('#')) {
      out.push(cur);
      continue;
    }
    const prevEndsSentence =
      /[.?!:」』)\]"'다요음함임]\s*$/.test(prev) && !/[가-힣A-Za-z0-9][다요]$/.test(prev)
        ? true
        : /[.?!。]\s*$/.test(prev);
    if (prevEndsSentence || prev.endsWith('다.') || prev.endsWith('함.') || prev.endsWith('임.')) {
      out.push(cur);
      continue;
    }
    const lastChar = prev.slice(-1);
    const firstChar = cur.slice(0, 1);
    const isShortWrapTail =
      /^[가-힣]{1,2}[)）,.]?(\s|$)/.test(cur) &&
      /[가-힣]$/.test(lastChar) &&
      !/[을를이가은는에의로과와도만]\s*$/.test(prev);
    if (isShortWrapTail || /^[)）,.\]]/.test(firstChar)) {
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
export const LxSkeleton: React.FC<{ className?: string; lines?: number }> = ({
  className = 'h-4 w-full',
  lines = 1,
}) => {
  if (lines <= 1) {
    return <div aria-hidden="true" className={`lx-skeleton ${className}`} />;
  }
  const widths = ['w-full', 'w-11/12', 'w-4/5', 'w-5/6', 'w-2/3', 'w-3/4'];
  return (
    <div aria-hidden="true" className="space-y-2.5">
      {Array.from({ length: lines }).map((_, idx) => (
        <div
          key={idx}
          className={`lx-skeleton h-3.5 ${widths[idx % widths.length]} ${idx === 0 ? className : ''}`}
        />
      ))}
    </div>
  );
};

/** Crisp monochrome editorial empty state with optional action */
export const LxEmptyState: React.FC<{
  icon?: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  graphic?: React.ReactNode;
  title: string;
  hint?: string;
  action?: React.ReactNode;
  compact?: boolean;
}> = ({ icon: Icon = BookOpen, graphic, title, hint, action, compact = false }) => (
  <div
    className={`flex flex-col items-center justify-center text-center ${
      compact ? 'px-3 py-6' : 'px-6 py-10'
    }`}
  >
    {graphic ? (
      <div className="mb-2.5 text-lx-muted">{graphic}</div>
    ) : (
      <div
        className={`mb-2.5 flex items-center justify-center rounded-xl border border-lx-border bg-lx-subtle text-lx-faint ${
          compact ? 'h-9 w-9' : 'h-11 w-11'
        }`}
      >
        <Icon className={compact ? 'h-4 w-4' : 'h-5 w-5'} strokeWidth={1.65} />
      </div>
    )}
    <p className={`font-medium text-lx-ink-2 ${compact ? 'text-[12.5px]' : 'text-[13.5px]'}`}>{title}</p>
    {hint && (
      <p className={`mt-1 max-w-[260px] leading-relaxed text-lx-muted ${compact ? 'text-[11.5px]' : 'text-[12.5px]'}`}>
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
      className="chip-nowrap inline-flex items-center gap-1.5 text-[11.5px] font-medium tabular-nums-safe text-lx-muted"
      title={`원문 근거 적합도 ${pct}%`}
    >
      <span className="h-1.5 w-10 overflow-hidden rounded-full bg-lx-pill">
        <span className={`block h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
      </span>
      <span>적합도 {pct}%</span>
    </span>
  );
};
