import React, { useEffect, useLayoutEffect, useRef, useState } from "react";

// Shows a rendered sheet with an SVG overlay in PDF point coordinates.
// Wheel = zoom at cursor, drag (or right/middle drag while a tool is active) = pan.
export type Pt = [number, number];

type Props = {
  page: { [k: string]: any };
  highlight?: number[] | null;          // bbox in PDF points
  tool?: string;                         // when set, left clicks are sent to onPoint instead of panning
  onPoint?: (p: Pt, e: React.MouseEvent) => void;
  onDouble?: () => void;
  onMove?: (p: Pt) => void;
  snap?: (p: Pt, scale: number) => Pt;
  // handle dragging (edit tool): return true from onDragStart to take over the drag instead of panning
  onDragStart?: (p: Pt, scale: number) => boolean;
  onDragMove?: (p: Pt) => void;
  onDragEnd?: (p: Pt, moved: boolean) => void;
  children?: (scale: number) => React.ReactNode;  // overlay content inside <svg>, receives zoom for stroke widths
  status?: React.ReactNode;
};

export default function PageViewer({ page, highlight, tool, onPoint, onDouble, onMove, snap, onDragStart, onDragMove, onDragEnd, children, status }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ s: 1, tx: 0, ty: 0 });
  const drag = useRef<{ x: number; y: number; tx: number; ty: number; moved: boolean; handle?: boolean } | null>(null);
  const [cursor, setCursor] = useState<Pt | null>(null);

  const fit = () => {
    const el = box.current;
    if (!el) return;
    const s = Math.min(el.clientWidth / page.width, el.clientHeight / page.height) * 0.98;
    setView({ s, tx: (el.clientWidth - page.width * s) / 2, ty: (el.clientHeight - page.height * s) / 2 });
  };
  useLayoutEffect(fit, [page.id]);

  useEffect(() => {
    const el = box.current;
    if (!highlight || !el) return;
    const [x0, y0, x1, y1] = highlight;
    const s = Math.min(3, Math.min(el.clientWidth / (x1 - x0 + 300), el.clientHeight / (y1 - y0 + 200)));
    setView({ s, tx: el.clientWidth / 2 - ((x0 + x1) / 2) * s, ty: el.clientHeight / 2 - ((y0 + y1) / 2) * s });
  }, [highlight?.join(","), page.id]);

  useEffect(() => {
    const el = box.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      const mx = e.clientX - r.left, my = e.clientY - r.top;
      setView((v) => {
        const s = Math.max(0.1, Math.min(12, v.s * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
        return { s, tx: mx - ((mx - v.tx) * s) / v.s, ty: my - ((my - v.ty) * s) / v.s };
      });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  const toPage = (e: React.MouseEvent): Pt => {
    const r = box.current!.getBoundingClientRect();
    return [(e.clientX - r.left - view.tx) / view.s, (e.clientY - r.top - view.ty) / view.s];
  };
  const zoomBy = (f: number) => {
    const el = box.current!;
    const mx = el.clientWidth / 2, my = el.clientHeight / 2;
    setView((v) => {
      const s = Math.max(0.1, Math.min(12, v.s * f));
      return { s, tx: mx - ((mx - v.tx) * s) / v.s, ty: my - ((my - v.ty) * s) / v.s };
    });
  };

  const down = (e: React.MouseEvent) => {
    const handle = e.button === 0 && !e.shiftKey && !!tool && !!onDragStart && onDragStart(toPage(e), view.s);
    drag.current = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty, moved: false, handle };
  };
  const move = (e: React.MouseEvent) => {
    let p = toPage(e);
    if (tool && snap) p = snap(p, view.s);
    setCursor(p);
    onMove?.(p);
    const d = drag.current;
    if (!d) return;
    if (d.handle) {
      if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 2) d.moved = true;
      if (d.moved) onDragMove?.(p);
      return;
    }
    const panning = !tool || e.buttons === 2 || e.buttons === 4 || e.shiftKey;
    if (!panning) return;
    if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 3) d.moved = true;
    if (d.moved) setView((v) => ({ ...v, tx: d.tx + e.clientX - d.x, ty: d.ty + e.clientY - d.y }));
  };
  const up = (e: React.MouseEvent) => {
    const d = drag.current;
    drag.current = null;
    if (d?.handle) {
      let p = toPage(e);
      if (snap) p = snap(p, view.s);
      onDragEnd?.(p, d.moved);
      return;
    }
    if (d?.moved || e.button !== 0 || !tool) return;
    let p = toPage(e);
    if (snap) p = snap(p, view.s);
    onPoint?.(p, e);
  };

  return (
    <div className="viewer" ref={box} onMouseDown={down} onMouseMove={move} onMouseUp={up}
      onDoubleClick={() => onDouble?.()} onContextMenu={(e) => e.preventDefault()}
      style={{ cursor: tool ? "crosshair" : drag.current ? "grabbing" : "grab" }}>
      <div className="stage" style={{ transform: `translate(${view.tx}px,${view.ty}px) scale(${view.s})` }}>
        <img src={`/api/pages/${page.id}/render?zoom=2`} width={page.width} height={page.height} alt={page.sheet_number || "sheet"} />
        <svg width={page.width} height={page.height} viewBox={`0 0 ${page.width} ${page.height}`}>
          {highlight && (
            <rect x={highlight[0] - 4} y={highlight[1] - 4} width={highlight[2] - highlight[0] + 8} height={highlight[3] - highlight[1] + 8}
              fill="rgba(255,214,0,.35)" stroke="#e0a800" strokeWidth={2 / view.s} />
          )}
          {children?.(view.s)}
          {tool && cursor && (
            <g stroke="#c8102e" strokeWidth={1 / view.s}>
              <line x1={cursor[0] - 10 / view.s} x2={cursor[0] + 10 / view.s} y1={cursor[1]} y2={cursor[1]} />
              <line y1={cursor[1] - 10 / view.s} y2={cursor[1] + 10 / view.s} x1={cursor[0]} x2={cursor[0]} />
            </g>
          )}
        </svg>
      </div>
      <div className="hud">
        <button className="small" onClick={() => zoomBy(1.3)} onMouseDown={(e) => e.stopPropagation()}>+</button>
        <button className="small" onClick={() => zoomBy(1 / 1.3)} onMouseDown={(e) => e.stopPropagation()}>−</button>
        <button className="small" onClick={fit} onMouseDown={(e) => e.stopPropagation()}>Fit</button>
      </div>
      <div className="status">
        {page.sheet_number || "?"} · {Math.round(view.s * 100)}%{cursor ? ` · x ${cursor[0].toFixed(0)} y ${cursor[1].toFixed(0)} pt` : ""}
        {tool ? " · shift/right-drag to pan" : ""}
        {status ? <> · {status}</> : null}
      </div>
    </div>
  );
}
