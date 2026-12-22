import { html, useEffect, useRef, useState, clamp, mm } from "./lib.js";
import { Dim, outline } from "./shapes.js";
import { focusField } from "./parts.js";

/** Where each piece sits right now, ahead of the program that is still being made. */
export function positionOf(key, door, auto) {
  const lock = door.lock_height ?? auto.lock;
  if (key.startsWith("hinge")) return (door.hinge_positions || auto.hinges)[+key.slice(5) - 1];
  return door.height - (key === "handle" ? door.handle_height ?? lock : lock);
}

/** The door seen flat, with both edges folded out beside it. Hinges, lock and barrel can be dragged. */
export function Front({ door, result, library, update, hint, setHint }) {
  const root = useRef();
  const [size, setSize] = useState([700, 700]);
  const [drag, setDrag] = useState(null);
  useEffect(() => {
    const observer = new ResizeObserver(([e]) => setSize([e.contentRect.width, e.contentRect.height]));
    observer.observe(root.current);
    return () => observer.disconnect();
  }, []);
  const { height: h, width: w, thickness: t, hand } = door;
  const placed = result?.placements || [], auto = result?.auto || { hinges: [], lock: h / 2 };
  // Edges are drawn wider than scale, or a 40 mm edge would be a hairline.
  const strip = 34, gap = 14, side = 62 + 24 * Math.min(4, placed.filter((p) => p.side === "hinge").length);
  const k = Math.max(0.05, Math.min((size[1] - 84) / h, (size[0] - 2 * (strip + gap) - side - 136) / w));
  const W = w * k, H = h * k, top = Math.max(26, (size[1] - H) / 2 - 8);
  const right = hand === "right";
  const roomLeft = right ? 130 : side, total = W + 2 * (strip + gap) + side + 130;
  const left = (size[0] - total) / 2 + roomLeft + strip + gap;
  const hingeX = right ? left + W + gap : left - gap - strip, lockX = right ? left - gap - strip : left + W + gap;
  const out = right ? 1 : -1;
  const y = (a) => top + a * k;
  const edgeB = (x, b) => ((x > left) ? x + (b / t) * strip : x + strip - (b / t) * strip);
  const faceX = (b) => (right ? left + b * k : left + W - b * k);

  const pieces = placed.filter((p) => positionOf(p.key, door, auto) !== undefined).map((p) => {
    const position = positionOf(p.key === "lockface" ? "lock" : p.key, door, auto);
    const item = library.find((x) => x.id === p.hardware);
    const shift = position - p.position;
    const cuts = (item?.features || []).filter((f) => (f.side === "face") === (p.side === "face"));
    const shapes = item?.gcode?.trim() || !cuts.length ? [{ a0: -8, a1: 100, b0: p.side === "face" ? -10 : p.b, b1: p.side === "face" ? 10 : p.b + 20, r: 4, macro: true }] : cuts.map((f) => {
      const o = outline(f).rect;
      if (o) return { a0: o.x, a1: o.x + o.width, b0: o.y, b1: o.y + o.height, r: Math.min(o.rx, 16) };
      const u = f.points.map((q) => q[0]), v = f.points.map((q) => q[1]);
      return { a0: Math.min(...u) - 4, a1: Math.max(...u) + 4, b0: Math.min(...v) - 4, b1: Math.max(...v) + 4, r: 4 };
    });
    return { ...p, position, a: p.a + shift, shapes: shapes.map((s) => (s.macro ? s : { ...s, b0: s.b0 + p.b, b1: s.b1 + p.b })) };
  });

  const down = (event, piece) => {
    event.preventDefault();
    root.current.setPointerCapture(event.pointerId);
    setDrag({ key: piece.key, y: event.clientY, from: piece.position, tag: `drag-${event.timeStamp}` });
    setHint(fieldOf(piece.key));
  };
  const move = (event) => {
    if (!drag) return;
    if (!drag.moved && Math.abs(event.clientY - drag.y) < 4) return;
    drag.moved = true;
    const grid = event.shiftKey ? 1 : 5;
    place(drag.key, Math.round((drag.from + (event.clientY - drag.y) / k) / grid) * grid, drag.tag);
  };
  const place = (key, position, tag) => {
    const at = clamp(position, 0, h);
    if (key.startsWith("hinge")) update({ hinge_positions: (door.hinge_positions || auto.hinges).map((p, i) => (i === +key.slice(5) - 1 ? at : p)) }, tag);
    else update({ [key === "handle" ? "handle_height" : "lock_height"]: h - at }, tag);
  };
  const release = () => {
    if (!drag) return;
    if (!drag.moved) focusField(fieldOf(drag.key));
    else setHint(null);
    setDrag(null);
  };
  const keys = (event, piece) => {
    const step = { ArrowUp: -1, ArrowDown: 1 }[event.key];
    if (event.key === "Enter") return focusField(fieldOf(piece.key));
    if (!step) return;
    event.preventDefault();
    place(piece.key, piece.position + step * (event.shiftKey ? 10 : 1), `keys-${piece.key}`);
  };
  const size1 = (field, props) => html`<g class=${`size ${hint === field ? "strong" : ""}`} onClick=${() => focusField(field)}><${Dim} ...${props} /></g>`;
  const hinges = pieces.filter((p) => p.side === "hinge"), lock = pieces.find((p) => p.key === "lock") || pieces.find((p) => p.key === "lockface"), barrel = pieces.find((p) => p.key === "handle");
  const outer = right ? hingeX + strip : hingeX, inner = right ? lockX : lockX + strip;
  const separate = barrel && (!lock || Math.abs(barrel.position - lock.position) > 0.5);
  return html`<svg class=${`front ${drag ? "dragging" : ""}`} ref=${root} onPointerMove=${move} onPointerUp=${release} onPointerCancel=${() => setDrag(null)}>
    <rect x=${left} y=${top} width=${W} height=${H} class="panel" />
    <rect x=${hingeX} y=${top} width=${strip} height=${H} class="edge" /><rect x=${lockX} y=${top} width=${strip} height=${H} class="edge" />
    <text x=${left + W / 2} y=${top - 9} text-anchor="middle" class="caption">Top</text>
    <text x=${right ? hingeX : hingeX + strip} y=${top + H + 17} text-anchor=${right ? "start" : "end"} class="caption">Hinge edge</text>
    <text x=${right ? lockX + strip : lockX} y=${top + H + 17} text-anchor=${right ? "end" : "start"} class="caption">Lock edge</text>
    ${pieces.map((p) => {
      const onFace = p.side === "face", strips = p.side === "hinge" ? hingeX : lockX;
      const boxes = p.shapes.map((s) => {
        const [x0, x1] = (onFace ? [faceX(s.b0), faceX(s.b1)] : [edgeB(strips, clamp(s.b0, 0, t)), edgeB(strips, clamp(s.b1, 0, t))]).sort((m, n) => m - n);
        return { x: x0, y: y(p.a + s.a0), width: Math.max(2, x1 - x0), height: Math.max(3, (s.a1 - s.a0) * k), rx: Math.min(s.r * k, 6) };
      });
      const y0 = Math.min(...boxes.map((b) => b.y)), y1 = Math.max(...boxes.map((b) => b.y + b.height)), x0 = Math.min(...boxes.map((b) => b.x)), x1 = Math.max(...boxes.map((b) => b.x + b.width));
      const grab = onFace ? { x: x0 - 10, y: y0 - 8, width: x1 - x0 + 20, height: y1 - y0 + 16 } : { x: strips, y: y0 - 4, width: strip, height: y1 - y0 + 8 };
      return html`<g key=${p.key} class=${`piece ${drag?.key === p.key || hint === fieldOf(p.key) ? "active" : ""}`} tabindex="0" role="button" aria-label=${`${p.label}, ${mm(p.position)} mm from the top`}
          onPointerDown=${(e) => down(e, p)} onKeyDown=${(e) => keys(e, p)}>
        <title>${p.label}. Drag to move it, hold Shift for 1 mm steps</title>
        <rect ...${grab} rx="4" class="grab" />${boxes.map((b, i) => html`<rect key=${i} ...${b} class="cut" />`)}</g>`;
    })}
    ${size1("width", { from: left, to: left + W, y: top + H + 34, base: top + H + 4, text: mm(w) })}
    ${size1("height", { from: top, to: top + H, x: inner - out * 94, base: inner - out * 5, text: mm(h) })}
    ${hinges.map((p, i) => [p, i]).reverse().map(([p, i]) => html`<g key=${p.key}>${size1(p.key, { from: top, to: y(p.position), x: outer + out * (18 + Math.min(i, 8) * (hinges.length > 4 ? 14 : 30)), base: outer + out * 4, text: mm(p.position) })}</g>`)}
    ${lock && size1("lock_height", { from: y(lock.position), to: top + H, x: inner - out * 46, base: inner - out * 5, text: mm(h - lock.position) })}
    ${separate && size1("handle_height", { from: y(barrel.position), to: top + H, x: faceX(barrel.b) + out * 34, base: faceX(barrel.b) + out * 8, text: mm(h - barrel.position) })}
  </svg>`;
}

const fieldOf = (key) => (key === "handle" ? "handle_height" : key.startsWith("lock") ? "lock_height" : key);
