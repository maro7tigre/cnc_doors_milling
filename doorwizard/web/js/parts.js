import { html, useEffect, useRef, duration, plural } from "./lib.js";
import { Icon } from "./ui.js";

/** Back, a line of context and Next, in the same place on every step. */
export const Steps = ({ back, next, children }) => html`<footer class="steps">
  ${back ? html`<button type="button" class="button big" onClick=${back.go}><${Icon} name="back" /><span>${back.label}</span></button>` : html`<span></span>`}
  <div class="context">${children}</div>
  ${next && html`<button type="button" class="button big primary" disabled=${next.disabled} onClick=${next.go}><span>${next.label}</span><${Icon} name=${next.icon || "forward"} /></button>`}
</footer>`;

export const HandMark = ({ hand }) => html`<svg class="hand-mark" width="15" height="24" viewBox="0 0 15 24" role="img" aria-label=${hand}>
  <rect x="1.5" y="1.5" width="12" height="21" rx="1" />
  <path d=${hand === "right" ? "M13.5 5v4M13.5 15v4" : "M1.5 5v4M1.5 15v4"} class="hinges" />
  <circle cx=${hand === "right" ? 4.5 : 10.5} cy="12.5" r="1.2" class="knob" />
</svg>`;

export const Status = ({ check }) => {
  if (!check) return html`<span class="status wait" title="Checking"></span>`;
  const kind = check.errors ? "error" : check.warnings ? "warning" : "ok";
  return html`<span class=${`status ${kind}`} title=${kind === "ok" ? "Ready to cut" : check.first}><${Icon} name=${kind === "ok" ? "check" : "alert"} size="16" /></span>`;
};

/** Three hinges with the same problem read as one line. */
function merge(checks) {
  const found = new Map();
  for (const c of checks) {
    const [, n, rest] = /^Hinge (\d+)(:.*)$/.exec(c.text) || [];
    const key = rest ? c.level + rest : found.size;
    const same = found.get(key);
    same ? same.numbers.push(n) : found.set(key, { ...c, numbers: [n], rest });
  }
  return [...found.values()].map((c) => (c.numbers.length > 1 ? { ...c, text: `Hinges ${c.numbers.join(", ")}${c.rest}` } : c));
}

export function Checks({ result, busy, error, onPick }) {
  if (error) return html`<div class="checks bad" role="status"><${Icon} name="alert" /><div><strong>Fix this first</strong><p>${error}</p></div></div>`;
  if (!result) return html`<div class="checks" role="status"><div><strong>Checking…</strong></div></div>`;
  const merged = merge(result.checks);
  const errors = merged.filter((c) => c.level === "error"), others = merged.filter((c) => c.level !== "error");
  const care = others.some((c) => c.level === "warning");
  return html`<div class=${`checks ${errors.length ? "bad" : care ? "care" : "good"} ${busy ? "busy" : ""}`} role="status">
    <${Icon} name=${errors.length || care ? "alert" : "check"} />
    <div>
      <strong>${errors.length ? `${plural(errors.length, "problem")} to fix` : care ? "Look at this before you cut" : "Ready to cut"}</strong>
      ${!errors.length && html`<p>${duration(result.minutes)}, ${plural(result.tools.length, "tool")} (${result.tools.map((t) => "T" + t).join(", ")})</p>`}
      ${merged.length > 0 && html`<ul>${[...errors, ...others].slice(0, 6).map((c, i) => html`<li key=${i}>
        ${c.line || c.key ? html`<button type="button" class="link plain" onClick=${() => onPick(c)}>${c.text}${c.line ? ` (line ${c.line})` : ""}</button>` : c.text}</li>`)}</ul>`}
      ${merged.length > 6 && html`<p>and ${merged.length - 6} more</p>`}
    </div>
  </div>`;
}

/** Keeps the active entry of a scrolling list in sight. */
export function useInSight(active) {
  const node = useRef();
  useEffect(() => { active && node.current?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [active]);
  return node;
}

export const focusField = (key) => {
  const input = document.querySelector(`[data-field="${key}"]`);
  input?.scrollIntoView({ block: "nearest" });
  input?.focus();
};
