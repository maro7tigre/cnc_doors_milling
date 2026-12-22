/**
 * Removes wood along the moves that the interpreter read back from the G-code.
 *
 * Each cut area is a height field: a grid over the surface holding how deep the tool has been.
 * What you see is therefore the program's own result, not a drawing of the intent.
 */

/** Rapids and air moves play faster than cutting. */
const RAPID = 8;

export function track(data) {
  const pieces = [];
  let time = 0;
  data.moves.forEach((move, index) => {
    const op = data.operations[move.op];
    if (!op) return;
    const p = move.p;
    for (let i = 3; i < p.length; i += 3) {
      const length = Math.hypot(p[i] - p[i - 3], p[i + 1] - p[i - 2], p[i + 2] - p[i - 1]);
      if (length < 1e-6) continue;
      const span = length / (move.rapid ? RAPID : 1);
      pieces.push({ index, op: move.op, line: move.line, rapid: move.rapid, side: op.side, r: op.diameter / 2, from: time, to: time + span, a: p[i - 3], b: p[i - 2], d: p[i - 1], a1: p[i], b1: p[i + 1], d1: p[i + 2] });
      time += span;
    }
  });
  return { pieces, total: time };
}

export function patches(data, door) {
  const boxes = [];
  data.operations.forEach((op, index) => {
    let box = op.bounds;
    if (!box) {
      box = [Infinity, -Infinity, Infinity, -Infinity];
      for (const move of data.moves) {
        if (move.op !== index || move.rapid) continue;
        for (let i = 0; i < move.p.length; i += 3) {
          if (move.p[i + 2] <= 0) continue;
          const r = op.diameter / 2;
          box = [Math.min(box[0], move.p[i] - r), Math.max(box[1], move.p[i] + r), Math.min(box[2], move.p[i + 1] - r), Math.max(box[3], move.p[i + 1] + r)];
        }
      }
      if (!Number.isFinite(box[0])) return;
    }
    const across = op.side === "face" ? door.width : door.thickness;
    const grown = [box[0] - 6, box[1] + 6, box[2] - 6, box[3] + 6];
    const range = op.side === "face" ? grown : [grown[0], grown[1], 0, across];
    const clipped = [Math.max(0, range[0]), Math.min(door.height, range[1]), Math.max(0, range[2]), Math.min(across, range[3])];
    if (clipped[1] - clipped[0] < 1 || clipped[3] - clipped[2] < 1) return;
    boxes.push({ side: op.side, box: clipped });
  });
  // Areas that touch become one, so no wood is drawn twice.
  for (let i = 0; i < boxes.length; i++)
    for (let j = i + 1; j < boxes.length; j++) {
      const p = boxes[i], q = boxes[j];
      if (p.side !== q.side || p.box[0] > q.box[1] || q.box[0] > p.box[1] || p.box[2] > q.box[3] || q.box[2] > p.box[3]) continue;
      p.box = [Math.min(p.box[0], q.box[0]), Math.max(p.box[1], q.box[1]), Math.min(p.box[2], q.box[2]), Math.max(p.box[3], q.box[3])];
      boxes.splice(j, 1);
      i = -1;
      break;
    }
  return boxes.map(({ side, box }) => new Patch(side, box, side === "face" ? door.thickness : door.width));
}

const LAP = 0.04;

export class Patch {
  constructor(side, [a0, a1, b0, b1], limit) {
    Object.assign(this, { side, a0, a1, b0, b1, limit });
    const cell = Math.max(0.4, Math.sqrt(((a1 - a0) * (b1 - b0)) / 90000));
    this.na = Math.max(2, Math.round((a1 - a0) / cell));
    this.nb = Math.max(2, Math.round((b1 - b0) / cell));
    this.ca = (a1 - a0) / this.na;
    this.cb = (b1 - b0) / this.nb;
    this.depth = new Float32Array(this.na * this.nb);
    this.dirty = true;
  }

  reset() {
    this.depth.fill(0);
    this.dirty = true;
  }

  stamp(a, b, d, r) {
    const { na, nb, ca, cb, depth } = this;
    const j0 = Math.max(0, Math.ceil((b - r - this.b0) / cb - 0.5));
    const j1 = Math.min(nb - 1, Math.floor((b + r - this.b0) / cb - 0.5));
    for (let j = j0; j <= j1; j++) {
      const y = this.b0 + (j + 0.5) * cb - b;
      const half = Math.sqrt(Math.max(0, r * r - y * y));
      const i0 = Math.max(0, Math.ceil((a - half - this.a0) / ca - 0.5));
      const i1 = Math.min(na - 1, Math.floor((a + half - this.a0) / ca - 0.5));
      for (let k = j * na + i0, end = j * na + i1; k <= end; k++) if (depth[k] < d) depth[k] = d;
    }
  }

