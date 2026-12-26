import React from 'react';

interface CodexIconProps {
  className?: string;
}

/**
 * 12 Bespoke Monoline Archival Codex SVG Micro-Graphics (strokeWidth=1.65/1.75)
 * Uses currentColor + 1-point Archival Brass / Oxford Prussian rubrication.
 */

export const CodexEmptyShelf: React.FC<CodexIconProps> = ({ className = 'h-12 w-12' }) => (
  <svg viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
    <path d="M10 48H54" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
    <rect x="14" y="16" width="10" height="32" rx="1.5" stroke="currentColor" strokeWidth="1.65" />
    <rect x="27" y="12" width="11" height="36" rx="1.5" stroke="currentColor" strokeWidth="1.65" />
    <path d="M42 18L50 16L54 46L46 48L42 18Z" stroke="var(--lx-accent)" strokeWidth="1.75" strokeLinejoin="round" />
    <path d="M30 20H35" stroke="var(--lx-scripture-rule)" strokeWidth="1.75" strokeLinecap="round" />
  </svg>
);

export const CodexAbstention: React.FC<CodexIconProps> = ({ className = 'h-11 w-11' }) => (
  <svg viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
    <path
      d="M14 14H40L50 24V50H14V14Z"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinejoin="round"
    />
    <path d="M40 14V24H50" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" />
    <circle cx="32" cy="36" r="8" stroke="var(--lx-scripture-rule)" strokeWidth="1.75" />
    <path d="M32 32V37" stroke="var(--lx-scripture-rule)" strokeWidth="1.75" strokeLinecap="round" />
    <circle cx="32" cy="40.5" r="0.9" fill="var(--lx-scripture-rule)" />
  </svg>
);

export const CodexOfflineVault: React.FC<CodexIconProps> = ({ className = 'h-11 w-11' }) => (
  <svg viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
    <rect x="12" y="16" width="40" height="34" rx="4" stroke="currentColor" strokeWidth="1.65" />
    <path d="M12 25H52" stroke="currentColor" strokeWidth="1.65" />
    <circle cx="32" cy="37" r="6" stroke="var(--lx-accent)" strokeWidth="1.75" />
    <path d="M32 34V40M29 37H35" stroke="var(--lx-accent)" strokeWidth="1.65" strokeLinecap="round" />
  </svg>
);

export const CodexSearchReady: React.FC<CodexIconProps> = ({ className = 'h-11 w-11' }) => (
  <svg viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
    <path d="M12 16C18 14 26 15 32 19C38 15 46 14 52 16V46C46 44 38 45 32 49C26 45 18 44 12 46V16Z" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" />
    <path d="M32 19V49" stroke="currentColor" strokeWidth="1.5" />
    <circle cx="43" cy="32" r="6.5" stroke="var(--lx-accent)" strokeWidth="1.75" />
    <path d="M47.8 36.8L52 41" stroke="var(--lx-accent)" strokeWidth="1.75" strokeLinecap="round" />
  </svg>
);

