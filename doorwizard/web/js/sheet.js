import { html, useEffect, useRef, useState, api, plural, readFile } from "./lib.js";
import { Button, Check, Dialog, Icon } from "./ui.js";

const NAMES = {
  "": "Ignore", ref: "Name / number", height: "Height", width: "Width", thickness: "Thickness", hand: "Hand (D/G)", qty: "Quantity",
  hinge: "Hinge", hinge_count: "Hinge count", hinge_offset: "Hinge from face", lock: "Lock", lock_height: "Lock height",
  lock_offset: "Lock from face", handle: "Handle", handle_height: "Handle height", backset: "Backset",
  ...Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`hinge${i + 1}`, `Hinge ${i + 1} from top`])),
};

/** Turns a spreadsheet, or cells pasted from one, into doors. */
export function SheetDialog({ onClose, onDoors, defaults, start }) {
  const [sheet, setSheet] = useState(null);
  const [mapping, setMapping] = useState({});
  const [header, setHeader] = useState(true);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const picker = useRef();

  const load = async (request) => {
    setError("");
    try {
      const found = await api("read_sheet", request);
      setSheet(found);
      setMapping(found.mapping);
      setHeader(found.header);
    } catch (e) {
      setError(e.message);
    }
  };
  const open = async (file) => file && load({ name: file.name, data: await readFile(file, "base64") });
  useEffect(() => {
    start && open(start);
    const paste = (e) => {
      const text = e.clipboardData?.getData("text/plain");
      if (e.clipboardData?.files[0]) open(e.clipboardData.files[0]);
      else if (text?.trim()) load({ text });
    };
    addEventListener("paste", paste);
    return () => removeEventListener("paste", paste);
  }, []);
  useEffect(() => {
    if (!sheet) return;
    let late = false;
    api("sheet_doors", { rows: sheet.rows, mapping, header, defaults })
      .then((r) => late || (setResult(r), setError("")))
      .catch((e) => late || (setResult(null), setError(e.message)));
    return () => (late = true);
  }, [sheet, mapping, header]);

  const assign = (column, name) => {
    const next = Object.fromEntries(Object.entries(mapping).filter(([c, n]) => n !== name && +c !== column));
    if (name) next[column] = name;
    setMapping(next);
  };
  const doors = result?.doors || [];
  const total = doors.reduce((n, d) => n + d.qty, 0);
  return html`<${Dialog} title="Add doors from a sheet" wide onClose=${onClose}
    footer=${html`
      ${sheet && html`<${Button} kind="ghost" onClick=${() => { setSheet(null); setResult(null); setError(""); }}>Choose another sheet</${Button}>`}
      <span class="grow"></span>
      <${Button} onClick=${onClose}>Cancel</${Button}>
      <${Button} kind="primary" disabled=${!doors.length} onClick=${() => onDoors(doors)}>${doors.length ? `Add ${plural(total, "door")}` : "Add doors"}</${Button}>`}>
    ${!sheet && html`<div class=${`drop ${over ? "over" : ""}`} onDragOver=${(e) => { e.preventDefault(); setOver(true); }} onDragLeave=${() => setOver(false)}
        onDrop=${(e) => { e.preventDefault(); setOver(false); open(e.dataTransfer.files[0]); }}>
      <${Icon} name="sheet" size="34" />
      <p><strong>Copy the rows in Excel and press Ctrl+V here</strong></p>
      <p>or drop an .xlsx, .ods or .csv file</p>
      <${Button} icon="folder" onClick=${() => picker.current.click()}>Choose a file</${Button}>
      <input ref=${picker} type="file" hidden accept=".xlsx,.xlsm,.ods,.csv,.tsv,.txt,.xls" onChange=${(e) => open(e.target.files[0])} />
    </div>`}
    ${error && html`<p class="notice error" role="alert"><${Icon} name="alert" />${error}</p>`}
    ${sheet && html`
      <div class="row spread"><p>Check what each column means. Identical rows are joined into one door with a quantity.</p>
        <${Check} label="First row is a header" checked=${header} onChange=${setHeader} /></div>
      <div class="scroll"><table class="grid">
        <thead><tr>${sheet.rows[0].map((_, c) => html`<th key=${c}>
          <select class=${mapping[c] ? "set" : ""} value=${mapping[c] || ""} onChange=${(e) => assign(c, e.target.value)}>
            ${["", ...sheet.fields].map((f) => html`<option key=${f} value=${f} selected=${f === (mapping[c] || "")}>${NAMES[f] || f}</option>`)}
          </select></th>`)}</tr></thead>
        <tbody>${sheet.rows.slice(0, 60).map((row, r) => html`<tr key=${r} class=${header && !r ? "header" : ""}>${row.map((cell, c) => html`<td key=${c} class=${mapping[c] ? "" : "ignored"}>${cell}</td>`)}</tr>`)}</tbody>
      </table></div>
      ${sheet.rows.length > 60 && html`<p class="quiet">Showing 60 of ${sheet.rows.length} rows. All of them are read.</p>`}
      ${result?.problems.length > 0 && html`<div class="notice warning"><${Icon} name="alert" /><div><strong>${plural(result.problems.length, "row")} will be left out</strong>
        <ul>${result.problems.slice(0, 8).map((p) => html`<li>${p}</li>`)}</ul>${result.problems.length > 8 && html`<p>and ${result.problems.length - 8} more</p>`}</div></div>`}`}
  </${Dialog}>`;
}
