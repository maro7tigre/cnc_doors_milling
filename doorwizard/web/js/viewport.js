import { html, useEffect, useLayoutEffect, useRef, useState, mm, clamp } from "./lib.js";
import { Button, Icon } from "./ui.js";
import { DoorScene } from "./scene.js";

const escape = (s) => String(s).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

/** Dimension arrows and name tags, redrawn with the camera. */
function paint(svg, marks) {
  const tags = [];
  svg.innerHTML = marks
    .map((m) => {
      if (!m.from) {
        const [x, y] = m.p;
        const width = m.text.length * 6.6 + 18;
        const left = x + m.dx - (m.dx > 0 ? 0 : width);
        // A tag that would cover an earlier one moves below it.
        let dy = 0;
        for (const t of tags) if (left < t.left + t.width && t.left < left + width && Math.abs(y + dy - t.y) < 24) dy = t.y + 26 - y;
        tags.push({ left, width, y: y + dy });
        return `<g class="tagline" data-key="${escape(m.key)}" transform="translate(${x + m.dx},${y + dy})">
          <line x1="${-m.dx}" y1="${-dy}" x2="0" y2="0"/><circle cx="${-m.dx}" cy="${-dy}" r="2.5"/>
          <rect x="${m.dx > 0 ? 0 : -width}" y="-11" width="${width}" height="22" rx="3"/>
          <text x="${m.dx > 0 ? width / 2 : -width / 2}" y="4">${escape(m.text)}</text></g>`;
      }
      const [x, y] = m.p, [u, v] = m.q;
      const length = Math.hypot(u - x, v - y);
      if (length < 4) return "";
      const i = (u - x) / length, j = (v - y) / length;
      const tip = (px, py, s) => `M${px + s * i * 8 - j * 3.2},${py + s * j * 8 + i * 3.2}L${px},${py}L${px + s * i * 8 + j * 3.2},${py + s * j * 8 - i * 3.2}`;
      const cx = (x + u) / 2, cy = (y + v) / 2, width = m.text.length * 6.8 + 10;
      return `<g class="dimension ${m.strong ? "strong" : ""}"><path d="M${x},${y}L${u},${v}${tip(x, y, 1)}${tip(u, v, -1)}"/>
        <rect x="${cx - width / 2}" y="${cy - 9}" width="${width}" height="18" rx="2"/><text x="${cx}" y="${cy + 4}">${escape(m.text)}</text></g>`;
    })
    .join("");
}

/** What to measure on the picture. The field being edited is drawn strong. */
function dimensions(scene, door, data, hint, focus) {
  const at = (a, b, side = "face", d = 0) => scene.place(side, a, b, d);
  const { width: w, height: h, thickness: t } = door;
  const marks = [];
  const show = (key, from, to, text, always) => {
    if (hint === key || (always && focus === "door")) marks.push({ from, to, text, strong: hint === key });
  };
  show("height", at(0, -170), at(h, -170), mm(h), true);
  show("width", at(h + 90, 0), at(h + 90, w), mm(w), true);
  show("thickness", at(-25, w, "face", 0), at(-25, w, "face", t), mm(t), false);
  data.placements.forEach((p, i) => {
    if (p.side === "hinge") show(p.key, at(0, w + 60 + i * 62), at(p.position, w + 60 + i * 62), mm(p.position), true);
    if (p.side === "hinge" && i === 0) show("hinge_offset", scene.place("hinge", p.position, 0, -1), scene.place("hinge", p.position, p.b, -1), mm(p.b));
    if (p.key === "lock") {
      show("lock_height", at(h, -85), at(p.position, -85), mm(h - p.position), true);
      show("lock_offset", scene.place("lock", p.position, 0, -1), scene.place("lock", p.position, p.b, -1), mm(p.b));
    }
    if (p.side === "face") {
      show("backset", at(p.position, 0), at(p.position, p.b), mm(p.b));
      show("handle_height", at(h, p.b), at(p.position, p.b), mm(h - p.position));
    }
  });
  const names = [];
  if (focus === "door" && !hint)
    for (const p of data.placements) {
      const right = (p.side === "hinge") === (door.hand === "right") && p.side !== "face";
      names.push({ at: scene.place(p.side, p.position, p.side === "face" ? p.b : 0, 0), text: p.label, key: p.key, dx: p.side === "face" ? (door.hand === "left" ? -46 : 46) : right ? -40 : 40 });
    }
  return [...marks, ...names];
}

