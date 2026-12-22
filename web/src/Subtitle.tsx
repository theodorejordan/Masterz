// A crate's subtitle: the owner's own words under its title (Serato has none, Masterz stores it). Typed in place: no field
// look, a cursor appears. Saved on its own, a moment after the last key, and on leaving.
import { useEffect, useRef, useState } from 'preact/hooks';

const SAVE_MS = 600;
const MAX_LENGTH = 200; // server: subtitles.MAX_LENGTH

/** Give it `key={crate}`: another crate is another subtitle, and what was typed here is saved as it goes. */
export function Subtitle(props: { crate: string; label: string; value: string; onSave: (crate: string, text: string) => void }) {
  const [text, setText] = useState(props.value);
  const timer = useRef(0);
  const unsaved = useRef<string | null>(null);
  const flush = () => {
    clearTimeout(timer.current);
    if (unsaved.current === null) return;
    props.onSave(props.crate, unsaved.current);
    unsaved.current = null;
  };
  const last = useRef(flush);
  last.current = flush;
  useEffect(() => () => last.current(), []);
  return (
    <input
      type="text"
      class="mz-subtitle"
      value={text}
      placeholder="Add a subtitle"
      aria-label={`Subtitle of ${props.label}`}
      maxLength={MAX_LENGTH}
      autocomplete="off"
      data-test-crate-subtitle
      onInput={(e) => {
        const typed = e.currentTarget.value;
        setText(typed);
        unsaved.current = typed;
        clearTimeout(timer.current);
        timer.current = window.setTimeout(() => last.current(), SAVE_MS);
      }}
      onBlur={flush}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === 'Escape') && e.currentTarget.blur()}
    />
  );
}
