// The start page. One page for every state of the library (see libraryState in api.ts); the sidebar reads the same state.
// Built on BeastUI's `b-empty` classes (CSS only for now: no Preact component yet).
import { Button, Progress } from '@beastui/preact';
import type { Analysis, Crate, LibraryState } from './api.ts';

/** The hosted demo (Fly.io, roadmap step 10): the local app links to it, for a visit without Serato. */
export const DEMO_URL = 'https://masterz-demo-calm-canyon-3160.fly.dev/';

// A link that looks like BeastUI's secondary button (its <Button> is a <button>, not a link)
export function DemoLink() {
  return (
    <a class="b-btn" data-variant="secondary" href={DEMO_URL} target="_blank" rel="noopener" title="A demo library to try without Serato, in your browser">
      Try the demo
    </a>
  );
}

const n = (x: number) => x.toLocaleString('en');

export const STEPS = [
  { name: 'Measure', text: 'Each track once: loudness, peaks, quality. Nothing is written.' },
  { name: 'Adjust', text: 'Gain and a true-peak limiter, dynamics kept. Backup first, undo any time.' },
  { name: 'Check', text: 'Listen before and after in the player. Serato keeps cues, plays and crates.' },
];

export function Steps() {
  return (
    <ol class="mz-steps">
      {STEPS.map((s, i) => (
        <li key={s.name}>
          <span class="mz-steps-no">{i + 1}</span>
          <span class="mz-steps-name">{s.name}</span>
          <span class="mz-muted">{s.text}</span>
        </li>
      ))}
    </ol>
  );
}

const RECENT = 3;

export function Home(props: {
  lib: LibraryState;
  crates: Crate[];
  analysis: Analysis | null;
  onOpen: (name: string) => void;
  onAnalyseAll: () => void;
  demo: boolean; // the hosted demo: its library is measured in advance, and the demo button has no use
}) {
  const { lib, analysis } = props;
  if (lib === 'loading' || lib === 'unconnected') return <div class="mz-welcome" />; // nothing known yet: no flash of an empty state

  const left = analysis ? analysis.library - analysis.measured : 0;
  const content = {
    empty: {
      title: 'Your Serato library has no crates yet',
      text: 'Make a crate in Serato and put tracks in it: it shows here, in the sidebar, as soon as Serato writes it.',
    },
    fresh: {
      title: "Your library hasn't been measured yet",
      text: `${n(analysis?.library ?? 0)} tracks in ${n(props.crates.length)} crates. Masterz measures each one once, then tells you which to bring up, turn down or replace.`,
    },
    partial: {
      title: analysis?.running ? 'Measuring your library' : 'Part of your library is measured',
      text: `${n(analysis?.measured ?? 0)} of ${n(analysis?.library ?? 0)} tracks measured. Pick a crate on the left, or measure the rest now.`,
    },
    ready: props.demo
      ? {
          title: 'A demo library, measured',
          text: `${n(analysis?.library ?? 0)} house and techno tracks under free licences, in ${n(props.crates.length)} crates. This copy is yours: open a crate, master, listen before and after, undo. It's reset after an hour away.`,
        }
      : {
          title: 'Your library is measured',
          text: `${n(analysis?.library ?? 0)} tracks. Pick a crate on the left to see what needs work.`,
        },
  }[lib];

  // Like the sidebar: a parent counts its subcrates' tracks too
  const total = (c: Crate) => props.crates.filter((o) => o.name === c.name || o.name.startsWith(`${c.name}%%`)).reduce((sum, o) => sum + o.count, 0);
  const recent = [...props.crates].sort((a, b) => b.modified - a.modified).slice(0, RECENT);
  const canAnalyse = lib === 'fresh' || (lib === 'partial' && !!analysis && analysis.unqueued > 0);

  return (
    <div class="mz-welcome">
      <div class="b-empty mz-home-empty">
        <div class="b-empty__media">
          <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 12h2M8 7v10M12 4v16M16 8v8M20 12h-2" />
          </svg>
        </div>
        <p class="b-empty__title">{content.title}</p>
        <p class="b-empty__description">{content.text}</p>
        {lib === 'partial' && analysis?.running && (
          <Progress class="mz-home-progress" size="thin" value={Math.round((100 * analysis.measured) / Math.max(1, analysis.library))} aria-label="Library measured" />
        )}
        <div class="b-empty__actions">
          {canAnalyse && (
            <Button variant="primary" disabled={analysis?.running} onClick={props.onAnalyseAll}>
              Analyse all{left ? ` · ${n(left)}` : ''}
            </Button>
          )}
          {!props.demo && <DemoLink />}
        </div>
      </div>

      {lib !== 'empty' && (
        <div class="mz-home-more">
          <Steps />
          {recent.length > 0 && (
            <div class="mz-home-recent">
              <p class="mz-home-label">{props.demo ? 'Crates' : 'Recently changed in Serato'}</p>
              <ul>
                {recent.map((c) => (
                  <li key={c.name}>
                    <button type="button" onClick={() => props.onOpen(c.name)}>
                      <span>{c.parts.join(' / ')}</span>
                      <span class="mz-home-count">{n(total(c))}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
