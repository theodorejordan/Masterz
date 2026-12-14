// The two welcome modals and the changelog (owner, 2026-12-07):
// - the demo's, on a visitor's first visit (then from the "Demo · your own copy" tag);
// - "What's new", once after an update, with a picture and a plain explanation for each change;
// - the changelog tab's text: CHANGELOG.md itself, the denser list, rendered here so there is one source.
import { Button, Modal } from '@beastui/preact';
import type { ComponentChildren } from 'preact';
import changelog from '../../CHANGELOG.md?raw';
import { Fold } from './Fold.tsx';
import openRow from './whatsnew/open-row.webp';
import progress from './whatsnew/progress.webp';
import quality from './whatsnew/quality.webp';
import settingsChanged from './whatsnew/settings-changed.webp';

/** Where the app can be downloaded. Empty while the repo is private (roadmap step 9): the link isn't shown then. */
export const GITHUB_URL = '';

const SEEN_DEMO = 'masterz-demo-intro';
const SEEN_VERSION = 'masterz-seen-version';

// localStorage can be blocked (private modes): then the modal just shows each time, and nothing breaks.
const read = (k: string) => {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
};
const write = (k: string, v: string) => {
  try {
    localStorage.setItem(k, v);
  } catch {
    /* nothing to remember it with */
  }
};

export const demoIntroSeen = () => read(SEEN_DEMO) === '1';
export const markDemoIntroSeen = () => write(SEEN_DEMO, '1');

type Note = { title: string; text: ComponentChildren; image?: string; alt?: string };
type Release = { title: string; lead: string; notes: Note[]; also: string[] };

/** What's new, by version. A version without an entry shows nothing. */
export const WHATS_NEW: Record<string, Release> = {
  '0.3.0': {
    title: "What's new in Masterz 0.3.0",
    lead: 'Masterz now steps aside while Serato is open, and masters faster.',
    notes: [
      {
        title: 'Serato open? Masterz waits',
        text: 'Serato and Masterz should never write to the same files at once. Open Serato while the app is open, and a window covers it until you quit Serato; a mastering job stops before writing the track it was making. Quit Serato, and Masterz reads the library again before coming back. A track Serato only retagged (cues, play count, a move between crates) is not measured again.',
      },
      {
        title: 'Jobs queue up',
        text: 'Start a mastering while another runs, and it waits its turn instead of being refused. In Settings, choose how many tracks are mastered at once: 2 is the default, more is faster on a Mac with plenty of memory.',
      },
      {
        title: 'Lossless downloads keep their original',
        text: 'Add a FLAC, WAV or ALAC download, and Masterz keeps that original in its backup folder, while Serato gets an MP3. Redo, Undo and Before / After all start from the lossless file, so nothing is encoded twice.',
      },
      {
        title: 'Most tracks in one pass',
        text: 'The limiter now leaves a little more room under 0 dB before encoding, so the MP3 rarely goes over and needs making again. Most bring-ups take one pass instead of two.',
      },
    ],
    also: [
      'The masterz command on its own opens the app, and rebuilds its screens when they are out of date.',
      'Choose how added files are named, in Settings.',
      'The side panel has three tabs, the light / dark switch moved to the top bar, the text is a little bigger.',
      'Adding a track: only the picked file goes to the Trash, and the dialog opens on the last folder.',
    ],
  },
  '0.2.0': {
    title: "What's new in Masterz 0.2.0",
    lead: 'Masterz now tells you what it is doing, and what your settings change.',
    notes: [
      {
        title: 'Each track shows its own progress',
        text: 'While you master, the row being worked on gets a bar with the real step: decoding, limiting, encoding, measuring, checking timing, writing. The rest of the list stays usable: sort, filter, listen. Each track flips to mastered as soon as it is done, and a failure arrives as a notification with its reason.',
        image: progress,
        alt: 'A crate being mastered: the first row has a progress bar, the others say waiting',
      },
      {
        title: 'Change a setting, and see which tracks it concerns',
        text: 'A mastered track remembers how it was made. Change the target loudness, say, and the tracks that would now be treated differently read "Settings changed". Master makes them again from the original, never on top of the mastered file, so nothing is squashed twice. A track already in range stays untouched.',
        image: settingsChanged,
        alt: 'Six tracks reading "settings changed" after the target moved from −11 to −9 LUFS',
      },
      {
        title: 'Say what "good quality" means for you',
        text: 'Settings > Quality: the format you aim for (MP3 320k, AIFF or WAV) and the bitrate under which a file goes on the re-download list. A library of WAV files is no longer judged as an MP3 one. Every setting saves itself, with the recommended value in its hint.',
        image: quality,
        alt: 'The quality settings: the format you aim for and the bitrate under which files are flagged',
      },
      {
        title: 'A clearer open row',
        text: 'Click a track to open it: the player with Before / After, its waveform, and the figures the row does not show (loudness before and after, true peak, punch, real treble). Master or Undo that one track from there.',
        image: openRow,
        alt: 'An open row with the waveform and, under it, loudness, peak, punch and treble',
      },
    ],
    also: [
      'Soulseek is an option, off until you turn it on in Settings > Folders.',
      'A missing mp3gain is said clearly, and at start-up.',
      'Replace and Add are shown greyed, with the reason, where they are not available.',
    ],
  },
};

