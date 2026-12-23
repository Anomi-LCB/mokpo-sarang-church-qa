import { api } from '../api';

export type JobStatus = Awaited<ReturnType<typeof api.getJob>>;

export interface PollJobOptions {
  signal?: AbortSignal;
  intervalMs?: number;
  timeoutMs?: number;
  onProgress?: (job: JobStatus) => void;
}

/**
 * Safe cancellable job poller replacing infinite while(true) loops.
 * Stops cleanly on abort, completion, error, or hard deadline timeout.
 */
export async function pollJobUntilDone(
  jobId: string,
  opts: PollJobOptions = {}
): Promise<JobStatus | null> {
  const { signal, intervalMs = 700, timeoutMs = 10 * 60 * 1000, onProgress } = opts;
  const deadline = Date.now() + timeoutMs;

  while (Date.now() < deadline) {
    if (signal?.aborted) return null;
    const job = await api.getJob(jobId, signal);
    if (signal?.aborted) return null;
    onProgress?.(job);
    if (job.status === 'done' || job.status === 'error') {
      return job;
    }
    await new Promise<void>((resolve) => {
      const timer = window.setTimeout(() => {
        signal?.removeEventListener('abort', onAbort);
        resolve();
      }, intervalMs);
      const onAbort = () => {
        window.clearTimeout(timer);
        resolve();
      };
      signal?.addEventListener('abort', onAbort, { once: true });
    });
  }
  throw new Error('작업 대기 시간이 초과되었습니다. 잠시 후 새로고침해 상태를 확인하세요.');
}