export function Viewport({ data, door, hint, focus, onFocus, lines, onMove, quiet }) {
  const host = useRef(), overlay = useRef(), scene = useRef();
  const [failed, setFailed] = useState(false);
  const [showPath, setShowPath] = useState(false);
  const [time, setTime] = useState(Infinity);
  const [playing, setPlaying] = useState(false);
  const total = scene.current?.track?.total || 1;

  useLayoutEffect(() => {
    try {
      scene.current = new DoorScene(host.current, (marks) => overlay.current && paint(overlay.current, marks));
      if (location.hash === "#debug") window.scene = scene.current;
    } catch {
      setFailed(true);
      return;
    }
    return () => scene.current.dispose();
  }, []);

  useLayoutEffect(() => {
    if (!scene.current || !data?.operations) return;
    scene.current.setData(data, door);
    setPlaying(false);
    setTime(Infinity);
    scene.current.setTime(Infinity);
  }, [data]);
  useEffect(() => scene.current?.setPath(showPath || playing || time !== Infinity), [showPath, playing, time === Infinity, data]);
  useEffect(() => scene.current?.look(focus), [focus]);
  useEffect(() => {
    if (scene.current?.door && data) scene.current.setMarks(quiet ? [] : dimensions(scene.current, door, data, hint, focus));
  }, [data, hint, focus, quiet]);
  useEffect(() => scene.current?.setLines(lines?.[0], lines?.[1]), [lines, data]);

  const seek = (value) => {
    const next = value >= total ? Infinity : value;
    setTime(next);
    scene.current.setTime(next);
    onMove?.(next === Infinity ? null : scene.current.current);
  };
  useEffect(() => {
    if (!playing) return;
    let last = performance.now(), now = time === Infinity ? 0 : time, frame;
    // A whole door plays in about 40 seconds, a small one no slower than real cutting looks.
    const speed = Math.max(400, total / 40);
    const step = (stamp) => {
      now += ((stamp - last) / 1000) * speed;
      last = stamp;
      seek(now);
      if (now >= total) return setPlaying(false);
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  const jump = (event) => {
    const key = event.target.closest("[data-key]")?.dataset.key;
    if (key) onFocus?.(key);
  };
  if (failed) return html`<div class="viewport empty"><p>This computer cannot show 3D. Use the Drawing view.</p></div>`;
  return html`<div class="viewport">
    <div class="canvas" ref=${host}></div>
    <svg class="marks" ref=${overlay} onClick=${jump}></svg>
    <div class="player">
      <${Button} kind="round" icon=${playing ? "pause" : "play"} label=${playing ? "Pause" : "Play the cut"} disabled=${!data?.moves?.length} onClick=${() => setPlaying(!playing)} />
      <input type="range" min="0" max="1000" step="1" aria-label="Position in the program" disabled=${!data?.moves?.length}
        value=${time === Infinity ? 1000 : clamp((time / total) * 1000, 0, 1000)}
        onInput=${(e) => { setPlaying(false); seek((e.target.value / 1000) * total); }} />
      <span class="readout">${time === Infinity || !scene.current?.current ? "Finished cut" : `Line ${scene.current.current.line}`}</span>
      <label class="tick"><input type="checkbox" checked=${showPath} onChange=${(e) => setShowPath(e.target.checked)} /><span>Toolpath</span></label>
      <${Button} kind="ghost" icon="fit" label="Reset the view" onClick=${() => scene.current.look(focus)} />
    </div>
  </div>`;
}
