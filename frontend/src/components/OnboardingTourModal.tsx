import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  FolderKanban,
  GraduationCap,
  Keyboard,
  MessageSquareText,
  X,
} from 'lucide-react';

export const ONBOARDING_STORAGE_KEY = 'lexia_onboarding_v20_done';

export type WorkspaceKey = 'qa' | 'std' | 'lecture';

interface Props {
  open: boolean;
  onClose: () => void;
  onNavigateWorkspace: (ws: WorkspaceKey) => void;
}

interface SlideDef {
  id: string;
  badge: string;
  title: string;
  subtitle: string;
  bullets: string[];
  accentWs?: WorkspaceKey;
}

const SLIDES: SlideDef[] = [
  {
    id: 'overview',
    badge: '1 / 5',
    title: 'LEXIA 3대 작업실',
    subtitle: '문서 검색부터 규정 표준화, 강의·목회 준비까지 한 공간에서 이어집니다.',
    bullets: [
      '행정 Q&A — 출처 근거 답변 · 원문 PDF 즉시 열람 · 9종 스튜디오',
      '표준화실 — 무제한 대량 접수 · 충돌 감사 · 위원회 투표 · 서명 공포',
      '강의 준비실 — 4중 근거 편집기 · 12종 목회·강의 스튜디오',
    ],
  },
  {
    id: 'qa',
    badge: '2 / 5',
    title: '행정 Q&A · 출처 검증',
    subtitle: '모든 답변은 로컬 시맨틱+키워드 하이브리드 검색으로 원문 쪽수와 연결됩니다.',
    bullets: [
      '인용 배지 클릭 → 우측 PDF 원문 해당 페이지 즉시 표시',
      '원클릭 스튜디오 9종 — 브리핑 A/B/C · 당회보고 · 3D 퀴즈 · 슬라이드',
      '비공개 대화 / 전체 팀 공유 카테고리별 접기 지원',
    ],
    accentWs: 'qa',
  },
  {
    id: 'std',
    badge: '3 / 5',
    title: '표준화실 · 대량 접수',
    subtitle: '폴더·ZIP 스트리밍 일괄 접수로 대규모 규정과 서식을 빠르게 정리합니다.',
    bullets: [
      '서버 재시작에도 작업 진행 상태 SQLite 체크포인트 보존',
      '유사 안건 자동 군집 · 충돌 법령 감사 · 정족수 점검',
      '최종 공포본 전자 서명 해시 및 서식 보관함 자동 등록',
    ],
    accentWs: 'std',
  },
  {
    id: 'lecture',
    badge: '4 / 5',
    title: '강의 준비실 · 12종 스튜디오',
    subtitle: '설교·제자훈련·소그룹 강의안 하나로 12가지 실전 자료를 즉시 만듭니다.',
    bullets: [
      '워크북(학생용/정답지) · 소그룹 나눔지 · 큐카드·카드뉴스',
      '5일 묵상집 · 예화(원클릭 삽입) · 예상 Q&A · 배경·용어 · 예배 순서지',
      'PDF · DOCX · XLSX · PPTX · HTML 즉시 내보내기',
    ],
    accentWs: 'lecture',
  },
  {
    id: 'shortcuts',
    badge: '5 / 5',
    title: '핵심 단축키 · 시작하기',
    subtitle: '필요한 작업실을 선택하거나 상단 ? 버튼으로 언제든 다시 열 수 있습니다.',
    bullets: [
      'Ctrl + K — 전체 빠른 검색 · 명령 팔레트',
      'Esc — 열려 있는 뷰어·모달 닫기',
      'PDF 뷰어 하단 스크롤 — 다음 페이지 자동 이동',
    ],
  },
];

function renderSlideIcon(slideId: string) {
  switch (slideId) {
    case 'qa':
      return <MessageSquareText className="h-6 w-6 text-lx-accent" />;
    case 'std':
      return <FolderKanban className="h-6 w-6 text-lx-accent" />;
    case 'lecture':
      return <GraduationCap className="h-6 w-6 text-lx-accent" />;
    case 'shortcuts':
      return <Keyboard className="h-6 w-6 text-lx-accent" />;
    default:
      return <BookOpen className="h-6 w-6 text-lx-accent" />;
  }
}

