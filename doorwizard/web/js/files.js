import { html, useEffect, useMemo, useState, api, duration, mm, plural } from "./lib.js";
import { Button, Check, Dialog, Icon, Segment, Text } from "./ui.js";
import { Viewport } from "./viewport.js";
import { Code } from "./code.js";
import { Sheet } from "./doorsheet.js";
import { Checks, HandMark, Status, Steps } from "./parts.js";
import { doorName, useProgram } from "./session.js";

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

/** Every program the job makes, one per hand when both are wanted. */
export const programsOf = (job) => job.doors.flatMap((door, index) => (job.both ? ["right", "left"] : [door.hand]).map((hand) => ({ key: door.id + hand, index, source: door, door: hand === door.hand ? door : { ...door, hand } })));

/** Step 3: look through the programs and write the files. */
export function FilesTab({ app, job, history, door, setPicked, setDoors, programs, checkOf, back, goMachine, toast }) {
  const { library, machine } = app.state;
  const [view, setView] = useState("3d");
  const [hand, setHand] = useState(door.hand);
  const [focus, setFocus] = useState("door");
  const [lines, setLines] = useState(null);
  const [current, setCurrent] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [saving, setSaving] = useState(false);
  const open = programs.find((p) => p.source === door && p.door.hand === hand) || programs.find((p) => p.source === door);
  const { data, door: shownDoor, result, error, busy } = useProgram(open.door, library, machine);
  useEffect(() => { setLines(null); setCurrent(null); }, [open.key]);
  useEffect(() => { if (result && focus !== "door" && !result.placements.some((p) => p.key === focus)) setFocus("door"); }, [result]);

  const checks = programs.map((p) => checkOf(p.door));
  const failing = checks.filter((c) => c?.errors).length;
  const time = programs.reduce((n, p, i) => n + (checks[i]?.minutes || 0) * p.door.qty, 0);
  const total = job.doors.reduce((n, d) => n + d.qty, 0), cut = job.doors.reduce((n, d) => n + (d.done ? d.qty : 0), 0);
  const write = async () => {
    setDialog(null);
    setSaving(true);
    try {
      await app.flush();
      setDialog(await api("export", { id: job.id }));
    } catch (e) {
      toast(e.message, null, "error");
    }
    setSaving(false);
  };
  const seeLine = (c) => {
    if (c.line) { setView("code"); setLines([c.line, c.line]); setCurrent(c.line); }
    else setFocus(c.key);
  };
  return html`<main class="files-tab">
    <aside class="left">
      <div class="head"><h3>${plural(programs.length, "program")}</h3><p class="quiet">${time ? `${duration(time)} of cutting` : ""}</p></div>
      <ul class="programs">${programs.map((p, i) => html`<li key=${p.key} class=${p.key === open.key ? "active" : ""}>
        <button type="button" class="main" aria-current=${p.key === open.key} onClick=${() => { setPicked(p.source.id); setHand(p.door.hand); }}>
          <${HandMark} hand=${p.door.hand} /><span class="what"><strong>${doorName(p.source, p.index)}${p.door.qty > 1 ? ` ×${p.door.qty}` : ""}</strong>
            <small>${mm(p.door.height)} × ${mm(p.door.width)}, ${p.door.hand}</small></span><${Status} check=${checks[i]} /></button>
        ${checks[i]?.errors ? html`<div class="why"><span>${checks[i].first}</span><button type="button" class="link" onClick=${() => { setPicked(p.source.id); back(); }}>Fix it</button></div>` : ""}
      </li>`)}</ul>
      <div class="foot">
        <${Check} label="Right and left file for every door" checked=${job.both} onChange=${(both) => history.set((j) => ({ ...j, both }))} />
      </div>
    </aside>
    <section class="stage">
      <div class="bar">
        <${Segment} label="View" value=${view} onChange=${setView} options=${[["3d", "Simulation"], ["code", "G-code"], ["sheet", "Drawing"]]} />
        ${view !== "sheet" && html`<div class="chips" role="group" aria-label="Look at">
          ${[{ key: "door", label: "Whole door" }, ...(result?.placements || [])].map((p) => html`<button type="button" key=${p.key} aria-pressed=${focus === p.key} onClick=${() => setFocus(p.key)}>${p.label}</button>`)}</div>`}
        <span class="grow"></span>
        ${view === "sheet" && html`<${Button} icon="print" onClick=${() => print()}>Print</${Button}>`}
        <${Check} label=${door.qty > 1 ? `All ${door.qty} cut` : "Already cut"} checked=${door.done} onChange=${(done) => setDoors((all) => all.map((d) => (d.id === door.id ? { ...d, done } : d)))} />
      </div>
      <div class=${`views view-${view}`}>
        ${view === "sheet" ? html`<${Sheet} door=${open.door} result=${result} library=${library} machine=${machine} job=${job} />` : html`
          ${view === "code" && html`<${Code} text=${data?.gcode || ""} lines=${lines} onLines=${setLines} current=${current} />`}
          <${Viewport} key="view" data=${data} door=${shownDoor} focus=${focus} onFocus=${setFocus} lines=${lines} onMove=${(s) => setCurrent(s ? s.line : null)} />`}
      </div>
      <div class="verdict"><${Checks} result=${result} busy=${busy} error=${error} onPick=${seeLine} />
        <span class="engine">${app.state.engine ? `Read back by ${app.state.engine.split(" · ")[0]}` : "Read back by the built-in estimate"}</span></div>
    </section>
    <${Steps} back=${{ label: "Back", go: back }} next=${{ label: saving ? "Writing…" : `Export ${plural(programs.length - failing, "file")}`, icon: "export", disabled: saving || failing === programs.length, go: () => (machine.confirmed ? write() : setDialog("confirm")) }}>
      <div class="output"><${Text} label="Save to" value=${machine.output} onChange=${(output) => app.saveMachine({ ...machine, output }).catch((e) => toast(e.message, null, "error"))} /></div>
      <span>${failing ? `${plural(failing, "program")} with problems will be left out` : cut ? `${cut} of ${plural(total, "door")} cut` : ""}</span></${Steps}>
    ${dialog === "confirm" && html`<${ConfirmSetup} machine=${machine} onClose=${() => setDialog(null)} onOpen=${goMachine}
      onConfirm=${async () => { try { await app.saveMachine({ ...machine, confirmed: true }); await write(); } catch (e) { toast(e.message, null, "error"); } }} />`}
    ${dialog?.files && html`<${Dialog} title=${dialog.files.length ? `${plural(dialog.files.length, "file")} ready` : "Nothing was exported"} onClose=${() => setDialog(null)}
      footer=${html`${dialog.files.length > 0 && html`<${Button} icon="folder" onClick=${() => api("open_folder", { folder: dialog.folder }).catch((e) => toast(e.message, null, "error"))}>Open folder</${Button}>`}<span class="grow"></span><${Button} kind="primary" onClick=${() => setDialog(null)}>Done</${Button}>`}>
      ${dialog.skipped.length > 0 && html`<div class="notice error"><${Icon} name="alert" /><div><strong>${plural(dialog.skipped.length, "program")} left out</strong><ul>${dialog.skipped.map((s) => html`<li>${s.label}: ${s.why}</li>`)}</ul></div></div>`}
      ${dialog.files.length > 0 && html`<p>In <code>${dialog.folder}</code></p><ul class="files">${dialog.files.map((f) => html`<li><${Icon} name="check" size="15" /><code>${f.name}</code></li>`)}</ul>`}
    </${Dialog}>`}
  </main>`;
}
