import React, { useEffect, useState } from 'react';
import { ArrowUpRight, Check, Download, ShieldCheck } from 'lucide-react';
import type { StudioArtifactDetail } from '../../types';

interface Props {
  artifact: StudioArtifactDetail;
  onOpenViewer: (docId: string, pageNo: number, highlightText?: string) => void;
  onDownloadPdf: () => void;
}

export const GovernanceBriefViewer: React.FC<Props> = ({
  artifact,
  onOpenViewer,
  onDownloadPdf,
}) => {
  const p = artifact.payload || {};
  const docNo = String(p.doc_no || 'LEXIA-BRIEF');
  const reportDate = String(p.report_date || p.prepared_at || '');
  const slots = Array.isArray(p.approval_slots)
    ? (p.approval_slots as string[])
    : ['기안', '검토', '당회서기', '당회장'];
  const execBox = (p.executive_box && typeof p.executive_box === 'object'
    ? p.executive_box
    : {}) as { purpose?: string; key_decision?: string; expected_impact?: string };
  const execSummary = String(p.executive_summary || '');
  const options = Array.isArray(p.options_comparison)
    ? (p.options_comparison as Array<{
        option: string;
        summary: string;
        pros: string;
        cons: string;
        recommended?: boolean;
      }>)
    : [];
  const audit = (p.hierarchy_audit && typeof p.hierarchy_audit === 'object'
    ? p.hierarchy_audit
    : null) as { status?: string; levels_checked?: string[]; note?: string } | null;
  const clauses = Array.isArray(p.basis_clauses)
    ? (p.basis_clauses as Array<Record<string, unknown>>)
    : [];
  const resolution = String(p.resolution_draft || '');
  const checklist = Array.isArray(p.risk_checklist) ? (p.risk_checklist as string[]) : [];
  const forms = Array.isArray(p.required_forms)
    ? (p.required_forms as Array<Record<string, unknown>>)
    : [];
  const bodies = Array.isArray(p.decision_bodies) ? (p.decision_bodies as string[]) : [];

  const [checked, setChecked] = useState<Record<number, boolean>>({});

  useEffect(() => {
    setChecked({});
  }, [artifact.id]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-lx-accent">
          <ShieldCheck className="h-4 w-4" />
          <span>공식 결재 보고 양식 (A4)</span>
        </span>
        <button
          type="button"
          onClick={onDownloadPdf}
          className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3 py-1.5 text-[12px] font-semibold text-lx-accent-ink hover:opacity-90"
        >
          <Download className="h-3.5 w-3.5" />
          <span>A4 PDF</span>
        </button>
      </div>

      {/* Authentic A4 Paper Sheet */}
      <article
        data-paper="a4"
        className="mx-auto max-w-[820px] space-y-6 rounded-2xl border border-lx-border bg-lx-surface p-6 shadow-[var(--lx-shadow-xs)] sm:p-8"
      >
        {/* Official Header + 결재란 */}
        <div className="flex flex-wrap items-start justify-between gap-4 border-b-2 border-lx-accent pb-4">
          <div className="min-w-0 flex-1">
            <div className="font-mono text-[11.5px] font-bold tracking-wider text-lx-accent">
              LEXIA · OFFICIAL GOVERNANCE BRIEF
            </div>
            <h2 className="mt-1 font-serif text-[20px] font-bold leading-snug text-lx-ink">
              {String(p.agenda_title || artifact.title)}
            </h2>
            <p className="mt-1.5 font-mono text-[11.5px] text-lx-muted">
              문서번호 {docNo} · 작성일 {reportDate}
              {bodies.length > 0 ? ` · 심의 ${bodies.join(', ')}` : ''}
            </p>
          </div>
          <div className="max-w-full overflow-x-auto">
          <table className="shrink-0 border-collapse text-center text-[11.5px]">
            <thead>
              <tr>
                <th
                  rowSpan={2}
                  className="w-7 border border-lx-border-strong bg-lx-rail px-1 font-bold text-lx-ink"
                >
                  결<br />재
                </th>
                {slots.map((s) => (
                  <th
                    key={s}
                    className="min-w-[54px] border border-lx-border-strong bg-lx-rail px-2 py-1 font-semibold text-lx-ink"
                  >
                    {s}
                  </th>
                ))}
              </tr>
              <tr>
                {slots.map((s) => (
                  <td
                    key={s}
                    className="h-10 border border-lx-border-strong bg-lx-surface"
                  />
                ))}
              </tr>
            </thead>
          </table>
          </div>
        </div>

        {/* Executive Summary Box */}
        {(execSummary || execBox.purpose || execBox.key_decision) && (
          <section className="space-y-1.5 rounded-xl border-l-4 border-lx-accent bg-lx-rail px-4 py-3.5 text-[13px] leading-relaxed text-lx-ink">
            {execSummary && <p className="font-semibold">{execSummary}</p>}
            {execBox.purpose && (
              <p className="text-lx-ink-2">
                <strong className="text-lx-ink">· 목적:</strong> {execBox.purpose}
              </p>
            )}
            {execBox.key_decision && (
              <p className="text-lx-ink-2">
                <strong className="text-lx-ink">· 핵심 의결:</strong> {execBox.key_decision}
              </p>
            )}
            {execBox.expected_impact && (
              <p className="text-lx-ink-2">
                <strong className="text-lx-ink">· 기대 효과:</strong> {execBox.expected_impact}
              </p>
            )}
          </section>
        )}

        {/* Options Comparison Matrix */}
        {options.length > 0 && (
          <section className="space-y-2">
            <h3 className="text-[13.5px] font-bold text-lx-accent">1. 대안 비교 검토</h3>
            <div className="overflow-x-auto rounded-xl border border-lx-border">
              <table className="w-full min-w-[540px] border-collapse text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-lx-border bg-lx-rail text-lx-ink">
                    <th className="px-3 py-2 font-bold">대안</th>
                    <th className="px-3 py-2 font-bold">내용</th>
                    <th className="px-3 py-2 font-bold">장점</th>
                    <th className="px-3 py-2 font-bold">유의</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-lx-border">
                  {options.map((o, oi) => (
                    <tr
                      key={oi}
                      className={o.recommended ? 'bg-lx-accent-soft/55' : 'bg-lx-surface'}
                    >
                      <td className="px-3 py-2.5 align-top font-bold text-lx-ink">
                        <div>{o.option}</div>
                        {o.recommended && (
                          <span className="mt-1 inline-block rounded bg-lx-accent px-1.5 py-0.5 text-[11.5px] font-semibold text-lx-accent-ink">
                            권고
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 align-top text-lx-ink-2">{o.summary}</td>
                      <td className="px-3 py-2.5 align-top text-lx-positive-ink">{o.pros}</td>
                      <td className="px-3 py-2.5 align-top text-lx-ink-2">{o.cons}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* Hierarchy Audit & Basis Clauses */}
        <section className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[13.5px] font-bold text-lx-accent">2. 상위 법규 근거 (위계순)</h3>
            {audit?.status && (
              <span className="rounded-full bg-lx-positive-bg px-2.5 py-0.5 text-[11.5px] font-semibold text-lx-positive-ink">
                {audit.status}
              </span>
            )}
          </div>
          <div className="space-y-2">
            {clauses.map((bc, bi) => (
              <div
                key={bi}
                className="rounded-xl border border-lx-border bg-lx-elevated px-3.5 py-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[12.5px] font-bold text-lx-ink">
                    [{String(bc.category || '규정')}] {String(bc.doc_title || '')} ·{' '}
                    {String(bc.heading || '')}
                  </span>
                  {Boolean(bc.doc_id) && (
                    <button
                      type="button"
                      onClick={() =>
                        onOpenViewer(
                          String(bc.doc_id || ''),
                          Number(bc.page_start || 1),
                          String(bc.heading || '')
                        )
                      }
                      className="lx-focus-ring inline-flex items-center gap-0.5 font-mono text-[11.5px] font-medium text-lx-accent hover:underline"
                    >
                      <span>p.{String(bc.page_start || 1)}</span>
                      <ArrowUpRight className="h-3 w-3" />
                    </button>
                  )}
                </div>
                <p className="mt-1 text-[12.5px] leading-relaxed text-lx-ink-2">
                  {String(bc.excerpt || '')}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Resolution Draft */}
        {resolution && (
          <section className="space-y-2">
            <h3 className="text-[13.5px] font-bold text-lx-accent">3. 의결 주문(안)</h3>
            <div className="rounded-xl border border-lx-accent bg-lx-accent-soft/45 px-4 py-3 text-[13px] font-semibold leading-relaxed text-lx-ink">
              {resolution}
            </div>
          </section>
        )}

        {/* Interactive Risk Checklist */}
        {checklist.length > 0 && (
          <section className="space-y-2">
            <h3 className="text-[13.5px] font-bold text-lx-accent">4. 사전 점검 체크리스트</h3>
            <ul className="space-y-1.5">
              {checklist.map((ck, ci) => {
                const done = Boolean(checked[ci]);
                return (
                  <li key={ci}>
                    <button
                      type="button"
                      role="checkbox"
                      aria-checked={done}
                      onClick={() => setChecked((prev) => ({ ...prev, [ci]: !prev[ci] }))}
                      className="lx-focus-ring flex w-full items-start gap-2.5 rounded-lg border border-lx-border bg-lx-elevated px-3 py-2 text-left text-[12.5px] transition hover:bg-lx-hover"
                    >
                      <span
                        className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                          done
                            ? 'border-lx-positive-ink bg-lx-positive-ink text-lx-surface'
                            : 'border-lx-border-strong bg-lx-surface'
                        }`}
                      >
                        {done && <Check className="h-3 w-3" />}
                      </span>
                      <span className={done ? 'text-lx-muted line-through' : 'text-lx-ink'}>
                        {ck}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {/* Required Forms */}
        {forms.length > 0 && (
          <section className="space-y-2 border-t border-lx-border pt-4">
            <h3 className="text-[13px] font-bold text-lx-ink">첨부 서식</h3>
            <div className="flex flex-wrap gap-2">
              {forms.map((f, fi) => (
                f.doc_id ? (
                  <button
                    key={fi}
                    type="button"
                    onClick={() =>
                      onOpenViewer(String(f.doc_id || ''), Number(f.page_start || 1), String(f.title || ''))
                    }
                    className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[12px] text-lx-ink hover:border-lx-accent-border hover:text-lx-accent"
                  >
                    <span>{String(f.title || '')}</span>
                    <span className="font-mono text-[11.5px] text-lx-muted">
                      p.{String(f.page_start || 1)}
                    </span>
                  </button>
                ) : (
                  <span
                    key={fi}
                    className="inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[12px] text-lx-ink"
                  >
                    <span>{String(f.title || '')}</span>
                  </span>
                )
              ))}
            </div>
          </section>
        )}
      </article>
    </div>
  );
};
