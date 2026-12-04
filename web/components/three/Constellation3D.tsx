"use client";

import { OrbitControls } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { useRouter } from "next/navigation";
import { useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { ScatterPoint } from "@/lib/api";
import { num, pct, shortAmc, shortName } from "@/lib/format";
import FundStars, { layoutStars, SPACE, type Star } from "./FundStars";
import TextSprite from "./TextSprite";

type Props = { points: ScatterPoint[]; highlightCategory: string | null; focusCode: number | null; height?: number };

/** Interactive 3D star map: x = volatility, y = CAGR, z = max drawdown. Drag to orbit, scroll to zoom. */
export default function Constellation3D({ points, highlightCategory, focusCode, height = 620 }: Props) {
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  const { stars, domain } = useMemo(() => layoutStars(points), [points]);
  const [hover, setHover] = useState<{ s: Star; x: number; y: number } | null>(null);
  const [spin, setSpin] = useState(true);

  return (
    <div className="chart c3d" ref={box} style={{ height }} onPointerDown={() => setSpin(false)}>
      <Canvas camera={{ position: [6.5, 3.2, 8.5], fov: 40 }} dpr={[1, 1.75]}
        onPointerMissed={() => setHover(null)} gl={{ antialias: true, alpha: true }}>
        <OrbitControls enablePan={false} minDistance={5} maxDistance={18} autoRotate={spin && !hover} autoRotateSpeed={0.45}
          enableDamping dampingFactor={0.08} />
        <Axes domain={domain} />
        <FundStars stars={stars} highlight={highlightCategory} focusCode={focusCode} hoverCode={hover?.s.p.scheme_code}
          onHover={(s, e) => {
            const r = box.current?.getBoundingClientRect();
            setHover(s && e && r ? { s, x: e.clientX - r.left, y: e.clientY - r.top } : null);
            document.body.style.cursor = s ? "pointer" : "";
          }}
          onPick={(s) => { document.body.style.cursor = ""; router.push(`/funds/${s.p.scheme_code}`); }} />
        {stars.filter((s) => s.p.scheme_code === focusCode).map((s) => (
          <TextSprite key={s.p.scheme_code} text={shortName(s.p.scheme_name)} position={[s.pos.x, s.pos.y + 0.35, s.pos.z]}
            color="#0b0d14" bg="#c8f05a" height={0.26} />
        ))}
      </Canvas>
      {hover && (
        <div className="tooltip" style={{ left: Math.min(hover.x + 18, (box.current?.clientWidth ?? 800) - 260), top: Math.max(0, hover.y - 70), width: 250 }}>
          <div style={{ fontSize: 13.5, marginBottom: 2 }}>{shortName(hover.s.p.scheme_name)}</div>
          <div className="t-head">{shortAmc(hover.s.p.amc)} · {hover.s.p.category}</div>
          <div className="t-row"><span>CAGR</span><span>{pct(hover.s.p.cagr)}</span></div>
          <div className="t-row"><span>Volatility</span><span>{pct(hover.s.p.volatility)}</span></div>
          <div className="t-row"><span>Max drawdown</span><span>{pct(hover.s.p.max_drawdown)}</span></div>
          <div className="t-row"><span>Sharpe</span><span>{num(hover.s.p.sharpe)}</span></div>
          <div className="t-head" style={{ marginTop: 8, marginBottom: 0 }}>click to open the fund →</div>
        </div>
      )}
      <div className="c3d-hint mono">drag to orbit · scroll to zoom · {spin ? "auto-rotating" : <button onClick={() => setSpin(true)}>resume rotation</button>}</div>
    </div>
  );
}

/** Box frame with three labelled axes and real tick values at each end. */
function Axes({ domain }: { domain: Record<"x" | "y" | "z", [number, number]> }) {
  const { x, y, z } = SPACE;
  const frame = useMemo(() => {
    const b = new THREE.BoxGeometry(x * 2, y * 2, z * 2);
    return new THREE.LineSegments(new THREE.EdgesGeometry(b), new THREE.LineBasicMaterial({ color: "#ede6d6", transparent: true, opacity: 0.08 }));
  }, [x, y, z]);
  const axis = (from: [number, number, number], to: [number, number, number]) => {
    const g = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...from), new THREE.Vector3(...to)]);
    return new THREE.Line(g, new THREE.LineBasicMaterial({ color: "#c8f05a", transparent: true, opacity: 0.45 }));
  };
  const axes = useMemo(() => [
    axis([-x, -y, z], [x, -y, z]),
    axis([-x, -y, z], [-x, y, z]),
    axis([-x, -y, -z], [-x, -y, z]),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  ], [x, y, z]);
  const grid = useMemo(() => {
    const g = new THREE.GridHelper(x * 2, 12, "#ede6d6", "#ede6d6");
    (g.material as THREE.Material).transparent = true;
    (g.material as THREE.Material).opacity = 0.05;
    g.scale.set(1, 1, z / x);
    g.position.y = -y;
    return g;
  }, [x, y, z]);
  const L = (pos: [number, number, number], text: string, strong = false) => (
    <TextSprite key={text + pos.join()} position={pos} text={text} color={strong ? "#b9b3a5" : "#7d796f"} height={strong ? 0.22 : 0.19} />
  );
  return (
    <group>
      <primitive object={frame} />
      <primitive object={grid} />
      {axes.map((a, i) => <primitive key={i} object={a} />)}
      {L([0, -y - 0.5, z + 0.3], "volatility (risk) →", true)}
      {L([-x + 0.25, -y - 0.32, z + 0.3], pct(domain.x[0], 0))}
      {L([x, -y - 0.32, z + 0.3], pct(domain.x[1], 0))}
      {L([-x - 0.9, 0, z], "CAGR ↑", true)}
      {L([-x - 0.5, -y + 0.15, z], pct(domain.y[0], 0))}
      {L([-x - 0.5, y, z], pct(domain.y[1], 0))}
      {L([-x - 1.0, -y - 0.1, 0], "max drawdown", true)}
      {L([-x - 0.55, -y - 0.1, -z], pct(domain.z[0], 0))}
      {L([-x - 0.55, -y - 0.1, z - 0.45], pct(domain.z[1], 0))}
    </group>
  );
}
