import React, { memo, useMemo } from 'react';
import { EpistemicBadge } from './ui/LxPrimitives';

interface Props {
  content: string;
  size?: 'default' | 'compact';
  onCitationClick?: (citeIndex: number) => void;
}

const INLINE_REGEX = /(\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`]+`|\[\d{1,2}\])/g;

function renderInline(text: string, onCitationClick?: (citeIndex: number) => void): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  INLINE_REGEX.lastIndex = 0;
  let last = 0;
  let m: RegExpExecArray | null;
  let key = 0;
  while ((m = INLINE_REGEX.exec(text)) !== null) {
    if (m.index > last) {
      parts.push(text.slice(last, m.index));
    }
    const token = m[0];
    if (token.startsWith('**') && token.endsWith('**')) {
      parts.push(
        <strong key={key++} className="font-semibold text-lx-ink">
          {token.slice(2, -2)}
        </strong>
      );
    } else if (token.startsWith('*') && token.endsWith('*') && token.length > 2) {
      parts.push(
        <em key={key++} className="italic text-lx-ink-2">
          {token.slice(1, -1)}
        </em>
      );
    } else if (token.startsWith('`') && token.endsWith('`')) {
      parts.push(
        <code
          key={key++}
          className="rounded-[5px] border border-lx-border bg-lx-pill px-1.5 py-[1px] font-mono text-[0.84em] text-lx-ink"
        >
          {token.slice(1, -1)}
        </code>
      );
    } else if (/^\[\d{1,2}\]$/.test(token)) {
      const idxNum = parseInt(token.slice(1, -1), 10);
      if (onCitationClick) {
        parts.push(
          <button
            key={key++}
            type="button"
            onClick={() => onCitationClick(idxNum)}
            aria-label={`근거 ${idxNum}번 원문 보기`}
            title={`근거 ${idxNum}번 원문 페이지 열기`}
            className="lx-focus-ring mx-0.5 inline-flex -translate-y-[1px] items-center justify-center rounded bg-lx-accent-soft px-1.5 py-[1px] font-mono text-[11.5px] font-bold text-lx-accent ring-1 ring-lx-accent-border transition hover:bg-lx-accent hover:text-lx-accent-ink"
          >
            {idxNum}
          </button>
        );
      } else {
        parts.push(
          <sup
            key={key++}
            className="mx-0.5 rounded bg-lx-accent-soft px-1 py-[1px] font-mono text-[11.5px] font-semibold text-lx-accent"
          >
            {idxNum}
          </sup>
        );
      }
    }
    last = m.index + token.length;
  }
  if (last < text.length) {
    parts.push(text.slice(last));
  }
  return parts;
}

function detectEpistemicAxis(headingText: string): 'strict' | 'practical' | 'advisory' | null {
  const t = headingText.trim();
  if (/원문\s*엄격|원문\s*근거|성경\s*본문|헌법\s*원문|조문\s*원문/.test(t)) return 'strict';
  if (/실무\s*정리|실무\s*적용|처리\s*절차|핵심\s*결론/.test(t)) return 'practical';
  if (/적용[·・\s]*제안|참고\s*제언|보완\s*제안|개정\s*제안/.test(t)) return 'advisory';
  return null;
}