  cut(piece, share0, share1) {
    const { a, b, d, a1, b1, d1, r } = piece;
    if (Math.max(d, d1) <= 0) return;
    if (Math.max(a, a1) + r < this.a0 || Math.min(a, a1) - r > this.a1) return;
    if (Math.max(b, b1) + r < this.b0 || Math.min(b, b1) - r > this.b1) return;
    this.dirty = true;
    const flat = Math.hypot(a1 - a, b1 - b) * (share1 - share0);
    const steps = Math.max(1, Math.ceil(flat / Math.max(this.ca, this.cb)));
    for (let i = flat < 1e-6 ? steps : 0; i <= steps; i++) {
      const t = share0 + ((share1 - share0) * i) / steps;
      const depth = d + (d1 - d) * t;
      if (depth > 0) this.stamp(a + (a1 - a) * t, b + (b1 - b) * t, depth, r);
    }
  }

  at(i, j) {
    if (i < 0 || j < 0 || i >= this.na || j >= this.nb) return -1;
    return Math.min(this.depth[j * this.na + i], this.limit);
  }

  /** Direction towards deeper cells, averaged, so curved walls shade as curves. */
  slope(i, j) {
    let x = 0, y = 0;
    for (let q = -4; q <= 4; q++)
      for (let p = -4; p <= 4; p++) {
        const v = this.at(i + p, j + q);
        if (v < 0 || p * p + q * q > 18) continue;
        x += v * p;
        y += v * q;
      }
    const l = Math.hypot(x, y);
    return l ? [x / l, y / l] : null;
  }

  /**
   * Calls `skin` for untouched surface and `cut` for carved surfaces.
   * Corners are (a, b, d) triples and normals are directions in the same frame.
   */
  mesh(skin, cut) {
    const { na, nb, ca, cb, a0, b0, limit } = this;
    for (let j = 0; j < nb; j++) {
      const y0 = b0 + j * cb, y1 = y0 + cb;
      for (let i = 0; i < na; ) {
        const d = this.at(i, j);
        let end = i + 1;
        while (end < na && Math.abs(this.at(end, j) - d) < 0.01) end++;
        if (d < limit - 0.01) {
          // Neighbours overlap by a hair, or rounding leaves pinholes between long and short quads.
          const x0 = a0 + i * ca - LAP, x1 = a0 + end * ca + LAP, top = y0 - LAP, low = y1 + LAP;
          (d < 0.005 ? skin : cut)([x0, top, d], [x1, top, d], [x1, low, d], [x0, low, d], [0, 0, -1]);
        }
        i = end;
      }
    }
    const wall = (d, other, i, j, p, q, axis) => {
      const n = this.slope(i, j) || axis;
      const facing = n[0] * axis[0] + n[1] * axis[1] > 0.2 ? n : axis;
      cut([...p, d], [...q, d], [...q, other], [...p, other], [facing[0], facing[1], 0]);
    };
    for (let j = 0; j < nb; j++)
      for (let i = 0; i < na; i++) {
        const d = this.at(i, j);
        const x = a0 + (i + 1) * ca, y = b0 + (j + 1) * cb;
        const right = this.at(i + 1, j), below = this.at(i, j + 1);
        if (right >= 0 && Math.abs(right - d) > 0.01)
          wall(Math.min(d, right), Math.max(d, right), i, j, [x, y - cb], [x, y], [right > d ? 1 : -1, 0]);
        if (below >= 0 && Math.abs(below - d) > 0.01)
          wall(Math.min(d, below), Math.max(d, below), i, j, [x - ca, y], [x, y], [0, below > d ? 1 : -1]);
      }
  }

  /** Depth along the border shared with the front (j = 0) or back face, as (a, depth) corners. */
  profile(row) {
    const points = [];
    for (let i = 0; i < this.na; i++) {
      const d = this.at(i, row);
      if (!points.length || Math.abs(points.at(-1)[1] - d) > 0.01) {
        if (points.length) points.push([this.a0 + i * this.ca, points.at(-1)[1]]);
        points.push([this.a0 + i * this.ca, d]);
      }
    }
    points.push([this.a1, points.at(-1)[1]]);
    return points;
  }
}
