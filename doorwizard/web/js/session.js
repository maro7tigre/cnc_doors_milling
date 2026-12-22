import { useEffect, useMemo, useRef, useState, api, newId } from "./lib.js";

export function newDoor(library, like) {
  const first = (kind) => library.find((h) => h.kind === kind)?.id || "";
  return {
    height: 2100, width: 900, thickness: 40, hand: "right", hinge: first("hinge"), hinge_count: 3, hinge_positions: null, hinge_offset: null,
    lock: first("lock"), lock_height: null, lock_offset: null, handle: "", handle_height: null, backset: null, order: [],
    ...like, id: newId(), ref: "", qty: 1, done: false,
  };
}

/** A door nobody has typed anything into yet, so an imported sheet may replace it. */
export function untouched(door, library) {
  const fresh = newDoor(library);
  return ["height", "width", "thickness", "hand", "qty", "ref", "hinge_count", "hinge_positions", "lock_height", "handle_height", "done"].every((k) => door[k] === fresh[k]);
}

export const doorName = (door, index) => door.ref || `Door ${index + 1}`;

const contentOf = (door) => JSON.stringify({ ...door, id: 0, qty: 0, done: 0 });

/** The checked program of one door. Only the newest answer counts, and the old one stays on screen until then. */
export function useProgram(door, library, machine) {
  const [answer, setAnswer] = useState({});
  const request = useRef(0);
  const content = door && contentOf(door);
  useEffect(() => {
    if (!door) return;
    const n = ++request.current;
    const timer = setTimeout(async () => {
      try {
        const data = await api("program", { door });
        if (n === request.current) setAnswer({ id: door.id, data, door, content });
      } catch (e) {
        if (n === request.current) setAnswer((a) => ({ ...a, id: door.id, content, error: e.message }));
      }
    }, answer.id === door.id ? 120 : 0);
    return () => clearTimeout(timer);
  }, [content, door?.id, library, machine]);
  const shown = answer.id === door?.id ? answer : {};
  return { data: shown.data, door: shown.door || door, result: shown.error ? null : shown.data, error: shown.error, busy: answer.content !== content };
}

/** Checks every door in the background, one at a time. Returns a lookup by door. */
export function useChecks(doors, library, machine) {
  const [checks, setChecks] = useState({});
  const stamp = useMemo(() => ({}), [library, machine]);
  useEffect(() => {
    let stop = false;
    (async () => {
      for (const door of doors) {
        const key = contentOf({ ...door, ref: 0 });
        if (checks[key]?.stamp === stamp) continue;
        let check;
        try {
          check = await api("summary", { door });
        } catch (e) {
          check = { errors: 1, first: e.message };
        }
        if (stop) return;
        setChecks((all) => ({ ...all, [key]: { ...check, stamp } }));
      }
    })();
    return () => (stop = true);
  }, [doors, stamp]);
  return (door) => {
    const check = checks[contentOf({ ...door, ref: 0 })];
    return check?.stamp === stamp ? check : null;
  };
}
