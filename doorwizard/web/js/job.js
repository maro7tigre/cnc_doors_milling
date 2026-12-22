import { html, useEffect, useMemo, useRef, useState, api, duration, mm, newId, plural } from "./lib.js";
import { Button, Check, Dialog, Icon, Menu, Num, Pick, Segment, Text, useUndoKeys } from "./ui.js";
import { Viewport } from "./viewport.js";
import { Code } from "./code.js";
import { SheetDialog } from "./sheet.js";
import { Sheet } from "./doorsheet.js";
import { Thumb } from "./shapes.js";

const SIDES = { right: "Right (droite)", left: "Left (gauche)" };

export function newDoor(library, like) {
  const first = (kind) => library.find((h) => h.kind === kind)?.id || "";
  return {
    height: 2100, width: 900, thickness: 40, hand: "right", hinge: first("hinge"), hinge_count: 3, hinge_positions: null, hinge_offset: null,
    lock: first("lock"), lock_height: null, lock_offset: null, handle: "", handle_height: null, backset: null, order: [],
    ...like, id: newId(), ref: "", qty: 1, done: false,
  };
}

const HandMark = ({ hand }) => html`<svg class="hand-mark" width="15" height="24" viewBox="0 0 15 24" role="img" aria-label=${hand}>
  <rect x="1.5" y="1.5" width="12" height="21" rx="1" />
  <path d=${hand === "right" ? "M13.5 5v4M13.5 15v4" : "M1.5 5v4M1.5 15v4"} class="hinges" />
  <circle cx=${hand === "right" ? 4.5 : 10.5} cy="12.5" r="1.2" class="knob" />
</svg>`;

const Status = ({ check }) => {
  if (!check) return html`<span class="status wait" title="Checking"></span>`;
  if (check.errors) return html`<span class="status error" title=${check.first}><${Icon} name="alert" size="15" /></span>`;
  if (check.warnings) return html`<span class="status warning" title=${check.first}><${Icon} name="alert" size="15" /></span>`;
  return html`<span class="status ok" title="Ready to cut"><${Icon} name="check" size="15" /></span>`;
};

function DoorRow({ door, index, active, check, onPick, onDone }) {
  const row = useRef();
  useEffect(() => active && row.current.scrollIntoView({ block: "nearest" }), [active]);
  return html`<li ref=${row} class=${`door ${active ? "active" : ""} ${door.done ? "done" : ""}`}>
    <button type="button" class="main" aria-current=${active} onClick=${onPick}>
      <${HandMark} hand=${door.hand} />
      <span class="what"><strong>${mm(door.height)} × ${mm(door.width)}</strong><small>${door.ref || `Door ${index + 1}`}, ${mm(door.thickness)} mm</small></span>
      ${door.qty > 1 && html`<span class="qty">×${door.qty}</span>`}
      <${Status} check=${check} />
    </button>
    <input type="checkbox" title="Mark as cut" aria-label=${`Door ${index + 1} is cut`} checked=${door.done} onChange=${(e) => onDone(e.target.checked)} />
  </li>`;
}

function HardwarePick({ label, kind, value, library, onChange, onEdit }) {
  const options = library.filter((h) => h.kind === kind);
  const chosen = library.find((h) => h.id === value);
  return html`<div class="hardware-pick">
    ${chosen ? html`<button type="button" class="frame" title=${`Open ${chosen.name}`} onClick=${() => onEdit(chosen.id)}><${Thumb} hardware=${chosen} /></button>` : html`<span class="frame none"></span>`}
    <${Pick} label=${label} value=${chosen ? value : value ? "gone" : ""} onChange=${onChange}
      options=${[["", "None"], ...(value && !chosen ? [["gone", "Deleted hardware"]] : []), ...options.map((h) => [h.id, h.name])]} />
  </div>`;
}

