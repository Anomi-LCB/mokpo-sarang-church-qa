import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { LectureStudioPanel } from '../src/components/lecture/LectureStudioPanel';
import { LectureWorkbookViewer } from '../src/components/studio/LectureStudioViewers';
import {
  LectureIllustrationViewer,
  LectureQaPrepViewer,
} from '../src/components/studio/LectureStudioViewers2';
import type { StudioArtifactDetail } from '../src/types';

vi.mock('../src/api', () => ({
  api: {
    lectureStudioListArtifacts: vi.fn().mockResolvedValue({
      items: [
        {
          id: 'a1',
          notebook_id: 'lecture:plan_test_1',
          artifact_type: 'lecture_workbook',
          title: '1강 워크북 자료',
          grounding_score: 100,
          generation_ms: 12,
          pinned: false,
          created_at: '2026-12-31T10:00:00+09:00',
        },
        {
          id: 'a2',
          notebook_id: 'lecture:plan_test_1',
          artifact_type: 'lecture_devotional',
          title: '1강 묵상집 자료',
          grounding_score: 100,
          generation_ms: 15,
          pinned: false,
          created_at: '2026-12-31T10:01:00+09:00',
        },
      ],
    }),
    listLectureStudioArtifacts: vi.fn().mockResolvedValue({ artifacts: [] }),
    getLectureStudioMeta: vi.fn().mockResolvedValue({ types: [], presets: [] }),
    generateLectureStudioArtifact: vi.fn(),
    generateLectureStudioBatch: vi.fn(),
    studioArtifactExportUrl: (id: string, fmt: string) => `/api/studio/artifacts/${id}/export/${fmt}`,
  },
  triggerTicketDownload: vi.fn(),
}));

describe('LectureStudioPanel (12-tool v19/v20)', () => {
  it('renders all 12 ministry and lecture studio cards and omits legacy timeline/mindmap', async () => {
    render(
      <LectureStudioPanel
        planId="plan_test_1"
        planTitle="요한계시록 1강"
        blockCount={4}
        boundDocCount={1}
        boundDocIds={['doc_1']}
        onJumpToCitation={() => {}}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('워크북')).toBeInTheDocument();
    });

    for (const label of [
      '워크북',
      '나눔지',
      '5일 묵상',
      '예화·비유',
      '예상 Q&A',
      '배경·용어',
      '예배·찬양',
      '슬라이드',
      '큐카드·홍보',
      '퀴즈',
      '비교표',
      '오디오',
    ]) {
      expect(screen.getAllByText(label).length).toBeGreaterThanOrEqual(1);
    }

    expect(screen.queryByText('타임라인')).not.toBeInTheDocument();
    expect(screen.queryByText('마인드맵')).not.toBeInTheDocument();
  });

  it('filters saved artifacts by type via top-right dropdown menu', async () => {
    render(
      <LectureStudioPanel
        planId="plan_test_1"
        planTitle="요한계시록 1강"
        blockCount={4}
        boundDocCount={1}
        boundDocIds={['doc_1']}
        onJumpToCitation={() => {}}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('1강 워크북 자료')).toBeInTheDocument();
      expect(screen.getByText('1강 묵상집 자료')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText('자료 종류별 보기'));
    const listbox = screen.getByRole('listbox');
    fireEvent.click(listbox.querySelectorAll('button')[2]); // 5일 묵상 (0: 전체 보기, 1: 워크북, 2: 5일 묵상)

    expect(screen.queryByText('1강 워크북 자료')).not.toBeInTheDocument();
    expect(screen.getByText('1강 묵상집 자료')).toBeInTheDocument();
    expect(screen.getByText('생성된 강의 자료 (1 / 2)')).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText('자료 종류별 보기'));
    fireEvent.click(screen.getByText('전체 보기'));
    expect(screen.getByText('1강 워크북 자료')).toBeInTheDocument();
    expect(screen.getByText('1강 묵상집 자료')).toBeInTheDocument();
  });
});

describe('LectureStudioViewers interactive toggles', () => {
  it('switches workbook between student blank mode and teacher answer mode', () => {
    const artifact = {
      id: 'art_wb',
      artifact_type: 'lecture_workbook',
      title: '워크북 테스트',
      markdown_text: '',
      citations: [],
      payload: {
        kind: 'lecture_workbook',
        cloze_items: [
          {
            no: 1,
            prompt: '우리는 (____)의 인도를 구합니다.',
            answer: '성령님',
            hint: '보혜사',
            page_no: 7,
          },
        ],
        word_bank: ['성령님'],
        answer_key: [{ no: 1, answer: '성령님', section: '서론' }],
      },
    } as unknown as StudioArtifactDetail;

    render(<LectureWorkbookViewer artifact={artifact} onOpenViewer={() => {}} />);
    expect(screen.getByText('워크북 A4 PDF')).toBeInTheDocument();

    fireEvent.click(screen.getByText('강사용 (정답 표시)'));
    expect(screen.getByText('정답지 PDF')).toBeInTheDocument();
    expect(screen.getByText('강사용 정답지')).toBeInTheDocument();
  });

  it('toggles Q&A prep between 30-second answer and deep grounded answer', () => {
    const artifact = {
      id: 'art_qa',
      artifact_type: 'lecture_qa_prep',
      title: '예상 Q&A 테스트',
      markdown_text: '',
      citations: [],
      payload: {
        kind: 'lecture_qa_prep',
        items: [
          {
            no: 1,
            difficulty: '기초',
            question: '왜 문맥으로 읽어야 합니까?',
            short_answer: '성경의 문맥이 저자의 의도를 가장 명확히 보여주기 때문입니다.',
            deep_answer: '전후 문맥과 구속사적 흐름을 함께 볼 때 자의적 해석을 피할 수 있습니다.',
            citation_ref: '요한계시록2 p.7',
          },
        ],
      },
    } as unknown as StudioArtifactDetail;

    render(<LectureQaPrepViewer artifact={artifact} onOpenViewer={() => {}} />);
    expect(screen.getByText(/30초 핵심 답변/)).toBeInTheDocument();

    fireEvent.click(screen.getByText('심화 근거'));
    expect(screen.getByText(/심화 근거 답변/)).toBeInTheDocument();
  });

  it('fires onInsertIllustrationBlock when clicking insert button', () => {
    const onInsert = vi.fn();
    const artifact = {
      id: 'art_ill',
      artifact_type: 'lecture_illustration',
      title: '예화 테스트',
      markdown_text: '',
      citations: [],
      payload: {
        kind: 'lecture_illustration',
        items: [
          {
            no: 1,
            category: '일상',
            matched_section: '본론 1',
            title: '등대와 나침반',
            story: '거센 파도 속에서도 항구로 이끄는 등대처럼 말씀이 방향을 비춥니다.',
            bridge_sentence: '우리 삶의 등대는 변함없는 복음입니다.',
          },
        ],
      },
    } as unknown as StudioArtifactDetail;

    render(
      <LectureIllustrationViewer
        artifact={artifact}
        onOpenViewer={() => {}}
        onInsertIllustrationBlock={onInsert}
      />
    );
    fireEvent.click(screen.getByText('강의안에 삽입'));
    expect(onInsert).toHaveBeenCalledTimes(1);
    expect(onInsert.mock.calls[0][0]).toContain('등대와 나침반');
  });
});
