const icons = {
  drill:
    "M12 1V8 M12 16V23 M1 12H8 M16 12H23 M12 4A8 8 0 1 0 12 20A8 8 0 1 0 12 4 M11 12H13",
  select: "M5 2L20 13L13 14L10 21Z",
  slot: "M7 6H17A6 6 0 0 1 17 18H7A6 6 0 0 1 7 6Z",
  box: "M5 4H19Q22 4 22 7V17Q22 20 19 20H5Q2 20 2 17V7Q2 4 5 4Z",
  bore: "M12 3A9 9 0 1 0 12 21A9 9 0 1 0 12 3 M9 12H15 M12 9V15",
  path: "M2 17L9 6L17 16L22 8 M1 16H4V19H1Z M7 4H11V8H7Z M15 14H19V18H15Z",
};
const toolnames = { select: "Select", ...kinds };
const glyph = (k) =>
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="1.8"><path d="' +
  icons[k] +
  '"/></svg>';
function segment(id, arr, n, key) {
  $(id).innerHTML = arr
    .map(
      (a, i) =>
        "<button data-" +
        key +
        '="' +
        i +
        '" class="' +
        (n === i ? "on" : "") +
        '">' +
        a +
        "</button>",
    )
    .join("");
}
function field(k, label, v, scope = "op", type = "number") {
  return (
    "<label>" +
    label +
    "<input data-" +
    scope +
    '="' +
    k +
    '" type="' +
    type +
    '" ' +
    (type === "text" ? 'maxlength="44"' : 'step="any"') +
    ' value="' +
    esc(v) +
    '"></label>'
  );
}
function fields(o, scope = "op") {
  let a = field("d", "Total depth", o.d, scope);
  if (o.kind === "drill")
    a =
      field("x", "Center X", o.x, scope) +
      field("z", "Center Z", o.z, scope) +
      a +
      '<label>Tool diameter<input disabled data-bit value="Ø ' +
      s.dia +
      ' mm"></label>';
  else if (o.kind !== "path")
    a =
      field("x", "Center X", o.x, scope) +
      field("z", "Center Z", o.z, scope) +
      (o.kind === "bore" ? "" : field("l", "Length X", o.l, scope)) +
      field("w", o.kind === "bore" ? "Diameter" : "Width Z", o.w, scope) +
      a;
  return '<div class="grid">' + a + "</div>";
}
function machine() {
  $("machine").innerHTML =
    '<div class="grid">' +
    [
      ["stock", "Edge thickness"],
      ["span", "Drawing length"],
      ["dia", "Tool diameter"],
      ["step", "Depth per pass"],
      ["feed", "Cut mm/min"],
      ["plunge", "Plunge mm/min"],
      ["snap", "Grid snap"],
    ]
      .map(([k, l]) => field(k, l, s[k], "machine"))
      .join("") +
    "</div><p>Datum at the center of the stock. X follows the door hand. Zero depth is the surface.</p>";
}
function list() {
  $("count").textContent = s.ops.length;
  $("list").innerHTML = s.ops
    .map(
      (o, i) =>
        '<button class="card ' +
        (i === selected ? "on" : "") +
        '" data-idx="' +
        i +
        '"><span class="swatch" style="background:' +
        color(i) +
        '"></span><span class="muted">' +
        (i + 1) +
        "</span><b>" +
        esc(o.label) +
        "</b><small>" +
        o.d +
        " mm</small></button>",
    )
    .join("");
}
function prop() {
  const card = $("list").querySelector(".on");
  if (card) {
    const viewport = $("list"),
      top =
        card.getBoundingClientRect().top - viewport.getBoundingClientRect().top;
    if (top < 0 || top + card.offsetHeight > viewport.clientHeight)
      viewport.scrollTop +=
        top - viewport.clientHeight / 2 + card.offsetHeight / 2;
  }
  const o = current();
  if (!o) {
    $("properties").innerHTML =
      '<div class="hint"><b>' +
      (!s.ops.length ? "Start with an empty edge" : "Pick a cut to edit") +
      "</b><p>Drag a slot or pocket across the grid. Choose Drill and click once per hole. Drag a bore from its center to the rim. Use Free path to click out a custom groove.</p><p>Know your measurements? Use <b>Add by dimensions</b> to enter them directly.</p></div>";
    return;
  }
  let p =
    '<div class="rule"></div><div class="row between"><h2>' +
    kinds[o.kind] +
    " · " +
    (selected + 1) +
    '</h2><div class="row"><button class="small" data-action="up" ' +
    (selected === 0 ? "disabled" : "") +
    ' title="Cut earlier">↑</button><button class="small" data-action="down" ' +
    (selected === s.ops.length - 1 ? "disabled" : "") +
    ' title="Cut later">↓</button></div></div><div style="margin-top:9px">' +
    field("label", "Cut name", o.label, "op", "text") +
    "</div>" +
    fields(o);
  if (o.kind === "path") {
    p +=
      '<div class="numbers"><span></span><small>X</small><small>Z</small><span></span>' +
      o.pts
        .map(
          ([x, z], i) =>
            "<small>" +
            (i + 1) +
            '</small><input aria-label="Point ' +
            (i + 1) +
            ' X" type="number" step="any" data-pt="' +
            i +
            ',0" value="' +
            x +
            '"><input aria-label="Point ' +
            (i + 1) +
            ' Z" type="number" step="any" data-pt="' +
            i +
            ',1" value="' +
            z +
            '"><button data-remove="' +
            i +
            '" ' +
            (o.pts.length <= 2 ? "disabled" : "") +
            ">×</button>",
        )
        .join("") +
      '</div><label class="check"><input type="checkbox" data-op="closed" ' +
      (o.closed ? "checked" : "") +
      ">Join last point to first</label><p>Tool-center groove. An open path retraces its points. Closed paths cut the outline only.</p>";
  } else if (o.kind === "drill")
    p +=
      "<p>Tool diameter sets the hole size. Each peck returns to the surface before the next plunge.</p>";
  else
    p +=
      "<p>" +
      (o.kind === "box"
        ? "Pocket corner radius equals the tool radius. Extend past the stock for an open relief."
        : o.kind === "slot"
          ? "Rounded ends follow the slot width."
          : "Circular pocket cleared from its center.") +
      "</p>";
  p +=
    '<div class="row wrap" style="margin-top:12px"><button data-action="dup" class="small">Duplicate</button>' +
    (!["drill", "path"].includes(o.kind)
      ? '<button class="small" data-action="nest">+ Inner cut</button>'
      : "") +
    '<button class="small ghost red" data-action="delete">Delete</button></div>';
  $("properties").innerHTML = p;
}
function toolbar() {
  segment("hand", ["Left", "Right"], s.hand < 0 ? 0 : 1, "hand");
  segment("views", ["Draw", "Toolpath"], view, "view");
  $("views").lastChild.disabled = !plan.moves.length;
  $("tools").hidden = !!view;
  $("tools").innerHTML =
    Object.entries(toolnames)
      .map(
        ([k, n]) =>
          '<button class="' +
          (tool === k ? "on" : "") +
          '" data-tool="' +
          k +
          '">' +
          glyph(k) +
          n +
          "</button>",
      )
      .join("") +
    '<button class="exact" id="bySize">+ Add by dimensions</button>';
  $("meta").textContent = s.family ? "Lock · −Y" : "Hinge · +Y";
  $("name").value = s.name;
  $("undo").disabled = !historyBack.length;
  $("redo").disabled = !historyNext.length;
  $("playbar").hidden = !view;
  $("diameter").textContent = "Ø " + s.dia + " mm";
}
function render(rebuild = true) {
  stop();
  plan = compile();
  document
    .querySelectorAll("[data-bit]")
    .forEach((el) => (el.value = "Ø " + s.dia + " mm"));
  if (!plan.moves.length) view = 0;
  move = plan.moves.length;
  $("scrub").max = move || 1;
  $("scrub").value = move || 1;
  list();
  if (rebuild) {
    prop();
    machine();
  }
  toolbar();
  draw();
  const outside = s.ops.some((o) => {
    let [a, b, c, d] = extent(o);
    return (
      a < -s.span / 2 || b > s.span / 2 || c < -s.stock / 2 || d > s.stock / 2
    );
  });
  const deep = s.ops.some((o) => o.d > 3 * s.dia);
  $("status").className =
    plan.error && s.ops.length
      ? "bad"
      : !s.ops.length
        ? "info"
        : outside || deep
          ? "bad"
          : "";
  $("status").textContent =
    plan.error ||
    (outside
      ? "Extends beyond stock. Check the open edge and fixtures. "
      : "") +
      (deep ? "Deep cut. Check tool reach and chip clearance. " : "") +
      plan.passes +
      " depth passes · " +
      move +
      " moves · " +
      (s.family ? "−Y" : " +Y") +
      " infeed";
  $("summary").textContent = plan.error
    ? "G-code · waiting for valid geometry"
    : "G-code · " + plan.code.length + " lines / reusable type";
  for (const id of ["copy"]) $(id).disabled = !!plan.error;
  if ($("output").open) {
    codeView();
    if (view) draw();
  }
}
function codeView() {
  segment("formats", ["Fragment", "Type template"], format, "format");
  $("codeInfo").textContent = format
    ? "L numbers follow cut order. The door program supplies #<_x_sign> and tool diameter #5410."
    : "Fixed " +
      (s.hand > 0 ? "right" : "left") +
      " hand. Select a motion line to locate the cutter.";
  $("code").innerHTML = (format ? plan.raw.split("\n") : plan.code)
    .map(
      (l, i) =>
        '<div data-line="' +
        (i + 1) +
        '" class="' +
        (l.trim().startsWith("(") ? "comment" : "") +
        '"><i>' +
        (i + 1) +
        "</i>" +
        esc(l).replace(/(G[0-9.]+)|(\{[^}]+\})/g, (m, g) =>
          g ? "<b>" + m + "</b>" : "<em>" + m + "</em>",
        ) +
        "</div>",
    )
    .join("");
}
$("output").ontoggle = () => {
  if ($("output").open) codeView();
};
let transform;
function frame(w, h) {
  const dims = [s.span, s.stock].map((v) =>
    Number.isFinite(v) && v > 0 ? v : 120,
  );
  let a = -dims[0] / 2,
    b = -a,
    c = -dims[1] / 2,
    d = -c;
  for (const o of s.ops) {
    let [l, r, bottom, top] = extent(o);
    a = Math.min(a, l);
    b = Math.max(b, r);
    c = Math.min(c, bottom);
    d = Math.max(d, top);
  }
  let k = Math.min((w - 86) / (b - a), (h - 160) / (d - c)) * zoom;
  if (!Number.isFinite(k) || k <= 0) k = 1;
  return {
    k,
    x: w / 2 - ((a + b) / 2) * k * s.hand + pan[0],
    z: h / 2 + ((c + d) / 2) * k + pan[1],
  };
}
function hsv(node) {
  return [node.clientWidth, node.clientHeight];
}
const svg = $("drawing"),
  amber = "#ffc074",
  pale = "#bfc8ed";
