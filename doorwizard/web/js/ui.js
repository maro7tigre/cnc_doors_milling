import { html, useState, useEffect, useRef, useLayoutEffect, calculate, mm } from "./lib.js";

const PATHS = {
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  close: "M6 6l12 12M18 6L6 18",
  check: "M5 12.5l4.5 4.5L19 7.5",
  down: "M6 9l6 6 6-6",
  up: "M6 15l6-6 6 6",
  play: "M8 5.5v13l10.5-6.5z",
  pause: "M8 5.5v13M16 5.5v13",
  undo: "M9 7L4.5 11.5 9 16M5 11.5h9a5 5 0 010 10h-2",
  redo: "M15 7l4.5 4.5L15 16M19 11.5h-9a5 5 0 000 10h2",
  trash: "M5 7h14M10 4h4M7 7l1 13h8l1-13",
  copy: "M9 9h10v11H9zM15 9V4H5v11h4",
  sun: "M12 8a4 4 0 100 8 4 4 0 000-8M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2",
  sheet: "M4 4h16v16H4zM4 9.3h16M4 14.6h16M10 4v16",
  export: "M12 15V4M7.5 8.5L12 4l4.5 4.5M5 14v6h14v-6",
  alert: "M12 4L2.8 20h18.4zM12 10v5M12 17.4v.2",
  fit: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  print: "M7 9V4h10v5M7 17H4V9h16v8h-3M7 14h10v6H7z",
  select: "M6 3l13 10-6.2.8L9.6 20z",
  slot: "M8 7h8a5 5 0 010 10H8A5 5 0 018 7z",
  pocket: "M6 6h12a2 2 0 012 2v8a2 2 0 01-2 2H6a2 2 0 01-2-2V8a2 2 0 012-2z",
  hole: "M12 5a7 7 0 100 14 7 7 0 000-14M12 10v4M10 12h4",
  groove: "M3 16l6-8 6 7 6-8",
  back: "M14 6l-6 6 6 6",
  forward: "M10 6l6 6-6 6",
  grab: "M9 6v.01M15 6v.01M9 12v.01M15 12v.01M9 18v.01M15 18v.01",
  gear: "M12 9a3 3 0 100 6 3 3 0 000-6M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.2 2.2M16.2 16.2l2.2 2.2M18.4 5.6l-2.2 2.2M7.8 16.2l-2.2 2.2",
  folder: "M3 6h7l2 2.5h9V19H3z",
};

export const Icon = ({ name, size = 18 }) => html`
  <svg class="icon" width=${size} height=${size} viewBox="0 0 24 24" aria-hidden="true">
    <path d=${PATHS[name]} />
  </svg>
`;

export function Button({ icon, children, kind = "", label, ...rest }) {
  return html`<button type="button" class=${`button ${kind} ${children ? "" : "square"}`} aria-label=${label} title=${label} ...${rest}>
    ${icon && html`<${Icon} name=${icon} />`}${children && html`<span>${children}</span>`}
  </button>`;
}

export const Segment = ({ options, value, onChange, label }) => html`
  <div class="segment" role="group" aria-label=${label}>
    ${options.map(
      ([key, text, title]) => html`<button type="button" key=${key} title=${title} aria-pressed=${key === value} onClick=${() => onChange(key)}>${text}</button>`,
    )}
  </div>
`;

/** Enter walks through the sizes of a panel, so a door can be typed in without the mouse. */
function onward(input) {
  const all = [...(input.closest("aside")?.querySelectorAll(".box input:not(:disabled)") || [])];
  const next = all[all.indexOf(input) + 1];
  next ? next.focus() : input.select();
}

/**
 * A length. With `auto` set, an empty field follows the rule and shows its value greyed out.
 * Commits on Enter or blur, never while typing.
 */
export function Num({ label, value, onChange, unit = "mm", auto, min = -Infinity, max = Infinity, step = 1, onHint, hint, disabled, compact, autofocus }) {
  const following = auto !== undefined && value === null;
  const shown = following ? mm(auto) : value === "" || value == null ? "" : mm(value, 3);
  const [text, setText] = useState(shown);
  const [bad, setBad] = useState("");
  const editing = useRef(false);
  const input = useRef();
  useEffect(() => {
    if (!editing.current) setText(shown);
  }, [shown]);
  useEffect(() => {
    if (autofocus) input.current.select();
  }, []);

  const commit = (raw = text) => {
    editing.current = false;
    if (auto !== undefined && raw.trim() === "") {
      setBad("");
      setText(mm(auto));
      return value !== null && onChange(null);
    }
    const number = calculate(raw);
    const problem = number === null ? "Type a number" : number < min ? `At least ${mm(min)}` : number > max ? `At most ${mm(max)}` : "";
    setBad(problem);
    if (problem) return;
    if (following && number === +mm(auto)) return setText(shown);
    setText(mm(number, 3));
    if (number !== value) onChange(number);
  };
  const nudge = (event) => {
    if (event.key === "Enter") return commit(), onward(event.target);
    if (event.key === "Escape") return (editing.current = false), setBad(""), setText(shown);
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    const size = step * (event.shiftKey ? 10 : 1);
    const now = calculate(text) ?? (following ? auto : value) ?? 0;
    const next = Math.min(max, Math.max(min, +(now + (event.key === "ArrowUp" ? size : -size)).toFixed(3)));
    setText(mm(next, 3));
    setBad("");
    onChange(next);
  };
  return html`<label class=${`field ${compact ? "compact" : ""} ${following ? "following" : ""} ${bad ? "bad" : ""}`}>
    <span class="name">${label}</span>
    <span class="box">
      <input ref=${input} type="text" inputmode="decimal" data-field=${hint} value=${text} disabled=${disabled} aria-invalid=${!!bad}
        onInput=${(e) => { editing.current = true; setText(e.target.value); setBad(""); }}
        onFocus=${(e) => { e.target.select(); onHint?.(hint); }}
        onBlur=${() => { commit(); onHint?.(null); }}
        onKeyDown=${nudge} />
      ${auto !== undefined &&
      (following
        ? html`<em class="tag">auto</em>`
        : html`<button type="button" class="tag" title=${`Back to automatic (${mm(auto)})`} onMouseDown=${(e) => e.preventDefault()} onClick=${() => { setText(mm(auto)); setBad(""); onChange(null); }}>reset</button>`)}
      ${unit && html`<em>${unit}</em>`}
    </span>
    ${bad && html`<span class="problem">${bad}</span>`}
  </label>`;
}

