import { useEffect, useMemo, useRef, useState } from "react";
import type { GraphLink } from "../types";

/**
 * An interactive neighbourhood graph.
 *
 * Why no graph library: measured neighbourhoods in this corpus are
 * 2–13 nodes. A force simulation would add a dependency, a settling
 * animation and its own keyboard model to lay out a dozen nodes that
 * a radial placement handles exactly. Keyboard navigation is a hard
 * requirement here and library defaults are usually the weakest part;
 * owning the SVG keeps it straightforward. Candidates considered and
 * rejected on that basis: @xyflow/react, cytoscape, vis-network,
 * sigma, d3-force.
 *
 * Nothing is laid out that the API did not return. Node positions are
 * geometry; every name, type, predicate and direction comes from the
 * response.
 */

export interface GraphNode {
  id: string;
  name: string;
  type: string | null;
  focus: boolean;
}

export interface GraphEdge {
  key: string;
  source: string;
  target: string;
  relType: string;
  /** null when the endpoint does not report verification at all. */
  predicateVerified: boolean | null;
  link: GraphLink;
}

/** Derive nodes and edges from relationships. Pure, so it is testable. */
export function buildGraph(
  relationships: GraphLink[],
  focusId: string | null,
): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const nodes = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const seen = new Set<string>();

  const remember = (ref: { id: string; name: string; type?: string | null }) => {
    if (!nodes.has(ref.id)) {
      nodes.set(ref.id, {
        id: ref.id,
        name: ref.name,
        type: ref.type ?? null,
        focus: ref.id === focusId,
      });
    }
  };

  for (const rel of relationships) {
    remember(rel.source);
    remember(rel.target);
    // Direction is part of identity: A->B and B->A are different
    // claims and must not collapse into one edge.
    const key = `${rel.source.id}|${rel.relType}|${rel.target.id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    edges.push({
      key,
      source: rel.source.id,
      target: rel.target.id,
      relType: rel.relType,
      predicateVerified: rel.predicateVerified,
      link: rel,
    });
  }

  return { nodes: [...nodes.values()], edges };
}

/** Focus at the centre, everything else on a ring around it. */
export function radialLayout(
  nodes: GraphNode[],
  width: number,
  height: number,
): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  const cx = width / 2;
  const cy = height / 2;
  const focus = nodes.find((n) => n.focus);
  const others = nodes.filter((n) => !n.focus);

  if (focus) positions.set(focus.id, { x: cx, y: cy });

  const radius = Math.min(width, height) / 2 - 90;
  const count = Math.max(others.length, 1);
  others.forEach((node, index) => {
    // Start at the top and go clockwise, so a one-node neighbourhood
    // sits directly above the focus rather than off to the right.
    const angle = (index / count) * Math.PI * 2 - Math.PI / 2;
    positions.set(node.id, {
      x: cx + Math.cos(angle) * radius,
      y: cy + Math.sin(angle) * radius,
    });
  });

  if (!focus && others.length > 0) {
    // No focus node in the data: centre the ring anyway.
    const first = others[0];
    positions.set(first.id, { x: cx, y: cy });
  }
  return positions;
}

/** Colour per entity type, paired with a visible type label. */
export function typeClass(type: string | null): string {
  const key = (type ?? "").toLowerCase();
  if (["service", "component", "system"].includes(key)) return "t-service";
  if (["pipeline", "process"].includes(key)) return "t-pipeline";
  if (["data", "dataset"].includes(key)) return "t-data";
  if (["team", "person", "role", "customer"].includes(key)) return "t-people";
  if (["document", "decision", "record", "incident"].includes(key))
    return "t-record";
  return "t-unknown";
}

const W = 980;
const H = 560;
const NODE_W = 150;
const NODE_H = 44;

export function EntityGraph({
  relationships,
  focusId,
  selectedNode,
  selectedEdge,
  onSelectNode,
  onSelectEdge,
  onExpand,
}: {
  relationships: GraphLink[];
  focusId: string | null;
  selectedNode: string | null;
  selectedEdge: string | null;
  onSelectNode: (id: string) => void;
  onSelectEdge: (key: string) => void;
  onExpand: (id: string) => void;
}) {
  const { nodes, edges } = useMemo(
    () => buildGraph(relationships, focusId),
    [relationships, focusId],
  );

  const base = useMemo(() => radialLayout(nodes, W, H), [nodes]);
  const [moved, setMoved] = useState<Record<string, { x: number; y: number }>>({});
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const [dragging, setDragging] = useState<string | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const pan = useRef<{ x: number; y: number } | null>(null);

  // A new neighbourhood invalidates hand-placed positions.
  useEffect(() => {
    setMoved({});
    setView({ x: 0, y: 0, k: 1 });
  }, [focusId, relationships]);

  const at = (id: string) =>
    moved[id] ?? base.get(id) ?? { x: W / 2, y: H / 2 };

  /** Client pixels -> SVG units, so dragging tracks the cursor at any zoom. */
  function toSvg(event: { clientX: number; clientY: number }) {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect) return { x: 0, y: 0 };
    const scaleX = W / rect.width;
    const scaleY = H / rect.height;
    return {
      x: (event.clientX - rect.left) * scaleX,
      y: (event.clientY - rect.top) * scaleY,
    };
  }

  function onPointerMove(event: React.PointerEvent) {
    if (dragging) {
      const point = toSvg(event);
      setMoved((previous) => ({
        ...previous,
        [dragging]: {
          x: (point.x - view.x) / view.k - NODE_W / 2,
          y: (point.y - view.y) / view.k - NODE_H / 2,
        },
      }));
      return;
    }
    if (pan.current) {
      const point = toSvg(event);
      setView((v) => ({
        ...v,
        x: v.x + (point.x - pan.current!.x),
        y: v.y + (point.y - pan.current!.y),
      }));
      pan.current = point;
    }
  }

  function endDrag(event: React.PointerEvent) {
    if (dragging || pan.current) {
      (event.target as Element).releasePointerCapture?.(event.pointerId);
    }
    setDragging(null);
    pan.current = null;
  }

  function zoom(factor: number) {
    setView((v) => ({ ...v, k: Math.min(2.4, Math.max(0.4, v.k * factor)) }));
  }

  function reset() {
    setMoved({});
    setView({ x: 0, y: 0, k: 1 });
  }

  if (nodes.length === 0) {
    return (
      <div className="graph-empty">
        <span className="empty-glyph" aria-hidden="true">
          ◌
        </span>
        <p>No connected relationships returned for this entity.</p>
        <p className="muted small">
          The graph holds the entity, but no one-hop context came back for
          it. That is an absence of recorded relationships, not proof there
          are none.
        </p>
      </div>
    );
  }

  return (
    <div className="entity-graph">
      <div className="graph-toolbar">
        <button type="button" onClick={() => zoom(1 / 1.2)} aria-label="Zoom out">
          −
        </button>
        <button type="button" onClick={() => zoom(1.2)} aria-label="Zoom in">
          +
        </button>
        <button type="button" onClick={reset}>
          Reset
        </button>
        <span className="muted graph-hint">
          Drag a node to move it · drag the canvas to pan · Enter selects ·
          E expands
        </span>
      </div>

      <svg
        ref={svgRef}
        className={`entity-canvas${pan.current ? " panning" : ""}`}
        viewBox={`0 0 ${W} ${H}`}
        role="application"
        aria-label={`Neighbourhood graph: ${nodes.length} entities, ${edges.length} relationships. A list of the same relationships follows.`}
        onPointerDown={(event) => {
          if (event.target === svgRef.current) {
            pan.current = toSvg(event);
          }
        }}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerLeave={endDrag}
        onWheel={(event) => {
          if (!event.ctrlKey) return; // let the page scroll normally
          event.preventDefault();
          zoom(event.deltaY < 0 ? 1.1 : 1 / 1.1);
        }}
      >
        <defs>
          <marker
            id="eg-arrow"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
          </marker>
        </defs>

        <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
          {edges.map((edge) => {
            const a = at(edge.source);
            const b = at(edge.target);
            const x1 = a.x + NODE_W / 2;
            const y1 = a.y + NODE_H / 2;
            const x2 = b.x + NODE_W / 2;
            const y2 = b.y + NODE_H / 2;
            const near =
              selectedNode === edge.source || selectedNode === edge.target;
            const dim = selectedNode !== null && !near;
            const classes = [
              "eg-edge",
              dim ? "dim" : "",
              selectedEdge === edge.key ? "selected" : "",
              edge.predicateVerified === false ? "unverified" : "",
              edge.predicateVerified === null ? "unreported" : "",
            ]
              .filter(Boolean)
              .join(" ");

            return (
              <g
                key={edge.key}
                className={classes}
                role="button"
                tabIndex={0}
                aria-label={`${edge.link.source.name} ${edge.relType} ${edge.link.target.name}${
                  edge.predicateVerified === false
                    ? ", predicate not verified"
                    : edge.predicateVerified === null
                      ? ", verification not reported"
                      : ""
                }`}
                onClick={() => onSelectEdge(edge.key)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelectEdge(edge.key);
                  }
                }}
              >
                <line x1={x1} y1={y1} x2={x2} y2={y2} className="eg-hit" />
                <line
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  markerEnd="url(#eg-arrow)"
                />
                <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 - 6} textAnchor="middle">
                  {edge.relType}
                  {edge.predicateVerified === false ? " ⚠" : ""}
                </text>
              </g>
            );
          })}

          {nodes.map((node) => {
            const point = at(node.id);
            const isSelected = selectedNode === node.id;
            const neighbour =
              selectedNode !== null &&
              edges.some(
                (e) =>
                  (e.source === selectedNode && e.target === node.id) ||
                  (e.target === selectedNode && e.source === node.id),
              );
            const classes = [
              "eg-node",
              typeClass(node.type),
              node.focus ? "focus" : "",
              isSelected ? "selected" : "",
              selectedNode !== null && !isSelected && !neighbour ? "dim" : "",
            ]
              .filter(Boolean)
              .join(" ");

            return (
              <g
                key={node.id}
                className={classes}
                transform={`translate(${point.x} ${point.y})`}
                role="button"
                tabIndex={0}
                aria-label={`${node.name}${node.type ? `, ${node.type}` : ""}${
                  node.focus ? ", focused entity" : ""
                }`}
                aria-pressed={isSelected}
                onPointerDown={(event) => {
                  event.stopPropagation();
                  setDragging(node.id);
                  (event.target as Element).setPointerCapture?.(event.pointerId);
                }}
                onClick={() => onSelectNode(node.id)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelectNode(node.id);
                  }
                  if (event.key.toLowerCase() === "e") {
                    event.preventDefault();
                    onExpand(node.id);
                  }
                }}
                onDoubleClick={() => onExpand(node.id)}
              >
                <rect width={NODE_W} height={NODE_H} rx={9} />
                <text x={NODE_W / 2} y={19} textAnchor="middle" className="eg-name">
                  {node.name.length > 19
                    ? `${node.name.slice(0, 18)}…`
                    : node.name}
                </text>
                <text
                  x={NODE_W / 2}
                  y={33}
                  textAnchor="middle"
                  className="eg-type"
                >
                  {(node.type ?? "unknown").toUpperCase()}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
