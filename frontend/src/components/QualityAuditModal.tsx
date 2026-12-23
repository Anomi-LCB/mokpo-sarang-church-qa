import React, { useEffect, useState } from 'react';
import { Check, CheckCircle2, AlertTriangle, Copy, X } from 'lucide-react';
import type { QualityAuditReport } from '../types';

const DOMAIN_LABELS: Record<string, string> = {
  de_ai_style: '탈-AI 문체',
  grounding_accuracy: '원문 근거 · 정확성',
  structure_completeness: '구조 · 완결성',
  editorial_visual_craft: '편집 · 시각 품격',
  format_standards: '형식별 전문 규격',
  recursive_quality_loop: '재귀 검증 루프',
};

const DOMAIN_ORDER = [
  'de_ai_style',
  'grounding_accuracy',
  'structure_completeness',
  'editorial_visual_craft',
  'format_standards',
  'recursive_quality_loop',
];

interface QualityAuditModalProps {
  title: string;
  report: QualityAuditReport;
  onClose: () => void;
}

export const QualityAuditModal: React.FC<QualityAuditModalProps> = ({
  title,
  report,
  onClose,
}) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const [copied, setCopied] = useState(false);

  const handleCopyIssues = () => {
    const lines = report.below_95.map((it) => `- ${it.label} (${it.score.toFixed(0)}점): ${it.advice}`);
    const text = `[${title} 품질 보완 체크리스트 (${report.overall_score.toFixed(1)}점)]\n${lines.join('\n')}`;
    navigator.clipboard?.writeText(text).catch(() => {});
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  const passed = report.passed_95;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="전문가 품질 점검 결과"
        className="modal-enter flex max-h-[88dvh] w-full max-w-xl flex-col overflow-hidden rounded-xl border border-[#e6e3dc] bg-white shadow-2xl dark:border-[#333330] dark:bg-[#1d1d22]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between border-b border-[#e6e3dc] bg-[#fafaf9] px-5 py-3.5 dark:border-[#333330] dark:bg-[#23232a]">
          <div className="min-w-0">
            <h3 className="truncate text-[14px] font-bold text-[#18181b] dark:text-[#f0f0ee]">
              {title} · {report.criteria_count}항목 품질 점검
            </h3>
            <p className="mt-0.5 text-[11.5px] text-[#71717a] dark:text-[#9b9a97]">
              {report.source_label
                ? report.source_label
                : '탈-AI 문체 · 근거 검증 · 편집 조판 · 형식 규격 종합 채점'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="닫기"
            className="rounded-md p-1.5 text-[#71717a] hover:bg-black/[0.06] dark:hover:bg-white/[0.08]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-5">
          {/* Overall Score Strip */}
          <div className="flex items-center justify-between gap-4 border-b border-[#e6e3dc] pb-4 dark:border-[#333330]">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#787774]">
                종합 전문가 평균
              </div>
              <div className="mt-0.5 flex items-baseline gap-1.5">
                <span className="tabular-nums-safe text-[34px] font-bold tracking-tight text-[#18181b] dark:text-[#f0f0ee]">
                  {report.overall_score.toFixed(1)}
                </span>
                <span className="text-[13px] font-medium text-[#787774]">/ 100</span>
              </div>
            </div>
            <div
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[12px] font-semibold ${
                passed
                  ? 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:ring-emerald-800/60'
                  : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:ring-amber-800/60'
              }`}
            >
              {passed ? (
                <CheckCircle2 className="h-3.5 w-3.5" />
              ) : (
                <AlertTriangle className="h-3.5 w-3.5" />
              )}
              <span>{passed ? '95점 전문가 기준 충족' : '보완 권장 항목 있음'}</span>
            </div>
          </div>

          {/* 6 Domain Breakdown */}
          <div className="space-y-2.5">
            <h4 className="text-[11.5px] font-semibold text-[#52525b] dark:text-[#bdbbb5]">
              영역별 점수 (각 9개 항목 평균)
            </h4>
            <div className="space-y-2">
              {DOMAIN_ORDER.filter((d) => d in report.domain_scores).map((dom) => {
                const sc = report.domain_scores[dom] ?? 0;
                const ok = sc >= 95;
                return (
                  <div key={dom} className="space-y-1">
                    <div className="flex items-center justify-between text-[12px]">
                      <span className="font-medium text-[#27272a] dark:text-[#e8e8e6]">
                        {DOMAIN_LABELS[dom] || dom}
                      </span>
                      <span
                        className={`tabular-nums-safe font-semibold ${
                          ok ? 'text-[#0f4c81] dark:text-[#7cb3e0]' : 'text-amber-700 dark:text-amber-300'
                        }`}
                      >
                        {sc.toFixed(1)}
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#efeee9] dark:bg-[#2c2c34]">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${
                          ok ? 'bg-[#0f4c81] dark:bg-[#7cb3e0]' : 'bg-amber-500'
                        }`}
                        style={{ width: `${Math.max(4, Math.min(100, sc))}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Actionable Weak Items */}
          <div className="space-y-2 border-t border-[#e6e3dc] pt-4 dark:border-[#333330]">
            <h4 className="text-[11.5px] font-semibold text-[#52525b] dark:text-[#bdbbb5]">
              95점 미만 진단 항목 ({report.below_95.length}건)
            </h4>
            {report.below_95.length === 0 ? (
              <div className="rounded-lg border border-emerald-200/70 bg-emerald-50/60 px-3.5 py-2.5 text-[12px] text-emerald-900 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-200">
                모든 {report.criteria_count}개 항목이 95점 이상입니다. 출판·배포 기준을 충족했습니다.
              </div>
            ) : (
              <div className="divide-y divide-[#eceae4] rounded-lg border border-[#eceae4] dark:divide-[#333330] dark:border-[#333330]">
                {report.below_95.map((item) => (
                  <div key={item.id} className="px-3.5 py-2.5">
                    <div className="flex items-center justify-between gap-2 text-[12px]">
                      <span className="font-semibold text-[#18181b] dark:text-[#f0f0ee]">
                        {item.label}
                      </span>
                      <span className="tabular-nums-safe font-semibold text-amber-700 dark:text-amber-300">
                        {item.score.toFixed(0)}점
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11.5px] leading-relaxed text-[#6b6a66] dark:text-[#a1a1aa]">
                      {item.advice}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
        {/* Sticky Footer */}
        <div className="flex shrink-0 items-center justify-between gap-2 border-t border-[#e6e3dc] bg-[#fafaf9] px-5 py-3 dark:border-[#333330] dark:bg-[#23232a]">
          {report.below_95.length > 0 ? (
            <button
              type="button"
              onClick={handleCopyIssues}
              className="chip-nowrap inline-flex items-center gap-1.5 rounded-lg border border-black/[0.1] bg-white px-3 py-1.5 text-[12px] font-medium text-[#18181b] hover:bg-[#f7f7f5]"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
              <span>{copied ? '복사됨' : `보완 항목 복사 (${report.below_95.length})`}</span>
            </button>
          ) : (
            <span className="text-[11.5px] text-[#6b6a66]">모든 품질 기준 통과</span>
          )}
          <button
            type="button"
            onClick={onClose}
            className="chip-nowrap rounded-lg bg-[#18181b] px-4 py-1.5 text-[12px] font-semibold text-white hover:bg-black"
          >
            닫기
          </button>
        </div>
      </div>
    </div>
  );
};
