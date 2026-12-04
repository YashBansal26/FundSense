"use client";

import { useMemo } from "react";
import * as THREE from "three";
import type { ScatterPoint } from "@/lib/api";

export const SPACE = { x: 4.2, y: 2.6, z: 2.4 };

export type Star = { p: ScatterPoint; pos: THREE.Vector3; size: number };

/**
 * Real metrics to 3D positions: x = annualised volatility, y = CAGR,
 * z = max drawdown (shallower drawdowns come forward). Size follows the Sharpe ratio.
 */
export function layoutStars(points: ScatterPoint[]): { stars: Star[]; domain: Record<"x" | "y" | "z", [number, number]> } {
  const valid = points.filter((p) => p.cagr != null && p.volatility != null && p.max_drawdown != null);
  const ext = (f: (p: ScatterPoint) => number): [number, number] => {
    const xs = valid.map(f);
    const lo = Math.min(...xs), hi = Math.max(...xs);
    const pad = (hi - lo) * 0.05 || 0.01;
    return [lo - pad, hi + pad];
  };
  const domain = { x: ext((p) => p.volatility!), y: ext((p) => p.cagr!), z: ext((p) => p.max_drawdown!) };
  const map = (v: number, [lo, hi]: [number, number], half: number) => ((v - lo) / (hi - lo) - 0.5) * 2 * half;
  const stars = valid.map((p) => ({
    p,
    pos: new THREE.Vector3(map(p.volatility!, domain.x, SPACE.x), map(p.cagr!, domain.y, SPACE.y), map(p.max_drawdown!, domain.z, SPACE.z)),
    size: 0.035 + 0.075 * Math.min(1, Math.max(0, (p.sharpe ?? 0) / 1.1)),
  }));
  return { stars, domain };
}

/** Soft round glow, drawn once into a canvas texture. */
export function useHaloTexture() {
  return useMemo(() => {
    const c = document.createElement("canvas");
    c.width = c.height = 128;
    const g = c.getContext("2d")!;
    const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    grd.addColorStop(0, "rgba(255,255,255,1)");
    grd.addColorStop(0.18, "rgba(255,255,255,0.55)");
    grd.addColorStop(0.45, "rgba(255,255,255,0.12)");
    grd.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = grd;
    g.fillRect(0, 0, 128, 128);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    return t;
  }, []);
}

const PAPER = new THREE.Color("#ede6d6");
const DIM = new THREE.Color("#5d5b55");
const LIME = new THREE.Color("#c8f05a");

type Props = {
  stars: Star[];
  highlight: string | null;
  focusCode?: number | null;
  hoverCode?: number | null;
  onHover?: (s: Star | null, e?: { clientX: number; clientY: number }) => void;
  onPick?: (s: Star) => void;
};

/** One sphere and halo per fund, plus faint lines joining funds of the highlighted category. */
export default function FundStars({ stars, highlight, focusCode, hoverCode, onHover, onPick }: Props) {
  const halo = useHaloTexture();
  const lines = useMemo(() => {
    if (!highlight) return null;
    const pts = stars.filter((s) => s.p.category === highlight).sort((a, b) => a.p.volatility! - b.p.volatility!);
    if (pts.length < 2) return null;
    const geo = new THREE.BufferGeometry().setFromPoints(pts.map((s) => s.pos));
    return new THREE.Line(geo, new THREE.LineBasicMaterial({ color: LIME, transparent: true, opacity: 0.35 }));
  }, [stars, highlight]);

  return (
    <group>
      {lines && <primitive object={lines} />}
      {stars.map((s) => {
        const on = !highlight || s.p.category === highlight;
        const lit = (highlight && on) || s.p.scheme_code === focusCode || s.p.scheme_code === hoverCode;
        const color = lit ? LIME : on ? PAPER : DIM;
        return (
          <group key={s.p.scheme_code} position={s.pos}>
            <mesh
              onPointerOver={onHover ? (e) => { e.stopPropagation(); onHover(s, e.nativeEvent); } : undefined}
              onPointerMove={onHover ? (e) => { e.stopPropagation(); onHover(s, e.nativeEvent); } : undefined}
              onPointerOut={onHover ? () => onHover(null) : undefined}
              onClick={onPick ? (e) => { e.stopPropagation(); onPick(s); } : undefined}
            >
              <sphereGeometry args={[s.size * (lit ? 1.25 : 1), 16, 12]} />
              <meshBasicMaterial color={color} transparent opacity={on ? 1 : 0.35} />
            </mesh>
            <sprite scale={s.size * (lit ? 11 : on ? 6 : 3)}>
              <spriteMaterial map={halo} color={color} transparent opacity={lit ? 0.75 : on ? 0.35 : 0.12}
                depthWrite={false} blending={THREE.AdditiveBlending} />
            </sprite>
          </group>
        );
      })}
    </group>
  );
}
