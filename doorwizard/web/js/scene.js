import * as T from "../vendor/three.js";
import { patches, track } from "./carve.js";

const VIEW = 28;
const still = matchMedia("(prefers-reduced-motion: reduce)");

/** Straight-grained veneer, drawn once. */
function woodTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 1024;
  const c = canvas.getContext("2d");
  c.fillStyle = "#c69a66";
  c.fillRect(0, 0, 512, 1024);
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 420; i++) {
    const x = random() * 512, drift = (random() - 0.5) * 10;
    c.strokeStyle = random() > 0.45 ? `rgba(110,70,32,${0.04 + random() * 0.13})` : `rgba(238,205,158,${0.05 + random() * 0.14})`;
    c.lineWidth = 0.5 + random() * 2.2;
    for (const shift of [-512, 0, 512]) {
      c.beginPath();
      c.moveTo(x + shift, 0);
      c.bezierCurveTo(x + shift + drift, 340, x + shift - drift, 680, x + shift, 1024);
      c.stroke();
    }
  }
  const texture = new T.CanvasTexture(canvas);
  texture.wrapS = texture.wrapT = T.RepeatWrapping;
  texture.colorSpace = T.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** Collects quads with the winding their normals ask for. */
class Quads {
  constructor(place, turn) {
    Object.assign(this, { place, turn, position: [], normal: [], uv: [], color: [], count: 0 });
  }

  add(corners, normal, shade) {
    const p = corners.map((c) => this.place(...c));
    const n = this.turn(...normal);
    const e = [0, 1, 2].map((i) => p[1][i] - p[0][i]);
    const f = [0, 1, 2].map((i) => p[3][i] - p[0][i]);
    const facing = (e[1] * f[2] - e[2] * f[1]) * n[0] + (e[2] * f[0] - e[0] * f[2]) * n[1] + (e[0] * f[1] - e[1] * f[0]) * n[2];
    const order = facing > 0 ? [0, 1, 2, 0, 2, 3] : [0, 2, 1, 0, 3, 2];
    for (const i of order) {
      this.position.push(...p[i]);
      this.normal.push(...n);
      this.uv.push((Math.abs(n[0]) > 0.5 ? p[i][2] : p[i][0]) / 420, p[i][1] / 1100);
      if (shade) this.color.push(...shade(corners[i][2]));
    }
  }

  geometry() {
    const g = new T.BufferGeometry();
    g.setAttribute("position", new T.BufferAttribute(new Float32Array(this.position), 3));
    g.setAttribute("normal", new T.BufferAttribute(new Float32Array(this.normal), 3));
    g.setAttribute("uv", new T.BufferAttribute(new Float32Array(this.uv), 2));
    if (this.color.length) g.setAttribute("color", new T.BufferAttribute(new Float32Array(this.color), 3));
    return g;
  }
}

/** Fresh wood inside a cut, darker with depth so pockets read without shadows. */
const fresh = (d) => {
  const light = 1 - 0.55 * Math.min(1, d / 70);
  return [0.86 * light, 0.66 * light * (0.9 + 0.1 * light), 0.4 * light * (0.8 + 0.2 * light)];
};

