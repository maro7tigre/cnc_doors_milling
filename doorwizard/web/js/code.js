import { html, useEffect, useMemo, useRef, useState } from "./lib.js";

const ROW = 19;
const WORD = /(\(.*?\)|;.*)|(\bo<[^>]*>|\bo\d+)|(#<[^>]*>|#\d+)|\b([GMT]\d+(?:\.\d+)?)|([XYZIJKFSHPR])(-?[\d.]+)/gi;

function colored(line) {
  const parts = [];
  let last = 0;
  for (const m of line.matchAll(WORD)) {
    if (m.index > last) parts.push(line.slice(last, m.index));
    if (m[1]) parts.push(html`<i class="note">${m[1]}</i>`);
    else if (m[2] || m[3]) parts.push(html`<i class="var">${m[0]}</i>`);
    else if (m[4]) parts.push(html`<b class=${/^G0$/i.test(m[4]) ? "rapid" : ""}>${m[4]}</b>`);
    else parts.push(html`<i class="axis">${m[5]}</i>${m[6]}`);
    last = m.index + m[0].length;
  }
  parts.push(line.slice(last));
  return parts;
}

/** Read-only program. Only the visible rows exist, so long programs scroll smoothly. */
export function Code({ text, lines, onLines, current, marks }) {
  const box = useRef();
  const [scroll, setScroll] = useState(0);
  const [height, setHeight] = useState(600);
  const rows = useMemo(() => text.replace(/\n$/, "").split("\n"), [text]);
  useEffect(() => {
    const observer = new ResizeObserver(([e]) => setHeight(e.contentRect.height));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!current) return;
    const y = (current - 1) * ROW, top = box.current.scrollTop;
    if (y < top + ROW * 2 || y > top + height - ROW * 4) box.current.scrollTop = y - height / 3;
  }, [current]);
  const first = Math.max(0, Math.floor(scroll / ROW) - 8), last = Math.min(rows.length, first + Math.ceil(height / ROW) + 16);
  const pick = (event, n) => onLines(event.shiftKey && lines ? [Math.min(lines[0], n), Math.max(lines[1], n)] : lines?.[0] === n && lines[1] === n ? null : [n, n]);
  return html`<div class="code" ref=${box} onScroll=${(e) => setScroll(e.target.scrollTop)} tabindex="0">
    <div style=${{ height: rows.length * ROW + "px", paddingTop: first * ROW + "px" }}>
      ${rows.slice(first, last).map((row, i) => {
        const n = first + i + 1;
        const on = (lines && n >= lines[0] && n <= lines[1]) || n === current;
        return html`<div key=${n} class=${`row ${on ? "on" : ""} ${marks?.[n] || ""}`} onClick=${(e) => pick(e, n)}><span class="n">${n}</span>${colored(row)}</div>`;
      })}
    </div>
  </div>`;
}
