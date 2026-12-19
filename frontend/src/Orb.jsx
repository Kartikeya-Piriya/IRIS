import React, { useEffect, useRef } from 'react';

/**
 * The glass orb. Light turns slowly inside it all the time, and it answers to what is going on:
 * typing makes the glass wobble and sends rings outwards, reading and thinking make the light swirl and the orb breathe,
 * a file held over the window makes it swell, a finished answer gives one bright pulse, and it leans towards the pointer.
 * state: rest, focus, read, think, wide      pace: frames a second, or 0 to hold still
 */
const TURN = Math.PI * 2;
const MOODS = { //  flow  breath  size  glow
  rest: [0.6, 0.008, 1, 0.82], focus: [0.95, 0.01, 1.015, 0.95], read: [2.6, 0.016, 0.97, 1.05], think: [3, 0.03, 1, 1.15], wide: [1.5, 0.014, 1.13, 1.2],
};
const DARK = { light: [186, 232, 180], leaf: [84, 176, 116], warm: [244, 248, 234], deep: [20, 36, 28], shade: [4, 9, 7] };
const LIGHT = { light: [122, 190, 132], leaf: [40, 122, 74], warm: [226, 240, 178], deep: [232, 242, 228], shade: [120, 156, 126] };
const ink = ([r, g, b], alpha = 1) => `rgba(${r | 0},${g | 0},${b | 0},${alpha})`;
const chance = i => { const n = Math.sin(i * 127.1 + 11.7) * 43758.5453; return n - Math.floor(n); }; // the same scatter every time
const mix = (p, q, k) => p.map((n, i) => n + (q[i] - n) * k);

function glow(c, x, y, r, colour, alpha) {
  const g = c.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, ink(colour, alpha)); g.addColorStop(0.35, ink(colour, alpha * 0.42)); g.addColorStop(1, ink(colour, 0));
  c.fillStyle = g; c.beginPath(); c.arc(x, y, r, 0, TURN); c.fill();
}

