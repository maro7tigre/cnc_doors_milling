import { html, mm, plural } from "./lib.js";
import { Dim } from "./shapes.js";
import { Detail } from "./board.js";

/** A printable drawing of one door: the face with positions, and each piece of hardware in detail. */
export function Sheet({ door, result, library, machine, job }) {
  if (!result) return html`<div class="paper"><p>Fix the problem on the right to see the drawing.</p></div>`;
  const { height: h, width: w, thickness: t, hand } = door;
  const k = Math.min(500 / h, 210 / w), H = h * k, W = w * k;
  const right = hand === "right";
  const hinges = result.placements.filter((p) => p.side === "hinge"), lock = result.placements.find((p) => p.key === "lock"), face = result.placements.find((p) => p.side === "face");
  const left = 105, top = 40, strip = Math.max(6, t * k);
  const hingeX = right ? left + W : left, lockX = right ? left : left + W, out = right ? 1 : -1;
  const boxOf = (key) => result.operations.filter((o) => o.key === key && o.bounds).map((o) => o.bounds);
  const groups = [];
  for (const p of result.placements) {
    const g = groups.find((o) => o.hardware === p.hardware && o.side === p.side);
    g ? g.places.push(p) : groups.push({ hardware: p.hardware, side: p.side, places: [p] });
  }
  return html`<div class="paper">
    <header><div><h2>${door.ref || `${mm(h)} × ${mm(w)} × ${mm(t)}`}</h2><p>${job.name}</p></div>
      <dl><div><dt>Size</dt><dd>${mm(h)} × ${mm(w)} × ${mm(t)}</dd></div><div><dt>Hand</dt><dd>${right ? "Right (droite)" : "Left (gauche)"}</dd></div><div><dt>Quantity</dt><dd>${door.qty}</dd></div><div><dt>Tools</dt><dd>${result.tools.map((n) => { const tool = machine.tools.find((o) => o.number === n); return `T${n} Ø${mm(tool?.diameter || 0)}`; }).join(", ")}</dd></div></dl></header>
    <div class="content">
      <svg width=${W + 220} height=${H + 90} viewBox=${`0 0 ${W + 220} ${H + 90}`} class="face">
        <rect x=${left} y=${top} width=${W} height=${H} class="panel" />
        ${hinges.map((p) => boxOf(p.key).slice(0, 1).map((b) => html`<rect x=${right ? hingeX - strip / 2 : hingeX - strip / 2} y=${top + b[0] * k} width=${strip} height=${(b[1] - b[0]) * k} class="cut" />`))}
        ${lock && boxOf("lock").slice(0, 1).map((b) => html`<rect x=${lockX - strip / 2} y=${top + b[0] * k} width=${strip} height=${(b[1] - b[0]) * k} class="cut" />`)}
        ${result.placements.filter((p) => p.side === "face").flatMap((p) => boxOf(p.key)).map((b) => html`<rect x=${right ? lockX + b[2] * k : lockX - b[3] * k} y=${top + b[0] * k} width=${(b[3] - b[2]) * k} height=${(b[1] - b[0]) * k} rx="2" class="cut" />`)}
        <${Dim} from=${left} to=${left + W} y=${top + H + 26} base=${top + H} text=${mm(w)} />
        ${hinges.map((p, i) => html`<${Dim} key=${p.key} from=${top} to=${top + p.position * k} x=${hingeX + out * (22 + i * (hinges.length > 4 ? 14 : 30))} base=${hingeX + out * 5} text=${mm(p.position)} />`)}
        <${Dim} from=${top} to=${top + H} x=${lockX - out * 84} base=${lockX - out * 5} text=${mm(h)} />
        ${lock && html`<${Dim} from=${top + lock.position * k} to=${top + H} x=${lockX - out * 40} base=${lockX - out * 5} text=${mm(h - lock.position)} />`}
        ${face && html`<${Dim} from=${lockX} to=${lockX + out * face.b * k} y=${top + face.position * k - 26} base=${top + face.position * k} text=${mm(face.b)} />`}
        <text x=${left + W / 2} y="22" text-anchor="middle" class="caption">Top, machined face</text>
      </svg>
      <div class="details">${groups.map((g) => {
        const item = library.find((x) => x.id === g.hardware);
        if (!item) return null;
        return html`<figure key=${g.hardware + g.side}><figcaption><strong>${item.name}</strong> ${g.side === "face" ? "face" : plural(g.places.length, "place")}</figcaption>
          ${item.gcode?.trim() ? html`<p>Runs its own G-code. See the 3D view.</p>` : html`<${Detail} hardware=${item} side=${g.side} machine=${machine} thickness=${t} width=${420} />`}</figure>`;
      })}</div>
    </div>
  </div>`;
}
