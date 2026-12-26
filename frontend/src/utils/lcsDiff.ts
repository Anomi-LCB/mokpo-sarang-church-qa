export type DiffOpKind = 'equal' | 'delete' | 'insert';

export interface DiffTokenOp {
  kind: DiffOpKind;
  text: string;
}

export interface DiffLineOp {
  kind: DiffOpKind;
  leftLine: string;
  rightLine: string;
}

/**
 * Compute Longest Common Subsequence (LCS) edit script over arbitrary string arrays.
 * Falls back to a compact Myers-like greedy window when inputs are extremely large (>1200 tokens)
 * so UI diffing stays instantaneous on any manuscript or regulation.
 */
function lcsEditScript(a: string[], b: string[], eq?: (x: string, y: string) => boolean): Array<{ kind: DiffOpKind; aIdx: number; bIdx: number }> {
  const same = eq || ((x: string, y: string) => x === y);
  const n = a.length;
  const m = b.length;

  // Trim common prefix and suffix first for O(1) on mostly unchanged clauses
  let prefix = 0;
  while (prefix < n && prefix < m && same(a[prefix], b[prefix])) {
    prefix++;
  }
  let suffix = 0;
  while (suffix < n - prefix && suffix < m - prefix && same(a[n - 1 - suffix], b[m - 1 - suffix])) {
    suffix++;
  }

  const out: Array<{ kind: DiffOpKind; aIdx: number; bIdx: number }> = [];
  for (let i = 0; i < prefix; i++) {
    out.push({ kind: 'equal', aIdx: i, bIdx: i });
  }

  const midN = n - prefix - suffix;
  const midM = m - prefix - suffix;

  if (midN === 0 && midM === 0) {
    // identical
  } else if (midN === 0) {
    for (let j = 0; j < midM; j++) out.push({ kind: 'insert', aIdx: -1, bIdx: prefix + j });
  } else if (midM === 0) {
    for (let i = 0; i < midN; i++) out.push({ kind: 'delete', aIdx: prefix + i, bIdx: -1 });
  } else if (midN * midM <= 360000) {
    // Exact DP LCS table
    const stride = midM + 1;
    const dp = new Int32Array((midN + 1) * stride);
    for (let i = midN - 1; i >= 0; i--) {
      const rowOff = i * stride;
      const nextOff = (i + 1) * stride;
      for (let j = midM - 1; j >= 0; j--) {
        if (same(a[prefix + i], b[prefix + j])) {
          dp[rowOff + j] = dp[nextOff + j + 1] + 1;
        } else {
          const down = dp[nextOff + j];
          const right = dp[rowOff + j + 1];
          dp[rowOff + j] = down >= right ? down : right;
        }
      }
    }
    let i = 0;
    let j = 0;
    while (i < midN && j < midM) {
      if (same(a[prefix + i], b[prefix + j])) {
        out.push({ kind: 'equal', aIdx: prefix + i, bIdx: prefix + j });
        i++;
        j++;
      } else if (dp[(i + 1) * stride + j] >= dp[i * stride + j + 1]) {
        out.push({ kind: 'delete', aIdx: prefix + i, bIdx: -1 });
        i++;
      } else {
        out.push({ kind: 'insert', aIdx: -1, bIdx: prefix + j });
        j++;
      }
    }
    while (i < midN) {
      out.push({ kind: 'delete', aIdx: prefix + i, bIdx: -1 });
      i++;
    }
    while (j < midM) {
      out.push({ kind: 'insert', aIdx: -1, bIdx: prefix + j });
      j++;
    }
  } else {
    // Linear-lookahead fallback for massive documents
    let i = 0;
    let j = 0;
    while (i < midN && j < midM) {
      if (same(a[prefix + i], b[prefix + j])) {
        out.push({ kind: 'equal', aIdx: prefix + i, bIdx: prefix + j });
        i++;
        j++;
        continue;
      }
      let matched = false;
      for (let d = 1; d <= 24 && !matched; d++) {
        if (j + d < midM && same(a[prefix + i], b[prefix + j + d])) {
          for (let k = 0; k < d; k++) out.push({ kind: 'insert', aIdx: -1, bIdx: prefix + j + k });
          j += d;
          matched = true;
        } else if (i + d < midN && same(a[prefix + i + d], b[prefix + j])) {
          for (let k = 0; k < d; k++) out.push({ kind: 'delete', aIdx: prefix + i + k, bIdx: -1 });
          i += d;
          matched = true;
        }
      }
      if (!matched) {
        out.push({ kind: 'delete', aIdx: prefix + i, bIdx: -1 });
        out.push({ kind: 'insert', aIdx: -1, bIdx: prefix + j });
        i++;
        j++;
      }
    }
    while (i < midN) {
      out.push({ kind: 'delete', aIdx: prefix + i, bIdx: -1 });
      i++;
    }
    while (j < midM) {
      out.push({ kind: 'insert', aIdx: -1, bIdx: prefix + j });
      j++;
    }
  }

  for (let s = suffix; s > 0; s--) {
    out.push({ kind: 'equal', aIdx: n - s, bIdx: m - s });
  }
  return out;
}

