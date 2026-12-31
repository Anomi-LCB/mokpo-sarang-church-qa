import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  encodePdfRectNote,
  parsePdfRectNote,
  splitTextByHighlights,
} from '../src/components/lecture/highlighterPalette';
import { SourceReaderPane } from '../src/components/lecture/SourceReaderPane';

const createHighlightMock = vi.fn();

vi.mock('../src/api', () => ({
  api: {
    lectureListHighlights: vi.fn().mockResolvedValue({ highlights: [] }),
    lectureCreateHighlight: (...args: unknown[]) => createHighlightMock(...args),
    lectureDeleteHighlight: vi.fn().mockResolvedValue({ ok: true }),
    lectureGetPage: vi.fn().mockResolvedValue({
      doc_id: 'doc_1',
      title: '요한계시록 강해',
      page_no: 7,
      total_pages: 100,
      running_header: '머리말',
      paragraphs: [
        {
          id: 'p1',
          page: 7,
          kind: 'body',
          text: '성령님의 조명해주심을 사모하며 문맥에 따라 읽고 묵상합니다.',
        },
      ],
    }),
    getPageImageUrl: () => '/api/test.png',
    fetchStudioMediaBlobUrl: vi.fn().mockResolvedValue('blob:test'),
  },
}));

describe('highlighterPalette helpers', () => {
  it('encodes and parses normalized PDF highlight rects accurately', () => {
    const encoded = encodePdfRectNote({ x: 0.12345, y: 0.25, w: 0.5, h: 0.08 });
    expect(encoded.startsWith('__pdf_rect__:')).toBe(true);
    const parsed = parsePdfRectNote(encoded);
    expect(parsed).toEqual({ x: 0.1235, y: 0.25, w: 0.5, h: 0.08 });
    expect(parsePdfRectNote('일반 메모')).toBeNull();
  });

  it('splits paragraph text cleanly across multiple non-overlapping colored highlights', () => {
    const segs = splitTextByHighlights(
      '우리는 성령님의 조명하심과 문맥을 따라 말씀을 읽습니다.',
      [
        { id: 'h1', quote: '성령님의 조명하심', color: 'emerald' },
        { id: 'h2', quote: '문맥을 따라', color: 'rose' },
      ]
    );
    expect(segs.filter((s) => s.highlight)).toHaveLength(2);
    expect(segs.find((s) => s.highlight?.id === 'h1')?.highlight?.color).toBe('emerald');
    expect(segs.find((s) => s.highlight?.id === 'h2')?.highlight?.color).toBe('rose');
  });

  it('matches highlights across newline and multi-space PDF reflow differences', () => {
    const segs = splitTextByHighlights(
      '우리는 성령님의 조명하심과 문맥을 따라\n말씀을 깊이 읽고   묵상합니다.',
      [
        { id: 'h_reflow', quote: '문맥을 따라 말씀을 깊이 읽고 묵상합니다.', color: 'violet' },
      ]
    );
    const hits = segs.filter((s) => s.highlight);
    expect(hits).toHaveLength(1);
    expect(hits[0].highlight?.color).toBe('violet');
    expect(hits[0].text).toContain('문맥을 따라');
  });
});

describe('SourceReaderPane direct highlighter controls', () => {
  beforeEach(() => {
    localStorage.clear();
    createHighlightMock.mockReset();
    createHighlightMock.mockResolvedValue({
      highlight: {
        id: 'hl_new',
        plan_id: 'plan_1',
        doc_id: 'doc_1',
        page_no: 7,
        quote: '성령님의 조명해주심을 사모하며 문맥에 따라 읽고 묵상합니다.',
        note: '',
        color: 'emerald',
        created_at: '2026-12-31T18:00:00+09:00',
      },
    });
  });

  it('toggles direct highlight mode and saves with the chosen palette color', async () => {
    render(
      <SourceReaderPane
        planId="plan_1"
        boundDocs={[{ doc_id: 'doc_1', title: '요한계시록 강해', page_count: 100 } as never]}
        activeBookId="doc_1"
        onSelectBook={() => {}}
        pageNo={7}
        onPageChange={() => {}}
        onInsertQuote={() => {}}
      />
    );

    await waitFor(() => {
      expect(screen.getByText(/성령님의 조명해주심을/)).toBeInTheDocument();
    });

    // Toggle highlight mode ON
    const hlToggle = screen.getByTitle('형광펜 직접 긋기 켜기 (드래그)');
    fireEvent.click(hlToggle);
    expect(hlToggle).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText(/텍스트 위를 드래그하면 노랑 형광펜이 바로 칠해집니다/)).toBeInTheDocument();

    // Select emerald color
    fireEvent.click(screen.getByLabelText('형광펜 색상 초록'));
    expect(screen.getByText(/텍스트 위를 드래그하면 초록 형광펜이 바로 칠해집니다/)).toBeInTheDocument();

    // Save highlight via paragraph action button using selected emerald color
    fireEvent.click(screen.getByText(/성령님의 조명해주심을/));
    fireEvent.click(screen.getByTitle('선택한 색상(초록)으로 문단 형광펜 저장'));

    await waitFor(() => {
      expect(createHighlightMock).toHaveBeenCalledWith(
        'plan_1',
        expect.objectContaining({
          doc_id: 'doc_1',
          page_no: 7,
          color: 'emerald',
        })
      );
    });
  });
});
