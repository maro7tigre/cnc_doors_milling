function stop() {
  clearInterval(clock);
  clock = null;
  $("play").textContent = "▶ Play";
}
function preview(w, h) {
  const moves = plan.moves;
  const project = ([x, y, z]) => [x + y * 0.34, -z * 0.85 + y * 0.58];
  let a = -s.span / 2,
    b = -a,
    c = -s.stock / 2,
    d = -c;
  for (const m of moves)
    for (const p of m[2]) {
      const [u, v] = project(p);
      a = Math.min(a, u);
      b = Math.max(b, u);
      c = Math.min(c, v);
      d = Math.max(d, v);
    }
  const k =
    Math.min((w - 72) / (b - a + s.dia), (h - 114) / (d - c + s.dia)) * zoom;
  function pos(p) {
    let [u, v] = project(p);
    return [
      w / 2 + (u - (a + b) / 2) * k + pan[0],
      h / 2 + (v - (c + d) / 2) * k + pan[1],
    ];
  }
  let paths = ["", "", ""],
    focus = "",
    last;
  for (let i = 0; i < moves.length; i++) {
    let [n, mode, pts] = moves[i],
      path = pathD(pts.map(pos));
    paths[i >= move ? 0 : pts[0][1] !== pts.at(-1)[1] ? 2 : 1] += path;
    if (i === move - 1) {
      last = pos(pts.at(-1));
      focus = stroke(path, amber, 4);
      $("xy").textContent =
        "L" +
        n +
        " · " +
        pts
          .at(-1)
          .map((v, j) => "XYZ"[j] + round(v, 3))
          .join(" ");
    }
  }
  svg.innerHTML =
    paths
      .map((d, i) =>
        d
          ? stroke(d, ["#535877", "#23c87b", "#00c4fe"][i], i === 0 ? 1 : 1.6)
          : "",
      )
      .join("") +
    focus +
    dot(...last, (s.dia * k) / 2, "#ffd49930", 'stroke="' + amber + '"') +
    dot(...last, 3, amber);
  $("counter").textContent = move + " / " + moves.length;
  $("scrub").value = move;
  $("tip").textContent = "Green · feed    Blue · infeed / retract";
  if (!format && $("output").open) {
    $("code").querySelector(".current")?.classList.remove("current");
    const row = $("code").children[moves[move - 1][0] - 1];
    if (row) {
      row.classList.add("current");
      $("code").scrollTop +=
        row.getBoundingClientRect().top -
        $("code").getBoundingClientRect().top -
        $("code").clientHeight / 2;
    }
  }
}
$("play").onclick = () => {
  if (clock) return stop();
  if (move >= plan.moves.length) move = 0;
  $("play").textContent = "Ⅱ Pause";
  clock = setInterval(
    () => {
      move++;
      draw();
      if (move >= plan.moves.length) stop();
    },
    Math.max(24, Math.min(240, 14000 / plan.moves.length)),
  );
};
$("scrub").oninput = (e) => {
  stop();
  move = +e.target.value;
  draw();
};
function snapshot() {
  return JSON.stringify([s, selected]);
}
function record(before = snapshot()) {
  historyBack.push(before);
  if (historyBack.length > 100) historyBack.shift();
  historyNext = [];
}
function clearDraft() {
  points = [];
  cursor = null;
  drag = null;
  $("xy").textContent = "";
}
function resetView() {
  pan = [0, 0];
  zoom = 1;
}
function restore(from, to) {
  if (!from.length) return;
  to.push(snapshot());
  [s, selected] = JSON.parse(from.pop());
  clearDraft();
  render();
}
$("undo").onclick = () => restore(historyBack, historyNext);
$("redo").onclick = () => restore(historyNext, historyBack);
function insert(o) {
  if (s.ops.length >= 20) return alert("Limit of 20 cuts per design.");
  record();
  selected = s.ops.push(o) - 1;
  tool = "select";
  view = 0;
  clearDraft();
  render();
}
function finish() {
  if (points.length > 1) insert({ ...freshCut("path"), pts: points });
}
$("finish").onclick = finish;
$("cancel").onclick = () => {
  clearDraft();
  draw();
};
function world(e) {
  const rect = svg.getBoundingClientRect(),
    { k, x, z } = transform;
  const snap = (v) =>
    round(
      Math.round(v / (s.snap > 0 ? s.snap : 1)) * (s.snap > 0 ? s.snap : 1),
      3,
    );
  return [
    snap(((e.clientX - rect.left - x) * s.hand) / k),
    snap((z - e.clientY + rect.top) / k),
  ];
}
svg.onpointerdown = (e) => {
  if (view || drag || e.button !== 0) return;
  const start = world(e),
    { shape, handle } = e.target.dataset;
  if (tool === "drill") {
    const depth = current()?.kind === "drill" ? current().d : 4;
    insert({ ...freshCut("drill"), x: start[0], z: start[1], d: depth });
    tool = "drill";
    toolbar();
    draw();
    return;
  }
  if (tool === "path") {
    if (points.length < 60 && String(points.at(-1)) !== String(start))
      points.push(start);
    cursor = null;
    draw();
    return;
  }
  svg.setPointerCapture(e.pointerId);
  drag = {
    start,
    frame: transform,
    before: snapshot(),
    cx: e.clientX,
    cy: e.clientY,
    pan,
    handle,
  };
  if (tool === "select") {
    if (shape != null) selected = +shape;
    else if (handle == null) drag.panning = true;
    drag.o = structuredClone(current());
  }
};
svg.onpointermove = (e) => {
  if (view) return;
  const p = world(e);
  $("xy").textContent = "X " + p[0] + "   Z " + p[1];
  if (tool === "path" && points.length) {
    cursor = p;
    draw();
    return;
  }
  if (!drag) return;
  const {
      start: [x, z],
      handle: h,
      o,
    } = drag,
    dx = round(p[0] - x, 3),
    dz = round(p[1] - z, 3);
  if (drag.panning) {
    pan = [
      drag.pan[0] + e.clientX - drag.cx,
      drag.pan[1] + e.clientY - drag.cy,
    ];
    drag.frame = frame(...hsv(svg));
  } else if (tool !== "select") {
    let a = freshCut(tool);
    if (tool === "bore") {
      a.x = x;
      a.z = z;
      a.l = a.w = round(2 * Math.hypot(dx, dz), 3);
    } else {
      a.l = Math.abs(dx);
      a.w = Math.abs(dz);
      a.x = round(x + dx / 2, 3);
      a.z = round(z + dz / 2, 3);
    }
    drag.draft = a;
  } else if (o) {
    const a = current();
    if (h === "length") a.l = Math.max(0, round(o.l + 2 * dx * s.hand, 3));
    else if (h === "width") a.w = Math.max(0, round(o.w - 2 * dz, 3));
    else if (h === "radius" || h === "diameter")
      a.l = a.w = Math.max(
        0,
        round(o.w + 2 * (h === "radius" ? dx * s.hand : -dz), 3),
      );
    else if (h != null && h !== "center") a.pts[+h] = p;
    else if (a.kind === "path")
      a.pts = o.pts.map(([u, v]) => [round(u + dx, 3), round(v + dz, 3)]);
    else {
      a.x = round(o.x + dx, 3);
      a.z = round(o.z + dz, 3);
    }
  }
  draw();
};
svg.onpointerup = (e) => {
  if (!drag) return;
  const { draft: a, before, o, panning } = drag;
  drag = null;
  if (a && a.w && a.l) return insert(a);
  if (o && !panning && JSON.stringify(current()) !== JSON.stringify(o))
    record(before);
  render();
};
svg.onpointercancel = () => {
  if (drag) {
    [s, selected] = JSON.parse(drag.before);
    drag = null;
    render();
  }
};
function scale(n) {
  zoom = Math.min(12, Math.max(0.35, zoom * n));
  if (points.length) transform = frame(...hsv(svg));
  draw();
}
$("fit").onclick = () => {
  resetView();
  scale(1);
};
$("plus").onclick = () => scale(1.25);
$("minus").onclick = () => scale(0.8);
function select(i) {
  selected = i;
  tool = "select";
  clearDraft();
  view = 0;
  render();
}
const depthView = $("depth");
depthView.onpointerdown = (e) => {
  if (e.button !== 0 || depthDrag || drag) return;
  const { shape, active } = e.target.dataset;
  if (shape != null && +shape !== selected) {
    select(+shape);
    return;
  }
  if (!current() || (!active && shape == null)) return;
  depthView.setPointerCapture(e.pointerId);
  depthDrag = {
    start: e.clientY,
    initial: current().d,
    scale: depthScale,
    before: snapshot(),
    id: e.pointerId,
  };
};
depthView.onpointermove = (e) => {
  const g = depthDrag;
  if (!g || g.id !== e.pointerId) return;
  const delta = e.clientY - g.start;
  if (!delta && !g.changed) return;
  const snap = s.snap >= 0.1 && s.snap <= 10 ? s.snap : 1;
  const d = Math.max(
    0.1,
    Math.min(
      200,
      round(g.initial + Math.round(delta / g.scale / snap) * snap, 3),
    ),
  );
  if (d === current().d) return;
  g.changed = true;
  current().d = d;
  $("properties").querySelector("[data-op=d]").value = d;
  render(false);
};
function endDepth(e) {
  const g = depthDrag;
  if (!g || g.id !== e.pointerId) return;
  depthDrag = null;
  if (e.type === "pointercancel") current().d = g.initial;
  else if (current().d !== g.initial) record(g.before);
  render();
}
depthView.onpointerup =
  depthView.onpointercancel =
  depthView.onlostpointercapture =
    endDepth;
