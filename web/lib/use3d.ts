"use client";

import { useEffect, useState } from "react";

/**
 * Decides whether to render WebGL scenes. Falls back to the 2D charts when WebGL is missing,
 * the user prefers reduced motion or reduced data, or the device looks low-end.
 * Returns null until it has checked (first client render), so pages can avoid a flash.
 */
export function use3D(): boolean | null {
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => {
    setOk(check());
  }, []);
  return ok;
}

function check(): boolean {
  try {
    if (new URLSearchParams(location.search).has("no3d")) return false;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
    const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
    if (nav.connection?.saveData) return false;
    if ((nav.hardwareConcurrency ?? 8) < 4) return false;
    if (nav.deviceMemory !== undefined && nav.deviceMemory < 4) return false;
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") || c.getContext("webgl");
    if (!gl) return false;
    (gl as WebGLRenderingContext).getExtension("WEBGL_lose_context")?.loseContext();
    return true;
  } catch {
    return false;
  }
}

/** True while the element is on screen, so off-screen scenes can stop rendering. */
export function useOnScreen<T extends Element>(ref: React.RefObject<T | null>) {
  const [on, setOn] = useState(true);
  useEffect(() => {
    if (!ref.current) return;
    const io = new IntersectionObserver(([e]) => setOn(e.isIntersecting), { rootMargin: "100px" });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [ref]);
  return on;
}
