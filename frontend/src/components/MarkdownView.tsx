import React, { memo, useMemo } from 'react';

interface Props {
  content: string;
  size?: 'default' | 'compact';
}

const INLINE_REGEX = /(\*\*[^*]+\*\*|`[^`]+`)/g;

function renderInline(text: string): React.ReactNode[] {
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
        <strong key={key++} className="font-semibold text-[#191919]">
          {token.slice(2, -2)}
        </strong>
      );
    } else if (token.startsWith('`') && token.endsWith('`')) {
      parts.push(
        <code key={key++} className="rounded-md bg-[#f7f6f3] px-1.5 py-0.5 text-[0.86em] text-[#191919]">
          {token.slice(1, -1)}
        </code>
      );
    }
    last = m.index + token.length;
  }
  if (last < text.length) {
    parts.push(text.slice(last));
  }
  return parts;
}

const MarkdownBlock = memo<{ chunk: string; compact: boolean }>(({ chunk, compact }) => {
  const nodes = useMemo(() => {
    const lines = chunk.split('\n');
    const out: React.ReactNode[] = [];
    let i = 0;
    let k = 0;

    const pCls = compact
      ? 'my-1 text-[12.5px] leading-[1.62] text-[#27272a]'
      : 'my-1.5 text-[14.5px] leading-[1.78] text-[#27272a]';
    const ulCls = compact
      ? 'my-1.5 list-disc space-y-1 pl-5 text-[12.5px] leading-[1.62] text-[#27272a]'
      : 'my-2 list-disc space-y-1.5 pl-5 text-[14.5px] leading-[1.76] text-[#27272a]';
    const olCls = compact
      ? 'my-1.5 space-y-1 text-[12.5px] leading-[1.62] text-[#27272a]'
      : 'my-2 space-y-1.5 text-[14.5px] leading-[1.76] text-[#27272a]';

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
            className="my-3 overflow-x-auto rounded-lg border border-black/[0.08] bg-[#f7f6f3] px-3.5 py-3 font-mono text-[12px] leading-[1.6] text-[#191919]"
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
          <div key={k++} className="my-3 overflow-x-auto rounded-xl border border-black/[0.08]">
            <table className={`w-full border-collapse text-left ${compact ? 'text-[11.5px]' : 'text-xs sm:text-[13.5px]'}`}>
              <thead className="bg-[#f7f6f3] text-[#191919]">
                <tr>
                  {headerCells.map((h, idx) => (
                    <th key={idx} className="align-top border-b border-black/[0.08] px-3 py-2 font-semibold leading-relaxed">
                      {renderInline(h)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-black/[0.05] bg-white tabular-nums-safe">
                {bodyRows.map((row, rIdx) => (
                  <tr key={rIdx} className="transition hover:bg-[#fafaf9]">
                    {row.map((cell, cIdx) => (
                      <td key={cIdx} className="align-top px-3 py-2 leading-relaxed text-[#37352f]">
                        {renderInline(cell)}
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
        out.push(
          <h3
            key={k++}
            className={
              compact
                ? 'mt-3 mb-1 text-[12.5px] font-semibold tracking-tight text-[#191919]'
                : 'mt-5 mb-1.5 text-[14px] font-semibold tracking-tight text-[#191919]'
            }
          >
            {renderInline(line.slice(4))}
          </h3>
        );
        i++;
        continue;
      }
      if (line.startsWith('## ')) {
        out.push(
          <h2
            key={k++}
            className={
              compact
                ? 'mt-3.5 mb-1.5 border-b border-black/[0.07] pb-1 text-[13.5px] font-semibold tracking-tight text-[#191919]'
                : 'mt-5 mb-2 border-b border-black/[0.07] pb-1.5 text-[15.5px] font-semibold tracking-tight text-[#191919]'
            }
          >
            {renderInline(line.slice(3))}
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
                ? 'mt-2.5 mb-1.5 text-[14.5px] font-bold tracking-tight text-[#191919]'
                : 'mt-4 mb-2 text-[17px] font-bold tracking-tight text-[#191919]'
            }
          >
            {renderInline(line.slice(2))}
          </h1>
        );
        i++;
        continue;
      }

      if (/^(-{3,}|\*{3,})$/.test(line)) {
        out.push(<hr key={k++} className={compact ? 'my-2.5 border-black/[0.07]' : 'my-4 border-black/[0.07]'} />);
        i++;
        continue;
      }

      if (line.startsWith('> ')) {
        const qLines: string[] = [];
        while (i < lines.length && lines[i].trim().startsWith('> ')) {
          qLines.push(lines[i].trim().slice(2));
          i++;
        }
        out.push(
          <blockquote
            key={k++}
            className="my-2.5 rounded-r-lg border-l-2 border-[#0f4c81] bg-[#f7f7f5] px-3.5 py-2 text-[0.94em] text-[#3f3f46]"
          >
            {qLines.map((ql, idx) => (
              <p key={idx} className="leading-relaxed">
                {renderInline(ql)}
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
              <li key={idx}>{renderInline(it)}</li>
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
                <span className="tabular-nums-safe font-medium text-[#52525b]">{it.marker}</span>
                <span>{renderInline(it.body)}</span>
              </div>
            ))}
          </div>
        );
        continue;
      }

      out.push(
        <p key={k++} className={pCls}>
          {renderInline(line)}
        </p>
      );
      i++;
    }
    return out;
  }, [chunk, compact]);

  return <>{nodes}</>;
});
MarkdownBlock.displayName = 'MarkdownBlock';

/**
 * Splits completed blocks separated by blank lines so streaming deltas only re-parse
 * the trailing in-progress block (O(1) per frame instead of O(N^2)).
 */
export const MarkdownView: React.FC<Props> = memo(({ content, size = 'default' }) => {
  const compact = size === 'compact';
  const chunks = useMemo(() => {
    const normalized = content.replace(/\r\n/g, '\n');
    // Keep fenced code blocks intact when splitting on blank lines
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
        <MarkdownBlock key={idx} chunk={ch} compact={compact} />
      ))}
    </div>
  );
});
MarkdownView.displayName = 'MarkdownView';
