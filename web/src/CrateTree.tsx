// Serato's crates as a tree: a parent crate opens to its subcrates; choosing any crate shows all the tracks under it.
import { useState } from 'preact/hooks';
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
}) {
  const [open, setOpen] = useState(loadOpen);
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

  // A thin line under every crate with tracks being analysed, filling up as they're done
  const analysed = (n: Node) => {
    const e = props.progress?.[n.name];
    return e && e[0] < e[1] ? Math.round((e[0] / e[1]) * 100) : null;
  };

  const render = (n: Node, depth: number) => (
    <li key={n.name}>
      {/* The whole row opens the crate; the arrow only folds it */}
      <div
        class="crate"
        aria-current={props.selected === n.name}
        style={{ paddingLeft: `${16 + depth * 14}px` }}
        onClick={() => props.onSelect(n.name)}
      >
        {n.children.length > 0 ? (
          <button class="crate-toggle" aria-expanded={open.has(n.name)} aria-label={`Open ${n.label}`} onClick={(e) => {
              e.stopPropagation();
              toggle(n.name);
            }}>
            <svg viewBox="0 0 10 10" width="10" height="10" aria-hidden="true">
              <path d="M3 1.5 L7 5 L3 8.5" fill="none" stroke="currentColor" stroke-width="1.3" />
            </svg>
          </button>
        ) : (
          <span class="crate-toggle" />
        )}
        <button class="crate-name" title={`Changed ${ago(n.latest)}`}>
          {n.label}
        </button>
        <span class="crate-count">{n.total}</span>
      </div>
      {analysed(n) !== null && (
        <div class="mini-progress crate-progress" style={{ marginLeft: `${16 + depth * 14}px` }} aria-hidden="true">
          <span style={{ width: `${analysed(n)}%` }} />
        </div>
      )}
      {n.children.length > 0 && open.has(n.name) && <ul>{n.children.map((c) => render(c, depth + 1))}</ul>}
    </li>
  );

  return <ul class="tree">{sortTree(buildTree(props.crates), props.order).map((n) => render(n, 0))}</ul>;
}
