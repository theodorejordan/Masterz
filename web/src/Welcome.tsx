// The welcome screen: what Masterz is for, then the one thing to do: find the Serato library.
// Shown until a library is connected; nothing of the app (crates, Serato state) appears before that.
import { Button } from '@beastui/preact';
import { Steps } from './Home.tsx';
import { LibraryFinder } from './LibraryFinder.tsx';

export function Welcome(props: { onUse: (path: string) => Promise<void> }) {
  return (
    <div class="mz-welcome mz-welcome-top">
      <div class="b-empty mz-home-empty">
        <div class="b-empty__media">
          <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 12h2M8 7v10M12 4v16M16 8v8M20 12h-2" />
          </svg>
        </div>
        <p class="b-empty__title">One loudness for your whole DJ library</p>
        <p class="b-empty__description">
          Masterz measures your tracks, brings the quiet ones up and the loud ones down, and keeps what makes them hit.
          Cues, play counts and crates stay where they are.
        </p>
      </div>

      <div class="mz-home-more">
        <Steps />
        <LibraryFinder
          onUse={props.onUse}
          extra={
            // The public demo comes with the Fly.io site (roadmap step 10): shown now, so its place is known
            <Button disabled title="A demo library to try without Serato, with the public site (soon)">
              Try the demo · soon
            </Button>
          }
        />
        <p class="mz-muted mz-welcome-note">
          Read-only: Masterz looks in your Music folder and on external drives for Serato's <span class="b-keep">_Serato_</span>{' '}
          folder, and reads its crates. Nothing is changed until you master a track, and every original is backed up first.
        </p>
      </div>
    </div>
  );
}
