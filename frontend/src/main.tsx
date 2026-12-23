import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { ErrorBoundary } from './components/ErrorBoundary';
import './index.css';

if ('serviceWorker' in navigator) {
  const host = (window.location.hostname || '').toLowerCase();
  const isLocalHost = host === '127.0.0.1' || host === 'localhost' || host === '::1';

  window.addEventListener('load', () => {
    if (isLocalHost) {
      // Desktop local app serves assets directly from local SSD; never register a PWA Service Worker
      // on localhost (prevents wedged Chromium WebView2 SW caches causing blank screens across updates).
      navigator.serviceWorker
        .getRegistrations()
        .then((regs) => Promise.all(regs.map((r) => r.unregister())))
        .catch(() => {});
      if ('caches' in window) {
        caches
          .keys()
          .then((keys) =>
            Promise.all(
              keys
                .filter((k) => k.startsWith('church-search-shell-') || k.startsWith('church-search-assets-'))
                .map((k) => caches.delete(k))
            )
          )
          .catch(() => {});
      }
    } else {
      // Remote HTTPS mobile/PWA clients keep Service Worker for offline shell caching
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    }
  });
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);