export function Text({ label, value, onChange, placeholder, area, mono, compact, rows = 3 }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const props = {
    value: text,
    placeholder,
    class: mono ? "mono" : "",
    spellcheck: false,
    onInput: (e) => setText(e.target.value),
    onBlur: () => text !== value && onChange(text),
    onKeyDown: (e) => e.key === "Enter" && !area && e.target.blur(),
  };
  return html`<label class=${`field ${compact ? "compact" : ""}`}>
    <span class="name">${label}</span>
    <span class="box">${area ? html`<textarea rows=${rows} ...${props}></textarea>` : html`<input type="text" ...${props} />`}</span>
  </label>`;
}

export const Pick = ({ label, value, options, onChange, compact }) => html`
  <label class=${`field ${compact ? "compact" : ""}`}>
    <span class="name">${label}</span>
    <span class="box">
      <select value=${value} onChange=${(e) => onChange(e.target.value)}>
        ${options.map(([key, text]) => html`<option key=${key} value=${key} selected=${key === value}>${text}</option>`)}
      </select>
      <${Icon} name="down" size="14" />
    </span>
  </label>
`;

export const Check = ({ label, checked, onChange, note }) => html`
  <label class="tick">
    <input type="checkbox" checked=${checked} onChange=${(e) => onChange(e.target.checked)} />
    <span>${label}${note && html`<small>${note}</small>`}</span>
  </label>
`;

export function Dialog({ title, onClose, children, footer, wide }) {
  const box = useRef();
  useLayoutEffect(() => {
    const before = document.activeElement;
    box.current.showModal();
    return () => before?.focus?.();
  }, []);
  return html`<dialog ref=${box} class=${wide ? "wide" : ""} onCancel=${(e) => { e.preventDefault(); onClose(); }}>
    <header><h2>${title}</h2><${Button} kind="ghost" icon="close" label="Close" onClick=${onClose} /></header>
    <div class="body">${children}</div>
    ${footer && html`<footer>${footer}</footer>`}
  </dialog>`;
}

export function Menu({ label, icon, children, kind = "" }) {
  const [open, setOpen] = useState(false);
  const root = useRef();
  useEffect(() => {
    if (!open) return;
    const away = (e) => !root.current.contains(e.target) && setOpen(false);
    const escape = (e) => e.key === "Escape" && setOpen(false);
    addEventListener("pointerdown", away);
    addEventListener("keydown", escape);
    return () => {
      removeEventListener("pointerdown", away);
      removeEventListener("keydown", escape);
    };
  }, [open]);
  return html`<div class="menu" ref=${root}>
    <button type="button" class=${`button ${kind}`} aria-expanded=${open} onClick=${() => setOpen(!open)}>
      ${icon && html`<${Icon} name=${icon} />`}<span>${label}</span><${Icon} name="down" size="14" />
    </button>
    ${open && html`<div class="sheet" onClick=${() => setOpen(false)}>${children}</div>`}
  </div>`;
}

/** Undo history for a plain JSON value. */
export function useHistory(initial) {
  const [state, setState] = useState({ past: [], now: initial, next: [] });
  return {
    value: state.now,
    changed: state.past.length > 0,
    canUndo: state.past.length > 0,
    canRedo: state.next.length > 0,
    reset: (now) => setState({ past: [], now, next: [] }),
    // Changes that share a tag, such as one drag, undo together.
    set: (change, tag) =>
      setState((s) => {
        const now = typeof change === "function" ? change(s.now) : change;
        if (now === s.now) return s;
        const past = tag && s.tag === tag ? s.past : [...s.past.slice(-99), s.now];
        return { past, now, next: [], tag };
      }),
    undo: () => setState((s) => (s.past.length ? { past: s.past.slice(0, -1), now: s.past.at(-1), next: [s.now, ...s.next] } : s)),
    redo: () => setState((s) => (s.next.length ? { past: [...s.past, s.now], now: s.next[0], next: s.next.slice(1) } : s)),
  };
}

export function useUndoKeys(history) {
  const latest = useRef();
  latest.current = history;
  useEffect(() => {
    const press = (e) => {
      if (!(e.ctrlKey || e.metaKey) || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || document.querySelector("dialog[open]")) return;
      const key = e.key.toLowerCase();
      if (key === "z" && !e.shiftKey) latest.current.undo();
      else if (key === "y" || (key === "z" && e.shiftKey)) latest.current.redo();
      else return;
      e.preventDefault();
    };
    addEventListener("keydown", press);
    return () => removeEventListener("keydown", press);
  }, []);
}