function action(k) {
  const o = current(),
    i = selected;
  if (!o) return;
  if (k === "dup")
    return insert({ ...structuredClone(o), label: o.label + " copy" });
  if (k === "nest") {
    const a = freshCut(o.kind === "bore" ? "bore" : "slot");
    a.x = o.x;
    a.z = o.z;
    a.d = round(o.d + s.step, 3);
    a.w = Math.max(s.dia, round(o.w * 0.7, 3));
    a.l = a.kind === "bore" ? a.w : Math.max(a.w, round(o.l * 0.72, 3));
    return insert(a);
  }
  record();
  if (k === "delete") {
    s.ops.splice(i, 1);
    selected = Math.min(i, s.ops.length - 1);
  } else {
    selected = i + (k === "up" ? -1 : 1);
    s.ops.splice(selected, 0, ...s.ops.splice(i, 1));
  }
  render();
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("button,[data-line]");
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.idx != null) return select(+d.idx);
  if (d.action) return action(d.action);
  if (d.remove != null) {
    record();
    current().pts.splice(+d.remove, 1);
    return render();
  }
  if (d.format != null) {
    format = +d.format;
    codeView();
    draw();
    return;
  }
  if (d.line != null && !format) {
    let n = plan.moves.findIndex((a) => a[0] === +d.line);
    if (n >= 0) {
      clearDraft();
      stop();
      move = n + 1;
      view = 1;
      toolbar();
      draw();
    }
    return;
  }
  if (d.tool) {
    clearDraft();
    tool = d.tool;
    toolbar();
    draw();
    return;
  }
  if (d.view != null) {
    clearDraft();
    stop();
    resetView();
    view = +d.view;
    toolbar();
    draw();
    return;
  }
  if (d.hand != null) {
    record();
    clearDraft();
    s.hand = +d.hand ? 1 : -1;
    return render();
  }
  if (b.id === "bySize") {
    $("addType").value = tool === "select" ? "slot" : tool;
    exactFields();
    $("add").showModal();
  }
});
document.addEventListener("input", (e) => {
  const el = e.target,
    { op, machine, pt } = el.dataset;
  if (!op && !machine && !pt && el.id !== "name") return;
  const val =
    el.type === "number"
      ? Number(el.value)
      : el.type === "checkbox"
        ? el.checked
        : el.value;
  record();
  if (op) {
    current()[op] = val;
    if (op === "w" && current().kind === "bore") current().l = val;
  } else if (machine) s[machine] = val;
  else if (pt) {
    let [i, j] = pt.split(",");
    current().pts[i][j] = val;
  } else s.name = val;
  render(false);
});
document.addEventListener("keydown", (e) => {
  if (
    $("add").open ||
    e.target.matches("input,textarea,select") ||
    drag ||
    depthDrag
  )
    return;
  if (e.key === "Escape") {
    e.preventDefault();
    clearDraft();
    tool = "select";
    toolbar();
    draw();
  }
  if (e.key === "Enter") finish();
  if (e.key === "Delete") action("delete");
  if (e.ctrlKey || e.metaKey) {
    if (["y", "z"].includes(e.key.toLowerCase())) {
      e.preventDefault();
      $(e.shiftKey || e.key === "y" ? "redo" : "undo").click();
    }
  }
});
$("addType").innerHTML = Object.entries(kinds)
  .map(([k, n]) => '<option value="' + k + '">' + n + "</option>")
  .join("");
