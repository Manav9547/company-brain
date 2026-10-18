import { useMemo, useState } from "react";
import type { ImpactPath, Relationship } from "../types";

/**
 * The returned investigation subgraph. Not the enterprise graph.
 *
 * Hand-laid SVG rather than a graph library: the shapes here are
 * short chains of two or three hops, a force simulation would add a
 * dependency and a settling animation for no gain, and the spec is
 * explicit about not pulling in a framework for the demo.
 *
 * Two rules the drawing obeys:
 *
 *  - Edges are labelled with the *semantic* predicate (DEPENDS_ON,
 *    CALLS), never the physical RELATES. A reader must see what the
 *    graph claims, not how it is stored.
 *  - An edge whose predicate the validator could not verify is drawn
 *    dashed *and* labelled, because colour and line style alone do
 *    not survive a colour-blind reader or a greyscale projector.
 */

export function edgeKey(rel: Relationship): string {
  return `${rel.source.id}|${rel.rel_type}|${rel.target.id}`;
}

interface Placed {
  id: string;
  name: string;
  type?: string | null;
  x: number;
  y: number;
  depth: number;
}

const COLUMN = 210;
const ROW = 84;
const NODE_W = 160;
const NODE_H = 46;
const PAD = 28;

/** Columns by depth along the path; rows spread within a column. */
function layout(paths: ImpactPath[]) {
  const depth = new Map<string, number>();
  const meta = new Map<string, { name: string; type?: string | null }>();

  for (const path of paths) {
    path.entities.forEach((entity, index) => {
      meta.set(entity.id, { name: entity.name, type: entity.type });
      // Deepest position wins, so a node shared by a one-hop and a
      // two-hop path sits where the longer chain needs it.
      depth.set(entity.id, Math.max(depth.get(entity.id) ?? 0, index));
    });
  }

  const byDepth = new Map<number, string[]>();
  for (const [id, d] of depth) {
    byDepth.set(d, [...(byDepth.get(d) ?? []), id]);
  }

  const placed = new Map<string, Placed>();
  for (const [d, ids] of [...byDepth].sort((a, b) => a[0] - b[0])) {
    ids.sort((a, b) =>
      (meta.get(a)?.name ?? "").localeCompare(meta.get(b)?.name ?? ""),
    );
    ids.forEach((id, row) => {
      placed.set(id, {
        id,
        name: meta.get(id)?.name ?? id,
        type: meta.get(id)?.type,
        depth: d,
        x: PAD + d * COLUMN,
        y: PAD + row * ROW,
      });
    });
  }

  const width =
    PAD * 2 + NODE_W + Math.max(0, ...[...depth.values()]) * COLUMN;
  const rows = Math.max(1, ...[...byDepth.values()].map((v) => v.length));
  const height = PAD * 2 + NODE_H + (rows - 1) * ROW;
  return { placed, width, height };
}

export function ImpactGraph({
  paths,
  selectedPath,
  selectedEdge,
  onSelectEdge,
  onSelectNode,
}: {
  paths: ImpactPath[];
  selectedPath: number | null;
  selectedEdge: string | null;
  onSelectEdge: (key: string) => void;
  onSelectNode: (id: string) => void;
}) {
  const [zoom, setZoom] = useState(1);
  const { placed, width, height } = useMemo(() => layout(paths), [paths]);

  if (paths.length === 0) {
    return (
      <div className="graph-empty">
        <p>No supported path found under the active policy.</p>
        <p className="muted">
          That is a result, not a failure: nothing in the indexed
          documents supports a dependency chain from here.
        </p>
      </div>
    );
  }

  // Edges on the highlighted path, so everything else can recede.
  const onSelected = new Set<string>(
    selectedPath !== null && paths[selectedPath]
      ? paths[selectedPath].relationships.map(edgeKey)
      : [],
  );

  const edges: { rel: Relationship; key: string }[] = [];
  const seen = new Set<string>();
  for (const path of paths) {
    for (const rel of path.relationships) {
      const key = edgeKey(rel);
      if (seen.has(key)) continue;
      seen.add(key);
      edges.push({ rel, key });
    }
  }

  return (
    <div className="graph">
      <div className="graph-toolbar">
        <button
          type="button"
          onClick={() => setZoom((z) => Math.max(0.5, z - 0.15))}
          aria-label="Zoom out"
        >
          −
        </button>
        <button
          type="button"
          onClick={() => setZoom((z) => Math.min(2, z + 0.15))}
          aria-label="Zoom in"
        >
          +
        </button>
        <button type="button" onClick={() => setZoom(1)}>
          Fit
        </button>
        <span className="muted graph-hint">
          Click an edge to read its source passage
        </span>
      </div>

      <div className="graph-scroll">
        <svg
          role="img"
          aria-label={`Dependency graph, ${placed.size} entities, ${edges.length} relationships. An ordered path list follows.`}
          width={width * zoom}
          height={height * zoom}
          viewBox={`0 0 ${width} ${height}`}
        >
          <defs>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
            </marker>
          </defs>

          {edges.map(({ rel, key }) => {
            const a = placed.get(rel.source.id);
            const b = placed.get(rel.target.id);
            if (!a || !b) return null;
            const x1 = a.x + NODE_W;
            const y1 = a.y + NODE_H / 2;
            const x2 = b.x;
            const y2 = b.y + NODE_H / 2;
            const midX = (x1 + x2) / 2;
            const midY = (y1 + y2) / 2;
            const dimmed = onSelected.size > 0 && !onSelected.has(key);
            const classes = [
              "edge",
              dimmed ? "dim" : "",
              selectedEdge === key ? "selected" : "",
              rel.predicate_verified ? "" : "unverified",
            ]
              .filter(Boolean)
              .join(" ");

            return (
              <g
                key={key}
                className={classes}
                onClick={() => onSelectEdge(key)}
                role="button"
                tabIndex={0}
                aria-label={`${rel.source.name} ${rel.rel_type} ${rel.target.name}`}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelectEdge(key);
                  }
                }}
              >
                {/* A wide invisible line so the edge is clickable. */}
                <line
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  className="edge-hit"
                  strokeWidth={16}
                />
                <line
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  markerEnd="url(#arrow)"
                />
                <text x={midX} y={midY - 8} textAnchor="middle">
                  {rel.rel_type}
                  {rel.predicate_verified ? "" : " ⚠"}
                </text>
              </g>
            );
          })}

          {[...placed.values()].map((node) => (
            <g
              key={node.id}
              className="node"
              onClick={() => onSelectNode(node.id)}
              role="button"
              tabIndex={0}
              aria-label={`${node.name}${node.type ? `, ${node.type}` : ""}`}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelectNode(node.id);
                }
              }}
            >
              <rect
                x={node.x}
                y={node.y}
                width={NODE_W}
                height={NODE_H}
                rx={8}
              />
              <text x={node.x + NODE_W / 2} y={node.y + 20} textAnchor="middle">
                {node.name.length > 20
                  ? `${node.name.slice(0, 19)}…`
                  : node.name}
              </text>
              {node.type ? (
                <text
                  x={node.x + NODE_W / 2}
                  y={node.y + 35}
                  textAnchor="middle"
                  className="node-type"
                >
                  {node.type}
                </text>
              ) : null}
            </g>
          ))}
        </svg>
      </div>
    </div>
  );
}
