import { Vector3 } from "./three.js";

const TURN = 0.009; // radians per pixel
const STEEPEST = Math.PI / 2 - 0.02;
const CLOSEST = 60;
const NOTCH = 0.0016; // zoom per wheel unit, one notch is about 120
/** Seconds the view takes to cover most of the way to where the hand put it, or where a button sends it. */
const FOLLOW = 0.045, FLY = 0.11;

const clamp = (v, low, high) => Math.min(high, Math.max(low, v));

/**
 * Turns, moves and zooms the view around the spot under the pointer.
 *
 * Input only changes `goal`. `step` eases the camera towards it by elapsed time, so the
 * movement takes equally long on a slow computer, with fewer frames.
 */
export class Controls {
  constructor(camera, element, { changed, started, reset }) {
    Object.assign(this, { camera, element, changed, started });
    this.view = { target: new Vector3(), yaw: 0, pitch: 0, distance: 1000 };
    this.goal = { target: new Vector3(), yaw: 0, pitch: 0, distance: 1000 };
    this.half = new Vector3(1, 1, 1);
    this.farthest = 30000;
    this.pace = FOLLOW;
    this.pointers = new Map();
    element.style.touchAction = "none";
    element.style.cursor = "grab";
    element.addEventListener("pointerdown", (e) => this.press(e));
    element.addEventListener("pointermove", (e) => this.move(e));
    for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) element.addEventListener(end, (e) => this.release(e));
    element.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
    element.addEventListener("dblclick", reset);
    element.addEventListener("contextmenu", (e) => e.preventDefault());
    // The middle button would start Chromium's own scrolling.
    element.addEventListener("mousedown", (e) => e.button === 1 && e.preventDefault());
  }

  /** The door is a box around the origin. */
  setBounds(width, height, thickness) {
    this.half.set(width / 2, height / 2, thickness / 2);
  }

  /** Look at `target` from `direction`, at once or in one smooth move. */
  go(target, direction, distance, now) {
    const { goal, view } = this;
    goal.target.copy(target);
    goal.pitch = Math.asin(direction.y);
    const yaw = Math.atan2(direction.x, direction.z);
    goal.yaw = view.yaw + Math.atan2(Math.sin(yaw - view.yaw), Math.cos(yaw - view.yaw));
    goal.distance = distance;
    this.pace = FLY;
    if (now) this.settle();
    this.changed();
  }

  settle() {
    const { view, goal } = this;
    view.target.copy(goal.target);
    Object.assign(view, { yaw: goal.yaw, pitch: goal.pitch, distance: goal.distance });
    this.apply();
  }

  /** Advance by `seconds`. False once the view has arrived. */
  step(seconds) {
    const { view, goal } = this;
    const near = goal.distance * 2e-4;
    const left = Math.max(
      view.target.distanceTo(goal.target) / near, Math.abs(view.distance - goal.distance) / near,
      Math.abs(view.yaw - goal.yaw) / 2e-4, Math.abs(view.pitch - goal.pitch) / 2e-4,
    );
    if (left < 1) {
      this.settle();
      return false;
    }
    const share = 1 - Math.exp(-seconds / this.pace);
    view.target.lerp(goal.target, share);
    for (const key of ["yaw", "pitch", "distance"]) view[key] += (goal[key] - view[key]) * share;
    this.apply();
    return true;
  }

  apply() {
    const { target, distance } = this.view;
    this.camera.position.copy(target).addScaledVector(this.axes(this.view).back, distance);
    this.camera.lookAt(target);
    this.camera.updateMatrixWorld();
  }

  axes({ yaw, pitch }) {
    const [s, c, t, d] = [Math.sin(yaw), Math.cos(yaw), Math.sin(pitch), Math.cos(pitch)];
    return { right: new Vector3(c, 0, -s), up: new Vector3(-s * t, d, -c * t), back: new Vector3(s * d, t, c * d) };
  }

  /** Millimetres one pixel covers at a distance of 1. */
  get pixel() {
    return (2 * Math.tan((this.camera.fov * Math.PI) / 360)) / this.element.clientHeight;
  }

  /** Where a ray enters and leaves the door, as lengths along it. */
  through(from, along) {
    let enter = -Infinity, leave = Infinity;
    for (const k of ["x", "y", "z"]) {
      const a = (-this.half[k] - from[k]) / along[k], b = (this.half[k] - from[k]) / along[k];
      if (Number.isNaN(a) || Number.isNaN(b)) continue;
      enter = Math.max(enter, Math.min(a, b));
      leave = Math.min(leave, Math.max(a, b));
    }
    return leave > Math.max(enter, 0) ? [enter, leave] : null;
  }

  /** The spot under a pixel of the goal view: on the door, or beside it at the same distance. */
  spot(x, y) {
    const { target, distance } = this.goal, { right, up, back } = this.axes(this.goal);
    const box = this.element.getBoundingClientRect();
    const camera = target.clone().addScaledVector(back, distance);
    const along = back.clone().negate()
      .addScaledVector(right, (x - box.left - box.width / 2) * this.pixel)
      .addScaledVector(up, (box.top + box.height / 2 - y) * this.pixel);
    const hit = this.through(camera, along);
    const depth = hit && hit[0] > 0 ? hit[0] : distance;
    return { point: camera.addScaledVector(along, depth), depth, hit: !!hit };
  }

  begin() {
    this.pace = FOLLOW;
    this.started();
  }

  press(event) {
    if (event.pointerType === "mouse" && this.pointers.size) return;
    this.element.setPointerCapture(event.pointerId);
    this.pointers.set(event.pointerId, [event.clientX, event.clientY]);
    this.panning = event.button !== 0 || event.shiftKey || event.ctrlKey;
    this.element.style.cursor = this.panning ? "move" : "grabbing";
    this.grab();
  }

  /** Fingers move the view around their middle. */
  middle() {
    const all = [...this.pointers.values()];
    const x = all.reduce((sum, p) => sum + p[0], 0) / all.length, y = all.reduce((sum, p) => sum + p[1], 0) / all.length;
    return { x, y, spread: all.length > 1 ? Math.hypot(all[0][0] - all[1][0], all[0][1] - all[1][1]) : 0 };
  }

  grab() {
    this.last = this.middle();
    const { point, depth, hit } = this.spot(this.last.x, this.last.y);
    this.depth = depth;
    this.pivot = hit ? point : this.goal.target.clone().clamp(this.half.clone().negate(), this.half);
  }

  move(event) {
    if (!this.pointers.has(event.pointerId)) return;
    this.pointers.set(event.pointerId, [event.clientX, event.clientY]);
    const now = this.middle(), x = now.x - this.last.x, y = now.y - this.last.y;
    if (!x && !y && now.spread === this.last.spread) return;
    this.begin();
    if (this.panning || this.pointers.size > 1) this.pan(x, y);
    else this.turn(x, y);
    if (now.spread && this.last.spread) this.zoom(now.x, now.y, this.last.spread / now.spread);
    this.last = now;
    this.changed();
  }

  release(event) {
    if (!this.pointers.delete(event.pointerId)) return;
    if (this.pointers.size) this.grab();
    else this.element.style.cursor = "grab";
  }

  turn(x, y) {
    const { goal, pivot } = this;
    const arm = goal.target.clone().sub(pivot), before = this.axes(goal);
    goal.yaw -= x * TURN;
    goal.pitch = clamp(goal.pitch + y * TURN, -STEEPEST, STEEPEST);
    const after = this.axes(goal);
    goal.target.copy(pivot);
    for (const k of ["right", "up", "back"]) goal.target.addScaledVector(after[k], arm.dot(before[k]));
    // Turning around a near spot can swing the camera into the wood. Back out of it.
    const camera = goal.target.clone().addScaledVector(after.back, goal.distance);
    const inside = this.through(camera, after.back);
    if (inside && inside[0] < 0) goal.distance += inside[1] + CLOSEST;
  }

  pan(x, y) {
    const { goal } = this, { right, up } = this.axes(goal), scale = this.pixel * this.depth;
    goal.target.addScaledVector(right, -x * scale).addScaledVector(up, y * scale);
    this.keep();
  }

  wheel(event) {
    event.preventDefault();
    const unit = [1, 40, 400][event.deltaMode];
    this.begin();
    this.zoom(event.clientX, event.clientY, Math.exp(clamp(event.deltaY * unit, -360, 360) * NOTCH));
    if (this.pointers.size) this.grab();
    this.changed();
  }

  /** Scale the distance to the spot under the pointer, so the spot stays there. */
  zoom(x, y, scale) {
    const { goal } = this, { point, depth } = this.spot(x, y);
    const share = clamp(scale, Math.min(1, CLOSEST / depth), Math.max(1, this.farthest / goal.distance));
    goal.target.sub(point).multiplyScalar(share).add(point);
    goal.distance *= share;
    this.keep();
  }

  /** The middle of the view stays on the door, so the door cannot get lost. */
  keep() {
    const { goal } = this, { back } = this.axes(goal);
    const hit = this.through(goal.target.clone().addScaledVector(back, goal.distance), back.clone().negate());
    if (hit) return;
    const inside = goal.target.clone().clamp(this.half.clone().negate(), this.half);
    goal.target.copy(inside);
  }
}
