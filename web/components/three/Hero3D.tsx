"use client";

import { Canvas, useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { ScatterPoint } from "@/lib/api";
import { useOnScreen } from "@/lib/use3d";
import FundStars, { layoutStars } from "./FundStars";

/** Hero scene: every fund as a star, placed by its real 3-year volatility, CAGR and max drawdown. */
export default function Hero3D({ points, onCategory }: { points: ScatterPoint[]; onCategory?: (c: string | null, n: number) => void }) {
  const wrap = useRef<HTMLDivElement>(null);
  const visible = useOnScreen(wrap);
  const { stars } = useMemo(() => layoutStars(points), [points]);
  const cats = useMemo(() => [...new Set(stars.map((s) => s.p.category))].sort(), [stars]);
  const [i, setI] = useState(-1);

  // walk through the categories, lighting one constellation at a time
  useEffect(() => {
    if (!cats.length) return;
    const t = setInterval(() => setI((x) => (x + 1) % cats.length), 3800);
    const first = setTimeout(() => setI(0), 1600);
    return () => { clearInterval(t); clearTimeout(first); };
  }, [cats]);
  const cat = i >= 0 ? cats[i] : null;
  useEffect(() => {
    onCategory?.(cat, cat ? stars.filter((s) => s.p.category === cat).length : 0);
  }, [cat, stars, onCategory]);

  return (
    <div ref={wrap} className="hero-3d" aria-hidden="true">
      <Canvas camera={{ position: [0, 0.4, 8.6], fov: 42 }} dpr={[1, 1.75]} frameloop={visible ? "always" : "never"}
        eventSource={typeof document !== "undefined" ? document.body : undefined} eventPrefix="client"
        gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}>
        <Scene stars={stars} highlight={cat} />
      </Canvas>
    </div>
  );
}

function Scene({ stars, highlight }: { stars: ReturnType<typeof layoutStars>["stars"]; highlight: string | null }) {
  const group = useRef<THREE.Group>(null);
  const rings = useRef<THREE.Group>(null);
  const t0 = useRef(0);
  useFrame((state, dt) => {
    t0.current += dt;
    const g = group.current!;
    // a slow turn plus a gentle tilt toward the pointer
    g.rotation.y += dt * 0.07;
    g.rotation.x += ((-state.pointer.y * 0.18) - g.rotation.x) * 0.04;
    state.camera.position.x += (state.pointer.x * 0.9 - state.camera.position.x) * 0.03;
    state.camera.lookAt(0, 0, 0);
    // intro: the cloud drifts in from far away
    const k = Math.min(1, t0.current / 2.4);
    const s = 0.6 + 0.4 * (1 - Math.pow(1 - k, 3));
    g.scale.setScalar(s);
    if (rings.current) rings.current.rotation.z += dt * 0.02;
  });
  return (
    <>
      <group ref={rings} rotation={[Math.PI / 2.3, 0, 0]}>
        {[5.2, 6.4].map((r, i) => (
          <mesh key={r}>
            <torusGeometry args={[r, 0.004, 8, 200]} />
            <meshBasicMaterial color="#ede6d6" transparent opacity={0.07 - i * 0.025} />
          </mesh>
        ))}
      </group>
      <group ref={group} position={[2.5, 0.1, 0]}>
        <FundStars stars={stars} highlight={highlight} />
      </group>
    </>
  );
}