const MarkdownBlock = memo<{
  chunk: string;
  compact: boolean;
  onCitationClick?: (citeIndex: number) => void;
}>(({ chunk, compact, onCitationClick }) => {
  const nodes = useMemo(() => {
    const lines = chunk.split('\n');
    const out: React.ReactNode[] = [];
    let i = 0;
    let k = 0;

    const pCls = compact
      ? 'my-1 text-[12.5px] leading-[1.64] text-lx-ink-2'
      : 'my-2 text-[14.5px] leading-[1.80] text-lx-ink-2';
    const ulCls = compact
      ? 'my-1.5 list-disc space-y-1 pl-5 text-[12.5px] leading-[1.64] text-lx-ink-2'
      : 'my-2.5 list-disc space-y-1.5 pl-5 text-[14.5px] leading-[1.78] text-lx-ink-2';
    const olCls = compact
      ? 'my-1.5 space-y-1 text-[12.5px] leading-[1.64] text-lx-ink-2'
      : 'my-2.5 space-y-1.5 text-[14.5px] leading-[1.78] text-lx-ink-2';

    while (i < lines.length) {
      const line = lines[i].trim();
      if (!line) {
        i++;
        continue;
      }

      if (line.startsWith('```')) {
        const codeLines: string[] = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith('```')) {
          codeLines.push(lines[i]);
          i++;
        }
        i++;
        out.push(
          <pre
            key={k++}
            className="my-3 overflow-x-auto rounded-lg border border-lx-border bg-lx-rail px-3.5 py-3 font-mono text-[12px] leading-[1.62] text-lx-ink"
          >
            <code>{codeLines.join('\n')}</code>
          </pre>
        );
        continue;
      }

      if (line.includes('|') && i + 1 < lines.length && /^\|?[\s:-]+\|[\s|:-]+$/.test(lines[i + 1].trim())) {
        const headerCells = line.replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
        i += 2;
        const bodyRows: string[][] = [];
        while (i < lines.length && lines[i].trim().includes('|')) {
          const rowCells = lines[i].trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
          bodyRows.push(rowCells);
          i++;
        }
        out.push(
          <div key={k++} className="my-3.5 overflow-x-auto rounded-xl border border-lx-border">
            <table className={`w-full border-collapse text-left ${compact ? 'text-[11.5px]' : 'text-xs sm:text-[13.5px]'}`}>
              <thead className="bg-lx-rail text-lx-ink">
                <tr>
                  {headerCells.map((h, idx) => (
                    <th key={idx} className="align-top border-b border-lx-border px-3.5 py-2.5 font-semibold leading-relaxed">
                      {renderInline(h, onCitationClick)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-lx-border bg-lx-surface tabular-nums-safe">
                {bodyRows.map((row, rIdx) => (
                  <tr key={rIdx} className="transition hover:bg-lx-hover">
                    {row.map((cell, cIdx) => (
                      <td key={cIdx} className="align-top px-3.5 py-2.5 leading-relaxed text-lx-ink-2">
                        {renderInline(cell, onCitationClick)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
        continue;
      }

      if (line.startsWith('### ')) {
        const text = line.slice(4);
        const axis = detectEpistemicAxis(text);
        out.push(
          <h3
            key={k++}
            className={`flex flex-wrap items-center gap-2 ${
              compact
                ? 'mt-3 mb-1 text-[13px] font-semibold tracking-[-0.015em] text-lx-ink'
                : 'mt-5 mb-1.5 text-[15px] font-semibold tracking-[-0.015em] text-lx-ink'
            }`}
          >
            {axis && <EpistemicBadge axis={axis} />}
            <span>{renderInline(text, onCitationClick)}</span>
          </h3>
        );
        i++;
        continue;
      }
      if (line.startsWith('## ')) {
        const text = line.slice(3);
        const axis = detectEpistemicAxis(text);
        out.push(
          <h2
            key={k++}
            className={`flex flex-wrap items-center gap-2 ${
              compact
                ? 'mt-4 mb-1.5 border-b border-lx-border pb-1 text-[14px] font-semibold tracking-[-0.02em] text-lx-ink'
                : 'mt-6 mb-2.5 border-b border-lx-border pb-1.5 text-[16.5px] font-semibold tracking-[-0.02em] text-lx-ink'
            }`}
          >
            {axis && <EpistemicBadge axis={axis} />}
            <span>{renderInline(text, onCitationClick)}</span>
          </h2>
        );
        i++;
        continue;
      }
      if (line.startsWith('# ')) {
        out.push(
          <h1
            key={k++}
            className={
              compact
                ? 'mt-3 mb-1.5 text-[15.5px] font-bold tracking-[-0.022em] text-lx-ink'
                : 'mt-5 mb-2.5 text-[20px] font-bold tracking-[-0.024em] text-lx-ink'
            }
          >
            {renderInline(line.slice(2), onCitationClick)}
          </h1>
        );
        i++;
        continue;
      }

      if (/^(-{3,}|\*{3,})$/.test(line)) {
        out.push(<hr key={k++} className={compact ? 'my-3 border-lx-border' : 'my-5 border-lx-border'} />);
        i++;
        continue;
      }

      if (/^>\s?/.test(line)) {
        const qLines: string[] = [];
        while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
          qLines.push(lines[i].trim().replace(/^>\s?/, ''));
          i++;
        }
        const firstLine = qLines[0] || '';
        const axis = detectEpistemicAxis(firstLine);
        const rubricCls =
          axis === 'strict'
            ? 'lx-rubric-strict'
            : axis === 'advisory'
              ? 'lx-rubric-advisory'
              : 'lx-rubric-practical';
        out.push(
          <blockquote
            key={k++}
            className={`${rubricCls} my-3 px-4 py-2.5 text-[0.95em] text-lx-ink-2`}
          >
            {qLines.map((ql, idx) => (
              <p key={idx} className="leading-[1.78]">
                {renderInline(ql, onCitationClick)}
              </p>
            ))}
          </blockquote>
        );
        continue;
      }

      if (/^[-*•]\s+/.test(line)) {
        const items: string[] = [];
        while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^[-*•]\s+/, ''));
          i++;
        }
        out.push(
          <ul key={k++} className={ulCls}>
            {items.map((it, idx) => (
              <li key={idx}>{renderInline(it, onCitationClick)}</li>
            ))}
          </ul>
        );
        continue;
      }

      if (/^(\d+\.|[①-⑮]|\d+\))\s+/.test(line)) {
        const items: Array<{ marker: string; body: string }> = [];
        while (i < lines.length) {
          const cur = lines[i].trim();
          const m = cur.match(/^(\d+\.|[①-⑮]|\d+\))\s+(.*)$/);
          if (!m) break;
          items.push({ marker: m[1], body: m[2] });
          i++;
        }
        out.push(
          <div key={k++} className={olCls}>
            {items.map((it, idx) => (
              <div key={idx} className="grid grid-cols-[auto_1fr] gap-x-1.5 pl-0.5">
                <span className="tabular-nums-safe font-medium text-lx-muted">{it.marker}</span>
                <span>{renderInline(it.body, onCitationClick)}</span>
              </div>
            ))}
          </div>
        );
        continue;
      }

      out.push(
        <p key={k++} className={pCls}>
          {renderInline(line, onCitationClick)}
        </p>
      );
      i++;
    }
    return out;
  }, [chunk, compact, onCitationClick]);

  return <>{nodes}</>;
});
MarkdownBlock.displayName = 'MarkdownBlock';

/**
 * Splits completed blocks separated by blank lines so streaming deltas only re-parse
 * the trailing in-progress block (O(1) per frame instead of O(N^2)).
 */
export const MarkdownView: React.FC<Props> = memo(({ content, size = 'default', onCitationClick }) => {
  const compact = size === 'compact';
  const chunks = useMemo(() => {
    const normalized = String(content ?? '').replace(/\r\n/g, '\n');
    const result: string[] = [];
    const lines = normalized.split('\n');
    let buf: string[] = [];
    let inFence = false;
    for (const ln of lines) {
      if (ln.trim().startsWith('```')) {
        inFence = !inFence;
      }
      if (!inFence && ln.trim() === '') {
        if (buf.length > 0) {
          result.push(buf.join('\n'));
          buf = [];
        }
      } else {
        buf.push(ln);
      }
    }
    if (buf.length > 0) result.push(buf.join('\n'));
    return result;
  }, [content]);

  return (
    <div className="min-w-0 space-y-0.5">
      {chunks.map((ch, idx) => (
        <MarkdownBlock key={idx} chunk={ch} compact={compact} onCitationClick={onCitationClick} />
      ))}
    </div>
  );
});
MarkdownView.displayName = 'MarkdownView';
