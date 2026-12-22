import { html, useEffect, useRef, useState, api, duration, mm, newId, plural, readFile } from "./lib.js";
import { Button, Check, Dialog, Icon, Menu, Num, Pick, Segment, Text, useHistory, useUndoKeys } from "./ui.js";
import { Viewport } from "./viewport.js";
import { Board, TOOLS } from "./board.js";
import { Thumb, bounds, sideOf } from "./shapes.js";

const KINDS = [["hinge", "Hinges"], ["lock", "Locks"], ["handle", "Handles"]];
const SHAPE = { slot: "Slot", pocket: "Pocket", hole: "Hole", groove: "Groove" };

const blank = (kind) => ({ id: newId(), kind, name: `New ${kind}`, notes: "", ref: "center", datum: 0, backset: 50, offset: 0, features: [], gcode: "", params: {}, placeholders: [] });

function CutPanel({ hardware, cut, side, machine, change, remove, duplicate, order }) {
  const set = (values) => change(cut.id, values);
  const tools = machine.tools.filter((t) => t.side === side);
  const index = hardware.features.indexOf(cut);
  const wide = 2 * Math.abs(cut.length - cut.width) > 1;
  return html`<section>
    <div class="row spread"><h3>${SHAPE[cut.shape]}</h3>
      <span class="row tight">
        <${Button} kind="ghost small" icon="up" label="Cut earlier" disabled=${!index} onClick=${() => order(index, -1)} />
        <${Button} kind="ghost small" icon="down" label="Cut later" disabled=${index === hardware.features.length - 1} onClick=${() => order(index, 1)} />
        <${Button} kind="ghost small" icon="copy" label="Duplicate" onClick=${duplicate} />
        <${Button} kind="ghost small" icon="trash" label="Delete" onClick=${() => remove(cut.id)} />
      </span></div>
    <${Text} label="Name" value=${cut.name} placeholder=${SHAPE[cut.shape]} onChange=${(name) => set({ name })} />
    ${cut.shape !== "groove" && html`<div class="cols">
      ${cut.shape === "hole" ? html`<${Num} label="Diameter" value=${cut.width} min=${0.5} max=${2000} onChange=${(width) => set({ width, length: width })} />`
        : html`<${Num} label="Length" value=${cut.length} min=${0.5} max=${3000} onChange=${(length) => set({ length })} />
               <${Num} label="Width" value=${cut.width} min=${0.5} max=${2000} onChange=${(width) => set({ width })} />`}
      ${cut.shape === "pocket" && html`<${Num} label="Corner radius" value=${cut.radius} min=${0} max=${1000} onChange=${(radius) => set({ radius })} />`}
    </div>`}
    <div class="cols">
      <${Num} label="Depth" value=${cut.through ? "" : cut.depth} disabled=${cut.through} min=${0.05} max=${400} step=${0.5} onChange=${(depth) => set({ depth })} />
      ${side === "face" && html`<${Check} label="Through the door" checked=${cut.through} onChange=${(through) => set({ through })} />`}
    </div>
    ${cut.shape === "groove" ? html`
      <div class="points"><span></span><span class="name">Along</span><span class="name">Across</span><span></span>
        ${cut.points.map(([u, v], i) => html`<span key=${`n${i}`}>${i + 1}</span>
          <${Num} key=${`u${i}`} compact label=${`Point ${i + 1} along`} unit="" value=${u} onChange=${(x) => set({ points: cut.points.map((p, n) => (n === i ? [x, p[1]] : p)) })} />
          <${Num} key=${`v${i}`} compact label=${`Point ${i + 1} across`} unit="" value=${v} onChange=${(x) => set({ points: cut.points.map((p, n) => (n === i ? [p[0], x] : p)) })} />
          <${Button} key=${`x${i}`} kind="ghost small" icon="close" label=${`Remove point ${i + 1}`} disabled=${cut.points.length < 3} onClick=${() => set({ points: cut.points.filter((_, n) => n !== i) })} />`)}
      </div>
      <${Check} label="Join the last point to the first" checked=${cut.closed} onChange=${(closed) => set({ closed })} />
      <p class="quiet">The tool's middle follows the line, so the groove is as wide as the tool.</p>`
    : html`<div class="cols">
      <${Num} label="Along the door" value=${cut.u} onChange=${(u) => set({ u })} />
      <${Num} label="Across" value=${cut.v} onChange=${(v) => set({ v })} />
    </div>`}
    ${side !== "face" && cut.shape === "pocket" && html`<${Check} label="Runs out over the machined face" note="For plates that wrap around the edge" checked=${cut.open} onChange=${(open) => set({ open })} />`}
    ${hardware.kind === "lock" && html`<${Segment} label="Side" value=${cut.side} onChange=${(s) => set({ side: s, u: cut.u, v: 0 })} options=${[["edge", "On the edge"], ["face", "On the face"]]} />`}
    ${tools.length > 1 && html`<${Pick} label="Tool" value=${tools.some((t) => t.id === cut.tool) ? cut.tool : tools[0].id} onChange=${(tool) => set({ tool })} options=${tools.map((t) => [t.id, `T${t.number} ${t.name}, Ø${mm(t.diameter)}`])} />`}
    ${wide && (cut.shape === "slot" || cut.shape === "pocket") && html`<${Check} label="Drill it out first" note="A row of plunges before the side passes. Good for deep lock bodies" checked=${cut.entry === "plunge"} onChange=${(on) => set({ entry: on ? "plunge" : "layers" })} />`}
  </section>`;
}

function ItemPanel({ item, set }) {
  const [u0, u1] = bounds(item.features, 0);
  const spots = [["top", "Top end", u0], ["middle", "Middle", (u0 + u1) / 2]];
  const spot = spots.find((s) => Math.abs(s[2] - item.datum) < 0.01)?.[0];
  return html`<section>
    <h3>${item.kind === "hinge" ? "Hinge" : item.kind === "lock" ? "Lock" : "Handle"}</h3>
    <${Text} label="Name" value=${item.name} onChange=${(name) => name.trim() && set({ name })} />
    ${item.kind !== "handle" && html`<${Pick} label="Sits" value=${item.ref} onChange=${(ref) => set({ ref })} options=${[["center", "On the middle of the edge"], ["face", "At a fixed distance from the machined face"]]} />`}
    ${item.gcode?.trim() && item.kind !== "handle" && html`<${Num} label=${item.ref === "face" ? "Start point from face" : "Start point from the middle"} value=${item.offset} onChange=${(offset) => set({ offset })} />`}
    ${(item.kind === "handle" || item.features.some((f) => f.side === "face")) && html`<${Num} label="From lock edge (backset)" value=${item.backset} min=${0} onChange=${(backset) => set({ backset })} />`}
    ${!item.gcode?.trim() && item.features.length > 0 && html`
      <span class="name">Position is measured to</span>
      <${Segment} label="Measured to" value=${spot} options=${spots} onChange=${(k) => set({ datum: Math.round(spots.find((s) => s[0] === k)[2] * 1000) / 1000 })} />
      <${Num} label="Measuring point, along the drawing" value=${item.datum} onChange=${(datum) => set({ datum })} />`}
    <${Text} label="Notes" area value=${item.notes} onChange=${(notes) => set({ notes })} />
  </section>`;
}

function MacroForm({ item, set }) {
  const list = item.placeholders?.length ? item.placeholders : [];
  return html`<div class="macro">
    <div class="params">
      <h3>Values</h3>
      ${list.map(([name, normal]) => html`<${Text} key=${name} label=${name} value=${item.params[name] ?? normal} onChange=${(v) => set({ params: { ...item.params, [name]: v } })} />`)}
      ${!list.length && html`<p class="quiet">Placeholders like {L1:20} in the code show up here.</p>`}
    </div>
    <${Text} label="G-code, starting 20 mm off the wood at the measured position" area mono rows=${18} value=${item.gcode} onChange=${(gcode) => set({ gcode, placeholders: placeholders(gcode) })} />
  </div>`;
}

const placeholders = (source) => {
  const found = new Map();
  for (const [, name, normal] of source.matchAll(/\{([^{}$:]+)(?::([^{}]*))?\}/g)) if (!found.has(name) || (normal && !found.get(name))) found.set(name, normal || "");
  return [...found];
};

export function HardwareScreen({ app, itemId, openItem, toast, guard }) {
  const { library, machine } = app.state;
  const stored = library.find((h) => h.id === itemId);
  const history = useHistory(stored || null);
  const [selected, setSelected] = useState(null);
  const [mode, setMode] = useState("select");
  const [side, setSide] = useState("edge");
  const [grid, setGrid] = useState(0.5);
  const [answer, setAnswer] = useState(null);
  const [dialog, setDialog] = useState(null);
  const file = useRef();
  useUndoKeys(history);
  const item = history.value;
  const loaded = useRef(itemId);
  useEffect(() => {
    if (loaded.current === itemId && history.value) return;
    loaded.current = itemId;
    const found = library.find((h) => h.id === itemId);
    if (!found) return;
    history.reset(found);
    setSelected(null);
    setMode("select");
    setSide("edge");
    setAnswer(null);
  }, [itemId, library]);
  const dirty = !!item && JSON.stringify(item) !== JSON.stringify(stored);
  useEffect(() => { guard.current = dirty ? item : null; return () => (guard.current = null); }, [dirty, item]);

  const request = useRef(0);
  const content = item && JSON.stringify(item);
  useEffect(() => {
    if (!item || (!item.features.length && !item.gcode.trim())) return setAnswer(null);
    const n = ++request.current;
    const timer = setTimeout(async () => {
      const { placeholders: _, ...hardware } = item;
      try {
        const data = await api("coupon", { hardware });
        // Without a program there is nothing to carve, so keep the last picture and say why.
        if (n === request.current) setAnswer((a) => (data.gcode ? { data } : { data: a?.data, error: data.checks[0]?.text }));
      } catch (e) {
        if (n === request.current) setAnswer((a) => ({ ...a, error: e.message }));
      }
    }, 160);
    return () => clearTimeout(timer);
  }, [content, machine]);

  const set = (values, tag) => history.set((h) => ({ ...h, ...values }), tag);
  const change = (id, values, tag) => history.set((h) => ({ ...h, features: h.features.map((f) => (f.id === id ? { ...f, ...values, ...(f.shape === "hole" && values.width ? { length: values.width } : {}) } : f)) }), tag);
  const remove = (id) => { history.set((h) => ({ ...h, features: h.features.filter((f) => f.id !== id) })); setSelected(null); };
  const drawnSide = item?.kind === "handle" ? "face" : item?.kind === "lock" ? side : "edge";
  const add = (cut) => {
    const id = newId();
    const above = item.features.find((f) => f.id === selected);
    const f = { id, shape: "slot", name: "", side: drawnSide, u: 0, v: 0, length: 100, width: 20, radius: 8, depth: drawnSide === "face" ? 20 : above?.depth ?? 4, through: false, open: false, entry: "layers", points: [], closed: false, tool: "", ...cut };
    if (f.shape === "hole") f.length = f.width;
    if (f.shape === "slot" && f.length < f.width) f.entry = "layers";
    history.set((h) => ({ ...h, features: [...h.features, f] }));
    setSelected(id);
    if (cut.shape !== "hole") setMode("select");
  };
  const save = async (copy) => {
    const { placeholders: _, ...hardware } = copy ? { ...item, id: newId(), name: `${item.name} copy` } : item;
    try {
      const saved = await app.saveHardware(hardware);
      history.reset(saved);
      loaded.current = saved.id;
      if (copy) openItem(saved.id);
      toast(copy ? "Saved as a copy" : "Saved. Doors that use it are updated");
      return true;
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  const create = async (kind) => {
    const made = await app.saveHardware(blank(kind));
    openItem(made.id);
  };
  const bring = async (request) => {
    try {
      const { added, notes } = await api("import_library", request);
      await app.reload();
      setDialog({ added, notes });
      if (added[0]) openItem(added[0].id);
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  const cut = item?.features.find((f) => f.id === selected);
  const macro = !!item?.gcode?.trim();
  const problem = answer?.error || answer?.data?.checks.find((c) => c.level !== "note")?.text;
  const focus = item?.kind === "handle" ? "handle" : item?.kind === "lock" ? (drawnSide === "face" ? "lockface" : "lock") : "hinge1";
  const shownFocus = answer?.data?.placements.some((p) => p.key === focus) ? focus : answer?.data?.placements[0]?.key || "door";
  return html`<main class="hardware">
    <aside class="list">
      <div class="row pad">
        <${Menu} label="New" icon="plus">${KINDS.map(([kind]) => html`<button type="button" key=${kind} onClick=${() => create(kind)}>${kind[0].toUpperCase() + kind.slice(1)}</button>`)}</${Menu}>
        <${Button} icon="folder" onClick=${() => file.current.click()}>Import</${Button}>
        <input ref=${file} type="file" hidden accept=".json" onChange=${async (e) => { const f = e.target.files[0]; e.target.value = ""; f && bring({ text: await readFile(f) }); }} />
      </div>
      ${app.state.old_library && !localStorage.getItem("old-library") && html`<div class="notice"><div><strong>Found your V2 library</strong><p>Bring its hinges, locks and barrels over?</p>
        <div class="row"><${Button} kind="primary" onClick=${() => { localStorage.setItem("old-library", "1"); bring({ old: true }); }}>Import it</${Button}><${Button} kind="ghost" onClick=${() => { localStorage.setItem("old-library", "1"); app.reload(); }}>Not now</${Button}></div></div></div>`}
      <div class="groups">${KINDS.map(([kind, title]) => html`<div key=${kind}><h3>${title}</h3>
        <ul>${library.filter((h) => h.kind === kind).map((h) => html`<li key=${h.id}><button type="button" aria-current=${h.id === itemId} onClick=${() => openItem(h.id)}>
          <${Thumb} hardware=${h.id === item?.id ? item : h} /><span>${h.id === item?.id ? item.name : h.name}</span></button></li>`)}</ul></div>`)}</div>
    </aside>
    ${item ? html`
      <section class="stage">
        <div class="bar">
          ${!macro && html`<div class="tools" role="toolbar" aria-label="Drawing tools">
            ${TOOLS.map(([key, name, help]) => html`<button type="button" key=${key} title=${help} aria-pressed=${mode === key} onClick=${() => setMode(key)}><${Icon} name=${key} /><span>${name}</span></button>`)}
          </div>`}
          ${item.kind === "lock" && !macro && html`<${Segment} label="Side" value=${side} onChange=${(s) => { setSide(s); setSelected(null); }} options=${[["edge", "Edge"], ["face", "Face"]]} />`}
          <span class="grow"></span>
          ${!macro && html`<label class="snap">Snap <select value=${grid} onChange=${(e) => setGrid(+e.target.value)}>${[0.1, 0.5, 1, 5].map((g) => html`<option value=${g} selected=${g === grid}>${g} mm</option>`)}</select></label>`}
          <${Button} kind="ghost" icon="undo" label="Undo (Ctrl+Z)" disabled=${!history.canUndo} onClick=${history.undo} />
          <${Button} kind="ghost" icon="redo" label="Redo (Ctrl+Y)" disabled=${!history.canRedo} onClick=${history.redo} />
        </div>
        <div class="work">
          ${macro ? html`<${MacroForm} item=${item} set=${set} />` : html`<div class="drawing"><${Board} hardware=${item} side=${drawnSide} machine=${machine} selected=${selected} onSelect=${setSelected} change=${change} add=${add} remove=${remove} mode=${mode} setMode=${setMode} grid=${grid} />
            ${!item.features.some((f) => (f.side === "face") === (drawnSide === "face")) && mode === "select" && html`<p class="hollow">Pick a shape above, then draw it on the wood.</p>`}
            ${mode !== "select" && html`<p class="help">${TOOLS.find((t) => t[0] === mode)[2]}. Esc to stop.</p>`}</div>`}
          ${answer?.data ? html`<${Viewport} key=${item.id} data=${answer.data} door=${answer.data.door} focus=${shownFocus} quiet />` : html`<div class="viewport empty"><p>The finished cut shows here.</p></div>`}
        </div>
      </section>
      <aside class="side">
        <div class="inspector">
          ${!macro && html`<section><h3>Cuts, in order</h3>
            ${item.features.length ? html`<ol class="order">${item.features.map((f) => html`<li key=${f.id} class=${f.id === selected ? "active" : ""}>
              <button type="button" class="link plain" onClick=${() => { if (item.kind === "lock") setSide(f.side); setSelected(f.id); setMode("select"); }}><${Icon} name=${f.shape} size="16" />${f.name || SHAPE[f.shape]}<small>${f.through ? "through" : `${mm(f.depth)} deep`}</small></button></li>`)}</ol>` : html`<p class="quiet">Nothing drawn yet.</p>`}
          </section>`}
          ${cut ? html`<${CutPanel} key=${cut.id} hardware=${item} cut=${cut} side=${sideOf(item, cut)} machine=${machine} change=${change} remove=${remove}
              duplicate=${() => add({ ...cut, id: newId(), u: cut.u + 10 })}
              order=${(i, by) => history.set((h) => { const all = [...h.features]; [all[i], all[i + by]] = [all[i + by], all[i]]; return { ...h, features: all }; })} />`
            : html`<${ItemPanel} item=${item} set=${set} />`}
        </div>
        <div class="foot">
          <div class=${`checks ${problem ? (answer.error || !answer.data.ok ? "bad" : "care") : answer?.data ? "good" : ""}`}>
            ${problem || answer?.data ? html`<${Icon} name=${problem ? "alert" : "check"} />` : ""}
            <div><strong>${problem ? "Check this" : answer?.data ? "Cuts cleanly" : "Nothing to check yet"}</strong><p>${problem || (answer?.data ? `About ${duration(answer.data.minutes)} for one, with the tool change` : "")}</p></div></div>
          <div class="row">
            <${Button} kind="primary" disabled=${!dirty} onClick=${() => save()}>Save</${Button}>
            <${Button} disabled=${!dirty} onClick=${() => { history.reset(stored); setSelected(null); }}>Discard</${Button}>
            <span class="grow"></span>
            <${Button} kind="ghost" icon="copy" label="Save as a copy" onClick=${() => save(true)} />
            <${Button} kind="ghost" icon="trash" label="Delete" onClick=${() => setDialog("delete")} />
          </div>
        </div>
      </aside>` : html`<section class="stage hollow-stage"><p>Pick a hinge, lock or handle to see its drawing.</p></section>`}
    ${dialog === "delete" && html`<${Dialog} title=${`Delete ${item.name}?`} onClose=${() => setDialog(null)} footer=${html`<span class="grow"></span><${Button} onClick=${() => setDialog(null)}>Keep it</${Button}>
        <${Button} kind="danger" onClick=${async () => { setDialog(null); await app.deleteHardware(item.id); history.reset(null); openItem(null); }}>Delete</${Button}>`}>
      <p>Doors that use it will show a problem until you pick something else.</p></${Dialog}>`}
    ${dialog?.added && html`<${Dialog} title=${`${plural(dialog.added.length, "item")} imported`} onClose=${() => setDialog(null)} footer=${html`<span class="grow"></span><${Button} kind="primary" onClick=${() => setDialog(null)}>Done</${Button}>`}>
      <ul>${dialog.added.map((h) => html`<li><strong>${h.name}</strong>, ${h.gcode ? "kept as G-code" : "now a drawing"}</li>`)}</ul>
      ${dialog.notes.length > 0 && html`<div class="notice warning"><${Icon} name="alert" /><ul>${dialog.notes.map((n) => html`<li>${n}</li>`)}</ul></div>`}
    </${Dialog}>`}
  </main>`;
}