function Inspector({ door, update, library, result, setHint, onEditHardware, focus, setFocus }) {
  const auto = result?.auto || { hinges: [], lock: door.height / 2 };
  const lockHeight = door.lock_height ?? auto.lock;
  const lock = library.find((h) => h.id === door.lock), handle = library.find((h) => h.id === door.handle), hinge = library.find((h) => h.id === door.hinge);
  const spots = door.hinge_positions || auto.hinges;
  const faced = handle || (lock && lock.features.some((f) => f.side === "face") ? lock : null);
  const field = (key, label, more = {}) => html`<${Num} key=${key} label=${label} value=${door[key]} hint=${key} onHint=${setHint} onChange=${(v) => update({ [key]: v })} ...${more} />`;
  const middle = (h) => (h?.ref === "face" ? 0 : door.thickness / 2) + (h?.offset || 0);
  const moveHinge = (i, v) => update({ hinge_positions: spots.map((s, n) => (n === i ? v : s)) });
  const placed = result?.placements || [];
  const reorder = (i, by) => {
    const keys = placed.map((p) => p.key);
    [keys[i], keys[i + by]] = [keys[i + by], keys[i]];
    update({ order: keys });
  };
  return html`<div class="inspector">
    <section>
      <h3>Door</h3>
      <div class="cols three">
        ${field("height", "Height", { min: 300, max: 4000, step: 10 })}
        ${field("width", "Width", { min: 100, max: 2500, step: 10 })}
        ${field("thickness", "Thickness", { min: 10, max: 200 })}
      </div>
      <${Segment} label="Hand" value=${door.hand} onChange=${(hand) => update({ hand })} options=${Object.entries(SIDES)} />
      <div class="cols wide-first">
        <${Text} label="Name" value=${door.ref} placeholder="Optional" onChange=${(ref) => update({ ref })} />
        <${Num} label="Quantity" unit="" value=${door.qty} min=${1} max=${9999} onChange=${(qty) => update({ qty: Math.round(qty) })} />
      </div>
    </section>
    <section>
      <h3>Hinges</h3>
      <${HardwarePick} label="Type" kind="hinge" value=${door.hinge} library=${library} onChange=${(v) => update({ hinge: v })} onEdit=${onEditHardware} />
      ${hinge && html`
        <div class="row spread"><span class="name">Count</span>
          <span class="stepper"><${Button} icon="minus" label="One hinge less" disabled=${door.hinge_count < 1} onClick=${() => update({ hinge_count: door.hinge_count - 1, hinge_positions: door.hinge_positions && spots.slice(0, -1) })} />
            <output>${spots.length}</output>
            <${Button} icon="plus" label="One more hinge" disabled=${door.hinge_count > 9} onClick=${() => update({ hinge_count: door.hinge_count + 1, hinge_positions: door.hinge_positions && [...spots, Math.round((spots.at(-1) || 0) + 150)] })} /></span></div>
        <${Segment} label="Hinge spacing" value=${door.hinge_positions ? "own" : "auto"} options=${[["auto", "Shop spacing"], ["own", "Own positions"]]}
          onChange=${(v) => update({ hinge_positions: v === "own" ? auto.hinges : null, hinge_count: spots.length })} />
        <div class="cols three">${spots.map((p, i) => html`<${Num} key=${i} label=${`Hinge ${i + 1}`} value=${p} min=${0} max=${door.height} hint=${`hinge${i + 1}`} onHint=${setHint} onChange=${(v) => moveHinge(i, v)} />`)}</div>
        <p class="quiet">From the top of the door</p>
        ${field("hinge_offset", hinge.ref === "face" ? "Shift from face" : "Hinge middle from face", { auto: middle(hinge), min: -200, max: 200 })}`}
    </section>
    <section>
      <h3>Lock</h3>
      <${HardwarePick} label="Type" kind="lock" value=${door.lock} library=${library} onChange=${(v) => update({ lock: v })} onEdit=${onEditHardware} />
      ${lock && html`<div class="cols">
        ${field("lock_height", "Height from bottom", { auto: auto.lock, min: 0, max: door.height, step: 10 })}
        ${field("lock_offset", "Lock middle from face", { auto: middle(lock), min: -200, max: 200 })}
      </div>`}
    </section>
    <section>
      <h3>Handle</h3>
      <${HardwarePick} label="Type" kind="handle" value=${door.handle} library=${library} onChange=${(v) => update({ handle: v })} onEdit=${onEditHardware} />
      ${faced && html`<div class="cols">
        ${handle && field("handle_height", "Height from bottom", { auto: lockHeight, min: 0, max: door.height, step: 10 })}
        ${field("backset", "From lock edge", { auto: faced.backset, min: 0, max: door.width })}
      </div>`}
    </section>
    ${placed.length > 1 && html`<section>
      <div class="row spread"><h3>Cutting order</h3>${door.order.length > 0 && html`<button type="button" class="link" onClick=${() => update({ order: [] })}>Back to automatic</button>`}</div>
      <ol class="order">${placed.map((p, i) => html`<li key=${p.key} class=${focus === p.key ? "active" : ""}>
        <button type="button" class="link plain" onClick=${() => setFocus(p.key)}>${p.label}</button>
        <${Button} kind="ghost small" icon="up" label=${`Cut ${p.label} earlier`} disabled=${!i} onClick=${() => reorder(i, -1)} />
        <${Button} kind="ghost small" icon="down" label=${`Cut ${p.label} later`} disabled=${i === placed.length - 1} onClick=${() => reorder(i, 1)} />
      </li>`)}</ol>
      ${door.order.length > 0 && html`<p class="quiet">Your own order can add tool changes</p>`}
    </section>`}
  </div>`;
}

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

