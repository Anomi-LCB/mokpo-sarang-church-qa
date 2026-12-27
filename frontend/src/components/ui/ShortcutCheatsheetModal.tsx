import React from 'react';
import { LxModal } from './LxModal';

interface Props {
  open: boolean;
  onClose: () => void;
}

const SHORTCUT_GROUPS: Array<{ title: string; items: Array<{ keys: string; label: string }> }> = [
  {
    title: '이동 · 검색',
    items: [
      { keys: 'Ctrl + K', label: '빠른 검색 및 실행' },
      { keys: 'Alt + 1', label: '행정 Q&A' },
      { keys: 'Alt + 2', label: '표준화실' },
      { keys: 'Alt + 3', label: '강의 준비실' },
    ],
  },
  {
    title: '작업대 · 패널',
    items: [
      { keys: 'Ctrl + B', label: '좌측 패널 접기 / 펼치기' },
      { keys: 'Ctrl + \\', label: '우측 패널 접기 / 펼치기' },
      { keys: 'Ctrl + Shift + O', label: '새 대화' },
      { keys: '?', label: '단축키 안내' },
    ],
  },
  {
    title: '슬라이드 · 뷰어',
    items: [
      { keys: '← / →', label: '이전 / 다음 슬라이드' },
      { keys: 'F', label: '전체화면 발표 전환' },
      { keys: 'Esc', label: '닫기 / 전체화면 해제' },
    ],
  },
];

export const ShortcutCheatsheetModal: React.FC<Props> = ({ open, onClose }) => (
  <LxModal open={open} onClose={onClose} title="단축키" maxWidthClass="max-w-md" dataModal="shortcuts">
    <div className="space-y-4 overflow-y-auto p-5">
      {SHORTCUT_GROUPS.map((grp) => (
        <div key={grp.title} className="space-y-1.5">
          <div className="text-[11.5px] font-semibold text-lx-muted">{grp.title}</div>
          <div className="divide-y divide-lx-border rounded-xl border border-lx-border bg-lx-surface">
            {grp.items.map((it) => (
              <div key={it.keys} className="flex items-center justify-between gap-3 px-3.5 py-2 text-[12.5px]">
                <span className="text-lx-ink-2">{it.label}</span>
                <kbd className="shrink-0 rounded-md border border-lx-border-strong bg-lx-rail px-2 py-0.5 font-mono text-[11.5px] font-semibold text-lx-ink">
                  {it.keys}
                </kbd>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  </LxModal>
);
