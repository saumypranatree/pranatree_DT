/**
 * "How it works" flow: store sensors / cameras (planned) -> data link (planned) -> digital twin (Isaac Sim, with the
 * simulation that feeds it today) <-> live stream <-> dashboard. Inline SVG, colours from theme.css variables
 * (classes in app.css). Two drawings of the same flow: left-to-right on wide screens, top-to-bottom on phones.
 */

interface FlowNode {
  x: number; y: number; w: number; h: number;
  kicker: string;
  title: string;
  sub: string[];
  kind: 'planned' | 'twin' | 'live' | 'sim';
}

interface FlowEdge { d: string; kind: 'planned' | 'live'; both?: boolean }

const NODES = {
  sensors: { kicker: 'In the store · planned', title: 'Sensors & cameras', sub: ['temperature, doors,', 'shelves, air, power, people'], kind: 'planned' },
  link: { kicker: 'Data link · planned', title: 'MQTT / AWS IoT', sub: ['small messages,', 'one per reading'], kind: 'planned' },
  twin: { kicker: 'NVIDIA Isaac Sim', title: 'Digital twin', sub: ['3D store, live values,', 'camera + lights'], kind: 'twin' },
  stream: { kicker: 'Live stream', title: 'Video + data', sub: ['WebRTC, same link', 'both ways'], kind: 'live' },
  dash: { kicker: 'You', title: 'Dashboard', sub: ['any browser: pages,', 'alerts, 3D view'], kind: 'live' },
  sim: { kicker: 'Today', title: 'Simulation', sub: ['shoppers, fridges,', 'store air, power'], kind: 'sim' },
} as const;

type Key = keyof typeof NODES;
const at = (k: Key, x: number, y: number, w: number, h: number): FlowNode =>
  ({ ...NODES[k], sub: [...NODES[k].sub], x, y, w, h });

// wide: five boxes in a row, the simulation under the twin
const WIDE = {
  vb: '0 0 1000 268',
  nodes: [at('sensors', 4, 30, 176, 100), at('link', 210, 30, 176, 100), at('twin', 416, 30, 176, 100),
    at('stream', 622, 30, 176, 100), at('dash', 828, 30, 168, 100), at('sim', 416, 176, 176, 88)],
  edges: [
    { d: 'M180 80H206', kind: 'planned' },
    { d: 'M386 80H412', kind: 'planned' },
    { d: 'M596 80H618', kind: 'live', both: true },
    { d: 'M802 80H824', kind: 'live', both: true },
    { d: 'M504 176V134', kind: 'live' },
  ] as FlowEdge[],
};

// phone: top to bottom, the simulation beside the twin
const TALL = {
  vb: '0 0 360 590',
  nodes: [at('sensors', 4, 4, 352, 88), at('link', 4, 122, 352, 88), at('twin', 4, 240, 214, 100),
    at('sim', 236, 246, 120, 88), at('stream', 4, 370, 352, 88), at('dash', 4, 488, 352, 88)],
  edges: [
    { d: 'M180 92V118', kind: 'planned' },
    { d: 'M111 210V236', kind: 'planned' },
    { d: 'M236 290H222', kind: 'live' },
    { d: 'M111 344V366', kind: 'live', both: true },
    { d: 'M180 462V484', kind: 'live', both: true },
  ] as FlowEdge[],
};

function Node({ n }: { n: FlowNode }) {
  const cx = n.x + 14;
  const narrow = n.w < 150;
  return (
    <g className={`flow-node flow-${n.kind}`}>
      <rect x={n.x} y={n.y} width={n.w} height={n.h} rx={10} />
      <text x={cx} y={n.y + 22} className="flow-kicker">{n.kicker}</text>
      <text x={cx} y={n.y + 45} className="flow-title" style={narrow ? { fontSize: 17 } : undefined}>{n.title}</text>
      {n.sub.map((s, i) => (
        <text key={s} x={cx} y={n.y + 66 + i * 16} className="flow-sub" style={narrow ? { fontSize: 12 } : undefined}>{s}</text>
      ))}
    </g>
  );
}

function Drawing({ layout, className, idp }: { layout: typeof WIDE; className: string; idp: string }) {
  return (
    <svg className={`flow-svg ${className}`} viewBox={layout.vb} role="img"
      aria-label="Flow: sensors and cameras in the store (planned) send data over MQTT or AWS IoT (planned) to the digital twin in NVIDIA Isaac Sim, which today is fed by its own simulation; the twin streams video and live data to the dashboard in your browser, and your clicks go back the same way.">
      <defs>
        <marker id={`${idp}-live`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" className="flow-head-live" />
        </marker>
        <marker id={`${idp}-planned`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" className="flow-head-planned" />
        </marker>
      </defs>
      {layout.edges.map((e) => (
        <path key={e.d} d={e.d} className={`flow-edge flow-edge-${e.kind}`} markerEnd={`url(#${idp}-${e.kind})`}
          markerStart={e.both ? `url(#${idp}-${e.kind})` : undefined} />
      ))}
      {layout.nodes.map((n) => <Node key={n.title} n={n} />)}
    </svg>
  );
}

export function FlowDiagram() {
  return (
    <figure className="flow">
      <Drawing layout={WIDE} className="flow-wide" idp="flow-w" />
      <Drawing layout={TALL} className="flow-tall" idp="flow-t" />
      <figcaption className="flow-legend">
        <span><i className="flow-key flow-key-live" />working today</span>
        <span><i className="flow-key flow-key-planned" />planned (real sensors)</span>
      </figcaption>
    </figure>
  );
}