/**
 * Token-level LCS diff preserving whitespace, order, repeated words, and numeric changes.
 */
export function diffTokensLcs(beforeText: string, afterText: string): {
  beforeTokens: DiffTokenOp[];
  afterTokens: DiffTokenOp[];
} {
  const bToks = (beforeText || '').split(/(\s+)/).filter((t) => t.length > 0);
  const aToks = (afterText || '').split(/(\s+)/).filter((t) => t.length > 0);
  const ops = lcsEditScript(bToks, aToks);

  const beforeTokens: DiffTokenOp[] = [];
  const afterTokens: DiffTokenOp[] = [];

  for (const op of ops) {
    if (op.kind === 'equal') {
      const text = bToks[op.aIdx];
      beforeTokens.push({ kind: 'equal', text });
      afterTokens.push({ kind: 'equal', text: aToks[op.bIdx] ?? text });
    } else if (op.kind === 'delete') {
      const text = bToks[op.aIdx];
      beforeTokens.push({ kind: text.trim() ? 'delete' : 'equal', text });
    } else {
      const text = aToks[op.bIdx];
      afterTokens.push({ kind: text.trim() ? 'insert' : 'equal', text });
    }
  }
  return { beforeTokens, afterTokens };
}

/**
 * Line-level LCS diff preserving duplicate lines, moved clauses, and ordering.
 */
export function diffLinesLcs(leftText: string, rightText: string): {
  left: Array<{ text: string; kind: 'same' | 'changed' }>;
  right: Array<{ text: string; kind: 'same' | 'changed' }>;
  ops: DiffLineOp[];
} {
  const lLines = (leftText || '')
    .split('\n')
    .map((s) => s.trimEnd())
    .filter((s, idx, arr) => s.length > 0 || (idx > 0 && arr[idx - 1].length > 0));
  const rLines = (rightText || '')
    .split('\n')
    .map((s) => s.trimEnd())
    .filter((s, idx, arr) => s.length > 0 || (idx > 0 && arr[idx - 1].length > 0));

  const norm = (s: string) => s.replace(/\s+/g, ' ').trim();
  const script = lcsEditScript(lLines, rLines, (x, y) => norm(x) === norm(y));

  const left: Array<{ text: string; kind: 'same' | 'changed' }> = [];
  const right: Array<{ text: string; kind: 'same' | 'changed' }> = [];
  const ops: DiffLineOp[] = [];

  for (const op of script) {
    if (op.kind === 'equal') {
      const lTxt = lLines[op.aIdx];
      const rTxt = rLines[op.bIdx];
      left.push({ text: lTxt, kind: 'same' });
      right.push({ text: rTxt, kind: 'same' });
      ops.push({ kind: 'equal', leftLine: lTxt, rightLine: rTxt });
    } else if (op.kind === 'delete') {
      const lTxt = lLines[op.aIdx];
      left.push({ text: lTxt, kind: norm(lTxt) ? 'changed' : 'same' });
      ops.push({ kind: 'delete', leftLine: lTxt, rightLine: '' });
    } else {
      const rTxt = rLines[op.bIdx];
      right.push({ text: rTxt, kind: norm(rTxt) ? 'changed' : 'same' });
      ops.push({ kind: 'insert', leftLine: '', rightLine: rTxt });
    }
  }

  return { left, right, ops };
}
