export { h, html, render, useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback } from "../vendor/preact.js";

export async function api(action, data = {}) {
  let response;
  try {
    response = await fetch("/api/" + action, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Door-Wizard": "1" },
      body: JSON.stringify(data),
    });
  } catch {
    throw new Error("The app's window lost its server. Start CNC Door Wizard again");
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

export const newId = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(5)), (b) => b.toString(16).padStart(2, "0")).join("");

/** Shortest text for a length. */
export const mm = (value, digits = 2) => {
  const text = (+value).toFixed(digits);
  return (text.includes(".") ? text.replace(/\.?0+$/, "") : text).replace(/^-0$/, "0");
};

export const clamp = (v, low, high) => Math.max(low, Math.min(high, v));

/**
 * Reads a number or simple arithmetic such as "235/2 + 10". Accepts a decimal comma.
 * A small parser instead of eval, so pasted text can never run.
 */
export function calculate(text) {
  const source = String(text).replace(/,/g, ".").replace(/\s*mm\s*$/i, "").replace(/\s+/g, "");
  let i = 0;
  const factor = () => {
    if (source[i] === "-") return i++, -factor();
    if (source[i] === "+") return i++, factor();
    if (source[i] === "(") {
      i++;
      const value = sum();
      if (source[i++] !== ")") throw new Error();
      return value;
    }
    const match = /^(\d+\.?\d*|\.\d+)/.exec(source.slice(i));
    if (!match) throw new Error();
    i += match[0].length;
    return +match[0];
  };
  const product = () => {
    let value = factor();
    while (source[i] === "*" || source[i] === "/") value = source[i++] === "*" ? value * factor() : value / factor();
    return value;
  };
  const sum = () => {
    let value = product();
    while (source[i] === "+" || source[i] === "-") value = source[i++] === "+" ? value + product() : value - product();
    return value;
  };
  try {
    const value = sum();
    return i === source.length && Number.isFinite(value) ? Math.round(value * 1000) / 1000 : null;
  } catch {
    return null;
  }
}

export function readFile(file, as = "text") {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(as === "text" ? reader.result : reader.result.split(",")[1] || "");
    reader.onerror = () => reject(new Error("The file could not be read"));
    as === "text" ? reader.readAsText(file) : reader.readAsDataURL(file);
  });
}

export function duration(minutes) {
  if (!minutes) return "0 min";
  if (minutes < 60) return `${minutes < 10 ? mm(minutes, 1) : Math.round(minutes)} min`;
  return `${Math.floor(minutes / 60)} h ${String(Math.round(minutes % 60)).padStart(2, "0")}`;
}

export const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
