import React, { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

type Pt = [number, number];
type Row = { [k: string]: any };

// 3D model of what has been measured on one sheet. Plan positions stay in PDF points (so the model sits exactly on
// the drawing); heights are converted from feet with each measurement's own calibration.
const PALETTE = ["#c8102e", "#1f6fff", "#00a86b", "#ff8a00", "#9b30d9", "#00a3b4", "#d4a000", "#e0004d", "#5a6b7d"];

export default function View3D({ page, meas, marks }: { page: Row; meas: Row[]; marks: Row[] }) {
  const box = useRef<HTMLDivElement>(null);
  const [showCeil, setShowCeil] = useState(true);
  const [showSheet, setShowSheet] = useState(true);
  const [colorBy, setColorBy] = useState<"tag" | "status">("tag");
  const cals: Row[] = page.calibrations || [];
  const fallback = cals.find((c) => !c.region) || cals[0];
  const fppFor = (m: Row) => (cals.find((c) => c.id === m.calibration_id) || fallback)?.ft_per_pt as number | undefined;

  const tags = useMemo(() => [...new Set(meas.map((m) => m.finish_tag || "(no tag)"))].sort(), [meas]);
  const colorOf = (m: Row) => colorBy === "status"
    ? (m.status === "approved" ? "#1d7a3a" : m.status === "suggested" ? "#7b3fc4" : "#1f5fbf")
    : m.color || PALETTE[tags.indexOf(m.finish_tag || "(no tag)") % PALETTE.length];

  // wall height per room (for ceilings)
  const roomHeight = useMemo(() => {
    const out: Record<string, number> = {};
    meas.forEach((m) => { if (m.measure_kind === "wall_area" && m.height_ft && m.room_number) out[m.room_number] = m.height_ft; });
    return out;
  }, [meas]);
  const missing = meas.filter((m) => m.measure_kind === "wall_area" && !m.height_ft && !(m.segments || []).some((s: Row) => s.height_ft)).length;

  useEffect(() => {
    const el = box.current!;
    const W = el.clientWidth, H = el.clientHeight;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
    renderer.setSize(W, H);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#eef0f3");
    const camera = new THREE.PerspectiveCamera(45, W / H, 1, 100000);
    const cx = page.width / 2, cz = page.height / 2;
    camera.position.set(cx - page.width * 0.35, Math.max(page.width, page.height) * 0.55, cz + page.height * 0.9);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(cx, 0, cz);
    controls.maxPolarAngle = Math.PI / 2 - 0.02;
    controls.update();
    scene.add(new THREE.AmbientLight(0xffffff, 0.75));
    const sun = new THREE.DirectionalLight(0xffffff, 0.9);
    sun.position.set(cx - 800, 1500, cz - 600);
    scene.add(sun);
    const disposables: { dispose: () => void }[] = [];
    const add = <T extends THREE.Object3D>(o: T) => { scene.add(o); return o; };
    const mat = (color: string, opacity = 1) => {
      const m = new THREE.MeshLambertMaterial({ color, side: THREE.DoubleSide, transparent: opacity < 1, opacity });
      disposables.push(m); return m;
    };

    // the sheet itself as the floor
    if (showSheet) {
      const tex = new THREE.TextureLoader().load(`/api/pages/${page.id}/render?zoom=1.5`);
      tex.colorSpace = THREE.SRGBColorSpace;
      const g = new THREE.PlaneGeometry(page.width, page.height);
      const floor = add(new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map: tex })));
      floor.rotation.x = -Math.PI / 2;
      floor.position.set(cx, 0, cz);
      disposables.push(g, tex);
    } else {
      const grid = add(new THREE.GridHelper(Math.max(page.width, page.height), 40, 0xbbbbbb, 0xdddddd));
      grid.position.set(cx, 0, cz);
    }
    // plan (x, y) -> world (x, 0, y)
    const flatShape = (pts: Pt[], y: number, color: string, opacity: number) => {
      if (pts.length < 3) return;
      const shape = new THREE.Shape(pts.map((p) => new THREE.Vector2(p[0], p[1])));
      const g = new THREE.ShapeGeometry(shape);
      const m = add(new THREE.Mesh(g, mat(color, opacity)));
      m.rotation.x = Math.PI / 2;
      m.position.y = y;
      disposables.push(g);
    };
    const edge = (pts: THREE.Vector3[], color: string) => {
      const g = new THREE.BufferGeometry().setFromPoints(pts);
      const lm = new THREE.LineBasicMaterial({ color });
      add(new THREE.Line(g, lm));
      disposables.push(g, lm);
    };

    for (const m of meas) {
      const pts = (m.points || []) as Pt[];
      const fpp = fppFor(m);
      if (!pts.length || !fpp) continue;
      const col = colorOf(m);
      const toPt = (ft: number) => ft / fpp;
      if (m.measure_kind === "wall_area" && pts.length >= 2) {
        const closed = m.tool === "polygon";
        const n = closed ? pts.length : pts.length - 1;
        const pos: number[] = [];
        for (let i = 0; i < n; i++) {
          const a = pts[i], b = pts[(i + 1) % pts.length];
          const hft = (m.segments || [])[i]?.height_ft ?? m.height_ft ?? 9;
          const h = toPt(hft);
          pos.push(a[0], 0, a[1], b[0], 0, b[1], b[0], h, b[1], a[0], 0, a[1], b[0], h, b[1], a[0], h, a[1]);
          edge([new THREE.Vector3(a[0], h, a[1]), new THREE.Vector3(b[0], h, b[1])], "#222");
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
        g.computeVertexNormals();
        add(new THREE.Mesh(g, mat(col, m.height_ft ? 0.85 : 0.45)));
        disposables.push(g);
      } else if (m.measure_kind === "ceiling_area" && pts.length >= 3) {
        if (showCeil) flatShape(pts, toPt(roomHeight[m.room_number] ?? 9), col, 0.3);
      } else if (m.measure_kind === "area" && pts.length >= 3) {
        flatShape(pts, 0.6, col, 0.55);
      } else if (m.measure_kind === "length") {
        const y = toPt(0.4);
        const line = pts.map((p) => new THREE.Vector3(p[0], y, p[1]));
        if (m.tool === "polygon") line.push(line[0].clone());
        edge(line, col);
      } else if (m.measure_kind === "count") {
        const w = toPt(3), h = toPt(7), d = toPt(0.2);
        for (const p of pts) {
          const g = new THREE.BoxGeometry(w, h, d);
          const door = add(new THREE.Mesh(g, mat(col, 0.9)));
          door.position.set(p[0], h / 2, p[1]);
          disposables.push(g);
        }
      }
    }
    for (const k of marks) {
      const p = (k.kind === "rect" && k.points.length === 2
        ? [k.points[0], [k.points[1][0], k.points[0][1]], k.points[1], [k.points[0][0], k.points[1][1]]] : k.points) as Pt[];
      flatShape(p, 0.4, k.color, 0.35);
    }

    let raf = 0;
    const loop = () => { raf = requestAnimationFrame(loop); controls.update(); renderer.render(scene, camera); };
    loop();
    const onResize = () => {
      const w = el.clientWidth, h = el.clientHeight;
      renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(onResize);
    ro.observe(el);
    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); controls.dispose();
      disposables.forEach((d) => d.dispose()); renderer.dispose();
      el.removeChild(renderer.domElement);
    };
  }, [page.id, meas, marks, showCeil, showSheet, colorBy]);

  return (
    <div>
      <div className="toolbar small" style={{ alignItems: "center" }}>
        <b>3D view</b>
        <label style={{ flexDirection: "row", alignItems: "center", marginLeft: 10 }}><input type="checkbox" checked={showCeil} onChange={(e) => setShowCeil(e.target.checked)} /> ceilings</label>
        <label style={{ flexDirection: "row", alignItems: "center", marginLeft: 10 }}><input type="checkbox" checked={showSheet} onChange={(e) => setShowSheet(e.target.checked)} /> drawing on floor</label>
        <select className="small" value={colorBy} onChange={(e) => setColorBy(e.target.value as any)} style={{ marginLeft: 10 }}>
          <option value="tag">color by finish tag</option><option value="status">color by status</option></select>
        <span className="muted" style={{ marginLeft: 10 }}>Drag to orbit · right-drag to pan · wheel to zoom</span>
      </div>
      {!cals.length && <div className="notice warning small">Calibrate this sheet first – heights need a scale.</div>}
      {missing > 0 && <div className="notice info small">{missing} wall measurement(s) have no height yet – shown faded at 9 ft.</div>}
      <div className="viewer" ref={box} style={{ cursor: "grab" }} />
      {colorBy === "tag" && tags.length > 0 && (
        <div className="row small" style={{ gap: 10, marginTop: 6 }}>
          {tags.map((t, i) => <span key={t} className="row" style={{ gap: 4 }}><span style={{ width: 12, height: 12, borderRadius: 2, background: PALETTE[i % PALETTE.length] }} />{t}</span>)}
          <span className="muted">(a measurement's own color overrides its tag color)</span>
        </div>
      )}
      <div className="small muted" style={{ marginTop: 4 }}>Built from your measurements on this sheet – walls rise to their measured heights, ceilings sit at the room height, doors stand where you clicked them. Unmeasured parts of the plan stay flat.</div>
    </div>
  );
}
