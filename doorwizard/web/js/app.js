import { html, render, useCallback, useEffect, useRef, useState, api, newId } from "./lib.js";
import { Button, Dialog, useHistory } from "./ui.js";
import { JobScreen } from "./job.js";
import { HardwareScreen } from "./hardware.js";
import { MachineScreen } from "./machine.js";

const Logo = () => html`<svg width="17" height="24" viewBox="0 0 17 24" aria-hidden="true"><rect x="1" y="1" width="15" height="22" rx="1.2" class="leaf" /><path d="M16 5v4M16 15v4" class="hinges" /><circle cx="4.5" cy="12.5" r="1.4" class="knob" /></svg>`;

function App() {
  const [state, setState] = useState(null);
  const [fatal, setFatal] = useState("");
  const [screen, setScreen] = useState("job");
  const [jobId, setJobId] = useState(null);
  const [itemId, setItemId] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [leaving, setLeaving] = useState(null);
  const [wantSheet, setWantSheet] = useState(false);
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
    setJobId(job?.id || null);
    job ? localStorage.setItem("job", job.id) : localStorage.removeItem("job");
  };
  const openJob = async (id) => {
    try {
      await flush();
      showJob(await api("job", { id }));
    } catch (e) {
      toast(e.message, null, "error");
    }
  };
  const app = {
    state, reload, flush, wantSheet, setWantSheet,
    createJob: async (doors, sheet) => {
      try {
        await flush();
        const now = new Date();
        const name = `Job ${now.toLocaleDateString("en-CA")}`;
        const names = state.jobs.map((j) => j.name);
        let n = 1;
        while (names.includes(n > 1 ? `${name} (${n})` : name)) n++;
        const job = await api("save_job", { job: { id: newId(), name: n > 1 ? `${name} (${n})` : name, doors } });
        await reload();
        showJob(job);
        setWantSheet(!!sheet);
      } catch (e) {
        toast(e.message, null, "error");
      }
    },
    deleteJob: async (id) => {
      saved.current = latest.current;
      await api("delete_job", { id }).catch((e) => toast(e.message, null, "error"));
      const next = await reload();
      const other = next.jobs.find((j) => !j.broken);
      other ? openJob(other.id) : showJob(null);
    },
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
        if (found) openJob(found.id);
        setItemId(s.library[0]?.id || null);
      })
      .catch((e) => setFatal(e.message));
  }, []);

  // Unsaved hardware asks before you walk away from it.
  const leave = (go) => (guard.current ? setLeaving({ go, item: guard.current }) : go());
  const switchTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    setTheme(next);
  };
  if (fatal) return html`<main class="welcome"><h1>The app could not start</h1><p>${fatal}</p></main>`;
  if (!state) return null;
  return html`
    <header class="top">
      <div class="brand"><${Logo} /><span>Door Wizard</span></div>
      <nav>${[["job", "Job"], ["hardware", "Hardware"], ["machine", "Machine"]].map(([key, name]) => html`<button type="button" key=${key} aria-current=${screen === key ? "page" : undefined} onClick=${() => screen !== key && leave(() => setScreen(key))}>${name}</button>`)}</nav>
      <span class="grow"></span>
      <button type="button" class="engine" title="What reads every program back before export" onClick=${() => leave(() => setScreen("machine"))}>${state.engine ? `Checked by ${state.engine.split(" · ")[0]}` : "Checked by built-in estimate"}</button>
      <${Button} kind="ghost" icon="sun" label=${theme === "dark" ? "Light colors" : "Dark colors"} onClick=${switchTheme} />
    </header>
    ${screen === "job" && html`<${JobScreen} app=${app} history=${history} jobId=${jobId} openJob=${openJob} toast=${toast} goMachine=${() => setScreen("machine")} onEditHardware=${(id) => { setItemId(id); setScreen("hardware"); }} />`}
    ${screen === "hardware" && html`<${HardwareScreen} app=${app} itemId=${itemId} openItem=${(id) => id !== itemId && leave(() => setItemId(id))} toast=${toast} guard=${guard} />`}
    ${screen === "machine" && html`<${MachineScreen} app=${app} toast=${toast} />`}
    ${leaving && html`<${Dialog} title="Save your changes?" onClose=${() => setLeaving(null)} footer=${html`<${Button} kind="ghost" onClick=${() => { guard.current = null; setLeaving(null); leaving.go(); }}>Discard them</${Button}><span class="grow"></span>
        <${Button} onClick=${() => setLeaving(null)}>Keep editing</${Button}><${Button} kind="primary" onClick=${async () => { const { placeholders, ...hardware } = leaving.item; try { await app.saveHardware(hardware); guard.current = null; setLeaving(null); leaving.go(); } catch (e) { setLeaving(null); toast(e.message, null, "error"); } }}>Save</${Button}>`}>
      <p>${leaving.item.name} has changes that are not saved yet.</p></${Dialog}>`}
    <div class="toasts" role="status">${toasts.map((t) => html`<div key=${t.id} class=${`toast ${t.kind}`}><span>${t.text}</span>
      ${t.action && html`<button type="button" class="link" onClick=${() => { t.action.run(); setToasts((all) => all.filter((o) => o.id !== t.id)); }}>${t.action.label}</button>`}</div>`)}</div>`;
}

render(html`<${App} />`, document.getElementById("app"));