function Checks({ result, busy, error, onLine, onFocus }) {
  if (error) return html`<div class="checks bad"><${Icon} name="alert" /><div><strong>Fix this first</strong><p>${error}</p></div></div>`;
  if (!result) return html`<div class="checks"><div><strong>Checking…</strong></div></div>`;
  const merged = merge(result.checks);
  const errors = merged.filter((c) => c.level === "error"), others = merged.filter((c) => c.level !== "error");
  return html`<div class=${`checks ${errors.length ? "bad" : others.some((c) => c.level === "warning") ? "care" : "good"} ${busy ? "busy" : ""}`}>
    <${Icon} name=${errors.length || others.some((c) => c.level === "warning") ? "alert" : "check"} />
    <div>
      <strong>${errors.length ? `${plural(errors.length, "problem")} to fix` : others.some((c) => c.level === "warning") ? "Look at this before you cut" : "Ready to cut"}</strong>
      ${!errors.length && html`<p>${duration(result.minutes)}, ${plural(result.tools.length, "tool")} (${result.tools.map((t) => "T" + t).join(", ")})</p>`}
      ${merged.length > 0 && html`<ul>${[...errors, ...others].slice(0, 6).map((c, i) => html`<li key=${i} class=${c.level}>
        ${c.line || c.key ? html`<button type="button" class="link plain" onClick=${() => (c.line ? onLine(c.line) : onFocus(c.key))}>${c.text}${c.line ? ` (line ${c.line})` : ""}</button>` : c.text}</li>`)}</ul>`}
      ${merged.length > 6 && html`<p>and ${merged.length - 6} more</p>`}
    </div>
  </div>`;
}

function ConfirmSetup({ machine, onClose, onConfirm, onOpen }) {
  const points = [
    ["tools", "Tool numbers, diameters and spindles match the machine", machine.tools.map((t) => `T${t.number} Ø${mm(t.diameter)} on $${t.spindle}`).join(", ")],
    ["zero", `Z zero is ${machine.zero === "table" ? "the table the door lies on" : "the top of the door"}, X zero is the top end of the door`, `Right door ${machine.right.offset}, left door ${machine.left.offset}`],
    ["sides", "Y zero is the hinge edge, and the lock is cut from the far side", "Hinge edge at Y 0, lock edge at the door width"],
    ["air", "I will run the first program of each hand in the air", "Watch which edge the hinges land on"],
  ];
  const [done, setDone] = useState({});
  return html`<${Dialog} title="Before the first export" onClose=${onClose} footer=${html`<${Button} kind="ghost" onClick=${onOpen}>Open machine setup</${Button}><span class="grow"></span>
      <${Button} onClick=${onClose}>Cancel</${Button}><${Button} kind="primary" disabled=${points.some(([k]) => !done[k])} onClick=${onConfirm}>Confirm and export</${Button}>`}>
    <p>The starting values come from your example programs. The app cannot see your machine, so please check these once.</p>
    <div class="stack">${points.map(([key, label, note]) => html`<${Check} key=${key} label=${label} note=${note} checked=${!!done[key]} onChange=${(v) => setDone({ ...done, [key]: v })} />`)}</div>
  </${Dialog}>`;
}