function drawOrb(c, px, f) {
  const { time, flow, mood, look, rings, pulse, dark } = f, tone = dark ? DARK : LIGHT, small = px < 400, mid = px / 2;
  const wobble = Math.min(1, rings.reduce((n, r) => n + r.force, 0)), breath = Math.sin(time * (1.1 + mood[0] * 0.75));
  const R = px * 0.345 * mood[2] * (1 + mood[1] * breath + pulse * 0.035), bright = mood[3] * (1 + pulse * 0.5);
  const cx = mid + look.x * px * 0.012, cy = mid + look.y * px * 0.012;

  c.globalCompositeOperation = 'source-over';
  glow(c, cx, cy, px * 0.5, tone.leaf, (dark ? 0.3 : 0.26) * bright);

  // The edge of the glass: nearly round, and it wobbles like a drop when touched
  const edge = new Path2D(), points = small ? 60 : 130;
  for (let i = 0; i <= points; i++) {
    const a = (i / points) * TURN;
    const r = R * (1 + 0.005 * Math.sin(3 * a + flow * 0.8) + 0.004 * Math.sin(2 * a - flow * 0.5) + wobble * 0.02 * Math.sin(5 * a - time * 11) + wobble * 0.014 * Math.sin(3 * a + time * 8));
    edge[i ? 'lineTo' : 'moveTo'](cx + Math.cos(a) * r, cy + Math.sin(a) * r);
  }
  edge.closePath();
  c.save(); c.clip(edge);

  const base = c.createRadialGradient(cx - R * 0.15, cy - R * 0.35, R * 0.05, cx, cy, R * 1.04);
  base.addColorStop(0, ink(dark ? mix(tone.deep, tone.leaf, 0.42) : [255, 255, 255])); base.addColorStop(0.55, ink(dark ? mix(tone.deep, tone.leaf, 0.12) : mix(tone.deep, tone.light, 0.25))); base.addColorStop(1, ink(dark ? tone.shade : mix(tone.light, tone.leaf, 0.12)));
  c.fillStyle = base; c.fillRect(0, 0, px, px);

  // Pools of light drifting round each other
  c.globalCompositeOperation = dark ? 'lighter' : 'source-over';
  for (const [colour, width, way, from] of [[tone.light, 0.6, 1, 0], [tone.leaf, 0.74, -0.8, 2.1], [tone.warm, 0.4, 1.25, 4], [tone.leaf, 0.6, 0.7, 1], [tone.light, 0.44, -1.1, 5.2]]) {
    const t = flow * 0.62 * way + from;
    c.save();
    c.translate(cx + (Math.cos(t) * 0.48 + Math.sin(t * 0.6 + from) * 0.18 + look.x * 0.16) * R, cy + (Math.sin(t * 1.18) * 0.46 + look.y * 0.16) * R);
    c.rotate(t * 0.7); c.scale(1, 0.52 + 0.16 * Math.sin(t));
    glow(c, 0, 0, R * width * 1.5, colour, (dark ? 0.46 : 0.5) * bright); c.restore();
  }

  // A fold of light like silk under water, built from many faint threads
  const threads = small ? 18 : 48, steps = small ? 22 : 44;
  for (let n = 0; n < threads; n++) {
    const v = n / threads;
    c.beginPath();
    for (let i = 0; i <= steps; i++) {
      const u = (i / steps) * 2 - 1, gather = Math.sin(u * 2.4 + flow * 0.5) * 0.46 + 0.66;
      let y = 0.42 * Math.sin(u * 2.1 + flow * 0.7) + (v - 0.5) * gather * 0.98 + 0.1 * Math.sin(u * 5 - flow * 0.9 + v * 3) + look.y * 0.1;
      for (const r of rings) { const d = Math.abs(u) - r.age * 1.5; y += Math.exp(-d * d * 26) * r.force * 0.22 * Math.sin(v * 8 + r.age * 16); }
      c[i ? 'lineTo' : 'moveTo'](cx + u * R * 1.04, cy + R * y);
    }
    c.strokeStyle = ink(mix(tone.light, v < 0.5 ? tone.warm : tone.leaf, Math.abs(v - 0.5) * 1.8), ((dark ? 0.085 : 0.2) * Math.sin(v * Math.PI) + 0.012) * bright);
    c.lineWidth = (R / threads) * 1.5; c.stroke();
  }

  // Motes circling inside, quicker while IRIS works
  for (let i = 0; i < (small ? 12 : 46); i++) {
    const own = chance(i), t = flow * (0.28 + own * 0.5) + chance(i + 50) * TURN, r = R * (0.2 + 0.7 * Math.sqrt(chance(i + 100))), tilt = 0.25 + chance(i + 150) * 0.65, lean = chance(i + 200) * Math.PI;
    const px0 = Math.cos(t) * r, py0 = Math.sin(t) * r * tilt, near = (Math.sin(t) + 1.4) / 2.4;
    const x = cx + px0 * Math.cos(lean) - py0 * Math.sin(lean), y = cy + px0 * Math.sin(lean) + py0 * Math.cos(lean);
    c.fillStyle = ink(dark ? tone.warm : tone.leaf, near * (0.25 + own * 0.6)); c.beginPath(); c.arc(x, y, px * (small ? 0.006 : 0.0013) * (0.6 + near * (0.6 + own)), 0, TURN); c.fill();
  }

  // Rings sent out by typing, and one by a finished answer
  for (const r of rings) {
    const radius = R * Math.min(1.1, 0.12 + r.age * 1.25);
    c.beginPath(); c.arc(cx, cy, radius, 0, TURN); c.strokeStyle = ink(dark ? tone.warm : tone.leaf, r.force * 0.5); c.lineWidth = px * 0.004 * (1 + r.force * 2); c.stroke();
  }
  if (pulse > 0.02) glow(c, cx, cy, R * (1.5 - pulse * 0.6), tone.warm, pulse * (dark ? 0.5 : 0.75));

  // The thickness of the glass: light gathered along the inside of the edge
  c.globalCompositeOperation = 'source-over';
  const depth = c.createRadialGradient(cx, cy - R * 0.06, R * 0.6, cx, cy, R * 1.02);
  depth.addColorStop(0, ink(tone.shade, 0)); depth.addColorStop(0.8, ink(tone.shade, dark ? 0.34 : 0.1)); depth.addColorStop(1, ink(tone.shade, dark ? 0.62 : 0.2));
  c.fillStyle = depth; c.fillRect(0, 0, px, px);
  const rim = c.createLinearGradient(cx - R, cy - R, cx + R, cy + R);
  rim.addColorStop(0, ink([255, 255, 255], 1)); rim.addColorStop(0.36, ink(tone.light, 0.42)); rim.addColorStop(0.62, ink(tone.leaf, 0.24)); rim.addColorStop(1, ink(tone.light, 0.95));
  c.strokeStyle = rim;
  for (const [width, alpha] of [[0.17, 0.035], [0.14, 0.04], [0.11, 0.05], [0.085, 0.06], [0.06, 0.08], [0.04, 0.11], [0.024, 0.2], [0.009, 0.8]]) { c.globalAlpha = alpha; c.lineWidth = R * width; c.stroke(edge); }
  c.globalAlpha = 1;
  // Window light on the top, and its echo at the bottom. They slide against the pointer, as on real glass.
  c.save(); c.translate(cx - R * (0.38 + look.x * 0.14), cy - R * (0.58 + look.y * 0.1)); c.rotate(-0.58); c.scale(1, 0.4); glow(c, 0, 0, R * 0.44, [255, 255, 255], dark ? 0.72 : 0.95); c.restore();
  c.save(); c.translate(cx + R * (0.42 - look.x * 0.1), cy + R * (0.7 - look.y * 0.06)); c.rotate(-0.55); c.scale(1, 0.26); glow(c, 0, 0, R * 0.36, tone.light, dark ? 0.4 : 0.7); c.restore();
  c.restore();
}

