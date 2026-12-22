import { html, useEffect, useRef, useState, api, mm, newId, readFile } from "./lib.js";
import { Button, Icon, Num, Pick, Segment, Text } from "./ui.js";

const SIDES = [["hinge", "Hinge edge"], ["lock", "Lock edge"], ["face", "Door face"]];
const OFFSETS = ["G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3"].map((g) => [g, g]);

/** The door on the table with the axes the programs use. */
function TableSketch({ machine }) {
  const reversed = machine.right.direction < 0;
  return html`<svg class="table-sketch" viewBox="0 0 560 210" role="img" aria-label="Door on the table, seen from above">
    <rect x="1" y="1" width="558" height="208" rx="3" class="bench" />
    <rect x="70" y="48" width="430" height="120" class="panel" />
    ${[110, 235, 430].map((x) => html`<rect x=${x} y="164" width="30" height="8" class="cut" />`)}
    <rect x="275" y="44" width="50" height="8" class="cut" /><circle cx="300" cy="66" r="4" class="cut" />
    <text x="285" y="112" text-anchor="middle">Machined face up</text>
    <text x="285" y="192" text-anchor="middle">Hinge edge, Y 0</text>
    <text x="285" y="30" text-anchor="middle">Lock edge, Y = door width</text>
    <text x="60" y="112" text-anchor="end">Top</text>
    <g class="axes"><path d="M70 168h60m-7 -4l7 4l-7 4M70 168v-52m-4 7l4 -7l4 7" /><circle cx="70" cy="168" r="4" /><text x="136" y="160">${reversed ? "X−" : "X+"}</text><text x="78" y="126">Y+</text></g>
  </svg>`;
}

