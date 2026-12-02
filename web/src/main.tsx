import { render } from 'preact';
import { App } from './App.tsx';
// BeastUI (tool theme, set on <html> in index.html). Its fonts are not bundled: Inter Tight 300 and
// IBM Plex Mono 400 are added here; Inter Tight 400/500 and Outfit 300 are still loaded by styles.css.
import '@beastui/css/beastui.css';
import '@fontsource/inter-tight/latin-300.css';
import '@fontsource/ibm-plex-mono/latin-400.css';
// The old look, removed screen by screen during the migration. Unlayered, so it beats BeastUI's layers.
import './styles.css';
// The new layout and Masterz's own pieces on BeastUI. After styles.css: where both style an element, this wins.
import './app.css';

render(<App />, document.getElementById('app')!);
