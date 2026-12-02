// Serato's crates as a tree: a parent crate opens to its subcrates; choosing any crate shows all the tracks under it.
import { useEffect, useRef, useState } from 'preact/hooks';
import { Progress } from '@beastui/preact';
import type { Crate } from './api.ts';

type Node = { name: string; label: string; own: number; total: number; latest: number; children: Node[] };

function buildTree(crates: Crate[]): Node[] {
  const roots: Node[] = [];
  const byName = new Map<string, Node>();
  for (const c of crates) {
    const node: Node = { name: c.name, label: c.parts[c.parts.length - 1], own: c.count, total: c.count, latest: c.modified, children: [] };
    byName.set(c.name, node);
    const parent = byName.get(c.parts.slice(0, -1).join('%%'));
    (parent ? parent.children : roots).push(node);
  }
  const sum = (n: Node): number => (n.total = n.own + n.children.reduce((s, c) => s + sum(c), 0));
  roots.forEach(sum);
  // A parent counts as recent when any of its subcrates is.
  const latest = (n: Node): number => (n.latest = Math.max(n.latest, ...n.children.map(latest)));
  roots.forEach(latest);
  return roots;
}

export type CrateOrder = 'name' | 'recent';

function sortTree(nodes: Node[], order: CrateOrder): Node[] {
  if (order === 'name') return nodes; // the server's order: A–Z, subcrates under their parent
  return [...nodes].sort((a, b) => b.latest - a.latest).map((n) => ({ ...n, children: sortTree(n.children, order) }));
}

const ago = (t: number) => {
  const days = Math.floor((Date.now() / 1000 - t) / 86400);
  return days < 1 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`;
};

const OPEN_KEY = 'masterz.open';

function loadOpen(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(OPEN_KEY) ?? '[]'));
  } catch {
    return new Set();
  }
}

export function CrateTree(props: {
  crates: Crate[];
  selected: string | null;
  order: CrateOrder;
  onSelect: (name: string) => void;
  progress: Record<string, [number, number]> | null; // crates being analysed (subcrates included): [done, total]
  job: { crate: string; pct: number } | null; // the crate being mastered, restored, replaced into or added to
}) {
  const [open, setOpen] = useState(loadOpen);
  // A–Z ⇄ recent moves every crate: bring the open one back into view, in the middle of the sidebar
  const list = useRef<HTMLUListElement>(null);
  const firstOrder = useRef(true);
  useEffect(() => {
    if (firstOrder.current) return void (firstOrder.current = false);
    list.current?.querySelector('.b-tree-name[aria-current="true"]')?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [props.order]);
  const toggle = (name: string) => {
    const next = new Set(open);
    next.has(name) ? next.delete(name) : next.add(name);
    setOpen(next);
    try {
      localStorage.setItem(OPEN_KEY, JSON.stringify([...next]));
    } catch {
      /* private window: the tree just forgets */
    }
  };

  // A thin line under every crate with work going on, filling up as it's done: the job's crate, or tracks being analysed
  const analysed = (n: Node) => {
    if (props.job?.crate === n.name) return props.job.pct;
    const e = props.progress?.[n.name];
    return e && e[0] < e[1] ? Math.round((e[0] / e[1]) * 100) : null;
  };

  // BeastUI's tree classes (b-tree), not its <Tree>: each row needs its analysis line under the name.
  const render = (n: Node, depth: number) => {
    const pct = analysed(n);
    return (
      <li key={n.name}>
        <div class="b-tree-row" style={{ '--b-tree-level': depth }}>
          {n.children.length > 0 && (
            <button type="button" class="b-tree-toggle" aria-expanded={open.has(n.name)} aria-label={`Open ${n.label}`} onClick={() => toggle(n.name)}>
              <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M9 6l6 6-6 6" />
              </svg>
            </button>
          )}
          <button
            type="button"
            class="b-tree-name"
            aria-current={props.selected === n.name ? 'true' : undefined}
            title={`Changed ${ago(n.latest)}`}
            onClick={() => props.onSelect(n.name)}
          >
            {n.label}
          </button>
          <span class="b-tree-count">{n.total}</span>
          {pct !== null && <Progress class="mz-tree-progress" size="thin" value={pct} aria-label={props.job?.crate === n.name ? `Working on ${n.label}` : `Analysing ${n.label}`} />}
        </div>
        {n.children.length > 0 && open.has(n.name) && <ul>{n.children.map((c) => render(c, depth + 1))}</ul>}
      </li>
    );
  };

  return (
    <ul class="b-tree" aria-label="Crates" ref={list}>
      {sortTree(buildTree(props.crates), props.order).map((n) => render(n, 0))}
    </ul>
  );
}
