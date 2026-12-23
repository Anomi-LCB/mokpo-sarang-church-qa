import React from 'react';

interface State {
  hasError: boolean;
  errorMessage: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { hasError: false, errorMessage: '' };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, errorMessage: error?.message || '알 수 없는 화면 오류' };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    // eslint-disable-next-line no-console
    console.error('[LEXIA ErrorBoundary]', error, info);
  }

  private handleReset = () => {
    this.setState({ hasError: false, errorMessage: '' });
  };

  private handleReload = () => {
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-[#fafaf9] p-6 text-[#18181b]">
          <div className="w-full max-w-md rounded-2xl border border-black/10 bg-white p-6 shadow-lg">
            <h1 className="text-base font-bold">화면을 표시하는 중 오류가 발생했습니다</h1>
            <p className="mt-2 text-xs leading-relaxed text-[#71717a]">
              일시적인 화면 렌더링 오류이거나 업데이트 후 이전 파일 캐시가 남아 있을 수 있습니다.
            </p>
            {this.state.errorMessage && (
              <pre className="mt-3 max-h-28 overflow-auto rounded-lg bg-[#f4f4f5] p-2.5 text-[11px] text-[#52525b]">
                {this.state.errorMessage}
              </pre>
            )}
            <div className="mt-5 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={this.handleReset}
                className="rounded-lg border border-black/15 px-3 py-1.5 text-xs font-medium hover:bg-black/5"
              >
                다시 시도
              </button>
              <button
                type="button"
                onClick={this.handleReload}
                className="rounded-lg bg-[#18181b] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#27272a]"
              >
                페이지 새로고침
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
