import { html, useEffect, useLayoutEffect, useRef, useState, mm, clamp } from "./lib.js";
import { Dim, bounds, extent, outline, stock, toolFor } from "./shapes.js";

const snapTo = (v, grid) => Math.round(v / grid) * grid;
const tidy = (v) => Math.round(v * 1000) / 1000;

/** Hatched wood with the cuts removed: what a saw through the middle would show. */
export function Section({ features, k, x0, width, top, thickness, active, radius, id }) {
  const height = thickness * k;
  return html`<g>
    <defs>
      <pattern id=${id} width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V7" class="hatch" /></pattern>
    </defs>
    <rect x="0" y=${top} width=${width} height=${height} class="wood" />
    <rect x="0" y=${top} width=${width} height=${height} fill=${`url(#${id})`} />
    ${features.map((f) => {
      const [u0, u1] = extent(f, radius(f));
      const depth = f.through ? height : Math.min(f.depth * k, height);
      return html`<rect key=${f.id} x=${x0 + u0 * k} y=${top - 1} width=${(u1 - u0) * k} height=${depth + 1} class="void" />`;
    })}
    ${features.map((f) => {
      const [u0, u1] = extent(f, radius(f));
      const depth = f.through ? height : Math.min(f.depth * k, height);
      return html`<path key=${f.id} d=${`M${x0 + u0 * k},${top}v${depth}h${(u1 - u0) * k}v${-depth}`} class=${`profile ${active === f.id ? "active" : ""}`} />`;
    })}
    <path d=${`M0,${top}H${width}`} class="surface" />
  </g>`;
}

const Outline = ({ f, k, active, radius, ...rest }) => {
  const o = outline(f, k);
  return o.path
    ? html`<g ...${rest}><path d=${o.path} class=${`groove ${active ? "active" : ""}`} stroke-width=${radius * 2 * k} /><path d=${o.path} class="spine" /></g>`
    : html`<rect ...${o.rect} class=${`cut ${active ? "active" : ""}`} ...${rest} />`;
};

/** Fixed drawing with every size on it, for the door sheet. */
export function Detail({ hardware, side, machine, thickness, width = 460 }) {
  const features = hardware.features.filter((f) => (f.side === "face") === (side === "face"));
  if (!features.length) return null;
  const radius = (f) => (toolFor(machine, side, f.tool)?.diameter || 8) / 2;
  const [u0, u1, v0, v1] = bounds(features, 6);
  const lengths = [...new Map(features.filter((f) => f.shape !== "groove").map((f) => [mm(extent(f)[0]) + mm(extent(f)[1]), f])).values()].sort((p, q) => p.length - q.length);
  const widths = [...new Map(features.filter((f) => f.shape !== "groove").map((f) => [mm(extent(f)[2]) + mm(extent(f)[3]), f])).values()].sort((p, q) => p.width - q.width);
  const depths = [...new Map(features.map((f) => [f.through ? "through" : f.depth, f])).values()].sort((p, q) => p.depth - q.depth);
  const deepest = Math.max(...features.map((f) => (f.through ? thickness : f.depth)));
  const right = 46 + 44 * Math.max(widths.length, depths.length);
  const k = Math.min((width - right - 24) / (u1 - u0 + 24), 2.4);
  const x0 = 14 + (12 - u0) * k;
  const body = (u1 - u0 + 24) * k + 14;
  const top = 14 + 20 * lengths.length;
  const low = side === "face" ? v0 - 14 : stock(hardware, side)[0] * (thickness / 40);
  const high = side === "face" ? v1 + 14 : stock(hardware, side)[1] * (thickness / 40);
  const shown = Math.min(deepest + 8, side === "face" ? thickness : 1e9);
  const plan = top + shown * k + 26 - low * k;
  const height = plan + high * k + 14;
  const id = `hatch-${hardware.id}-${side}`;
  return html`<svg class="sheet-detail" width=${width} height=${height} viewBox=${`0 0 ${width} ${height}`}>
    <svg x="14" y="0" width=${body - 14} height=${height} viewBox=${`14 0 ${body - 14} ${height}`}>
      <${Section} features=${features} k=${k} x0=${x0} width=${body} top=${top} thickness=${shown} radius=${radius} id=${id} />
      <rect x="0" y=${plan + low * k} width=${body} height=${(high - low) * k} class="wood" />
      <g transform=${`translate(${x0},${plan})`}>${features.map((f) => html`<${Outline} key=${f.id} f=${f} k=${k} radius=${radius(f)} />`)}</g>
      <path d=${`M${x0 + hardware.datum * k},${top - 6}V${plan + high * k}`} class="datum" />
    </svg>
    ${lengths.map((f, i) => {
      const [a, b] = extent(f);
      return html`<${Dim} key=${f.id} from=${x0 + a * k} to=${x0 + b * k} y=${top - 8 - 20 * i} base=${top} text=${f.shape === "hole" ? `Ø${mm(f.width)}` : mm(b - a)} />`;
    })}
    ${depths.map((f, i) => html`<${Dim} key=${f.id} from=${top} to=${top + (f.through ? shown : f.depth) * k} x=${body + 12 + 44 * i} base=${body - 8} text=${f.through ? "thru" : mm(f.depth)} />`)}
    ${widths.map((f, i) => {
      const [, , a, b] = extent(f);
      return html`<${Dim} key=${f.id} from=${plan + a * k} to=${plan + b * k} x=${body + 12 + 44 * i} base=${body - 8} text=${mm(b - a)} />`;
    })}
  </svg>`;
}

export const TOOLS = [
  ["select", "Select", "Move and resize"],
  ["slot", "Slot", "Drag from corner to corner. Round ends"],
  ["pocket", "Pocket", "Drag from corner to corner. Square with corner radius"],
  ["hole", "Hole", "Click, or drag from the middle to size it"],
  ["groove", "Groove", "Click each point. Enter or double-click to finish"],
];

/**
 * The drawing surface. Section on top, plan below, sharing one scale along the door.
 * `change(id, values, tag)` edits a cut, `add(cut)` creates one.
 */
export function Board({ hardware, side, machine, selected, onSelect, change, add, remove, mode, setMode, grid }) {
  const root = useRef();
  const [size, setSize] = useState([800, 480]);
  const [camera, setCamera] = useState(null);
  const [drag, setDrag] = useState(null);
  const [trail, setTrail] = useState([]);
  const [cursor, setCursor] = useState(null);
  const features = hardware.features.filter((f) => (f.side === "face") === (side === "face"));
  const radius = (f) => (toolFor(machine, side, f.tool)?.diameter || 8) / 2;
  const [wood0, wood1] = stock(hardware, side);
  const thickness = side === "face" ? 40 : Math.max(60, ...features.map((f) => f.depth + 12));

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize([entry.contentRect.width, entry.contentRect.height]));
    observer.observe(root.current);
    return () => observer.disconnect();
  }, []);

  const fit = () => {
    const [u0, u1, v0, v1] = bounds(features, 6);
    const low = Math.min(v0, side === "face" ? v0 : wood0), high = Math.max(v1, side === "face" ? v1 : wood1);
    const k = Math.min((size[0] - 190) / Math.max(u1 - u0, 80), (size[1] - 150) / (thickness + high - low), 6);
    return { k, u: (u0 + u1) / 2, v: (low + high) / 2 };
  };
  useEffect(() => setCamera(null), [hardware.id, side, size[0], size[1]]);
  useEffect(() => { setTrail([]); }, [mode, hardware.id]);
  const auto = useRef();
  // Keep the scale still while something is dragged, otherwise the drawing slides under the hand.
  if (!drag || !auto.current) auto.current = fit();
  const { k, u: cu, v: cv } = camera || auto.current;
  const x0 = size[0] / 2 - 25 - cu * k;
  const top = 58;
  const split = top + thickness * k + 40;
  const y0 = split + (size[1] - split) / 2 - cv * k - 6;
  const active = features.find((f) => f.id === selected);

  const point = (event) => {
    const box = root.current.getBoundingClientRect();
    return { u: (event.clientX - box.left - x0) / k, v: (event.clientY - box.top - y0) / k, d: (event.clientY - box.top - top) / k };
  };
  const snapped = (p) => ({ u: tidy(snapTo(p.u, grid)), v: tidy(snapTo(p.v, grid)) });

  const zoom = (event) => {
    event.preventDefault();
    const factor = Math.exp(-event.deltaY * 0.0015);
    const p = point(event);
    const next = clamp(k * factor, 0.2, 30);
    setCamera({ k: next, u: p.u + ((cu - p.u) * k) / next, v: cv });
  };
  useEffect(() => {
    const node = root.current;
    node.addEventListener("wheel", zoom, { passive: false });
    return () => node.removeEventListener("wheel", zoom);
  });

  const finish = (points = trail) => {
    setTrail([]);
    if (points.length < 2) return;
    add({ shape: "groove", points });
  };
  useLayoutEffect(() => {
    const press = (e) => {
      if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || document.querySelector("dialog[open]")) return;
      if (e.key === "Escape") return trail.length ? setTrail([]) : mode !== "select" ? setMode("select") : onSelect(null);
      if (e.key === "Enter" && trail.length) return finish();
      if (!active) return;
      if (e.key === "Delete" || e.key === "Backspace") return remove(active.id);
      const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!step) return;
      e.preventDefault();
      shift(active, step[0] * grid * (e.shiftKey ? 10 : 1), step[1] * grid * (e.shiftKey ? 10 : 1), `keys-${active.id}`);
    };
    addEventListener("keydown", press);
    return () => removeEventListener("keydown", press);
  });
  const shift = (f, du, dv, tag) =>
    change(f.id, f.shape === "groove" ? { points: f.points.map(([u, v]) => [tidy(u + du), tidy(v + dv)]) } : { u: tidy(f.u + du), v: tidy(f.v + dv) }, tag);

  const down = (event) => {
    if (event.button > 1) return;
    const p = point(event), at = snapped(p);
    const grip = event.target.closest("[data-grip]")?.dataset.grip;
    const hit = event.target.closest("[data-cut]")?.dataset.cut;
    root.current.setPointerCapture(event.pointerId);
    const tag = `drag-${event.timeStamp}`;
    if (event.button === 1) return setDrag({ kind: "pan", x: event.clientX, y: event.clientY, u: cu, v: cv, k });
    if (grip) return setDrag({ kind: grip, f: active, p, tag });
    if (mode === "groove") return setTrail((t) => (t.length && t.at(-1)[0] === at.u && t.at(-1)[1] === at.v ? t : [...t, [at.u, at.v]]));
    if (mode !== "select") return setDrag({ kind: "draw", p: at, q: at });
    if (hit) {
      onSelect(hit);
      return setDrag({ kind: "move", f: features.find((f) => f.id === hit), p, tag });
    }
    onSelect(null);
    setDrag({ kind: "pan", x: event.clientX, y: event.clientY, u: cu, v: cv, k });
  };
  const move = (event) => {
    const p = point(event);
    setCursor(snapped(p));
    if (!drag) return;
    const { kind, f, tag } = drag;
    if (kind === "pan") return setCamera({ k: drag.k, u: drag.u - (event.clientX - drag.x) / k, v: drag.v - (event.clientY - drag.y) / k });
    if (kind === "draw") return setDrag({ ...drag, q: snapped(p) });
    if (kind === "move") {
      const anchor = f.shape === "groove" ? f.points[0] : [f.u, f.v];
      const du = snapTo(anchor[0] + p.u - drag.p.u, grid) - anchor[0], dv = snapTo(anchor[1] + p.v - drag.p.v, grid) - anchor[1];
      if (Math.hypot(p.u - drag.p.u, p.v - drag.p.v) * k < 3 && !drag.moved) return;
      drag.moved = true;
      return shift(f, du, dv, tag);
    }
    const floor = Math.max(1, grid);
    if (kind === "length") return change(f.id, f.shape === "hole" ? { width: Math.max(floor, tidy(snapTo(Math.abs(p.u - f.u) * 2, grid))) } : { length: Math.max(floor, tidy(snapTo(Math.abs(p.u - f.u) * 2, grid))) }, tag);
    if (kind === "width") return change(f.id, { width: Math.max(floor, tidy(snapTo(Math.abs(p.v - f.v) * 2, grid))) }, tag);
    if (kind === "depth") return change(f.id, { depth: clamp(tidy(snapTo(p.d, grid)), Math.min(0.5, grid), 400) }, tag);
    if (kind.startsWith("point")) {
      const n = +kind.slice(5);
      const q = snapped(p);
      return change(f.id, { points: f.points.map((o, i) => (i === n ? [q.u, q.v] : o)) }, tag);
    }
  };
  const shapeOf = ({ p, q }) => {
    if (mode === "hole") {
      const r = Math.hypot(q.u - p.u, q.v - p.v);
      return { shape: "hole", u: p.u, v: p.v, width: r * k < 5 ? 20 : tidy(snapTo(r * 2, grid)) };
    }
    return { shape: mode, u: tidy((p.u + q.u) / 2), v: tidy((p.v + q.v) / 2), length: tidy(Math.abs(q.u - p.u)), width: tidy(Math.abs(q.v - p.v)) };
  };
  const release = () => {
    if (drag?.kind === "draw") {
      const cut = shapeOf(drag);
      if (cut.shape === "hole" || (cut.length >= 2 && cut.width >= 2)) add(cut);
    }
    setDrag(null);
  };

  const step = [1, 2, 5, 10, 20, 50, 100].find((s) => s * k > 14) || 200;
  const preview = drag?.kind === "draw" && shapeOf(drag);
  const e = active && extent(active, radius(active));
  return html`<svg class=${`board mode-${mode}`} ref=${root} onPointerDown=${down} onPointerMove=${move} onPointerUp=${release} onPointerCancel=${() => setDrag(null)}
    onPointerLeave=${() => setCursor(null)} onDblClick=${() => mode === "groove" && finish()}>
    <defs>
      <pattern id="grid" width=${step * k} height=${step * k} x=${x0} y=${y0} patternUnits="userSpaceOnUse"><path d=${`M0 0H${step * k}M0 0V${step * k}`} class="gridline" /></pattern>
      <clipPath id="plan-area"><rect x="0" y=${split - 16} width=${size[0]} height=${Math.max(0, size[1] - split + 16)} /></clipPath>
    </defs>
    <${Section} features=${features} k=${k} x0=${x0} width=${size[0]} top=${top} thickness=${thickness} active=${selected} radius=${radius} id="board-hatch" />
    <g clip-path="url(#plan-area)">
      <rect x="0" y=${y0 + wood0 * k} width=${size[0]} height=${(wood1 - wood0) * k} class="wood" />
      <rect x="0" y=${split - 16} width=${size[0]} height=${Math.max(0, size[1] - split + 16)} fill="url(#grid)" />
      <path d=${`M0,${y0 + wood0 * k}H${size[0]}${side === "face" ? "" : `M0,${y0 + wood1 * k}H${size[0]}`}`} class="surface" />
      ${side !== "face" && html`<path d=${`M0,${y0 + ((wood0 + wood1) / 2) * k}H${size[0]}`} class="axis" />`}
      ${side === "face" && html`<path d=${`M0,${y0}H${size[0]}`} class="axis" />`}
      <g transform=${`translate(${x0},${y0})`}>
        ${features.map((f) => html`<${Outline} key=${f.id} f=${f} k=${k} radius=${radius(f)} active=${f.id === selected} data-cut=${f.id} />`)}
        ${preview && html`<${Outline} f=${{ radius: 8, ...preview }} k=${k} radius=${4} active=${true} />`}
        ${trail.length > 0 && html`<path class="spine active" d=${[...trail, ...(cursor ? [[cursor.u, cursor.v]] : [])].map(([u, v], i) => `${i ? "L" : "M"}${u * k},${v * k}`).join("")} />
          ${trail.map(([u, v], i) => html`<circle key=${i} cx=${u * k} cy=${v * k} r="3.5" class="grip" />`)}`}
      </g>
    </g>
    <text x="14" y="22" class="caption">Section</text>
    <text x="14" y=${split - 2} class="caption">${side === "face" ? "Door face, lock edge at the top" : "Edge, machined face at the top"}</text>
    <text x="14" y=${size[1] - 14} class="caption">← top of door</text>
    <g class="datum-mark"><path d=${`M${x0 + hardware.datum * k},${top - 14}V${size[1]}`} class="datum" />
      <text x=${x0 + hardware.datum * k + 6} y=${size[1] - 14}>measured from here</text></g>
    ${active && html`<g>
      ${active.shape !== "groove" && html`
        <${Dim} from=${x0 + e[0] * k} to=${x0 + e[1] * k} y=${top - 22} base=${top} text=${active.shape === "hole" ? `Ø${mm(active.width)}` : mm(active.length)} />
        ${active.shape !== "hole" && html`<${Dim} from=${y0 + e[2] * k} to=${y0 + e[3] * k} x=${x0 + e[1] * k + 26} base=${x0 + e[1] * k + 6} text=${mm(active.width)} />`}
        <circle data-grip="length" cx=${x0 + e[1] * k} cy=${y0 + active.v * k} r="6" class="grip ew" />
        ${active.shape !== "hole" && html`<circle data-grip="width" cx=${x0 + active.u * k} cy=${y0 + e[3] * k} r="6" class="grip ns" />`}`}
      ${active.shape === "groove" && active.points.map(([u, v], i) => html`<circle key=${i} data-grip=${`point${i}`} cx=${x0 + u * k} cy=${y0 + v * k} r="6" class="grip" />`)}
      ${!active.through && html`
        <${Dim} from=${top} to=${top + active.depth * k} x=${x0 + e[1] * k + 26} base=${x0 + e[1] * k + 4} text=${mm(active.depth)} />
        <circle data-grip="depth" cx=${x0 + ((e[0] + e[1]) / 2) * k} cy=${top + active.depth * k} r="6" class="grip ns" />`}
    </g>`}
    ${cursor && html`<text x=${size[0] - 14} y=${size[1] - 14} text-anchor="end" class="caption">along ${mm(cursor.u)}, across ${mm(cursor.v)}</text>`}
  </svg>`;
}