export class DoorScene {
  constructor(host, overlay) {
    this.host = host;
    this.overlay = overlay;
    this.renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    host.append(this.renderer.domElement);
    this.scene = new T.Scene();
    this.scene.add(new T.HemisphereLight(0xffffff, 0x9a948a, 1.9));
    this.sun = new T.DirectionalLight(0xffffff, 1.7);
    this.scene.add(this.sun);
    this.camera = new T.PerspectiveCamera(VIEW, 1, 5, 30000);
    this.controls = new T.OrbitControls(this.camera, this.renderer.domElement);
    this.controls.addEventListener("change", () => this.draw());
    this.controls.addEventListener("start", () => {
      this.flight = null;
      this.touched = true;
    });
    this.wood = new T.MeshStandardMaterial({ map: woodTexture(), roughness: 0.72 });
    this.raw = new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.95 });
    this.steel = new T.MeshStandardMaterial({ color: 0xb9c2c6, roughness: 0.35, metalness: 0.55 });
    this.lines = {
      feed: new T.LineBasicMaterial({ color: 0x2f49d1, transparent: true, opacity: 0.75, depthTest: false }),
      rapid: new T.LineBasicMaterial({ color: 0xd9822b, transparent: true, opacity: 0.55, depthTest: false }),
      pick: new T.LineBasicMaterial({ color: 0xff3b1f, depthTest: false }),
    };
    this.body = new T.Group();
    this.paths = new T.Group();
    this.paths.renderOrder = 5;
    this.tool = new T.Mesh(new T.CylinderGeometry(1, 1, 1, 40), this.steel);
    this.tool.visible = false;
    this.scene.add(this.body, this.paths, this.tool);
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(host);
    this.marks = [];
    this.time = Infinity;
    this.focus = "door";
  }

  dispose() {
    this.gone = true;
    this.observer.disconnect();
    this.controls.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  resize() {
    const { clientWidth: w, clientHeight: h } = this.host;
    if (!w || !h) return;
    const first = !this.size;
    this.size = [w, h];
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (first || !this.touched) this.look(this.focus, true);
    this.draw();
  }

  /** (a, b, d) on a side to world millimetres. The door stands up, its machined face forward. */
  place(side, a, b, d) {
    const { width: w, height: h, thickness: t, hand } = this.door;
    const mirrored = hand === "left";
    let x, z;
    if (side === "face") [x, z] = [b, -d];
    else if (side === "lock") [x, z] = [d, -b];
    else [x, z] = [w - d, -b];
    return [(mirrored ? w - x : x) - w / 2, h / 2 - a, z + t / 2];
  }

  turn(side, a, b, d) {
    const o = this.place(side, 0, 0, 0);
    return this.place(side, a, b, d).map((v, i) => v - o[i]);
  }

  setData(data, door) {
    const resized = !this.door || ["width", "height", "thickness", "hand"].some((k) => this.door[k] !== door[k]);
    this.data = data;
    this.door = door;
    this.track = track(data);
    this.cells = patches(data, door);
    this.cursor = 0;
    this.body.clear();
    for (const p of this.cells) {
      p.skin = new T.Mesh(new T.BufferGeometry(), this.wood);
      p.cut3d = new T.Mesh(new T.BufferGeometry(), this.raw);
      this.body.add(p.skin, p.cut3d);
    }
    this.shell = new T.Mesh(new T.BufferGeometry(), this.wood);
    this.front = new T.Mesh(new T.BufferGeometry(), this.wood);
    this.back = new T.Mesh(new T.BufferGeometry(), this.wood);
    this.body.add(this.shell, this.front, this.back);
    this.buildShell();
    this.buildPaths();
    this.setTime(this.time);
    if (resized || !data.placements.some((p) => p.key === this.focus)) this.look(this.focus, true);
  }

  /** The parts of the door no tool touches: edges between the cut areas, and both ends. */
  buildShell() {
    const { width: w, height: h, thickness: t } = this.door;
    const out = { position: [], normal: [], uv: [] };
    const collect = (side, quads) => {
      const q = new Quads((...c) => this.place(side, ...c), (...n) => this.turn(side, ...n));
      for (const [corners, normal] of quads) q.add(corners, normal);
      for (const k in out) out[k] = out[k].concat(q[k]);
    };
    for (const side of ["hinge", "lock"]) {
      const spans = this.cells.filter((p) => p.side === side).sort((p, q) => p.a0 - q.a0);
      const quads = [];
      let from = 0;
      for (const { a0, a1 } of [...spans, { a0: h, a1: h }]) {
        if (a0 > from) quads.push([[[from, 0, 0], [a0, 0, 0], [a0, t, 0], [from, t, 0]], [0, 0, -1]]);
        from = a1;
      }
      collect(side, quads);
    }
    collect("face", [
      [[[0, 0, 0], [0, w, 0], [0, w, t], [0, 0, t]], [-1, 0, 0]],
      [[[h, 0, 0], [h, w, 0], [h, w, t], [h, 0, t]], [1, 0, 0]],
    ]);
    const g = Object.assign(new Quads(), out).geometry();
    this.shell.geometry.dispose();
    this.shell.geometry = g;
  }

  /** Front or back face as an outline, notched where edge cuts break out, with holes for face cuts. */
  buildFace(mesh, front) {
    const { width: w, height: h, thickness: t } = this.door;
    const depth = front ? 0 : t;
    const point = (a, b) => this.place("face", a, b, depth);
    const edge = (side) =>
      this.cells
        .filter((p) => p.side === side)
        .sort((p, q) => p.a0 - q.a0)
        .flatMap((p) => p.profile(front ? 0 : p.nb - 1));
    const lock = [[0, 0], ...edge("lock"), [h, 0]].map(([a, d]) => point(a, Math.min(d, w)));
    const hinge = [[0, 0], ...edge("hinge"), [h, 0]].map(([a, d]) => point(a, Math.max(w - d, 0)));
    const outline = [...lock, ...hinge.reverse()].filter((p, i, all) => !i || Math.hypot(p[0] - all[i - 1][0], p[1] - all[i - 1][1]) > 1e-4);
    const shape = new T.Shape();
    outline.forEach(([x, y], i) => (i ? shape.lineTo(x, y) : shape.moveTo(x, y)));
    for (const p of this.cells.filter((c) => c.side === "face")) {
      const hole = new T.Path();
      const [a0, a1, b0, b1] = [p.a0 + 0.04, p.a1 - 0.04, p.b0 + 0.04, p.b1 - 0.04];
      [[a0, b0], [a0, b1], [a1, b1], [a1, b0]].forEach(([a, b], i) => {
        const [x, y] = point(a, b);
        i ? hole.lineTo(x, y) : hole.moveTo(x, y);
      });
      shape.holes.push(hole);
    }
    const g = new T.ShapeGeometry(shape);
    const position = g.getAttribute("position"), uv = g.getAttribute("uv"), normal = g.getAttribute("normal");
    const z = point(0, 0)[2];
    for (let i = 0; i < position.count; i++) {
      position.setZ(i, z);
      uv.setXY(i, position.getX(i) / 420, position.getY(i) / 1100);
      if (!front) normal.setXYZ(i, 0, 0, -1);
    }
    if (!front) {
      const index = g.getIndex();
      for (let i = 0; i < index.count; i += 3) {
        const keep = index.getX(i);
        index.setX(i, index.getX(i + 1));
        index.setX(i + 1, keep);
      }
    }
    mesh.geometry.dispose();
    mesh.geometry = g;
  }

  buildPatches() {
    let edges = false;
    for (const p of this.cells) {
      if (!p.dirty) continue;
      p.dirty = false;
      edges = true;
      const place = (...c) => this.place(p.side, ...c), turn = (...n) => this.turn(p.side, ...n);
      const skin = new Quads(place, turn), cut = new Quads(place, turn);
      p.mesh((...q) => skin.add(q.slice(0, 4), q[4]), (...q) => cut.add(q.slice(0, 4), q[4], fresh));
      if (p.side === "face") {
        // Behind a face cut the back of the door shows, except where the hole goes through.
        for (let j = 0; j < p.nb; j++)
          for (let i = 0; i < p.na; ) {
            const open = p.at(i, j) >= p.limit - 0.01;
            let end = i + 1;
            while (end < p.na && p.at(end, j) >= p.limit - 0.01 === open) end++;
            const a = p.a0 + i * p.ca, a1 = p.a0 + end * p.ca, b = p.b0 + j * p.cb;
            if (!open) skin.add([[a, b, p.limit], [a1, b, p.limit], [a1, b + p.cb, p.limit], [a, b + p.cb, p.limit]], [0, 0, 1]);
            i = end;
          }
      }
      p.skin.geometry.dispose();
      p.cut3d.geometry.dispose();
      p.skin.geometry = skin.geometry();
      p.cut3d.geometry = cut.geometry();
    }
    if (edges || !this.front.geometry.getAttribute("position")) {
      this.buildFace(this.front, true);
      this.buildFace(this.back, false);
    }
  }

  buildPaths() {
    for (const child of this.paths.children) child.geometry.dispose();
    this.paths.clear();
    this.drawn = {};
    for (const kind of ["feed", "rapid"]) {
      const points = [], ends = [];
      for (const s of this.track.pieces) {
        if (s.rapid !== (kind === "rapid")) continue;
        points.push(...this.place(s.side, s.a, s.b, s.d), ...this.place(s.side, s.a1, s.b1, s.d1));
        ends.push(s.to);
      }
      const g = new T.BufferGeometry();
      g.setAttribute("position", new T.BufferAttribute(new Float32Array(points), 3));
      const mesh = new T.LineSegments(g, this.lines[kind]);
      mesh.frustumCulled = false;
      this.drawn[kind] = { mesh, ends };
      this.paths.add(mesh);
    }
    const g = new T.BufferGeometry();
    g.setAttribute("position", new T.BufferAttribute(new Float32Array(0), 3));
    this.picked = new T.LineSegments(g, this.lines.pick);
    this.picked.frustumCulled = false;
    this.scene.remove(this.scene.getObjectByName("picked"));
    this.picked.name = "picked";
    this.scene.add(this.picked);
    this.paths.visible = !!this.showPath;
  }

  /** Show the door as it is `time` into the program. Infinity is the finished door. */
  setTime(time) {
    this.time = time;
    if (!this.data) return;
    const { pieces, total } = this.track;
    const now = Math.min(time, total);
    if (now < (this.shown ?? 0) || this.cursor === 0) {
      for (const p of this.cells) p.reset();
      this.cursor = 0;
      this.shown = 0;
    }
    while (this.cursor < pieces.length && pieces[this.cursor].from < now) {
      const s = pieces[this.cursor];
      const length = s.to - s.from;
      const from = Math.max(0, (this.shown - s.from) / length), to = Math.min(1, (now - s.from) / length);
      for (const p of this.cells) if (p.side === s.side) p.cut(s, from, to);
      if (s.to > now) break;
      this.cursor++;
    }
    this.shown = now;
    this.buildPatches();
    const s = pieces[Math.min(this.cursor, pieces.length - 1)];
    this.tool.visible = time < total && !!s;
    if (this.tool.visible) {
      const t = Math.max(0, Math.min(1, (now - s.from) / (s.to - s.from)));
      const at = this.place(s.side, s.a + (s.a1 - s.a) * t, s.b + (s.b1 - s.b) * t, s.d + (s.d1 - s.d) * t);
      const out = new T.Vector3(...this.turn(s.side, 0, 0, -1));
      const length = Math.max(110, s.r * 5);
      this.tool.scale.set(s.r, length, s.r);
      this.tool.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), out);
      this.tool.position.set(...at).addScaledVector(out, length / 2);
    }
    for (const { mesh, ends } of Object.values(this.drawn)) {
      let n = ends.length;
      if (time < total) {
        n = ends.findIndex((e) => e > now);
        if (n < 0) n = ends.length;
      }
      mesh.geometry.setDrawRange(0, n * 2);
    }
    this.current = s;
    this.draw();
  }

  setPath(visible) {
    this.showPath = visible;
    this.paths.visible = visible;
    this.draw();
  }

  /** Highlight the moves of the selected program lines. */
  setLines(from, to) {
    if (!this.picked) return;
    const points = [];
    if (from)
      for (const s of this.track.pieces)
        if (s.line >= from && s.line <= to) points.push(...this.place(s.side, s.a, s.b, s.d), ...this.place(s.side, s.a1, s.b1, s.d1));
    this.picked.geometry.dispose();
    this.picked.geometry = new T.BufferGeometry();
    this.picked.geometry.setAttribute("position", new T.BufferAttribute(new Float32Array(points), 3));
    this.draw();
  }

  look(key, now = false) {
    this.focus = key;
    this.touched = false;
    if (!this.door || !this.size) return;
    const { width: w, height: h, thickness: t, hand } = this.door;
    const outward = hand === "left" ? -1 : 1;
    const place = this.data.placements.find((p) => p.key === key);
    let target = [0, 0, 0], from, tall = h * 1.2, wide = w * 1.9;
    if (!place) from = [0.95 * outward, 0.12, 1];
    else {
      const ops = this.data.operations.filter((o) => o.key === key && o.bounds);
      const low = Math.min(...ops.map((o) => o.bounds[0]), place.a - 60), high = Math.max(...ops.map((o) => o.bounds[1]), place.a + 60);
      const side = place.side;
      const b = side === "face" ? place.b : t / 2;
      target = this.place(side, (low + high) / 2, b, 0);
      tall = (high - low) * 1.45;
      wide = side === "face" ? 200 : 150;
      if (side === "face") from = [-0.35 * outward, 0.18, 1];
      else from = [(side === "hinge" ? 1 : -1) * outward, 0.14, 0.42];
    }
    const direction = new T.Vector3(...from).normalize();
    const spread = Math.tan((VIEW * Math.PI) / 360);
    const distance = Math.max(tall / 2 / spread, wide / 2 / (spread * this.camera.aspect));
    const to = { target: new T.Vector3(...target), position: new T.Vector3(...target).addScaledVector(direction, distance) };
    if (now || still.matches) {
      this.flight = null;
      this.controls.target.copy(to.target);
      this.camera.position.copy(to.position);
      this.controls.update();
      return this.draw();
    }
    this.flight = { ...to, target0: this.controls.target.clone(), position0: this.camera.position.clone(), start: performance.now() };
    this.draw();
  }

  /** Arrows and labels over the picture: {from, to, text, key, strong} or {at, text, key}. */
  setMarks(marks) {
    this.marks = marks;
    this.draw();
  }

  draw() {
    if (this.pending || this.gone) return;
    this.pending = true;
    requestAnimationFrame(() => {
      this.pending = false;
      if (this.gone || !this.size) return;
      if (this.flight) {
        const f = this.flight, t = Math.min(1, (performance.now() - f.start) / 420), ease = 1 - (1 - t) ** 3;
        this.controls.target.lerpVectors(f.target0, f.target, ease);
        this.camera.position.lerpVectors(f.position0, f.position, ease);
        if (t === 1) this.flight = null;
        this.controls.update();
        this.draw();
      }
      this.sun.position.copy(this.camera.position).add(new T.Vector3(-0.35, 0.55, 0.1).multiplyScalar(this.camera.position.distanceTo(this.controls.target)));
      this.sun.target = this.body;
      this.renderer.render(this.scene, this.camera);
      this.drawMarks();
    });
  }

  screen(point) {
    const v = new T.Vector3(...point).project(this.camera);
    return [((v.x + 1) / 2) * this.size[0], ((1 - v.y) / 2) * this.size[1], v.z];
  }

  drawMarks() {
    this.overlay?.(this.marks.map((m) => (m.from ? { ...m, p: this.screen(m.from), q: this.screen(m.to) } : { ...m, p: this.screen(m.at) })));
  }
}