export const CodexSealVerified: React.FC<CodexIconProps> = ({ className = 'h-9 w-9' }) => (
  <svg viewBox="0 0 48 48" fill="none" className={className} aria-hidden="true">
    <path
      d="M24 6L38 11V23C38 32 31.8 39 24 42C16.2 39 10 32 10 23V11L24 6Z"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinejoin="round"
    />
    <path d="M17.5 24.5L22 29L31 19" stroke="var(--lx-scripture-rule)" strokeWidth="1.85" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

export const CodexLecternPodium: React.FC<CodexIconProps> = ({ className = 'h-10 w-10' }) => (
  <svg viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
    <path d="M14 22H50L46 31H18L14 22Z" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" />
    <path d="M32 31V50M21 50H43" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
    <path d="M24 14H40" stroke="var(--lx-scripture-rule)" strokeWidth="1.75" strokeLinecap="round" />
    <path d="M28 18H36" stroke="var(--lx-accent)" strokeWidth="1.65" strokeLinecap="round" />
  </svg>
);

export const CodexColophonFleuron: React.FC<CodexIconProps> = ({ className = 'h-4 w-24' }) => (
  <svg viewBox="0 0 120 16" fill="none" className={className} aria-hidden="true">
    <path d="M4 8H44" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" opacity="0.45" />
    <path d="M76 8H116" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" opacity="0.45" />
    <path d="M60 3L65 8L60 13L55 8L60 3Z" stroke="var(--lx-scripture-rule)" strokeWidth="1.5" strokeLinejoin="round" />
    <circle cx="49" cy="8" r="1.4" fill="var(--lx-accent)" />
    <circle cx="71" cy="8" r="1.4" fill="var(--lx-accent)" />
  </svg>
);

export const CodexBlastRadius: React.FC<CodexIconProps> = ({ className = 'h-9 w-9' }) => (
  <svg viewBox="0 0 48 48" fill="none" className={className} aria-hidden="true">
    <circle cx="24" cy="24" r="16" stroke="currentColor" strokeWidth="1.5" strokeDasharray="3 3" opacity="0.55" />
    <circle cx="24" cy="24" r="9.5" stroke="currentColor" strokeWidth="1.65" />
    <circle cx="24" cy="24" r="3.2" fill="var(--lx-accent)" />
    <path d="M24 6V12M24 36V42M6 24H12M36 24H42" stroke="var(--lx-scripture-rule)" strokeWidth="1.65" strokeLinecap="round" />
  </svg>
);

export const CodexTwinVault: React.FC<CodexIconProps> = ({ className = 'h-9 w-9' }) => (
  <svg viewBox="0 0 48 48" fill="none" className={className} aria-hidden="true">
    <rect x="7" y="10" width="14" height="28" rx="2.5" stroke="currentColor" strokeWidth="1.65" />
    <rect x="27" y="10" width="14" height="28" rx="2.5" stroke="currentColor" strokeWidth="1.65" />
    <path d="M21 20H27M24.5 17.5L27 20L24.5 22.5" stroke="var(--lx-accent)" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M27 28H21M23.5 25.5L21 28L23.5 30.5" stroke="var(--lx-scripture-rule)" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

export const CodexTriPillar: React.FC<CodexIconProps> = ({ className = 'h-9 w-9' }) => (
  <svg viewBox="0 0 48 48" fill="none" className={className} aria-hidden="true">
    <circle cx="24" cy="11" r="4.5" stroke="var(--lx-scripture-rule)" strokeWidth="1.65" />
    <circle cx="11" cy="35" r="4.5" stroke="var(--lx-accent)" strokeWidth="1.65" />
    <circle cx="37" cy="35" r="4.5" stroke="currentColor" strokeWidth="1.65" />
    <path d="M21.5 15L13.5 30.8M26.5 15L34.5 30.8M16 35H32" stroke="currentColor" strokeWidth="1.5" />
  </svg>
);

export const CodexWatchtower: React.FC<CodexIconProps> = ({ className = 'h-9 w-9' }) => (
  <svg viewBox="0 0 48 48" fill="none" className={className} aria-hidden="true">
    <path d="M18 40L21 16H27L30 40H18Z" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" />
    <path d="M17 16L24 8L31 16H17Z" stroke="var(--lx-accent)" strokeWidth="1.65" strokeLinejoin="round" />
    <path d="M14 40H34" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
    <circle cx="24" cy="23" r="2" fill="var(--lx-scripture-rule)" />
  </svg>
);

export const CodexEmergencyKit: React.FC<CodexIconProps> = ({ className = 'h-9 w-9' }) => (
  <svg viewBox="0 0 48 48" fill="none" className={className} aria-hidden="true">
    <rect x="8" y="14" width="32" height="24" rx="3" stroke="currentColor" strokeWidth="1.65" />
    <path d="M18 14V10H30V14" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" />
    <path d="M24 21V31M19 26H29" stroke="var(--lx-scripture-rule)" strokeWidth="1.85" strokeLinecap="round" />
  </svg>
);
