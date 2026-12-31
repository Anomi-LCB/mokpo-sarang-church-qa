import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ONBOARDING_STORAGE_KEY,
  OnboardingTourModal,
} from '../src/components/OnboardingTourModal';

describe('OnboardingTourModal', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('steps through all 5 slides and persists completion flag on start', () => {
    const onClose = vi.fn();
    const onJump = vi.fn();
    render(
      <OnboardingTourModal open={true} onClose={onClose} onNavigateWorkspace={onJump} />
    );

    expect(screen.getByText('LEXIA 3대 작업실')).toBeInTheDocument();
    fireEvent.click(screen.getByText('다음'));
    expect(screen.getByText('행정 Q&A · 출처 검증')).toBeInTheDocument();
    fireEvent.click(screen.getByText('다음'));
    expect(screen.getByText('표준화실 · 대량 접수')).toBeInTheDocument();
    fireEvent.click(screen.getByText('다음'));
    expect(screen.getByText('강의 준비실 · 12종 스튜디오')).toBeInTheDocument();
    fireEvent.click(screen.getByText('다음'));
    expect(screen.getByText('핵심 단축키 · 시작하기')).toBeInTheDocument();

    fireEvent.click(screen.getByText('시작하기'));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem(ONBOARDING_STORAGE_KEY)).toBe('1');
  });

  it('navigates directly to selected workspace and marks onboarding complete', () => {
    const onClose = vi.fn();
    const onJump = vi.fn();
    render(
      <OnboardingTourModal open={true} onClose={onClose} onNavigateWorkspace={onJump} />
    );

    fireEvent.click(screen.getByText('표준화실'));
    expect(onJump).toHaveBeenCalledWith('std');
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem(ONBOARDING_STORAGE_KEY)).toBe('1');
  });
});
