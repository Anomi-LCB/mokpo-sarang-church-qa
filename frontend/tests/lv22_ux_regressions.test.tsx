import React, { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { AdminUpdatesTab } from '../src/components/admin/AdminUpdatesTab';
import { SlideInlineEditorBar } from '../src/components/studio/SlideInlineEditorBar';
import { MindMapCanvas } from '../src/components/studio/MindMapCanvas';
import { MarkdownView } from '../src/components/MarkdownView';
import type { StudioArtifactDetail, UpdateCheckResponse } from '../src/types';

describe('Lv.22 UX & Dark-Mode Regressions', () => {
  it('renders offline staged-ready apply CTA even when updateInfo.latest is null', () => {
    const info: UpdateCheckResponse = {
      current_version: '12.1.0',
      install_mode: 'frozen_installed',
      update_available: false,
      should_notify: false,
      latest: null,
      last_checked_at: '',
      error: '',
      settings: {
        channel: 'github',
        github_repo: 'Anomi-LCB/mokpo-sarang-church-qa',
        custom_manifest_url: '',
        auto_check: true,
        skipped_version: '',
      },
      progress: {
        status: 'ready',
        progress_pct: 100,
        message: '오프라인 패치 검증 완료',
        downloaded_bytes: 0,
        total_bytes: 0,
        staged_ready: true,
        error: '',
      },
    };
    const onApply = vi.fn();
    render(
      <AdminUpdatesTab
        isAdmin
        updateInfo={info}
        checkingUpdate={false}
        updateRestarting={false}
        busyAction={false}
        updateAutoCheck
        setUpdateAutoCheck={vi.fn()}
        updateChannel="github"
        setUpdateChannel={vi.fn()}
        updateRepo="Anomi-LCB/mokpo-sarang-church-qa"
        setUpdateRepo={vi.fn()}
        updateCustomUrl=""
        setUpdateCustomUrl={vi.fn()}
        handleCheckUpdatesNow={vi.fn(async () => {})}
        handleApplyStagedUpdate={onApply}
        handleStartUpdateDownload={vi.fn(async () => {})}
        handleUploadOfflinePatch={vi.fn(async () => {})}
        handleSaveUpdateSettings={vi.fn(async () => {})}
      />
    );
    const btn = screen.getByRole('button', { name: 'DB 백업 후 적용 · 재시작' });
    expect(btn).toBeTruthy();
    fireEvent.click(btn);
    expect(onApply).toHaveBeenCalledTimes(1);
  });

  it('preserves Enter newlines and trailing spaces while editing slide bullets', () => {
    const Wrapper: React.FC = () => {
      const [slide, setSlide] = useState<Record<string, unknown>>({
        title: '핵심 요약',
        layout: 'asymmetric_split',
        lead: '',
        bullets: ['첫째 요점'],
        speaker_notes: '',
      });
      return (
        <SlideInlineEditorBar
          editing
          onToggleEdit={vi.fn()}
          slideIndex={0}
          slideCount={2}
          slide={slide}
          saving={false}
          dirty={false}
          savedMsg={null}
          onUpdateSlide={(patch) => setSlide((prev) => ({ ...prev, ...patch }))}
          onMoveSlide={vi.fn()}
          onDuplicateSlide={vi.fn()}
          onAddSlide={vi.fn()}
          onDeleteSlide={vi.fn()}
          onSave={vi.fn()}
        />
      );
    };
    render(<Wrapper />);
    const textarea = screen.getByLabelText('본문 요점 (줄바꿈 구분)') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '첫째 요점 \n둘째 요점\n' } });
    expect(textarea.value).toBe('첫째 요점 \n둘째 요점\n');
    fireEvent.blur(textarea);
    expect(textarea.value).toBe('첫째 요점\n둘째 요점');
  });

  it('uses valid CSS variables in MindMapCanvas radial SVG', () => {
    const artifact = {
      id: 'art_mind_1',
      notebook_id: 'nb_1',
      kind: 'mindmap',
      title: '조직도',
      citations_verified: true,
      payload: {
        root: {
          label: '중심',
          branches: [
            {
              id: 'b1',
              label: '당회',
              category: '행정',
              doc_id: 'd1',
              page_count: 10,
              children: [
                {
                  id: 'l1',
                  label: '개회성수',
                  detail: '재적 과반수',
                  doc_id: 'd1',
                  doc_title: '헌법',
                  page_start: 12,
                  cite_idx: 1,
                },
              ],
            },
          ],
        },
      },
      created_at: '',
      elapsed_ms: 10,
    } as unknown as StudioArtifactDetail;

    const { container } = render(<MindMapCanvas artifact={artifact} onOpenViewer={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: '방사형' }));
    const html = container.innerHTML;
    expect(html).toContain('var(--lx-surface-elevated)');
    expect(html).toContain('var(--lx-ink-primary)');
    expect(html).not.toContain('var(--lx-elevated)');
    expect(html).not.toContain('fill="var(--lx-ink)"');
  });

  it('renders MarkdownView safely when content is undefined', () => {
    const { container } = render(
      <MarkdownView content={undefined as unknown as string} size="compact" />
    );
    expect(container.textContent).toBe('');
  });
});