export function MachineScreen({ app, toast }) {
  const [machine, setMachine] = useState(app.state.machine);
  const [error, setError] = useState("");
  const table = useRef();
  const wait = useRef(0);
  useEffect(() => {
    if (JSON.stringify(machine) === JSON.stringify(app.state.machine)) return;
    const n = ++wait.current;
    const timer = setTimeout(async () => {
      try {
        // Any change to how the machine moves asks for a new check at the next export.
        const saved = await app.saveMachine({ ...machine, confirmed: sameSetup(machine, app.state.machine) && app.state.machine.confirmed });
        if (n === wait.current) { setMachine(saved); setError(""); }
      } catch (e) {
        if (n === wait.current) setError(e.message);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [machine]);
  const set = (values) => setMachine((m) => ({ ...m, ...values }));
  const tool = (id, values) => set({ tools: machine.tools.map((t) => (t.id === id ? { ...t, ...values } : t)) });
  const num = (key, label, more) => html`<${Num} label=${label} value=${machine[key]} onChange=${(v) => set({ [key]: v })} ...${more} />`;
  const free = () => { let n = 1; while (machine.tools.some((t) => t.number === n)) n++; return n; };
  const fromTable = async (file) => {
    if (!file) return;
    try {
      const rows = await api("read_tool_table", { text: await readFile(file) });
      let updated = 0;
      const tools = machine.tools.map((t) => {
        const row = rows.find((r) => r.number === t.number && r.diameter > 0);
        if (row) updated++;
        return row ? { ...t, diameter: row.diameter } : t;
      });
      set({ tools });
      const missing = machine.tools.filter((t) => !rows.some((r) => r.number === t.number && r.diameter > 0)).map((t) => `T${t.number}`);
      toast(`${updated} of ${machine.tools.length} diameters read${missing.length ? `. ${missing.join(", ")} had none in the table` : ""}`);
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  return html`<main class="machine"><div class="page">
    <header><div><h1>Machine</h1><p>Every program is written for these settings. Changes save as you type.</p></div>
      <span class=${`setup ${machine.confirmed ? "ok" : ""}`}><${Icon} name=${machine.confirmed ? "check" : "alert"} />${machine.confirmed ? "Setup confirmed" : "You confirm this setup at the first export"}</span></header>
    ${error && html`<p class="notice error" role="alert"><${Icon} name="alert" />${error}. Not saved yet.</p>`}

    <section><div class="row spread"><h2>Tools</h2><span class="row">
        <${Button} icon="folder" onClick=${() => table.current.click()}>Read diameters from tool.tbl</${Button}>
        <${Button} icon="plus" onClick=${() => set({ tools: [...machine.tools, { ...machine.tools.at(-1), id: newId(), number: free(), name: "New tool" }] })}>Tool</${Button}></span>
        <input ref=${table} type="file" hidden accept=".tbl,.txt" onChange=${(e) => { fromTable(e.target.files[0]); e.target.value = ""; }} /></div>
      <div class="scroll"><table class="tools-table">
        <thead><tr><th>T</th><th>Name</th><th>Cuts on</th><th>Ø mm</th><th>Spindle $</th><th>RPM</th><th>Feed</th><th>Plunge</th><th>Pass depth</th><th>Stepover %</th><th>Reach</th><th></th></tr></thead>
        <tbody>${machine.tools.map((t) => {
          const cell = (key, label, more) => html`<td><${Num} compact unit="" label=${`T${t.number} ${label}`} value=${t[key]} onChange=${(v) => tool(t.id, { [key]: v })} ...${more} /></td>`;
          return html`<tr key=${t.id}>
            ${cell("number", "number", { min: 1, max: 99 })}
            <td class="long"><${Text} compact label="Name" value=${t.name} onChange=${(name) => tool(t.id, { name })} /></td>
            <td class="long"><${Pick} compact label="Cuts on" value=${t.side} options=${SIDES} onChange=${(side) => tool(t.id, { side })} /></td>
            ${cell("diameter", "diameter", { min: 0.5, max: 200, step: 0.1 })}${cell("spindle", "spindle", { min: 0, max: 7 })}${cell("rpm", "speed", { min: 1, max: 60000, step: 100 })}
            ${cell("feed", "feed", { min: 1, max: 60000, step: 100 })}${cell("plunge", "plunge feed", { min: 1, max: 60000, step: 100 })}${cell("step", "pass depth", { min: 0.1, max: 200, step: 0.5 })}
            ${cell("stepover", "stepover", { min: 5, max: 90, step: 5 })}${cell("reach", "reach", { min: 1, max: 500 })}
            <td><${Button} kind="ghost small" icon="trash" label=${`Remove T${t.number}`} onClick=${() => set({ tools: machine.tools.filter((o) => o.id !== t.id) })} /></td></tr>`;
        })}</tbody></table></div>
      <p class="quiet">The first tool of each side is used unless a cut asks for another one. Feeds are mm per minute.</p></section>

    <section class="split"><div>
        <h2>Door on the table</h2>
        <${TableSketch} machine=${machine} />
        <p class="quiet">Right door shown. The left door mirrors X. On a standard machine, an X+ door has its hinges on the left when you stand at its bottom end and look at the face that is up.</p></div>
      <div class="stack">
        ${["right", "left"].map((h) => html`<div class="cols" key=${h}><${Pick} label=${h === "right" ? "Right door offset" : "Left door offset"} value=${machine[h].offset} options=${OFFSETS} onChange=${(offset) => set({ [h]: { ...machine[h], offset } })} />
          <${Pick} label="Top to bottom runs" value=${String(machine[h].direction)} options=${[["1", "Along X+"], ["-1", "Along X−"]]} onChange=${(d) => set({ [h]: { ...machine[h], direction: +d } })} /></div>`)}
        <${Segment} label="Z zero" value=${machine.zero} onChange=${(zero) => set({ zero })} options=${[["table", "Z zero on the table"], ["top", "Z zero on the door"]]} />
        <div class="cols three">${num("clearance", "Travel clearance", { min: 1 })}${num("hop", "Hop between cuts", { min: 0.5 })}${num("overcut", "Through overcut", { min: 0, step: 0.5 })}</div>
      </div></section>

    <section class="split"><div class="stack"><h2>Where hardware goes</h2>
        <div class="cols three">${num("hinge_first", "First hinge, from top")}${num("hinge_last", "Last hinge, from top")}${num("hinge_bottom", "But at least from bottom")}</div>
        ${num("lock_height", "Lock height, from bottom", { auto: 1050 })}
        <p class="quiet">Automatic puts the lock at half the door height. Any door can override these.</p></div>
      <div class="stack"><h2>Files</h2>
        <div class="cols wide-first"><${Text} label="Output folder" value=${machine.output} onChange=${(output) => set({ output })} /><${Text} label="File ending" value=${machine.extension} onChange=${(extension) => set({ extension })} /></div>
        <p class="quiet">Each job gets its own folder in there. Your library and jobs live in ${app.state.folder}.</p></div></section>

    <section><h2>G-code around the cuts</h2>
      <div class="cols three"><${Text} area mono label="Go to safe height" value=${machine.safe} onChange=${(safe) => set({ safe })} />
        <${Text} area mono label="Extra lines at the start" value=${machine.start} onChange=${(start) => set({ start })} />
        <${Text} area mono label="Park at the end" value=${machine.end} onChange=${(end) => set({ end })} /></div>
      <div class="cols three">${num("spindles", "Spindles", { unit: "", min: 1, max: 8 })}${num("rapid", "Rapid speed, for time estimates", { unit: "mm/min", step: 1000 })}${num("tool_change", "Tool change, for time estimates", { unit: "s" })}</div></section>

    <section><h2>Who reads the G-code back</h2>
      ${app.state.engine ? html`<p><strong>${app.state.engine}</strong>. The same interpreter your controller uses reads every program before you can export it.</p>`
        : html`<p><strong>Built-in estimate.</strong> LinuxCNC is not installed on this computer, so a reader made from its rules checks every program. On the LinuxCNC PC the real interpreter takes over by itself.</p>`}</section>
  </div></main>`;
}

const sameSetup = (a, b) => {
  const key = (m) => JSON.stringify([m.tools.map((t) => [t.number, t.diameter, t.spindle, t.side]), m.right, m.left, m.zero, m.safe, m.start, m.end, m.spindles]);
  return key(a) === key(b);
};