function exactFields() {
  const k = $("addType").value;
  $("inline").textContent = "";
  $("exact").innerHTML =
    fields(freshCut(k), "exact") +
    (k === "path"
      ? '<label>Tool centers · one X, Z pair per line<textarea id="pointList" rows="5" style="display:block;width:100%" placeholder="-40, 0&#10;0, 10&#10;40, 0"></textarea></label>'
      : "");
  $("exact")
    .querySelectorAll("[data-exact]")
    .forEach((el) => (el.required = true));
}
$("addType").onchange = exactFields;
$("close").onclick = () => $("add").close();
$("newCut").onsubmit = (e) => {
  e.preventDefault();
  let o = freshCut($("addType").value);
  for (const el of $("exact").querySelectorAll("[data-exact]"))
    o[el.dataset.exact] = +el.value;
  if (o.kind === "bore") o.l = o.w;
  if (o.kind === "path") {
    o.pts = $("pointList")
      .value.trim()
      .split(/\n/)
      .map((v) =>
        v
          .trim()
          .split(/[,\s]+/)
          .map(Number),
      );
    if (
      o.pts.length < 2 ||
      o.pts.length > 60 ||
      o.pts.some((p) => p.length !== 2 || !p.every(Number.isFinite))
    )
      return ($("inline").textContent = "Enter 2–60 pairs of X and Z numbers.");
  }
  clearDraft();
  $("add").close();
  insert(o);
};
$("copy").onclick = async () => {
  const txt = format ? plan.raw : plan.code.join("\n");
  try {
    await navigator.clipboard.writeText(txt);
    $("copy").textContent = "Copied";
    setTimeout(() => ($("copy").textContent = "Copy"), 1400);
  } catch {
    prompt("Copy the text", txt);
  }
};
function loadDesign(a) {
  record();
  s = a;
  selected = a.ops.length - 1;
  tool = a.ops.length ? "select" : "slot";
  view = 0;
  clearDraft();
  resetView();
  render();
}
// Qt only exchanges plain JSON. Never evaluate imported drawing content.
function restoreDesign(payload) {
  try {
    const { version, design: a } = payload;
    if (a.family !== family)
      return "Open this drawing in a " + (family ? "hinge" : "lock") + " type.";
    const num = (v) => Number.isFinite(v) && Math.abs(v) <= 1e6;
    if (
      version !== 1 ||
      typeof a.name !== "string" ||
      ![0, 1].includes(a.family) ||
      ![-1, 1].includes(a.hand) ||
      !Object.keys(blank())
        .slice(3, -1)
        .every((k) => num(a[k])) ||
      !Array.isArray(a.ops) ||
      a.ops.length > 20
    )
      throw Error();
    for (const o of a.ops) {
      if (
        typeof o.kind !== "string" ||
        !Object.hasOwn(kinds, o.kind) ||
        typeof o.label !== "string" ||
        typeof o.closed !== "boolean" ||
        ![o.x, o.z, o.l, o.w, o.d].every(num) ||
        !Array.isArray(o.pts) ||
        o.pts.length > 60 ||
        (o.kind === "path" && o.pts.length < 2) ||
        o.pts.some((p) => !Array.isArray(p) || p.length !== 2 || !p.every(num))
      )
        throw Error();
    }
    loadDesign(a);
    return "";
  } catch {
    return "Choose a valid Mortise Studio design JSON file.";
  }
}
function initialize(kind, name, diameter, design) {
  family = kind;
  s = blank();
  s.dia = diameter;
  if (name) s.name = name;
  if (design) {
    const error = restoreDesign(design);
    if (error) return error;
    historyBack = [];
    if (name) s.name = name;
    s.dia = diameter;
  }
  render();
  return "";
}
function studioResult(apply) {
  if (points.length || drag || depthDrag || $("add").open)
    return JSON.stringify({ error: "Finish or cancel the current cut first." });
  const error = apply && (check() || (!s.name.trim() && "Enter a type name."));
  return JSON.stringify(
    error
      ? { error }
      : { drawing: { version: 1, design: s }, source: apply ? template() : "" },
  );
}
window.addEventListener("resize", draw);