/** The newest version that has an entry. */
export const LATEST = Object.keys(WHATS_NEW).sort().pop()!;
/** What's new for the running version, if it is not seen yet. */
export const newToShow = (version: string): string | null => (WHATS_NEW[version] && read(SEEN_VERSION) !== version ? version : null);
export const markSeen = (version: string) => write(SEEN_VERSION, version);

export function DemoIntro(props: { open: boolean; onClose: () => void }) {
  return (
    <Modal
      open={props.open}
      onClose={props.onClose}
      title="Welcome to the Masterz demo"
      class="mz-tour"
      footer={
        <>
          {GITHUB_URL && (
            <a class="mz-tour-link" href={GITHUB_URL} target="_blank" rel="noopener">
              Download on GitHub
            </a>
          )}
          <Button variant="primary" onClick={props.onClose}>
            Try it
          </Button>
        </>
      }
    >
      <p>
        Masterz brings the tracks of a DJ library to the same loudness, keeps their dynamics, leaves alone what is already
        mastered, and keeps Serato's data. Here it runs on 35 house and techno tracks under free licences, measured in advance.
      </p>
      <h3>This copy is yours</h3>
      <p>
        Master, undo, change the settings: nobody else sees it. Your copy is reset after an hour away.
      </p>
      <h3>Try this</h3>
      <ol>
        <li>Open a crate on the left. The loudness line shows what is to do.</li>
        <li>Master it, and watch each track's progress.</li>
        <li>Click a track to listen Before and After.</li>
        <li>Change the target in Settings, and see which mastered tracks it concerns.</li>
      </ol>
      <h3>Only in the app you download</h3>
      <p>
        Connecting your Serato library, adding tracks and replacing one with a better copy need your disk, so they are shown
        greyed here, with the reason. You can open this window again from the "Demo · your own copy" tag.
      </p>
    </Modal>
  );
}

export function WhatsNew(props: { version: string; onClose: () => void }) {
  const r = WHATS_NEW[props.version];
  return (
    <Modal
      open
      onClose={props.onClose}
      title={r.title}
      class="mz-tour"
      footer={
        <Button variant="primary" onClick={props.onClose}>
          Got it
        </Button>
      }
    >
      <p>{r.lead}</p>
      {r.notes.map((n) => (
        <section class="mz-note" key={n.title}>
          <h3>{n.title}</h3>
          <p>{n.text}</p>
          {n.image && <img src={n.image} alt={n.alt ?? ''} loading="lazy" />}
        </section>
      ))}
      <h3>Also</h3>
      <ul>
        {r.also.map((a) => (
          <li key={a}>{a}</li>
        ))}
      </ul>
    </Modal>
  );
}

// CHANGELOG.md, as it is written: "## version (date)", a line, "- **Bold** text" items that wrap on indented lines.
function inline(s: string): ComponentChildren[] {
  return s.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((part, i) =>
    part.startsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part.startsWith('`') ? <code key={i}>{part.slice(1, -1)}</code> : part,
  );
}

const SECTIONS = ['Features', 'Interface', 'Speed', 'Fixes'];

/** One version per fold (owner, 2026-12-07): the newest open, the others closed, each with its date. Inside, what
 * you gain first (Features), then how it looks (Interface), how fast (Speed), then Fixes. */
export function Changelog() {
  type Block = { name: string; date: string; lead: string; groups: Record<string, string[]> };
  const blocks: Block[] = [];
  let group = '';
  for (const line of changelog.split('\n')) {
    const head = /^## (\S+) \((.+)\)/.exec(line);
    const cur = blocks.at(-1);
    if (head) {
      blocks.push({ name: head[1], date: head[2], lead: '', groups: {} });
      group = '';
    } else if (!cur) continue;
    else if (line.startsWith('### ')) {
      group = line.slice(4).trim();
      cur.groups[group] = [];
    } else if (group && line.startsWith('- ')) cur.groups[group].push(line.slice(2));
    else if (group && line.startsWith('  ') && cur.groups[group].length) cur.groups[group][cur.groups[group].length - 1] += ` ${line.trim()}`;
    else if (!group && line.trim()) cur.lead += `${cur.lead ? ' ' : ''}${line.trim()}`;
  }
  return (
    <div class="mz-changelog">
      {blocks.map((b, i) => (
        <Fold key={b.name} title={b.name} end={b.date} open={i === 0}>
          {b.lead && <p class="mz-muted">{b.lead}</p>}
          {SECTIONS.filter((g) => b.groups[g]?.length).map((g) => (
            <div key={g}>
              <h5>{g}</h5>
              <ul>
                {b.groups[g].map((it) => (
                  <li key={it}>{inline(it)}</li>
                ))}
              </ul>
            </div>
          ))}
        </Fold>
      ))}
    </div>
  );
}
