"use strict";
const kinds = {
  slot: "Slot",
  box: "Pocket",
  drill: "Drill",
  bore: "Bore",
  path: "Free path",
};
const $ = (id) => document.getElementById(id),
  round = (v, n = 5) => +v.toFixed(n),
  esc = (v) =>
    String(v)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
let family = 0;
const blank = () => ({
  name: family ? "Untitled lock" : "Untitled hinge",
  family,
  hand: 1,
  stock: 44,
  span: 220,
  dia: 15,
  step: 4,
  feed: 1200,
  plunge: 400,
  snap: 1,
  ops: [],
});
let s = blank(),
  selected = -1,
  tool = "slot",
  view = 0,
  format = 0,
  plan,
  move = 0,
  clock = null,
  zoom = 1,
  pan = [0, 0],
  drag = null,
  points = [],
  cursor = null,
  historyBack = [],
  historyNext = [];
const current = () => s.ops[selected],
  edge = () => (s.family ? -1 : 1),
  color = (i) => ["#00c4fe", "#bb86fc", "#23c87b", "#ffaf59", "#ff668f"][i % 5];
const freshCut = (kind) => ({
  kind,
  label: kinds[kind],
  x: 0,
  z: 0,
  l: kind === "bore" ? 20 : 100,
  w: kind === "bore" ? 20 : 24,
  d: 4,
  closed: false,
  pts: [],
});
function extent(o) {
  if (o.kind === "drill") {
    const r = s.dia / 2;
    return [o.x - r, o.x + r, o.z - r, o.z + r];
  }
  if (o.kind === "path") {
    const xs = o.pts.map((p) => p[0]),
      zs = o.pts.map((p) => p[1]),
      r = s.dia / 2;
    return [
      Math.min(...xs) - r,
      Math.max(...xs) + r,
      Math.min(...zs) - r,
      Math.max(...zs) + r,
    ];
  }
  return [o.x - o.l / 2, o.x + o.l / 2, o.z - o.w / 2, o.z + o.w / 2];
}
function check() {
  if (round(s.dia, 2) !== s.dia)
    return "Tool diameter supports two decimal places.";
  const limits = {
    stock: [5, 300],
    span: [20, 3500],
    dia: [1, 60],
    step: [0.1, 50],
    feed: [1, 30000],
    plunge: [1, 30000],
    snap: [0.1, 10],
  };
  for (const [k, [min, max]] of Object.entries(limits)) {
    const x = s[k];
    if (!Number.isFinite(x) || x < min || x > max || round(x, 3) !== x)
      return (
        "Check " + k + " · " + min + " to " + max + " with up to 3 decimals."
      );
  }
  if (!s.ops.length) return "Draw your first cut or use Add by dimensions.";
  if (s.ops.length > 20) return "This demo supports up to 20 cuts.";
  let size = 0;
  for (const [i, o] of s.ops.entries()) {
    const tag = "Cut " + (i + 1) + " · ";
    if (
      ![o.x, o.z, o.l, o.w, o.d, ...o.pts.flat()].every(
        (x) => Number.isFinite(x) && Math.abs(x) <= 5000 && round(x, 3) === x,
      )
    )
      return tag + "Use dimensions within ±5000 mm, with up to 3 decimals.";
    if (o.d <= 0 || o.d > 200)
      return tag + "Depth must be greater than 0 and at most 200 mm.";
    if (o.kind === "path") {
      if (o.pts.length < 2 || o.pts.length > 60)
        return tag + "Specify 2–60 points.";
      if (
        o.pts.some(
          (p, i) => i && p[0] === o.pts[i - 1][0] && p[1] === o.pts[i - 1][1],
        )
      )
        return tag + "Remove repeated points.";
    } else if (o.kind !== "drill") {
      if (o.w < s.dia || o.l < s.dia)
        return (
          tag +
          "The Ø" +
          s.dia +
          " cutter does not fit. Enlarge the shape or choose a smaller tool."
        );
      if (o.kind === "slot" && o.l < o.w)
        return tag + "Slot length must be at least its width.";
      if (o.kind === "bore" && o.l !== o.w) return tag + "Check bore diameter.";
      if (o.w > s.dia && o.w - s.dia < 0.01)
        return (
          tag +
          "Use an exact cutter fit or increase the width by at least 0.01 mm."
        );
    }
    size +=
      Math.ceil(o.d / s.step) *
      (o.kind === "drill"
        ? 2
        : o.kind === "path"
          ? 4 + 2 * o.pts.length
          : 12 + 6 * Math.ceil(o.w / (0.45 * s.dia)));
    if (size > 32000)
      return "Too many moves for this study. Reduce depth, passes or size.";
  }
  return "";
}
function commentName(v) {
  return v
    .normalize("NFKD")
    .replace(/[^A-Za-z0-9 _.-]/g, "")
    .slice(0, 50)
    .trim();
}
function compile() {
  const error = check();
  if (error) return { error, moves: [], code: [], raw: "", passes: 0 };
  const code = [
      "(MORTISE STUDIO - REVIEW ONLY - POSITIONED PROFILE FRAGMENT)",
      "(Type " + commentName(s.name) + ")",
      "(Metric / " +
        (s.family ? "lock -Y" : "hinge +Y") +
        " / " +
        (s.hand > 0 ? "right" : "left") +
        " / cutter " +
        s.dia +
        " mm)",
      "G21 G18 G91 G91.1 G40",
    ],
    moves = [];
  let here = [0, 0, 0],
    passes = 0;
  function line(target, feed, arc = false) {
    const end = target.map((v) => round(v)),
      delta = end.map((v, i) => round(v - here[i]));
    if (delta.every((v) => v === 0)) return;
    const start = here,
      mode = arc ? (s.hand > 0 ? 3 : 2) : 1;
    let pts = [start, end],
      words = delta
        .map((v, i) => (v ? "XYZ"[i] + v : ""))
        .filter(Boolean)
        .join(" ");
    if (arc) {
      const r = -delta[2] / 2;
      words += " K" + -r;
      pts = Array.from({ length: 33 }, (_, i) => [
        start[0] + s.hand * r * Math.sin((Math.PI * i) / 32),
        start[1],
        start[2] - r + r * Math.cos((Math.PI * i) / 32),
      ]);
    }
    code.push("G" + mode + " " + words + " F" + feed);
    moves.push([code.length, mode, pts]);
    here = end;
  }
  s.ops.forEach((o, i) => {
    code.push(
      "",
      "(Cut " +
        (i + 1) +
        " - " +
        (commentName(o.label) || kinds[o.kind]) +
        " / depth " +
        o.d +
        " mm)",
    );
    if (o.kind === "drill") {
      const x = s.hand * o.x,
        surface = edge() * 20;
      line([x, 0, o.z], s.feed);
      line([x, surface, o.z], s.plunge);
      const count = Math.ceil(round(o.d / s.step, 8));
      for (let j = 1; j <= count; j++) {
        const depth = Math.min(j * s.step, o.d);
        code.push(
          "(Peck " + j + " of " + count + " / " + round(depth) + " mm)",
        );
        passes++;
        line([x, surface + edge() * depth, o.z], s.plunge);
        if (j < count) line([x, surface, o.z], s.plunge);
      }
      line([x, 0, o.z], s.plunge);
      line([0, 0, 0], s.feed);
      return;
    }
    const path = o.kind === "path",
      box = o.kind === "box";
    const x0 = path ? o.pts[0][0] : o.x - (o.l - (box ? s.dia : o.w)) / 2,
      z0 = path ? o.pts[0][1] : o.z - (box ? (o.w - s.dia) / 2 : 0);
    const run = path ? 0 : o.l - (box ? s.dia : o.w),
      r = (o.w - s.dia) / 2;
    const lanes = box
        ? Math.max(1, Math.ceil((2 * r) / (0.45 * s.dia)))
        : Math.ceil(r / (0.45 * s.dia)),
      count = Math.ceil(round(o.d / s.step, 8));
    const at = (x, z, y, f = s.feed, arc = false) =>
      line([s.hand * x, y, z], f, arc);
    at(x0, z0, 0);
    at(x0, z0, edge() * 20, s.plunge);
    for (let j = 1; j <= count; j++) {
      const depth = Math.min(j * s.step, o.d),
        y = edge() * (20 + depth);
      code.push("(Pass " + j + " of " + count + " / " + round(depth) + " mm)");
      passes++;
      const cut = (dx, dz, arc = false) => at(x0 + dx, z0 + dz, y, s.feed, arc);
      at(x0, z0, y, s.plunge);
      if (path) {
        for (const [x, z] of route(o)) at(x, z, y);
      } else if (box) {
        for (let l = 0; l <= lanes; l++) {
          const z = (l * 2 * r) / lanes;
          cut(0, z);
          cut(run, z);
          cut(0, z);
        }
        cut(0, 0);
        cut(run, 0);
        cut(run, 2 * r);
        cut(0, 2 * r);
        cut(0, 0);
      } else {
        cut(run, 0);
        cut(0, 0);
        for (let l = 1; l <= lanes; l++) {
          const rr = round((l * r) / lanes);
          cut(0, rr);
          cut(run, rr);
          cut(run, -rr, true);
          cut(0, -rr);
          cut(0, rr, true);
        }
        cut(0, 0);
      }
    }
    at(x0, z0, 0, s.plunge);
    line([0, 0, 0], s.feed);
  });
  code.push("G90 G17", "(End profile fragment)");
  return { code, moves, passes, raw: template() };
}
function route(o) {
  return o.pts
    .slice(1)
    .concat(o.closed ? [o.pts[0]] : o.pts.slice(0, -1).reverse());
}
function template() {
  const base = s.family ? 1800 : 800;
  let lines = [
    "(MORTISE STUDIO / VERIFY TOOL AND CLEARANCE)",
    "(Positioned spindle 20 mm from surface / " +
      (s.family ? "lock -Y" : "hinge +Y") +
      ")",
    "(Type " + commentName(s.name) + ")",
    "(X centers follow door hand / total depth measured from surface)",
    "#<ml_feed> = {cut feed:" + s.feed + "}",
    "#<ml_plunge> = {plunge feed:" + s.plunge + "}",
    "#<ml_step> = {max mill:" + s.step + "}",
    "G21 G18 G91 G91.1 G40",
    "#<ml_tool> = #5410",
    "#<ml_sign> = #<_x_sign>",
    "o" +
      (base + 0) +
      " if [[#<ml_tool> LT 1] OR [#<ml_step> LT 0.1] OR [#<ml_feed> LE 0] OR [#<ml_plunge> LE 0]]",
    "  (ABORT,Check tool diameter and feeds)",
    "o" + (base + 0) + " endif",
    "o" + (base + 1) + " if [ABS[#<ml_sign>] NE 1]",
    "  (ABORT,Invalid door hand)",
    "o" + (base + 1) + " endif",
    "#<ml_arc> = [2.5 + 0.5 * #<ml_sign>]",
  ];
  let l = 0;
  for (const [i, o] of s.ops.entries()) {
    const param = (name, val) => {
      l++;
      lines.push(
        "#<ml_" +
          name +
          "> = {L" +
          l +
          ":" +
          val +
          "}  (cut " +
          (i + 1) +
          " " +
          name +
          ")",
      );
    };
    const n = base + 10 + 10 * i,
      bore = o.kind === "bore",
      box = o.kind === "box",
      path = o.kind === "path",
      y = s.family ? "-" : "",
      back = s.family ? "" : "-";
    lines.push(
      "",
      "(Cut " + (i + 1) + " / " + (commentName(o.label) || kinds[o.kind]) + ")",
    );
    if (o.kind === "drill") {
      param("x", o.x);
      param("z", o.z);
      param("depth", o.d);
      lines.push(
        "o" + n + " if [#<ml_depth> GT 0]",
        "  #<ml_start> = [#<ml_sign> * #<ml_x>]",
        "  G1 X#<ml_start> Z#<ml_z> F#<ml_feed>",
        "  G1 Y" + y + "20 F#<ml_plunge>",
        "  #<ml_done> = 0",
        "  o" + (n + 1) + " while [#<ml_done> LT #<ml_depth>]",
        "    #<ml_done> = [#<ml_done> + #<ml_step>]",
        "    o" + (n + 2) + " if [#<ml_done> GE #<ml_depth>]",
        "      #<ml_done> = #<ml_depth>",
        "    o" + (n + 2) + " endif",
        "    G1 Y" + y + "#<ml_done>",
        "    o" + (n + 3) + " if [#<ml_done> LT #<ml_depth>]",
        "      G1 Y" + back + "#<ml_done>",
        "    o" + (n + 3) + " endif",
        "  o" + (n + 1) + " endwhile",
        "  G1 Y" + back + "[20 + #<ml_depth>]",
        "  G1 X-#<ml_start> Z-#<ml_z> F#<ml_feed>",
        "o" + n + " endif",
      );
      continue;
    }
    if (!path) {
      if (!bore) param("length", o.l);
      param("width", o.w);
      if (bore) lines.push("#<ml_length> = #<ml_width>");
      param("x", o.x);
      param("z", o.z);
    } else
      o.pts.forEach(([x, z], j) => {
        param("x" + j, x);
        param("z" + j, z);
      });
    param("depth", o.d);
    lines.push("o" + n + " if [#<ml_depth> GT 0]");
    if (path)
      lines.push(
        "  #<ml_start> = [#<ml_sign> * #<ml_x0>]",
        "  #<ml_z> = #<ml_z0>",
      );
    else {
      lines.push(
        "  o" +
          (n + 1) +
          " if [[#<ml_width> LT #<ml_tool>] OR [#<ml_length> LT " +
          (box ? "#<ml_tool>" : "#<ml_width>") +
          "]]",
        "    (ABORT,Check length width and tool for cut " + (i + 1) + ")",
        "  o" + (n + 1) + " endif",
        "  #<ml_run> = [#<ml_sign> * [#<ml_length> - " +
          (box ? "#<ml_tool>" : "#<ml_width>") +
          "]]",
        "  #<ml_start> = [#<ml_sign> * #<ml_x> - #<ml_run> / 2]",
        "  #<ml_rad> = [[#<ml_width> - #<ml_tool>] / 2]",
        "  #<ml_rings> = FUP[" +
          (box ? "2 * " : "") +
          "#<ml_rad> / [0.45 * #<ml_tool>]]",
      );
      if (box) lines.push("  #<ml_z> = [#<ml_z> - #<ml_rad>]");
    }
    lines.push(
      "  G1 X#<ml_start> Z#<ml_z> F#<ml_feed>",
      "  G1 Y" + y + "20 F#<ml_plunge>",
      "  #<ml_done> = 0",
      "  o" + (n + 2) + " while [#<ml_done> LT #<ml_depth>]",
      "    #<ml_inc> = [#<ml_depth> - #<ml_done>]",
      "    o" + (n + 3) + " if [#<ml_inc> GT #<ml_step>]",
      "      #<ml_inc> = #<ml_step>",
      "    o" + (n + 3) + " endif",
      "    G1 Y" + y + "#<ml_inc> F#<ml_plunge>",
      "    #<ml_done> = [#<ml_done> + #<ml_inc>]",
      "    F#<ml_feed>",
    );
    if (path) {
      let prev = 0;
      for (const pt of route(o)) {
        const j = o.pts.indexOf(pt);
        lines.push(
          "    G1 X[#<ml_sign> * [#<ml_x" +
            j +
            "> - #<ml_x" +
            prev +
            ">]] Z[#<ml_z" +
            j +
            "> - #<ml_z" +
            prev +
            ">]",
        );
        prev = j;
      }
    } else {
      lines.push(
        "    G1 X#<ml_run>",
        "    G1 X-#<ml_run>",
        "    #<ml_count> = 0",
        "    #<ml_r> = 0",
        "    o" + (n + 4) + " while [#<ml_count> LT #<ml_rings>]",
        "      #<ml_count> = [#<ml_count> + 1]",
        "      #<ml_dr> = [" + (box ? "2 * " : "") + "#<ml_rad> / #<ml_rings>]",
        "      #<ml_r> = [#<ml_r> + #<ml_dr>]",
        "      G1 Z#<ml_dr>",
        "      G1 X#<ml_run>",
      );
      if (box) lines.push("      G1 X-#<ml_run>");
      else
        lines.push(
          "      G#<ml_arc> Z[-2 * #<ml_r>] K-#<ml_r>",
          "      G1 X-#<ml_run>",
          "      G#<ml_arc> Z[2 * #<ml_r>] K#<ml_r>",
        );
      lines.push("    o" + (n + 4) + " endwhile", "    G1 Z-#<ml_r>");
      if (box)
        lines.push(
          "    G1 X#<ml_run>",
          "    G1 Z#<ml_r>",
          "    G1 X-#<ml_run>",
          "    G1 Z-#<ml_r>",
        );
    }
    lines.push(
      "  o" + (n + 2) + " endwhile",
      "  G1 Y" + back + "[20 + #<ml_depth>] F#<ml_plunge>",
      "  G1 X-#<ml_start> Z-#<ml_z> F#<ml_feed>",
      "o" + n + " endif",
    );
  }
  return lines.concat("G90 G17", "(End profile)").join("\n");
}
