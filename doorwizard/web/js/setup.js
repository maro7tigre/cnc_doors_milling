import { html, useEffect, useState, mm, newId } from "./lib.js";
import { Button, Icon, Num, Pick, Segment, Text } from "./ui.js";
import { Viewport } from "./viewport.js";
import { Front } from "./front.js";
import { Thumb } from "./shapes.js";
import { Checks, HandMark, Status, Steps, focusField, useInSight } from "./parts.js";
import { doorName, newDoor, useProgram } from "./session.js";

const HANDS = [["right", "Right (droite)"], ["left", "Left (gauche)"]];

/** Heading with a switch that leaves the part out of this door. */
const Part = ({ title, on, onSwitch, children }) => html`<section class=${on ? "" : "off"}>
  <label class="switch"><h3>${title}</h3><input type="checkbox" role="switch" checked=${on} aria-label=${title} onChange=${(e) => onSwitch(e.target.checked)} /></label>
  ${on && children}
</section>`;

function HardwarePick({ kind, label, value, library, onChange, onChoose }) {
  const options = library.filter((h) => h.kind === kind);
  const chosen = options.find((h) => h.id === value);
  return html`<div class="hardware-pick">
    <button type="button" class="frame" title="See all pictures" onClick=${onChoose}>${chosen && html`<${Thumb} hardware=${chosen} />`}</button>
    <${Pick} label=${label} value=${chosen ? value : "gone"} onChange=${onChange} options=${[...(chosen ? [] : [["gone", "Deleted, pick another"]]), ...options.map((h) => [h.id, h.name])]} />
  </div>`;
}

