import React from 'react';

/**
 * Editorial visual-storytelling illustration for the "LEXIA 정보" popup:
 *   Lexis (말씀·텍스트) + -ia (공간) = LEXIA (문서와 책에서 지혜를 길어 올리는 지능형 작업실)
 * Uses exclusively CSS theme tokens (--lx-*) so all 4 OKLCH themes render harmoniously.
 */
export const LexiaAboutArtwork: React.FC = () => {
  return (
    <div className="space-y-3">
      {/* Hero Architectural Editorial Illustration */}
      <div className="overflow-hidden rounded-xl border border-lx-border bg-lx-rail/75">
        <svg
          viewBox="0 0 360 164"
          className="block h-auto w-full"
          role="img"
          aria-label="열린 책(Lexis)과 고요한 아치형 공간(-ia)에서 지혜의 빛이 피어오르는 일러스트"
        >
          <defs>
            <radialGradient id="lxAboutAura" cx="50%" cy="38%" r="54%">
              <stop offset="0%" style={{ stopColor: 'var(--lx-accent)', stopOpacity: 0.24 }} />
              <stop offset="58%" style={{ stopColor: 'var(--lx-accent)', stopOpacity: 0.06 }} />
              <stop offset="100%" style={{ stopColor: 'var(--lx-accent)', stopOpacity: 0 }} />
            </radialGradient>
            <linearGradient id="lxAboutBeam" x1="50%" y1="100%" x2="50%" y2="0%">
              <stop offset="0%" style={{ stopColor: 'var(--lx-accent)', stopOpacity: 0.22 }} />
              <stop offset="100%" style={{ stopColor: 'var(--lx-accent)', stopOpacity: 0.02 }} />
            </linearGradient>
            <linearGradient id="lxAboutPageL" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" style={{ stopColor: 'var(--lx-elevated)', stopOpacity: 1 }} />
              <stop offset="100%" style={{ stopColor: 'var(--lx-rail)', stopOpacity: 0.96 }} />
            </linearGradient>
            <linearGradient id="lxAboutPageR" x1="100%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" style={{ stopColor: 'var(--lx-elevated)', stopOpacity: 1 }} />
              <stop offset="100%" style={{ stopColor: 'var(--lx-rail)', stopOpacity: 0.96 }} />
            </linearGradient>
          </defs>

          {/* Atmospheric Radial Light */}
          <rect width="360" height="164" fill="url(#lxAboutAura)" />

          {/* Architectural Blueprint Ticks & Meridian */}
          <g style={{ stroke: 'var(--lx-ink)', opacity: 0.12 }} strokeWidth="0.8">
            <line x1="16" y1="16" x2="26" y2="16" />
            <line x1="16" y1="16" x2="16" y2="26" />
            <line x1="344" y1="16" x2="334" y2="16" />
            <line x1="344" y1="16" x2="344" y2="26" />
            <line x1="28" y1="138" x2="332" y2="138" />
            <line x1="180" y1="10" x2="180" y2="138" strokeDasharray="2 4" />
          </g>

          {/* Sanctuary Arch (-ia · 공간) */}
          <path
            d="M110 138 V82 A70 70 0 0 1 250 82 V138"
            fill="none"
            style={{ stroke: 'var(--lx-ink)', opacity: 0.24 }}
            strokeWidth="1.2"
          />
          <path
            d="M120 138 V84 A60 60 0 0 1 240 84 V138"
            fill="url(#lxAboutBeam)"
            style={{ stroke: 'var(--lx-accent)', opacity: 0.42 }}
            strokeWidth="1"
          />
          <path
            d="M96 138 V80 A84 84 0 0 1 264 80 V138"
            fill="none"
            style={{ stroke: 'var(--lx-accent)', opacity: 0.16 }}
            strokeWidth="0.8"
            strokeDasharray="3 5"
          />

          {/* Subtle Side Architectural Pilasters */}
          <g style={{ stroke: 'var(--lx-muted)', opacity: 0.28 }} strokeWidth="0.9">
            <line x1="68" y1="126" x2="88" y2="126" />
            <line x1="78" y1="108" x2="78" y2="138" />
            <line x1="272" y1="126" x2="292" y2="126" />
            <line x1="282" y1="108" x2="282" y2="138" />
          </g>

          {/* Orbital Wisdom Halo */}
          <circle
            cx="180"
            cy="52"
            r="26"
            fill="none"
            style={{ stroke: 'var(--lx-accent)', opacity: 0.28 }}
            strokeWidth="0.9"
            strokeDasharray="2 4"
          />
          <circle
            cx="180"
            cy="52"
            r="16"
            fill="none"
            style={{ stroke: 'var(--lx-accent)', opacity: 0.45 }}
            strokeWidth="0.9"
          />

          {/* Wisdom Threads Rising from Book Pages to Apex Star */}
          <g fill="none" strokeLinecap="round" style={{ stroke: 'var(--lx-accent)' }}>
            <path d="M148 112 C148 86, 166 74, 180 54" strokeWidth="1.2" opacity="0.52" />
            <path d="M212 112 C212 86, 194 74, 180 54" strokeWidth="1.2" opacity="0.52" />
            <path d="M180 108 L180 58" strokeWidth="1.4" opacity="0.72" />
            <path d="M132 114 C132 76, 152 60, 162 48" strokeWidth="0.85" opacity="0.30" />
            <path d="M228 114 C228 76, 208 60, 198 48" strokeWidth="0.85" opacity="0.30" />
          </g>

          {/* Floating Constellation Nodes */}
          <g style={{ fill: 'var(--lx-accent)' }}>
            <circle cx="155" cy="70" r="2" opacity="0.6" />
            <circle cx="205" cy="70" r="2" opacity="0.6" />
            <circle cx="162" cy="48" r="1.6" opacity="0.48" />
            <circle cx="198" cy="48" r="1.6" opacity="0.48" />
            <circle cx="180" cy="26" r="1.4" opacity="0.4" />
          </g>

          {/* Central Wisdom Prism / 4-Point Star */}
          <g transform="translate(180 52)">
            <path
              d="M0 -13 C1.5 -3.5, 3.5 -1.5, 13 0 C3.5 1.5, 1.5 3.5, 0 13 C-1.5 3.5, -3.5 1.5, -13 0 C-3.5 -1.5, -1.5 -3.5, 0 -13 Z"
              style={{ fill: 'var(--lx-accent)', opacity: 0.92 }}
            />
            <circle r="3" style={{ fill: 'var(--lx-elevated)', opacity: 0.95 }} />
          </g>

          {/* Open Codex (Lexis · 말씀·텍스트) */}
          <g transform="translate(0 2)">
            {/* Subtle Drop Shadow Base */}
            <ellipse cx="180" cy="140" rx="68" ry="6" style={{ fill: 'var(--lx-ink)', opacity: 0.09 }} />
            {/* Hard Cover Rim */}
            <path
              d="M118 118 L175 130 L180 134 L185 130 L242 118 L244 132 L180 144 L116 132 Z"
              style={{ fill: 'var(--lx-accent)', opacity: 0.85 }}
            />
            {/* Left Page */}
            <path
              d="M180 112 C164 103, 141 102, 122 108 L120 128 C139 122, 162 123, 180 133 Z"
              fill="url(#lxAboutPageL)"
              style={{ stroke: 'var(--lx-ink)', opacity: 0.72 }}
              strokeWidth="1.2"
              strokeLinejoin="round"
            />
            {/* Right Page */}
            <path
              d="M180 112 C196 103, 219 102, 238 108 L240 128 C221 122, 198 123, 180 133 Z"
              fill="url(#lxAboutPageR)"
              style={{ stroke: 'var(--lx-ink)', opacity: 0.72 }}
              strokeWidth="1.2"
              strokeLinejoin="round"
            />
            {/* Center Spine */}
            <line
              x1="180"
              y1="112"
              x2="180"
              y2="133"
              style={{ stroke: 'var(--lx-accent)', opacity: 0.9 }}
              strokeWidth="1.5"
            />
            {/* Delicate Typography Lines */}
            <g fill="none" strokeLinecap="round" style={{ stroke: 'var(--lx-muted)', opacity: 0.55 }} strokeWidth="1.1">
              <path d="M132 113 C144 110, 158 111, 169 116" />
              <path d="M131 119 C143 116, 157 117, 168 122" />
              <path d="M228 113 C216 110, 202 111, 191 116" />
              <path d="M229 119 C217 116, 203 117, 192 122" />
            </g>
            {/* Bookmark Ribbon */}
            <path
              d="M180 132 L177 147 L180 144 L183 147 Z"
              style={{ fill: 'var(--lx-accent)', opacity: 0.95 }}
            />
          </g>
        </svg>
      </div>

      {/* Visual Etymology Equation Strip: Lexis + -ia = LEXIA */}
      <div className="flex items-center justify-between gap-1.5 px-1">
        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-border bg-lx-rail/55 px-2 py-2 text-center">
          <svg viewBox="0 0 28 24" className="h-5 w-6" aria-hidden="true">
            <path
              d="M14 6 C11 4, 6 4, 3 5.5 V18.5 C6 17, 11 17, 14 19.5 C17 17, 22 17, 25 18.5 V5.5 C22 4, 17 4, 14 6 Z"
              fill="none"
              style={{ stroke: 'var(--lx-ink)', opacity: 0.8 }}
              strokeWidth="1.5"
              strokeLinejoin="round"
            />
            <line x1="14" y1="6" x2="14" y2="19.5" style={{ stroke: 'var(--lx-accent)' }} strokeWidth="1.4" />
          </svg>
          <span className="mt-1 font-mono text-[11.5px] font-bold tracking-tight text-lx-ink">Lexis</span>
          <span className="text-[11.5px] text-lx-muted">말씀·텍스트</span>
        </div>

        <span className="shrink-0 font-mono text-[14px] font-semibold text-lx-muted" aria-hidden="true">+</span>

        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-border bg-lx-rail/55 px-2 py-2 text-center">
          <svg viewBox="0 0 28 24" className="h-5 w-6" aria-hidden="true">
            <path
              d="M6 20 V11 A8 8 0 0 1 22 11 V20"
              fill="none"
              style={{ stroke: 'var(--lx-ink)', opacity: 0.8 }}
              strokeWidth="1.5"
            />
            <path
              d="M10 20 V12 A4 4 0 0 1 18 12 V20"
              fill="none"
              style={{ stroke: 'var(--lx-accent)' }}
              strokeWidth="1.3"
            />
            <line x1="3" y1="20" x2="25" y2="20" style={{ stroke: 'var(--lx-ink)', opacity: 0.65 }} strokeWidth="1.4" />
          </svg>
          <span className="mt-1 font-mono text-[11.5px] font-bold tracking-tight text-lx-ink">-ia</span>
          <span className="text-[11.5px] text-lx-muted">공간</span>
        </div>

        <span className="shrink-0 font-mono text-[14px] font-semibold text-lx-accent" aria-hidden="true">=</span>

        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-accent-border bg-lx-accent-soft/65 px-2 py-2 text-center">
          <svg viewBox="0 0 28 24" className="h-5 w-6" aria-hidden="true">
            <path
              d="M14 2 C15.2 8.2, 16.8 9.8, 23 11 C16.8 12.2, 15.2 13.8, 14 20 C12.8 13.8, 11.2 12.2, 5 11 C11.2 9.8, 12.8 8.2, 14 2 Z"
              style={{ fill: 'var(--lx-accent)' }}
            />
            <circle cx="14" cy="11" r="2.2" style={{ fill: 'var(--lx-elevated)' }} />
          </svg>
          <span className="mt-1 font-mono text-[11.5px] font-extrabold tracking-[0.06em] text-lx-accent">LEXIA</span>
          <span className="text-[11.5px] font-medium text-lx-ink-2">지혜의 공간</span>
        </div>
      </div>
    </div>
  );
};
