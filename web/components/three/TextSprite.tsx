"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";

/** Text drawn onto a canvas texture and shown as a camera-facing sprite (no DOM overlays). */
export default function TextSprite({ text, position, color = "#7d796f", height = 0.2, bg }: {
  text: string; position: [number, number, number] | THREE.Vector3; color?: string; height?: number; bg?: string;
}) {
  const { tex, aspect } = useMemo(() => {
    const fontPx = 48, pad = bg ? 18 : 4;
    const c = document.createElement("canvas");
    const g = c.getContext("2d")!;
    const font = `${fontPx}px "JetBrains Mono", ui-monospace, monospace`;
    g.font = font;
    const w = Math.ceil(g.measureText(text).width) + pad * 2;
    c.width = w;
    c.height = fontPx + pad * 2;
    if (bg) {
      g.fillStyle = bg;
      g.beginPath();
      g.roundRect(0, 0, c.width, c.height, 14);
      g.fill();
    }
    g.font = font;
    g.fillStyle = color;
    g.textBaseline = "middle";
    g.fillText(text, pad, c.height / 2 + 2);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 4;
    return { tex: t, aspect: c.width / c.height };
  }, [text, color, bg]);
  useEffect(() => () => tex.dispose(), [tex]);
  return (
    <sprite position={position} scale={[height * aspect, height, 1]} renderOrder={10}>
      <spriteMaterial map={tex} transparent depthWrite={false} depthTest={false} />
    </sprite>
  );
}
