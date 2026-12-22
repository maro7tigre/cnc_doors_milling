import { html, mm } from "./lib.js";

/** Plan outline of a feature as SVG attributes, u to the right and v down. */
export function outline(f, scale = 1) {
  if (f.shape === "groove") {
    const d = f.points.map(([u, v], i) => `${i ? "L" : "M"}${u * scale},${v * scale}`).join("") + (f.closed ? "Z" : "");
    return { path: d };
  }
  const l = f.shape === "hole" ? f.width : f.length, w = f.width;
  const r = f.shape === "pocket" ? Math.min(f.radius, l / 2, w / 2) : Math.min(l, w) / 2;
  return { rect: { x: (f.u - l / 2) * scale, y: (f.v - w / 2) * scale, width: l * scale, height: w * scale, rx: r * scale, ry: r * scale } };
}

export function extent(f, radius = 4) {
  if (f.shape === "groove") {
    const u = f.points.map((p) => p[0]), v = f.points.map((p) => p[1]);
    return [Math.min(...u) - radius, Math.max(...u) + radius, Math.min(...v) - radius, Math.max(...v) + radius];
  }
  const l = f.shape === "hole" ? f.width : f.length;
  return [f.u - l / 2, f.u + l / 2, f.v - f.width / 2, f.v + f.width / 2];
}

export function bounds(features, radius) {
  const all = features.map((f) => extent(f, radius));
  if (!all.length) return [-60, 60, -15, 15];
  return [0, 1, 2, 3].map((i) => (i % 2 ? Math.max : Math.min)(...all.map((e) => e[i])));
}

export const toolFor = (machine, side, wanted) => {
  const options = machine.tools.filter((t) => t.side === side);
  return options.find((t) => t.id === wanted) || options[0];
};

export const sideOf = (hardware, feature) => (feature?.side === "face" || hardware.kind === "handle" ? "face" : hardware.kind);

/** Where the wood is across the drawing: v of the machined face or lock edge, and its far side. */
export const stock = (hardware, side) => {
  if (side === "face") return [-hardware.backset, 160];
  return hardware.ref === "face" ? [0, 40] : [-20, 20];
};

/** Small picture for lists. */
export function Thumb({ hardware, width = 72, height = 44 }) {
  if (hardware.gcode?.trim()) return html`<svg class="thumb" width=${width} height=${height}><text x="50%" y="50%" dy="4">G-code</text></svg>`;
  const [u0, u1, v0, v1] = bounds(hardware.features);
  const k = Math.min((width - 10) / Math.max(u1 - u0, 1), (height - 10) / Math.max(v1 - v0, 1), 1.2);
  return html`<svg class="thumb" width=${width} height=${height}>
    <g transform=${`translate(${width / 2 - ((u0 + u1) / 2) * k},${height / 2 - ((v0 + v1) / 2) * k})`}>
      ${hardware.features.map((f, i) => {
        const o = outline(f, k);
        return o.path ? html`<path key=${i} d=${o.path} class="groove" stroke-width=${Math.max(2, 6 * k)} />` : html`<rect key=${i} ...${o.rect} class="cut" />`;
      })}
    </g>
  </svg>`;
}

/** Straight dimension with extension lines. Horizontal when `y` is given, vertical when `x` is. */
export function Dim({ from, to, x, y, text, base, onClick }) {
  const flat = y !== undefined;
  const tight = Math.abs(to - from) < 26;
  const middle = (from + to) / 2;
  const label = text ?? mm(Math.abs(to - from));
  const arrow = (p, s) => (flat ? `M${p + s * 6},${y - 2.6}L${p},${y}L${p + s * 6},${y + 2.6}` : `M${x - 2.6},${p + s * 6}L${x},${p}L${x + 2.6},${p + s * 6}`);
  const [low, high] = from < to ? [from, to] : [to, from];
  const lines = flat
    ? `M${low},${base}V${y + Math.sign(y - base) * 4}M${high},${base}V${y + Math.sign(y - base) * 4}M${tight ? low - 12 : low},${y}H${tight ? high + 12 : high}`
    : `M${base},${low}H${x + Math.sign(x - base) * 4}M${base},${high}H${x + Math.sign(x - base) * 4}M${x},${tight ? low - 12 : low}V${tight ? high + 12 : high}`;
  const s = tight ? -1 : 1;
  return html`<g class="dim" onClick=${onClick}>
    <path d=${lines + arrow(low, s) + arrow(high, -s)} />
    ${flat
      ? html`<text x=${tight ? high + 16 : middle} y=${tight ? y + 4 : y - 5} text-anchor=${tight ? "start" : "middle"}>${label}</text>`
      : html`<text x=${x + 6} y=${tight ? low - 16 : middle + 4} text-anchor="start">${label}</text>`}
  </g>`;
}