export const OnboardingTourModal: React.FC<Props> = ({ open, onClose, onNavigateWorkspace }) => {
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (!open) return;
    setStep(0);
  }, [open]);

  const finishAndClose = useCallback(() => {
    try {
      localStorage.setItem(ONBOARDING_STORAGE_KEY, '1');
    } catch {
      /* ignore storage errors */
    }
    onClose();
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        finishAndClose();
      } else if (e.key === 'ArrowRight') {
        e.stopPropagation();
        setStep((s) => Math.min(SLIDES.length - 1, s + 1));
      } else if (e.key === 'ArrowLeft') {
        e.stopPropagation();
        setStep((s) => Math.max(0, s - 1));
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [open, finishAndClose]);

  if (!open) return null;
  const cur = SLIDES[step] || SLIDES[0];
  const isFirst = step === 0;
  const isLast = step === SLIDES.length - 1;

  const jumpTo = (ws: WorkspaceKey) => {
    try {
      localStorage.setItem(ONBOARDING_STORAGE_KEY, '1');
    } catch {
      /* ignore */
    }
    onNavigateWorkspace(ws);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]"
      onClick={(e) => {
        if (e.target === e.currentTarget) finishAndClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="LEXIA 사용 가이드"
        className="flex max-h-[90dvh] w-full max-w-[540px] flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated shadow-[var(--lx-shadow-popover)]"
      >
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between border-b border-lx-border px-5 py-3.5">
          <div className="flex items-center gap-2">
            <span className="rounded-md bg-lx-accent-soft px-2 py-0.5 text-[11.5px] font-semibold text-lx-accent">
              가이드 {cur.badge}
            </span>
          </div>
          <button
            type="button"
            onClick={finishAndClose}
            aria-label="가이드 닫기"
            className="lx-focus-ring rounded-lg p-1 text-lx-muted transition hover:bg-lx-hover hover:text-lx-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-6 py-5">
          <div className="flex items-start gap-3.5">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-lx-accent-soft">
              {renderSlideIcon(cur.id)}
            </div>
            <div className="min-w-0 flex-1">
              <h3 className="font-serif text-[19px] font-bold tracking-tight text-lx-ink">
                {cur.title}
              </h3>
              <p className="mt-1 text-[13px] leading-relaxed text-lx-ink-2">{cur.subtitle}</p>
            </div>
          </div>

          <ul className="space-y-2 rounded-xl border border-lx-border bg-lx-surface px-4 py-3.5">
            {cur.bullets.map((b, i) => (
              <li key={i} className="flex items-start gap-2.5 text-[12.5px] leading-snug text-lx-ink">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-lx-accent" aria-hidden="true" />
                <span>{b}</span>
              </li>
            ))}
          </ul>

          {/* Direct Workspace Jump Cards on overview or final slide */}
          {(cur.id === 'overview' || isLast) && (
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => jumpTo('qa')}
                className="lx-focus-ring flex flex-col items-center gap-1.5 rounded-xl border border-lx-border bg-lx-surface px-2 py-2.5 text-[12px] font-semibold text-lx-ink transition hover:border-lx-accent-border hover:bg-lx-accent-soft"
              >
                <MessageSquareText className="h-4 w-4 text-lx-accent" />
                <span>행정 Q&A</span>
              </button>
              <button
                type="button"
                onClick={() => jumpTo('std')}
                className="lx-focus-ring flex flex-col items-center gap-1.5 rounded-xl border border-lx-border bg-lx-surface px-2 py-2.5 text-[12px] font-semibold text-lx-ink transition hover:border-lx-accent-border hover:bg-lx-accent-soft"
              >
                <FolderKanban className="h-4 w-4 text-lx-accent" />
                <span>표준화실</span>
              </button>
              <button
                type="button"
                onClick={() => jumpTo('lecture')}
                className="lx-focus-ring flex flex-col items-center gap-1.5 rounded-xl border border-lx-border bg-lx-surface px-2 py-2.5 text-[12px] font-semibold text-lx-ink transition hover:border-lx-accent-border hover:bg-lx-accent-soft"
              >
                <GraduationCap className="h-4 w-4 text-lx-accent" />
                <span>강의 준비실</span>
              </button>
            </div>
          )}

          {cur.accentWs && (
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => jumpTo(cur.accentWs!)}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent-soft px-3 py-1.5 text-[12px] font-semibold text-lx-accent transition hover:bg-lx-hover"
              >
                <span>이 작업실로 이동</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-lx-border bg-lx-rail/60 px-5 py-3">
          <div className="flex items-center gap-1.5" aria-label="단계 표시">
            {SLIDES.map((s, idx) => (
              <button
                key={s.id}
                type="button"
                onClick={() => setStep(idx)}
                aria-label={`${idx + 1}단계`}
                className={`h-1.5 rounded-full transition-all ${
                  idx === step ? 'w-5 bg-lx-accent' : 'w-1.5 bg-lx-border-strong hover:bg-lx-muted'
                }`}
              />
            ))}
          </div>
          <div className="flex items-center gap-2">
            {!isFirst && (
              <button
                type="button"
                onClick={() => setStep((s) => Math.max(0, s - 1))}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-[12px] font-medium text-lx-ink-2 transition hover:bg-lx-hover hover:text-lx-ink"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                <span>이전</span>
              </button>
            )}
            {isLast ? (
              <button
                type="button"
                onClick={finishAndClose}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent px-4 py-1.5 text-[12px] font-semibold text-lx-accent-ink transition hover:bg-lx-accent-hover"
              >
                <span>시작하기</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setStep((s) => Math.min(SLIDES.length - 1, s + 1))}
                className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-lx-accent px-3.5 py-1.5 text-[12px] font-semibold text-lx-accent-ink transition hover:bg-lx-accent-hover"
              >
                <span>다음</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
