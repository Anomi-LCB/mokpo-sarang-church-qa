import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface Props {
  label?: string;
  onReset?: () => void;
  children: React.ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

/** Granular ErrorBoundary isolating workspace/modal crashes so active chat stays alive. */
export class WorkspaceErrorBoundary extends React.Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error?.message || '알 수 없는 화면 오류' };
  }

  componentDidCatch(error: Error): void {
    // Keep lightweight diagnostic output for local debugging
    console.error(`[WorkspaceErrorBoundary:${this.props.label || 'view'}]`, error);
  }

  handleRecover = (): void => {
    this.setState({ hasError: false, message: '' });
    this.props.onReset?.();
  };

  render(): React.ReactNode {
    if (this.state.hasError) {
      return (
        <div className="flex h-full min-h-[240px] w-full flex-col items-center justify-center gap-3 rounded-2xl border border-lx-border bg-lx-surface p-6 text-center text-lx-ink">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-lx-warn-bg text-lx-warn-ink">
            <AlertTriangle className="h-5 w-5" />
          </span>
          <div className="space-y-1">
            <p className="text-[14px] font-bold">
              {this.props.label ? `${this.props.label} 화면을 표시하지 못했습니다` : '화면을 표시하지 못했습니다'}
            </p>
            <p className="max-w-md text-[12px] text-lx-muted">{this.state.message}</p>
          </div>
          <button
            type="button"
            onClick={this.handleRecover}
            className="lx-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-lx-accent px-3.5 py-1.5 text-[12.5px] font-semibold text-lx-accent-ink transition hover:opacity-90"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>다시 시도</span>
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