function Order({ placed, custom, update }) {
  const [from, setFrom] = useState(null);
  const [over, setOver] = useState(null);
  const move = (i, to) => {
    const keys = placed.map((p) => p.key);
    keys.splice(to, 0, ...keys.splice(i, 1));
    update({ order: keys });
  };
  return html`<section>
    <div class="row spread"><h3>Milling order</h3>${custom && html`<button type="button" class="link" onClick=${() => update({ order: [] })}>Back to automatic</button>`}</div>
    <ol class="order">${placed.map((p, i) => html`<li key=${p.key} draggable="true" class=${over === i && from !== null && from !== i ? (from < i ? "after" : "before") : ""}
        onDragStart=${(e) => { setFrom(i); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", p.label); }} onDragOver=${(e) => { if (from !== null) { e.preventDefault(); setOver(i); } }}
        onDrop=${(e) => { e.preventDefault(); from !== null && from !== i && move(from, i); }} onDragEnd=${() => { setFrom(null); setOver(null); }}>
      <span class="label"><${Icon} name="grab" size="15" />${p.label}</span>
      <${Button} kind="ghost small" icon="up" label=${`Mill ${p.label} earlier`} disabled=${!i} onClick=${() => move(i, i - 1)} />
      <${Button} kind="ghost small" icon="down" label=${`Mill ${p.label} later`} disabled=${i === placed.length - 1} onClick=${() => move(i, i + 1)} />
    </li>`)}</ol></section>`;
}

const DoorChip = ({ door, index, active, check, onPick }) => {
  const node = useInSight(active);
  return html`<button type="button" ref=${node} class="door" aria-pressed=${active} onClick=${onPick}>
    <${HandMark} hand=${door.hand} /><span class="what"><strong>${doorName(door, index)}${door.qty > 1 ? ` ×${door.qty}` : ""}</strong><small>${mm(door.height)} × ${mm(door.width)}</small></span><${Status} check=${check} /></button>`;
};

/** Step 2: the door in the middle, its sizes and lock on the left, hinges and order on the right. */
export function SetupTab({ app, door, doors, setDoors, setPicked, history, checkOf, onSheet, back, next, toast }) {
  const { library, machine } = app.state;
  const [view, setView] = useState("front");
  const [hint, setHint] = useState(null);
  const [focus, setFocus] = useState("door");
  const [last, setLast] = useState({});
  const { data, door: shownDoor, result, error, busy } = useProgram(door, library, machine);
  useEffect(() => { setHint(null); setFocus("door"); }, [door.id]);
  useEffect(() => { if (result && focus !== "door" && !result.placements.some((p) => p.key === focus)) setFocus("door"); }, [result]);

  const update = (values, tag) => setDoors((all) => all.map((d) => (d.id === door.id ? { ...d, ...values } : d)), tag);
  const auto = data?.auto || { hinges: [], lock: door.height / 2 };
  const item = (kind) => library.find((h) => h.id === door[kind]);
  const hinge = item("hinge"), lock = item("lock"), barrel = item("handle");
  const spots = door.hinge_positions || auto.hinges;
  const middle = (h) => (h?.ref === "face" ? 0 : door.thickness / 2) + (h?.offset || 0);
  const lockHeight = door.lock_height ?? auto.lock;
  const lockFace = lock?.features.some((f) => f.side === "face");
  const field = (key, label, more = {}) => html`<${Num} key=${key} label=${label} value=${door[key]} hint=${key} onHint=${setHint} onChange=${(v) => update({ [key]: v })} ...${more} />`;
  const onOff = (kind) => (on) => {
    if (!on) { setLast({ ...last, [kind]: door[kind] }); return update({ [kind]: "" }); }
    const id = last[kind] && library.some((h) => h.id === last[kind]) ? last[kind] : library.find((h) => h.kind === kind)?.id;
    id ? update({ [kind]: id }) : back();
  };
  const choose = (kind, label) => html`<${HardwarePick} kind=${kind} label=${label} value=${door[kind]} library=${library} onChoose=${back} onChange=${(id) => id !== "gone" && update({ [kind]: id })} />`;
  const count = (n) => update({ hinge_count: n, hinge_positions: door.hinge_positions && (n < spots.length ? spots.slice(0, n) : [...spots, Math.min(door.height, Math.round((spots.at(-1) || 0) + 150))]) });
  const add = (more) => { setDoors((all) => [...all, ...more]); setPicked(more[0].id); };
  const drop = () => {
    const i = doors.indexOf(door);
    setDoors((all) => all.filter((d) => d.id !== door.id));
    setPicked((doors[i + 1] || doors[i - 1]).id);
    toast("Door removed", { label: "Undo", run: history.undo });
  };
  const jump = (c) => {
    if (!c.key) return;
    setFocus(c.key === "lockface" && !result?.placements.some((p) => p.key === "lockface") ? "lock" : c.key);
    focusField(c.key.startsWith("lock") ? "lock_height" : c.key === "handle" ? "handle_height" : c.key);
  };
  return html`<main class="door-setup">
    <aside class="left">
      <section><h3>Door</h3>
        ${field("height", "Height", { min: 300, max: 4000, step: 10 })}
        ${field("width", "Width", { min: 100, max: 2500, step: 10 })}
        ${field("thickness", "Thickness", { min: 10, max: 200 })}
        <div class="cols wide-first"><${Text} label="Name" value=${door.ref} placeholder=${doorName(door, doors.indexOf(door))} onChange=${(ref) => update({ ref })} />
          <${Num} label="Quantity" unit="" value=${door.qty} min=${1} max=${9999} onChange=${(qty) => update({ qty: Math.round(qty) })} /></div>
      </section>
      <${Part} title="Lock" on=${!!door.lock} onSwitch=${onOff("lock")}>
        ${choose("lock", "Lock type")}
        ${field("lock_height", "Height from bottom", { auto: auto.lock, min: 0, max: door.height, step: 10 })}
        ${lock && field("lock_offset", "Middle from face", { auto: middle(lock), min: -200, max: 200 })}
        ${lockFace && !barrel && field("backset", "From lock edge", { auto: lock.backset, min: 0, max: door.width })}
      </${Part}>
      <${Part} title="Barrel" on=${!!door.handle} onSwitch=${onOff("handle")}>
        ${choose("handle", "Barrel type")}
        ${field("handle_height", "Height from bottom", { auto: lockHeight, min: 0, max: door.height, step: 10 })}
        ${barrel && field("backset", "From lock edge", { auto: barrel.backset, min: 0, max: door.width })}
      </${Part}>
    </aside>
    <section class="stage">
      <div class="bar">
        <${Segment} label="Hand" value=${door.hand} onChange=${(hand) => update({ hand })} options=${HANDS} />
        <span class="grow"></span>
        <${Segment} label="View" value=${view} onChange=${setView} options=${[["front", "Flat"], ["3d", "3D"]]} />
      </div>
      <div class="views">
        ${view === "front" ? html`<${Front} door=${door} result=${data} library=${library} update=${update} hint=${hint} setHint=${setHint} />`
          : html`<${Viewport} data=${data} door=${shownDoor} hint=${hint} focus=${focus} onFocus=${setFocus} />`}
      </div>
      <div class="strip">
        <div class="doors">${doors.map((d, i) => html`<${DoorChip} key=${d.id} door=${d} index=${i} active=${d === door} check=${checkOf(d)} onPick=${() => setPicked(d.id)} />`)}</div>
        <div class="row">
          <${Button} icon="plus" onClick=${() => add([newDoor(library, door)])}>Door</${Button}>
          <${Button} icon="sheet" onClick=${onSheet}>From Excel</${Button}>
          <${Button} kind="ghost" icon="copy" label="Duplicate this door" onClick=${() => add([{ ...door, id: newId(), done: false }])} />
          <${Button} kind="ghost" icon="trash" label="Remove this door" disabled=${doors.length < 2} onClick=${drop} />
        </div>
      </div>
    </section>
    <aside class="right">
      <div class="inspector">
        <${Part} title="Hinges" on=${!!door.hinge} onSwitch=${onOff("hinge")}>
          ${choose("hinge", "Hinge type")}
          <div class="row spread"><span class="name">Number of hinges</span>
            <span class="stepper"><${Button} icon="minus" label="One hinge less" disabled=${spots.length < 2} onClick=${() => count(spots.length - 1)} /><output>${spots.length}</output>
              <${Button} icon="plus" label="One more hinge" disabled=${spots.length > 9} onClick=${() => count(spots.length + 1)} /></span></div>
          <div class="row spread"><span class="name">From the top of the door</span>
            ${door.hinge_positions ? html`<button type="button" class="link" onClick=${() => update({ hinge_positions: null, hinge_count: spots.length })}>Back to automatic</button>` : html`<span class="name">automatic</span>`}</div>
          <div class=${`hinges ${spots.length > 5 ? "cols" : ""} ${door.hinge_positions ? "" : "following"}`}>${spots.map((p, i) => html`<${Num} key=${i} label=${`Hinge ${i + 1}`} value=${p} min=${0} max=${door.height} hint=${`hinge${i + 1}`} onHint=${setHint}
            onChange=${(v) => update({ hinge_positions: spots.map((s, n) => (n === i ? v : s)) })} />`)}</div>
          ${hinge && field("hinge_offset", hinge.ref === "face" ? "Shift from face" : "Middle from face", { auto: middle(hinge), min: -200, max: 200 })}
        </${Part}>
        ${data?.placements.length > 1 && html`<${Order} placed=${data.placements} custom=${door.order.length > 0} update=${update} />`}
      </div>
      <div class="foot"><${Checks} result=${result} busy=${busy} error=${error} onPick=${jump} /></div>
    </aside>
    <${Steps} back=${{ label: "Back", go: back }} next=${{ label: "Next", go: next }}>Click a size to change it. Drag a hinge or the lock to move it.</${Steps}>
  </main>`;
}
