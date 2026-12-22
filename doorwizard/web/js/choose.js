import { html, useRef, useState, api, newId, plural, readFile } from "./lib.js";
import { Button, Dialog, Icon, Segment } from "./ui.js";
import { Thumb } from "./shapes.js";
import { Steps } from "./parts.js";
import { doorName } from "./session.js";

const KINDS = [["hinge", "Hinges", "hinge"], ["lock", "Locks", "lock"], ["handle", "Barrels", "barrel"]];
const blank = (kind, name) => ({ id: newId(), kind, name: `New ${name}`, notes: "", ref: "center", datum: 0, backset: 50, offset: 0, features: [], gcode: "", params: {} });

/** Step 1: pick the hinge, lock and barrel from pictures. */
export function ChooseTab({ app, door, doors, setDoors, history, onEdit, next, toast }) {
  const { library } = app.state;
  const same = KINDS.every(([k]) => doors.every((d) => d[k] === doors[0][k]));
  const [scope, setScope] = useState(same ? "all" : "one");
  const [imported, setImported] = useState(null);
  const file = useRef();
  const all = doors.length > 1 && scope === "all";
  const pick = (kind, id) => {
    const value = door[kind] === id ? "" : id;
    const reset = kind === "hinge" ? { hinge_offset: null } : kind === "lock" ? { lock_offset: null, backset: null } : { backset: null };
    setDoors((list) => list.map((d) => (all || d.id === door.id ? { ...d, [kind]: value, ...reset } : d)));
    if (all) toast(`Changed on ${plural(doors.length, "door")}`, { label: "Undo", run: history.undo });
  };
  const create = async (kind, name) => {
    try {
      onEdit((await app.saveHardware(blank(kind, name))).id);
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  const bring = async (request) => {
    try {
      const found = await api("import_library", request);
      await app.reload();
      setImported(found);
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  const old = app.state.old_library && !localStorage.getItem("old-library");
  const settle = () => localStorage.setItem("old-library", "1");
  const nameOf = (kind) => library.find((h) => h.id === door[kind])?.name || "none";
  return html`<main class="choose">
    <div class="bar">
      ${doors.length > 1 ? html`<span class="name">Choosing for</span><${Segment} label="Choosing for" value=${scope} onChange=${setScope}
          options=${[["all", `All ${doors.length} doors`], ["one", `Only ${doorName(door, doors.indexOf(door))}`]]} />` : html`<span class="name">Click what this door gets. Click again to leave it out.</span>`}
      <span class="grow"></span>
      <${Button} icon="folder" onClick=${() => file.current.click()}>Load a profile set</${Button}>
      <input ref=${file} type="file" hidden accept=".json" onChange=${async (e) => { const f = e.target.files[0]; e.target.value = ""; f && bring({ text: await readFile(f) }); }} />
    </div>
    ${old && html`<div class="notice"><${Icon} name="folder" /><div><strong>Your profiles from the last version are on this computer</strong>
      <div class="row"><${Button} kind="primary" onClick=${() => { settle(); bring({ old: true }); }}>Bring them over</${Button}><${Button} kind="ghost" onClick=${() => { settle(); app.reload(); }}>Not now</${Button}></div></div></div>`}
    <div class="columns">${KINDS.map(([kind, title, name]) => html`<section key=${kind} aria-label=${title}>
      <h2>${title}</h2>
      <div class="cards">
        ${library.filter((h) => h.kind === kind).map((h) => html`<div key=${h.id} class=${`card ${door[kind] === h.id ? "chosen" : ""}`}>
          <button type="button" class="pick" aria-pressed=${door[kind] === h.id} onClick=${() => pick(kind, h.id)}>
            <${Thumb} hardware=${h} width=${168} height=${84} /><span>${h.name}</span>
            ${door[kind] === h.id && html`<i class="badge"><${Icon} name="check" size="16" /></i>`}
          </button>
          <button type="button" class="link" aria-label=${`Edit ${h.name}`} onClick=${() => onEdit(h.id)}>Edit</button>
        </div>`)}
        <button type="button" class="card new" onClick=${() => create(kind, name)}><${Icon} name="plus" size="26" /><span>Draw a new ${name}</span></button>
      </div></section>`)}</div>
    <${Steps} next=${{ label: "Next", go: next }}>
      <span>Hinge: <strong>${nameOf("hinge")}</strong>, lock: <strong>${nameOf("lock")}</strong>, barrel: <strong>${nameOf("handle")}</strong></span></${Steps}>
    ${imported && html`<${Dialog} title=${`${plural(imported.added.length, "profile")} loaded`} onClose=${() => setImported(null)} footer=${html`<span class="grow"></span><${Button} kind="primary" onClick=${() => setImported(null)}>Done</${Button}>`}>
      <ul>${imported.added.map((h) => html`<li><strong>${h.name}</strong>, ${h.gcode ? "kept as G-code" : "now a drawing"}</li>`)}</ul>
      ${imported.notes.length > 0 && html`<div class="notice warning"><${Icon} name="alert" /><ul>${imported.notes.map((n) => html`<li>${n}</li>`)}</ul></div>`}
    </${Dialog}>`}
  </main>`;
}