const line = (x, y, u, v, col = pale, dash = "") =>
  '<line x1="' +
  x +
  '" y1="' +
  y +
  '" x2="' +
  u +
  '" y2="' +
  v +
  '" stroke="' +
  col +
  '" stroke-width="1" stroke-dasharray="' +
  dash +
  '" pointer-events="none"/>';
const text = (x, y, t, col = pale, size = 12, attr = "") =>
  '<text x="' +
  x +
  '" y="' +
  y +
  '" text-anchor="middle" font-family="monospace" fill="' +
  col +
  '" font-size="' +
  size +
  '" ' +
  attr +
  ">" +
  esc(t) +
  "</text>";
const dot = (x, y, r, col, attr = "") =>
  '<circle cx="' +
  x +
  '" cy="' +
  y +
  '" r="' +
  r +
  '" fill="' +
  col +
  '" ' +
  attr +
  "/>";
const pathD = (pts) => "M" + pts.map((p) => p.join(",")).join(" L");
const stroke = (d, col, width, extra = "") =>
  '<path d="' +
  d +
  '" fill="none" stroke="' +
  col +
  '" stroke-width="' +
  width +
  '" stroke-linecap="round" stroke-linejoin="round" ' +
  extra +
  "/>";
function draw() {
  let [w, h] = hsv(svg);
  if (!w) return;
  svg.setAttribute("viewBox", "0 0 " + w + " " + h);
  $("pending").hidden = !points.length;
  $("finish").disabled = points.length < 2;
  $("hud").textContent = view
    ? "CUTTER CENTER  /  OBLIQUE"
    : "EDGE  /  X–Z   ·   mm";
  svg.style.cursor = view
    ? "default"
    : tool === "select"
      ? "grab"
      : "crosshair";
  if (view) {
    preview(w, h);
    section();
    return;
  }
  const t =
    drag?.frame || (transform && points.length && transform) || frame(w, h);
  transform = t;
  const { k, x, z } = t,
    X = (a) => x + s.hand * a * k,
    Z = (a) => z - a * k;
  const grid =
    [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((n) => k * n > 19) || 1000;
  let step = grid * k,
    html =
      '<defs><pattern id="grid" width="' +
      step +
      '" height="' +
      step +
      '" x="' +
      x +
      '" y="' +
      z +
      '" patternUnits="userSpaceOnUse"><path d="M0 0H' +
      step +
      "M0 0V" +
      step +
      '" stroke="#44475c" stroke-width="1" fill="none"/></pattern></defs><rect width="100%" height="100%" fill="url(#grid)"/>';
  const sx = x - (s.span * k) / 2,
    sy = z - (s.stock * k) / 2;
  html +=
    '<rect x="' +
    sx +
    '" y="' +
    sy +
    '" width="' +
    Math.max(0, s.span * k) +
    '" height="' +
    Math.max(0, s.stock * k) +
    '" rx="2" fill="#8b95c01c" stroke="#8b95c0"/>';
  html +=
    line(0, z, w, z, "#8b95c0", "6 6") +
    line(x, 42, x, h - 40, "#8b95c0", "6 6");
  for (let n = Math.ceil(-x / step); n <= (w - x) / step && step > 1; n++) {
    const px = x + n * step;
    if (px > 22 && px < w - 22)
      html +=
        line(px, sy - 6, px, sy, "#77918f") +
        (n % Math.max(1, Math.ceil(47 / step)) === 0
          ? text(px, sy - 12, n * grid * s.hand, "#bdbdc0", 11)
          : "");
  }
  if (!current() && !drag?.draft)
    html += text(
      Math.min(w - 28, Math.max(28, x)),
      Math.max(60, sy - 36),
      "+Z",
      pale,
      12,
    );
  html += text(s.hand > 0 ? w - 22 : 22, z - 8, "+X", pale, 12);
  html += text(
    x,
    sy + s.stock * k + 20,
    s.span + " × " + s.stock + " mm  ·  stock",
    "#bdbdc0",
    12,
  );
  function shape(o, i, ghost = false) {
    const col = ghost ? amber : color(i),
      sel = i === selected,
      attr = 'data-shape="' + i + '"';
    if (o.kind === "path") {
      let pts = o.pts.map(([a, b]) => [X(a), Z(b)]);
      if (o.closed) pts.push(pts[0]);
      return (
        stroke(pathD(pts), col + "42", Math.max(1, s.dia * k), attr) +
        stroke(pathD(pts), col, sel ? 2 : 1.4, attr)
      );
    }
    if (o.kind === "drill") {
      const cx = X(o.x),
        cy = Z(o.z),
        r = Math.max(0, (s.dia * k) / 2);
      return (
        dot(
          cx,
          cy,
          r,
          col + "42",
          attr + ' stroke="' + col + '" stroke-width="2"',
        ) +
        line(cx - r - 5, cy, cx + r + 5, cy, col) +
        line(cx, cy - r - 5, cx, cy + r + 5, col) +
        dot(cx, cy, 3, sel ? amber : col, attr)
      );
    }
    const cx = X(o.x),
      cy = Z(o.z),
      width = o.l * k,
      height = o.w * k,
      r = ((o.kind === "box" ? Math.min(o.w, o.l, s.dia) : o.w) * k) / 2;
    if (!(width > 0 && height > 0 && r > 0)) return "";
    return (
      '<rect x="' +
      (cx - width / 2) +
      '" y="' +
      (cy - height / 2) +
      '" width="' +
      width +
      '" height="' +
      height +
      '" rx="' +
      r +
      '" fill="' +
      col +
      (sel ? "42" : "28") +
      '" stroke="' +
      col +
      '" stroke-width="' +
      (sel ? 2.4 : 1.6) +
      '" ' +
      attr +
      "/>"
    );
  }
  s.ops.forEach((o, i) => (html += shape(o, i)));
  if (drag?.draft) html += shape(drag.draft, -1, true);
  const handle = (a, b, key) =>
    dot(
      a,
      b,
      6,
      amber,
      'stroke="#1d1f28" stroke-width="1.5" data-handle="' +
        key +
        '" class="handle"',
    );
  let o = drag?.draft || current();
  if (o?.kind === "drill") {
    const cx = X(o.x),
      cy = Z(o.z);
    html += text(
      cx,
      cy - (s.dia * k) / 2 - 13,
      "Ø " + s.dia,
      amber,
      13,
      'pointer-events="none"',
    );
  } else if (o && o.kind !== "path" && o.l > 0 && o.w > 0) {
    const cx = X(o.x),
      cy = Z(o.z),
      l = (o.l * k) / 2,
      r = (o.w * k) / 2;
    const top = Math.max(54, Math.min(cy - r - 22, sy - 34));
    const label = o.kind === "bore" ? "Ø " + o.w : o.l + " × " + o.w;
    html +=
      line(cx - l, cy - r, cx - l, top, amber) +
      line(cx + l, cy - r, cx + l, top, amber) +
      line(cx - l, top, cx + l, top, amber);
    html += text(
      cx,
      top - 7,
      label + " mm",
      amber,
      13,
      'style="paint-order:stroke;stroke:#1d1f28;stroke-width:5px" pointer-events="none"',
    );
    if (!drag?.draft && tool === "select")
      html +=
        handle(cx, cy, "center") +
        handle(cx + l, cy, o.kind === "bore" ? "radius" : "length") +
        handle(cx, cy + r, o.kind === "bore" ? "diameter" : "width");
  } else if (o && tool === "select")
    o.pts.forEach(([a, b], i) => (html += handle(X(a), Z(b), i)));
  if (points.length) {
    const chain = points
      .concat(cursor ? [cursor] : [])
      .map(([a, b]) => [X(a), Z(b)]);
    html += stroke(pathD(chain), amber, 2);
    points.forEach(([a, b]) => (html += dot(X(a), Z(b), 4, amber)));
  }
  if (!s.ops.length && !drag && !points.length) {
    html += text(
      w / 2,
      h / 2 - 8,
      "Draw your first cut",
      "#e3f4ef",
      w > 460 ? 18 : 15,
      'font-weight="bold" pointer-events="none"',
    );
    html += text(
      w / 2,
      h / 2 + 18,
      tool === "drill"
        ? "Click to place a hole"
        : tool === "path"
          ? "Click each point, then finish"
          : tool === "select"
            ? "Choose a drawing tool"
            : "Drag inside the edge to draw a " + kinds[tool].toLowerCase(),
      pale,
      w > 460 ? 13 : 11,
      'pointer-events="none"',
    );
  }
  svg.innerHTML = html;
  $("tip").textContent =
    tool === "drill"
      ? "Click each hole center · Esc to select"
      : tool === "path"
        ? "Click points · Enter to finish"
        : tool === "select"
          ? "Drag handles or background to pan"
          : tool === "bore"
            ? "Drag from center to rim"
            : "Drag between opposite corners";
  section();
}
let depthDrag = null,
  depthScale;
function section() {
  const el = $("depth"),
    [w, h] = hsv(el);
  el.setAttribute("viewBox", "0 0 " + w + " " + h);
  const max = Math.max(0, ...s.ops.map((o) => o.d));
  const span = Math.max(
    s.span,
    ...s.ops.flatMap((o) =>
      extent(o)
        .slice(0, 2)
        .map((v) => Math.abs(v) * 2),
    ),
    20,
  );
  const k = (w - 90) / span,
    b = w / 2,
    top = 18;
  depthScale =
    depthDrag?.scale ?? (h - 44) / Math.max(12, Math.ceil(max * 1.4));
  let html =
    line(25, top, w - 25, top, "#8b95c0") +
    text(w - 20, top + 4, "0", "#bdbdc0", 11);
  if (!s.ops.length)
    html += text(w / 2, 70, "Cut depths appear here", "#bdbdc0", 13);
  else {
    const gap =
      [1, 2, 5, 10, 20, 50, 100, 200].find((n) => n * depthScale > 23) || 200;
    for (let j = 1; j <= 6 && top + j * gap * depthScale < h - 8; j++) {
      const y = top + j * gap * depthScale;
      html +=
        line(25, y, w - 32, y, "#44475c", "4 5") +
        text(w - 18, y + 4, j * gap, "#bdbdc0", 11);
    }
  }
  for (const [i, o] of s.ops.entries()) {
    const [l, r] = extent(o),
      x = b + (s.hand === 1 ? l : -r) * k,
      d = Math.max(0, o.d * depthScale);
    html +=
      '<rect x="' +
      x +
      '" y="' +
      top +
      '" width="' +
      Math.max(0, (r - l) * k) +
      '" height="' +
      d +
      '" fill="' +
      color(i) +
      '60" stroke="' +
      color(i) +
      '" data-shape="' +
      i +
      '"/>';
  }
  if (current()) {
    const [l, r] = extent(current()),
      mid = b + (s.hand * (l + r) * k) / 2;
    const x = b + (s.hand === 1 ? l : -r) * k,
      y = Math.min(h - 23, top + Math.max(0, current().d) * depthScale);
    html +=
      '<rect x="' +
      x +
      '" y="' +
      top +
      '" width="' +
      Math.max(0, (r - l) * k) +
      '" height="' +
      (y - top) +
      '" fill="transparent" stroke="' +
      amber +
      '" data-active="1"/>';
    html +=
      '<rect x="' +
      (mid - 18) +
      '" y="' +
      (y - 6) +
      '" width="36" height="12" rx="4" fill="' +
      amber +
      '" data-active="1"/>' +
      line(mid - 10, y, mid + 10, y, "#282a36");
    html += text(
      Math.min(w - 43, Math.max(mid, 43)),
      y + 20,
      current().d + " mm",
      amber,
      12,
      'pointer-events="none"',
    );
  }
  el.innerHTML = html;
  $("depthlabel").textContent = current()
    ? "↕ Drag to set depth"
    : "From edge surface";
}
