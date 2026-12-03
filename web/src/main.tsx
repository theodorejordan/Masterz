import { render } from 'preact';
import { App } from './App.tsx';
// BeastUI (tool theme, set on <html> in index.html). Its fonts are not bundled: added here.
import '@beastui/css/beastui.css';
import '@fontsource/inter-tight/latin-300.css';
import '@fontsource/inter-tight/latin-400.css';
import '@fontsource/inter-tight/latin-500.css';
import '@fontsource/inter-tight/latin-600.css';
import '@fontsource/outfit/latin-300.css';
import '@fontsource/ibm-plex-mono/latin-400.css';
// The layout and Masterz's own pieces on BeastUI.
import './app.css';

render(<App />, document.getElementById('app')!);
