// Light, dark or the Mac's setting, from the top bar (owner, 2026-12-07): data-mode on <html>, remembered in this
// browser (index.html applies it before the first paint, so there is no flash of the other mode).
import { SegmentedControl } from '@beastui/preact';
import type { ComponentChildren } from 'preact';
import { useState } from 'preact/hooks';

type Mode = 'system' | 'light' | 'dark';
const MODE_KEY = 'masterz.appearance';

// One icon per choice; the text stays for a screen reader, and as a tooltip (title)
const Icon = (props: { name: string; children: ComponentChildren }) => (
  <span title={props.name}>
    <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
      {props.children}
    </svg>
    <span class="mz-hidden">{props.name}</span>
  </span>
);

const OPTIONS = [
  {
    value: 'system' as const,
    label: (
      <Icon name="System">
        <rect x="4" y="4" width="16" height="11" rx="1.5" />
        <path d="M9 20h6M12 15v5" />
      </Icon>
    ),
  },
  {
    value: 'light' as const,
    label: (
      <Icon name="Light">
        <circle cx="12" cy="12" r="4" />
        <path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4" />
      </Icon>
    ),
  },
  {
    value: 'dark' as const,
    label: (
      <Icon name="Dark">
        <path d="M19.4 14.9A8 8 0 0 1 8.9 4.4 8 8 0 1 0 19.4 14.9z" />
      </Icon>
    ),
  },
];

export function ThemeSwitch() {
  const [mode, setMode] = useState<Mode>(() => (document.documentElement.dataset.mode as Mode | undefined) ?? 'system');
  const change = (m: Mode) => {
    setMode(m);
    if (m === 'system') delete document.documentElement.dataset.mode;
    else document.documentElement.dataset.mode = m;
    try {
      m === 'system' ? localStorage.removeItem(MODE_KEY) : localStorage.setItem(MODE_KEY, m);
    } catch {
      /* private window: not remembered */
    }
  };
  return <SegmentedControl class="mz-theme" label="Appearance" value={mode} onChange={change} options={OPTIONS} />;
}
