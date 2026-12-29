import { DoorScene } from "./scene.js";

/** Time one move takes while playing. Matches the step of the Qt player. */
const STEP = 160;

let scene, ends = [], frame;

/** Position in the cut after each program move. Moves away from the wood add nothing. */
function timeline(data, track) {
  const after = new Float64Array(data.count + 1);
  for (const piece of track.pieces) after[piece.move + 1] = piece.to;
  for (let i = 1; i <= data.count; i++) after[i] = Math.max(after[i], after[i - 1]);
  return after;
}

window.door = {
  load(data, moves) {
    cancelAnimationFrame(frame);
    document.body.classList.toggle("empty", !data);
    if (!data) return;
    scene.time = Infinity;
    scene.moves = null;
    scene.setData(data, data.door);
    ends = timeline(data, scene.track);
    this.seek(moves, false);
    this.fresh = true;
  },

  /** Show the wood after `moves` program moves. */
  seek(moves, playing) {
    cancelAnimationFrame(frame);
    if (!scene.data) return;
    const last = moves >= ends.length - 1;
    scene.moves = last ? null : moves;
    const to = last ? Infinity : ends[moves];
    const from = scene.shown ?? 0, goal = Math.min(to, scene.track.total);
    if (!playing || goal <= from) return scene.setTime(to);
    const start = performance.now();
    const step = (now) => {
      const t = (now - start) / STEP;
      if (t >= 1) return scene.setTime(to);
      scene.setTime(from + (goal - from) * Math.max(0, t));
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
  },

  pick: (indices) => scene.data && scene.pick(indices),
  look(name) {
    // Reloading after an edit must not take back a view the user turned.
    if (!scene.data || (name === scene.focus && scene.touched && this.fresh)) return (this.fresh = false);
    this.fresh = false;
    scene.look(name);
  },
  showPath: (visible) => scene.setPath(visible),
};

try {
  scene = new DoorScene(document.getElementById("scene"));
  document.title = "ready";
} catch {
  document.title = "no-webgl";
}
