import { html, render, useCallback, useEffect, useMemo, useRef, useState, api, newId, plural } from "./lib.js";
import { Button, Dialog, Icon, Menu, Text, useHistory, useUndoKeys } from "./ui.js";
import { newDoor, untouched, useChecks } from "./session.js";
import { ChooseTab } from "./choose.js";
import { SetupTab } from "./setup.js";
import { FilesTab, programsOf } from "./files.js";
import { SheetDialog } from "./sheet.js";
import { HardwareScreen } from "./hardware.js";
import { MachineScreen } from "./machine.js";

const TABS = [["choose", "Profile Selection"], ["setup", "Door Setup"], ["files", "Generate Files"]];

const Logo = () => html`<svg width="17" height="24" viewBox="0 0 17 24" aria-hidden="true"><rect x="1" y="1" width="15" height="22" rx="1.2" class="leaf" /><path d="M16 5v4M16 15v4" class="hinges" /><circle cx="4.5" cy="12.5" r="1.4" class="knob" /></svg>`;

function App() {
  const [state, setState] = useState(null);
  const [fatal, setFatal] = useState("");
  const [screen, setScreen] = useState("choose");
  const [picked, setPicked] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [itemId, setItemId] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [leaving, setLeaving] = useState(null);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const history = useHistory(null);
  const guard = useRef(null);

  const toast = useCallback((text, action, kind = "") => {
    const id = newId();
    setToasts((all) => [...all.slice(-2), { id, text, action, kind }]);
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), kind === "error" ? 9000 : 5000);
  }, []);
  const reload = async () => {
    const next = await api("state");
    setState(next);
    return next;
  };

  // Jobs save themselves shortly after each change.
  const saved = useRef(null), latest = useRef(null), saving = useRef(Promise.resolve());
  latest.current = history.value;
  const flush = useCallback(() => {
    saving.current = saving.current.then(async () => {
      const job = latest.current;
      if (!job || job === saved.current) return;
      await api("save_job", { job });
      saved.current = job;
      setState((s) => ({ ...s, jobs: [{ ...s.jobs.find((j) => j.id === job.id), id: job.id, name: job.name, doors: job.doors.reduce((n, d) => n + d.qty, 0), done: job.doors.reduce((n, d) => n + (d.done ? d.qty : 0), 0) }, ...s.jobs.filter((j) => j.id !== job.id)] }));
    });
    const result = saving.current;
    saving.current = result.catch(() => {});
    return result;
  }, []);
  useEffect(() => {
    if (!history.value || history.value === saved.current) return;
    const timer = setTimeout(() => flush().catch((e) => toast(`Not saved: ${e.message}`, null, "error")), 300);
    return () => clearTimeout(timer);
  }, [history.value]);
  useEffect(() => {
    const warn = (e) => (guard.current || (latest.current && latest.current !== saved.current)) && e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, []);

  const showJob = (job) => {
    saved.current = job;
    history.reset(job);
    setPicked(null);
    localStorage.setItem("job", job.id);
  };
  const openJob = async (id) => {
    try {
      await flush();
      showJob(await api("job", { id }));
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  const createJob = async (current) => {
    try {
      if (latest.current) await flush();
      const name = `Job ${new Date().toLocaleDateString("en-CA")}`;
      const names = current.jobs.map((j) => j.name);
      let n = 1;
      while (names.includes(n > 1 ? `${name} (${n})` : name)) n++;
      const job = await api("save_job", { job: { id: newId(), name: n > 1 ? `${name} (${n})` : name, doors: [newDoor(current.library)], both: !!latest.current?.both } });
      await reload();
      showJob(job);
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  const deleteJob = async (id) => {
    saved.current = latest.current;
    await api("delete_job", { id }).catch((e) => toast(e.message, null, "error"));
    const next = await reload();
    const other = next.jobs.find((j) => !j.broken && j.id !== id);
    other ? await openJob(other.id) : await createJob(next);
  };
  const app = {
    state, reload, flush,
    saveHardware: async (hardware) => {
      const item = await api("save_hardware", { hardware });
      setState((s) => ({ ...s, library: s.library.some((h) => h.id === item.id) ? s.library.map((h) => (h.id === item.id ? item : h)) : [...s.library, item] }));
      return item;
    },
    deleteHardware: async (id) => {
      await api("delete_hardware", { id });
      setState((s) => ({ ...s, library: s.library.filter((h) => h.id !== id) }));
    },
    saveMachine: async (machine) => {
      const item = await api("save_machine", { machine });
      setState((s) => ({ ...s, machine: item }));
      return item;
    },
  };
  useEffect(() => {
    reload()
      .then((s) => {
        const last = localStorage.getItem("job");
        const found = s.jobs.find((j) => j.id === last && !j.broken) || s.jobs.find((j) => !j.broken);
        return found ? openJob(found.id) : createJob(s);
      })
      .catch((e) => setFatal(e.message));
  }, []);

  const job = history.value;
  // An empty job can only come from an older file. It still needs a door to show.
  const doors = useMemo(() => (job && state ? (job.doors.length ? job.doors : [newDoor(state.library)]) : []), [job, !!state]);
  const door = doors.find((d) => d.id === picked) || doors[0];
  const setDoors = (change, tag) => history.set((j) => ({ ...j, doors: change(j.doors.length ? j.doors : doors) }), tag);
  const programs = useMemo(() => (job ? programsOf({ ...job, doors }) : []), [doors, job?.both]);
  const wanted = useMemo(() => [...doors, ...programs.map((p) => p.door)], [doors, programs]);
  const checkOf = useChecks(wanted, state?.library, state?.machine);
  const undoable = useRef();
  undoable.current = TABS.some(([key]) => key === screen);
  useUndoKeys({ undo: () => undoable.current && history.undo(), redo: () => undoable.current && history.redo() });

  // Unsaved hardware asks before you walk away from it.
  const leave = (go) => (guard.current ? setLeaving({ go, item: guard.current }) : go());
  const switchTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    setTheme(next);
  };
  if (fatal) return html`<main class="welcome"><h1>The app could not start</h1><p>${fatal}</p></main>`;
  if (!state || !job) return null;
  const go = (to) => screen !== to && leave(() => setScreen(to));
  const problems = programs.filter((p) => checkOf(p.door)?.errors).length;
  const shared = { app, job: { ...job, doors }, door, doors, setDoors, setPicked, history, checkOf, toast };
  return html`
    <header class="top">
      <div class="brand"><${Logo} /><span>Door Wizard</span></div>
      <nav aria-label="Steps">${TABS.map(([key, name], i) => html`<button type="button" key=${key} aria-current=${screen === key || (screen === "hardware" && key === "choose") ? "step" : undefined} onClick=${() => go(key)}>
        <i>${i + 1}</i>${name}${key === "files" && problems > 0 && html`<b title=${`${plural(problems, "program")} with problems`}>${problems}</b>`}</button>`)}</nav>
      <span class="grow"></span>
      ${undoable.current && html`<${Button} kind="ghost" icon="undo" label="Undo (Ctrl+Z)" disabled=${!history.canUndo} onClick=${history.undo} />
      <${Button} kind="ghost" icon="redo" label="Redo (Ctrl+Y)" disabled=${!history.canRedo} onClick=${history.redo} />`}
      <${Menu} label=${job.name} icon="folder">
        ${state.jobs.map((j) => html`<button type="button" key=${j.id} disabled=${j.broken} aria-current=${j.id === job.id} onClick=${() => j.id !== job.id && leave(() => { setScreen((s) => (TABS.some(([key]) => key === s) ? s : "choose")); openJob(j.id); })}><span>${j.id === job.id ? job.name : j.name}</span><small>${j.done} of ${j.doors} cut</small></button>`)}
        <hr />
        <button type="button" onClick=${() => leave(() => { setScreen("choose"); createJob(state); })}><${Icon} name="plus" />New job</button>
        <button type="button" onClick=${() => setDialog("rename")}>Rename this job</button>
        <button type="button" onClick=${() => setDialog("delete")}><${Icon} name="trash" />Delete this job</button>
      </${Menu}>
      <button type="button" class=${`button ghost ${screen === "machine" ? "on" : ""}`} onClick=${() => go("machine")}><${Icon} name="gear" /><span>Machine</span></button>
      <${Button} kind="ghost" icon="sun" label=${theme === "dark" ? "Light colors" : "Dark colors"} onClick=${switchTheme} />
    </header>
    ${screen === "choose" && html`<${ChooseTab} key=${job.id} ...${shared} next=${() => go("setup")} onEdit=${(id) => { setItemId(id); setScreen("hardware"); }} />`}
    ${screen === "setup" && html`<${SetupTab} ...${shared} back=${() => go("choose")} next=${() => go("files")} onSheet=${() => setDialog("sheet")} />`}
    ${screen === "files" && html`<${FilesTab} ...${shared} programs=${programs} back=${() => go("setup")} goMachine=${() => go("machine")} />`}
    ${screen === "hardware" && html`<${HardwareScreen} app=${app} itemId=${itemId} openItem=${setItemId} close=${() => leave(() => setScreen("choose"))} toast=${toast} guard=${guard} />`}
    ${screen === "machine" && html`<${MachineScreen} app=${app} toast=${toast} />`}
    ${dialog === "sheet" && html`<${SheetDialog} defaults=${newDoor(state.library, doors.at(-1))} onClose=${() => setDialog(null)}
      onDoors=${(more) => { setDoors((all) => (all.length === 1 && untouched(all[0], state.library) ? more : [...all, ...more])); setPicked(more[0].id); setDialog(null); }} />`}
    ${dialog === "rename" && html`<${Dialog} title="Rename this job" onClose=${() => setDialog(null)} footer=${html`<span class="grow"></span><${Button} kind="primary" onClick=${() => setDialog(null)}>Done</${Button}>`}>
      <${Text} label="Name" value=${job.name} onChange=${(name) => name.trim() && history.set((j) => ({ ...j, name: name.trim().slice(0, 80) }))} /></${Dialog}>`}
    ${dialog === "delete" && html`<${Dialog} title="Delete this job?" onClose=${() => setDialog(null)} footer=${html`<span class="grow"></span><${Button} onClick=${() => setDialog(null)}>Keep it</${Button}><${Button} kind="danger" onClick=${() => { setDialog(null); deleteJob(job.id); }}>Delete job</${Button}>`}>
      <p>${job.name} with ${plural(doors.length, "door")} moves to the trash folder in ${state.folder}. Exported files stay where they are.</p></${Dialog}>`}
    ${leaving && html`<${Dialog} title="Save your changes?" onClose=${() => setLeaving(null)} footer=${html`<${Button} kind="ghost" onClick=${() => { guard.current = null; setLeaving(null); leaving.go(); }}>Discard them</${Button}><span class="grow"></span>
        <${Button} onClick=${() => setLeaving(null)}>Keep editing</${Button}><${Button} kind="primary" onClick=${async () => { const { placeholders, ...hardware } = leaving.item; try { await app.saveHardware(hardware); guard.current = null; setLeaving(null); leaving.go(); } catch (e) { setLeaving(null); toast(e.message, null, "error"); } }}>Save</${Button}>`}>
      <p>${leaving.item.name} has changes that are not saved yet.</p></${Dialog}>`}
    <div class="toasts" role="status">${toasts.map((t) => html`<div key=${t.id} class=${`toast ${t.kind}`}><span>${t.text}</span>
      ${t.action && html`<button type="button" class="link" onClick=${() => { t.action.run(); setToasts((all) => all.filter((o) => o.id !== t.id)); }}>${t.action.label}</button>`}</div>`)}</div>`;
}

render(html`<${App} />`, document.getElementById("app"));