export function Orb({ size, state = 'rest', pace = 60, dark = true, look, keys = 0, done = 0 }) {
  const canvas = useRef(null), now = useRef({}), f = useRef({ flow: 4, mood: [...MOODS.rest], rings: [], pulse: 0, look: { x: 0, y: 0 }, last: 0 });
  now.current = { state, dark, pace };
  useEffect(() => {
    const el = canvas.current, c = el.getContext('2d'), still = window.matchMedia('(prefers-reduced-motion: reduce)'), s = f.current;
    el.width = el.height = size;
    let frame, drawn = -1e9, held = '';
    const tick = t => {
      const { state, dark, pace } = now.current, hold = still.matches || !pace || (!document.hasFocus() && drawn > 0), // rest when nobody is looking, so the AI gets the power
        key = state + dark;
      if (hold ? held !== key : t - drawn >= 1000 / pace - 4) {
        const step = Math.max(0, Math.min(0.1, (t - (s.last || t)) / 1000)), goal = MOODS[state] || MOODS.rest, want = look?.current || { x: 0, y: 0 }, ease = k => Math.min(1, step * k);
        s.last = t; s.time = t / 1000;
        s.mood = s.mood.map((n, i) => n + (goal[i] - n) * ease(3));
        s.flow += step * s.mood[0] * 1.4;
        s.look = { x: s.look.x + (want.x - s.look.x) * ease(3), y: s.look.y + (want.y - s.look.y) * ease(3) };
        s.rings = s.rings.map(r => ({ age: r.age + step, force: r.force * (1 - ease(1.9)) })).filter(r => r.force > 0.03);
        s.pulse *= 1 - ease(1.6);
        c.clearRect(0, 0, size, size);
        drawOrb(c, size, { ...s, dark });
        drawn = t; held = hold ? key : '';
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [size, look]);
  useEffect(() => { if (keys && f.current.rings.length < 5) f.current.rings.push({ age: 0, force: 0.5 }); }, [keys]);
  useEffect(() => { if (done) { f.current.pulse = 1; f.current.rings.push({ age: 0, force: 0.9 }); } }, [done]);
  return <canvas ref={canvas} className="orb" aria-hidden="true" />;
}