export function JobScreen({ app, history, jobId, openJob, onEditHardware, goMachine, toast }) {
  const { library, machine, jobs } = app.state;
  const job = history.value;
  const [picked, setPicked] = useState(null);
  const [view, setView] = useState("3d");
  const [focus, setFocus] = useState("door");
  const [hint, setHint] = useState(null);
  const [lines, setLines] = useState(null);
  const [current, setCurrent] = useState(null);
  const [answer, setAnswer] = useState({});
  const [checks, setChecks] = useState({});
  const [dialog, setDialog] = useState(null);
  const [exported, setExported] = useState(null);
  const [saving, setSaving] = useState(false);
  useUndoKeys(history);

  const doors = job?.doors || [];
  const door = doors.find((d) => d.id === picked) || doors[0];
  const setDoors = (change, tag) => history.set((j) => ({ ...j, doors: change(j.doors) }), tag);
  const update = (values) => setDoors((all) => all.map((d) => (d.id === door.id ? { ...d, ...values } : d)));

  // Ask for the program of the open door. Only the newest answer counts.
  const request = useRef(0);
  const content = door && JSON.stringify({ ...door, id: 0, qty: 0, done: 0 });
  useEffect(() => {
    if (!door) return;
    const n = ++request.current;
    const timer = setTimeout(async () => {
      try {
        const data = await api("program", { door });
        if (n === request.current) setAnswer({ id: door.id, data, door, content });
      } catch (e) {
        if (n === request.current) setAnswer((a) => ({ ...a, id: door.id, content, error: e.message }));
      }
    }, answer.id === door.id ? 120 : 0);
    return () => clearTimeout(timer);
  }, [content, door?.id, library, machine]);
  useEffect(() => { setLines(null); setCurrent(null); setHint(null); }, [door?.id]);
  const result = answer.id === door?.id && !answer.error ? answer.data : null;
  const busy = answer.content !== content;
  useEffect(() => {
    if (result && focus !== "door" && !result.placements.some((p) => p.key === focus)) setFocus("door");
  }, [result]);

  // Check the other doors in the background, one at a time.
  const key = (d) => JSON.stringify([{ ...d, id: 0, qty: 0, done: 0, ref: 0 }]);
  const stamp = useMemo(() => ({}), [library, machine]);
  useEffect(() => {
    let stop = false;
    (async () => {
      for (const d of doors) {
        const k = key(d);
        if (checks[k]?.stamp === stamp) continue;
        try {
          const check = await api("summary", { door: d });
          if (stop) return;
          setChecks((all) => ({ ...all, [k]: { ...check, stamp } }));
        } catch (e) {
          if (stop) return;
          setChecks((all) => ({ ...all, [k]: { errors: 1, first: e.message, stamp } }));
        }
      }
    })();
    return () => (stop = true);
  }, [job, stamp]);
  const checkOf = (d) => { const c = checks[key(d)]; return c?.stamp === stamp ? c : null; };

  const add = (more) => {
    setDoors((all) => [...all, ...more]);
    setPicked(more[0].id);
  };
  const dropDoor = () => {
    const i = doors.indexOf(door);
    setDoors((all) => all.filter((d) => d.id !== door.id));
    setPicked((doors[i + 1] || doors[i - 1])?.id);
    toast("Door removed", { label: "Undo", run: history.undo });
  };
  const runExport = async (ids) => {
    setSaving(true);
    try {
      await app.flush();
      setExported({ ...(await api("export", { id: job.id, doors: ids })) });
      setDialog("exported");
    } catch (e) {
      toast(e.message, null, "error");
    }
    setSaving(false);
  };
  const askExport = (ids) => (machine.confirmed ? runExport(ids) : setDialog({ confirm: ids }));
  const seeLine = (line) => { setView("code"); setLines([line, line]); setCurrent(line); };

  if (!job) return html`<main class="welcome">
    <h1>Start with an order or a single door</h1>
    <p>A job holds the doors you cut together. Each one gets its own checked program.</p>
    <div class="row">
      <${Button} kind="primary big" icon="sheet" onClick=${() => app.createJob([], true)}>Add doors from a sheet</${Button}>
      <${Button} kind="big" icon="plus" onClick=${() => app.createJob([newDoor(library)])}>Add one door</${Button}>
    </div>
    ${jobs.length > 0 && html`<h2>Your jobs</h2><ul class="jobs">${jobs.map((j) => html`<li key=${j.id}><button type="button" disabled=${j.broken} onClick=${() => openJob(j.id)}><strong>${j.name}</strong><span>${j.done} of ${plural(j.doors, "door")} cut</span></button></li>`)}</ul>`}
  </main>`;

  const total = doors.reduce((n, d) => n + d.qty, 0), cut = doors.reduce((n, d) => n + (d.done ? d.qty : 0), 0);
  const failing = doors.filter((d) => checkOf(d)?.errors).length;
  const time = doors.reduce((n, d) => n + (checkOf(d)?.minutes || 0) * d.qty, 0);
  const shown = answer.id === door?.id ? answer : null;
  return html`<main class="job">
    <aside class="list">
      <div class="head">
        <${Menu} label=${job.name} kind="title">
          ${jobs.map((j) => html`<button type="button" key=${j.id} aria-current=${j.id === jobId} onClick=${() => openJob(j.id)}><span>${j.id === jobId ? job.name : j.name}</span><small>${j.id === jobId ? `${cut}/${total}` : `${j.done}/${j.doors}`}</small></button>`)}
          <hr />
          <button type="button" onClick=${() => app.createJob([])}><${Icon} name="plus" />New job</button>
          <button type="button" onClick=${() => setDialog("rename")}>Rename</button>
          <button type="button" onClick=${() => setDialog("delete")}><${Icon} name="trash" />Delete job</button>
        </${Menu}>
        <${Button} kind="ghost" icon="undo" label="Undo (Ctrl+Z)" disabled=${!history.canUndo} onClick=${history.undo} />
        <${Button} kind="ghost" icon="redo" label="Redo (Ctrl+Y)" disabled=${!history.canRedo} onClick=${history.redo} />
      </div>
      <div class="row pad">
        <${Button} icon="plus" onClick=${() => add([newDoor(library, door)])}>Door</${Button}>
        <${Button} icon="sheet" onClick=${() => setDialog("sheet")}>From a sheet</${Button}>
      </div>
      ${doors.length ? html`<ul class="doors">${doors.map((d, i) => html`<${DoorRow} key=${d.id} door=${d} index=${i} active=${d === door} check=${checkOf(d)}
          onPick=${() => setPicked(d.id)} onDone=${(done) => setDoors((all) => all.map((o) => (o.id === d.id ? { ...o, done } : o)))} />`)}</ul>`
        : html`<p class="hollow">No doors yet. Add one, or paste rows from Excel.</p>`}
      <div class="foot">
        <div class="progress"><i style=${{ width: `${total ? (cut / total) * 100 : 0}%` }}></i></div>
        <p>${cut} of ${plural(total, "door")} cut${time ? `, ${duration(time)} in all` : ""}</p>
        <${Button} kind="primary" icon="export" disabled=${!doors.length || saving} onClick=${() => askExport(null)}>Export ${plural(doors.length, "program")}</${Button}>
        ${failing > 0 && html`<p class="quiet">${plural(failing, "door")} with problems will be skipped</p>`}
      </div>
    </aside>
    ${door ? html`
      <section class="stage">
        <div class="bar">
          <${Segment} label="View" value=${view} onChange=${setView} options=${[["3d", "3D"], ["sheet", "Drawing"], ["code", "G-code"]]} />
          ${view !== "sheet" && html`<div class="chips" role="group" aria-label="Look at">
            ${[{ key: "door", label: "Whole door" }, ...(result?.placements || [])].map((p) => html`<button type="button" key=${p.key} aria-pressed=${focus === p.key} onClick=${() => setFocus(p.key)}>${p.label}</button>`)}
          </div>`}
          <span class="grow"></span>
          ${view === "sheet" && html`<${Button} icon="print" onClick=${() => print()}>Print</${Button}>`}
          <${Button} kind="ghost" icon="copy" label="Duplicate door" onClick=${() => add([{ ...door, id: newId(), done: false }])} />
          <${Button} kind="ghost" icon="trash" label="Remove door" onClick=${dropDoor} />
        </div>
        <div class=${`views view-${view}`}>
          ${view === "sheet" ? html`<${Sheet} door=${door} result=${result} library=${library} machine=${machine} job=${job} />` : html`
            ${view === "code" && html`<${Code} text=${shown?.data?.gcode || ""} lines=${lines} onLines=${setLines} current=${current} />`}
            <${Viewport} key="view" data=${shown?.data} door=${shown?.door || door} hint=${hint} focus=${focus} onFocus=${setFocus} lines=${lines} onMove=${(s) => setCurrent(s ? s.line : null)} />`}
        </div>
      </section>
      <aside class="side">
        <${Inspector} key=${door.id} door=${door} update=${update} library=${library} result=${result || (answer.id === door.id ? answer.data : null)} setHint=${setHint} onEditHardware=${onEditHardware} focus=${focus} setFocus=${setFocus} />
        <div class="foot">
          <${Checks} result=${result} busy=${busy} error=${answer.id === door.id && answer.error} onLine=${seeLine} onFocus=${(k) => { setView("3d"); setFocus(k); }} />
          <${Button} icon="export" disabled=${!result?.ok || busy || saving} onClick=${() => askExport([door.id])}>Export this door</${Button}>
        </div>
      </aside>` : html`<section class="stage hollow-stage"><p>Doors you add show up here.</p></section>`}
    ${(dialog === "sheet" || app.wantSheet) && html`<${SheetDialog} defaults=${newDoor(library, doors.at(-1))} onClose=${() => { setDialog(null); app.setWantSheet(false); }}
      onDoors=${(more) => { add(more); setDialog(null); app.setWantSheet(false); }} />`}
    ${dialog === "rename" && html`<${Rename} name=${job.name} onClose=${() => setDialog(null)} onSave=${(name) => { history.set((j) => ({ ...j, name })); setDialog(null); }} />`}
    ${dialog === "delete" && html`<${Dialog} title="Delete this job?" onClose=${() => setDialog(null)} footer=${html`<span class="grow"></span><${Button} onClick=${() => setDialog(null)}>Keep it</${Button}><${Button} kind="danger" onClick=${() => { setDialog(null); app.deleteJob(job.id); }}>Delete job</${Button}>`}>
      <p>“${job.name}” with ${plural(total, "door")} moves to the trash folder in ${app.state.folder}. Exported programs stay where they are.</p></${Dialog}>`}
    ${dialog?.confirm !== undefined && html`<${ConfirmSetup} machine=${machine} onClose=${() => setDialog(null)} onOpen=${goMachine}
      onConfirm=${async () => { await app.saveMachine({ ...machine, confirmed: true }); const ids = dialog.confirm; setDialog(null); runExport(ids); }} />`}
    ${dialog === "exported" && html`<${Dialog} title=${exported.files.length ? `${plural(exported.files.length, "program")} exported` : "Nothing was exported"} onClose=${() => setDialog(null)}
      footer=${html`${exported.files.length > 0 && html`<${Button} icon="folder" onClick=${() => api("open_folder", { folder: exported.folder }).catch((e) => toast(e.message, null, "error"))}>Open folder</${Button}>`}<span class="grow"></span><${Button} kind="primary" onClick=${() => setDialog(null)}>Done</${Button}>`}>
      ${exported.skipped.length > 0 && html`<div class="notice error"><${Icon} name="alert" /><div><strong>${plural(exported.skipped.length, "door")} skipped</strong><ul>${exported.skipped.map((s) => html`<li>${s.label}: ${s.why}</li>`)}</ul></div></div>`}
      ${exported.files.length > 0 && html`<p>In <code>${exported.folder}</code></p><ul class="files">${exported.files.map((f) => html`<li><${Icon} name="check" size="15" /><code>${f.name}</code></li>`)}</ul>`}
    </${Dialog}>`}
  </main>`;
}

function Rename({ name, onClose, onSave }) {
  const [text, setText] = useState(name);
  const input = useRef();
  useEffect(() => input.current.select(), []);
  return html`<${Dialog} title="Rename job" onClose=${onClose} footer=${html`<span class="grow"></span><${Button} onClick=${onClose}>Cancel</${Button}><${Button} kind="primary" disabled=${!text.trim()} onClick=${() => onSave(text.trim())}>Rename</${Button}>`}>
    <label class="field"><span class="name">Name</span><span class="box"><input ref=${input} type="text" maxlength="80" value=${text} onInput=${(e) => setText(e.target.value)} onKeyDown=${(e) => e.key === "Enter" && text.trim() && onSave(text.trim())} /></span></label>
  </${Dialog}>`;
}
