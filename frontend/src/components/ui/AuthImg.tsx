import React, { useEffect, useState } from 'react';
import { ImageOff, RefreshCw } from 'lucide-react';
import { authHeaders } from '../../api';

const MAX_BLOB_CACHE = 60;
const blobUrlCache = new Map<string, string>();

/** Revoke a single cached blob URL (e.g. right after deleting a visual asset). */
export function evictAuthImgCache(src: string): void {
  const prev = blobUrlCache.get(src);
  if (prev) {
    try {
      URL.revokeObjectURL(prev);
    } catch {
      // ignore
    }
    blobUrlCache.delete(src);
  }
}

/** Revoke all cached blob URLs (call on logout to prevent memory retention). */
export function clearAuthImgCache(): void {
  for (const url of blobUrlCache.values()) {
    try {
      URL.revokeObjectURL(url);
    } catch {
      // ignore
    }
  }
  blobUrlCache.clear();
}

function setBlobCacheEntry(key: string, url: string): void {
  if (blobUrlCache.has(key)) {
    const prev = blobUrlCache.get(key);
    if (prev && prev !== url) {
      try {
        URL.revokeObjectURL(prev);
      } catch {
        // ignore
      }
    }
    blobUrlCache.delete(key);
  }
  blobUrlCache.set(key, url);
  while (blobUrlCache.size > MAX_BLOB_CACHE) {
    const oldestKey = blobUrlCache.keys().next().value;
    if (!oldestKey) break;
    const oldestUrl = blobUrlCache.get(oldestKey);
    blobUrlCache.delete(oldestKey);
    if (oldestUrl) {
      try {
        URL.revokeObjectURL(oldestUrl);
      } catch {
        // ignore
      }
    }
  }
}

interface AuthImgProps extends React.ImgHTMLAttributes<HTMLImageElement> {
  src: string;
  alt: string;
  fallbackClassName?: string;
}

/** Authenticated image loader for same-origin `/api/...` assets with blob caching & retry. */
export const AuthImg: React.FC<AuthImgProps> = ({
  src,
  alt,
  className = '',
  fallbackClassName = '',
  onClick,
  loading,
  ...rest
}) => {
  const isApiPath = src.startsWith('/api/');
  const [resolved, setResolved] = useState<string>(() => {
    if (!isApiPath) return src;
    return blobUrlCache.get(src) || '';
  });
  const [failed, setFailed] = useState(false);
  const [retryTick, setRetryTick] = useState(0);

  useEffect(() => {
    setRetryTick(0);
    setFailed(false);
    if (!isApiPath) {
      setResolved(src);
      return;
    }
    setResolved(blobUrlCache.get(src) || '');
  }, [src, isApiPath]);

  useEffect(() => {
    if (!isApiPath) {
      setResolved(src);
      setFailed(false);
      return;
    }
    const cached = blobUrlCache.get(src);
    if (cached && retryTick === 0) {
      setResolved(cached);
      setFailed(false);
      return;
    }

    let alive = true;
    const ctrl = new AbortController();
    setFailed(false);
    fetch(src, {
      credentials: 'include',
      headers: authHeaders(),
      signal: ctrl.signal,
    })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        if (!blob.size || blob.type.includes('json')) {
          throw new Error('Invalid image response');
        }
        const objUrl = URL.createObjectURL(blob);
        setBlobCacheEntry(src, objUrl);
        if (alive) {
          setResolved(objUrl);
          setFailed(false);
        }
      })
      .catch((err) => {
        if (err?.name === 'AbortError') return;
        if (alive) setFailed(true);
      });

    return () => {
      alive = false;
      ctrl.abort();
    };
  }, [src, isApiPath, retryTick]);

  if (failed) {
    return (
      <div
        className={`flex h-full w-full flex-col items-center justify-center gap-1.5 bg-lx-rail px-3 py-4 text-center text-lx-muted ${fallbackClassName}`}
      >
        <ImageOff className="h-5 w-5 opacity-60" />
        <span className="text-[11.5px] font-medium">미리보기를 불러오지 못했습니다</span>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            blobUrlCache.delete(src);
            setRetryTick((t) => t + 1);
          }}
          className="lx-focus-ring inline-flex items-center gap-1 rounded-md border border-lx-border bg-lx-elevated px-2 py-0.5 text-[11.5px] font-semibold text-lx-ink hover:bg-lx-hover"
        >
          <RefreshCw className="h-3 w-3" />
          다시 불러오기
        </button>
      </div>
    );
  }

  if (!resolved) {
    return (
      <div
        aria-label={alt}
        className={`lx-skeleton h-full w-full ${fallbackClassName}`}
      />
    );
  }

  return (
    <img
      src={resolved}
      alt={alt}
      loading={loading}
      onClick={onClick}
      onError={() => {
        if (isApiPath) blobUrlCache.delete(src);
        setFailed(true);
      }}
      className={className}
      {...rest}
    />
  );
};
