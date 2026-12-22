import type { LectureBlockType, LecturePlanStatus } from '../../types';

export const BLOCK_TYPE_META: Record<
  LectureBlockType,
  { label: string; short: string; placeholder: string }
> = {
  thesis: {
    label: '핵심 논지',
    short: '논지',
    placeholder: '저자의 핵심 논지나 강단에서 전할 내용을 입력하세요...',
  },
  quote: {
    label: '원문 인용',
    short: '인용',
    placeholder: '이 인용이 보여주는 의미와 현장 적용을 입력하세요...',
  },
  scripture: {
    label: '성경 본문',
    short: '성경',
    placeholder: '교재 내 수록된 본문이나 장·절 배지 및 문맥 해설을 입력하세요...',
  },
  discussion: {
    label: '질문 · 소그룹 나눔',
    short: '나눔',
    placeholder: '수강생과 함께 나눌 질문이나 소그룹 활동을 입력하세요...',
  },
  illustration: {
    label: '예화 · 비유',
    short: '예화',
    placeholder: '책 속 비유나 강사 개인 예화를 입력하세요...',
  },
  application: {
    label: '적용 · 생활 과제',
    short: '적용',
    placeholder: '이번 주 구체적인 실천 과제를 한 줄씩 입력하세요...',
  },
  private_note: {
    label: '강사 전용 메모',
    short: '비공개',
    placeholder: '강단 뷰·발표자 노트에만 표시되는 사적 메모 (학습지·PPT·공유 자동 제외)...',
  },
};

export const BLOCK_TYPE_ORDER: LectureBlockType[] = [
  'thesis',
  'quote',
  'scripture',
  'discussion',
  'illustration',
  'application',
  'private_note',
];

export const STATUS_META: Record<
  LecturePlanStatus,
  { label: string; next: LecturePlanStatus; cls: string }
> = {
  unwritten: {
    label: '미작성',
    next: 'draft',
    cls: 'bg-[#f1efea] text-[#787774] border-[#e6e3dc]',
  },
  draft: {
    label: '초안',
    next: 'confirmed',
    cls: 'bg-[#ebf1f6] text-[#2b5b84] border-[#d3e0ec]',
  },
  confirmed: {
    label: '확정',
    next: 'completed',
    cls: 'bg-[#eef4ee] text-[#2f6638] border-[#cde0cf]',
  },
  completed: {
    label: '강의완료',
    next: 'unwritten',
    cls: 'bg-[#191919] text-white border-[#191919]',
  },
};

export const ORIGIN_LABEL: Record<string, string> = {
  book_quote: '원문 근거',
  ai_draft: 'AI 제안',
  human_edited: '강사 편집됨',
  human_authored: '강사 작성',
};
