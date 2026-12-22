"use strict";
// ---------- The waves behind the avatar: soft rings of colour that spread from the face over the whole page, like ripples on
// water. They show what it is doing (avGlow in avatar.js says so) and carry the loudness of the voice outward.
// One small WebGL picture behind everything else, stretched over the window, so it has no edge and costs little.
const WV = { canvas: null, gl: null, uni: {}, raf: 0, last: 0, on: false, still: matchMedia("(prefers-reduced-motion: reduce)"),
  now: { a: [0, 0, 0], b: [0, 0, 0], power: 0, travel: 0, speed: 0.1 }, want: null, flash: 9, level: 0, past: new Float32Array(32), step: 0 };
// two colours, how strong, and how fast the waves go (below 0: inward, while it gathers its thoughts)
const WV_LOOK = {
  idle: { a: [0.35, 0.6, 0.9], b: [0.5, 0.45, 0.9], power: 0, speed: 0.06 },
  waiting: { a: [0.18, 0.72, 0.66], b: [0.25, 0.55, 0.85], power: 0.42, speed: 0.08 },
  recording: { a: [0.13, 0.77, 0.47], b: [0.2, 0.75, 0.75], power: 0.8, speed: 0.2 },
  thinking: { a: [0.6, 0.42, 1], b: [0.95, 0.45, 0.75], power: 0.8, speed: -0.09 },
  answered: { a: [0.3, 0.6, 1], b: [0.55, 0.8, 1], power: 0.95, speed: 0.3 },
  speaking: { a: [0.85, 0.3, 0.85], b: [0.42, 0.45, 0.97], power: 0.85, speed: 0.22 },
};
const WV_PAINT = `#version 300 es
precision highp float;
uniform vec2 size, face; uniform vec3 a, b; uniform float power, travel, time, flash, dark, past[32];
out vec4 colour;
void main() {
  vec2 p = (vec2(gl_FragCoord.x, size.y - gl_FragCoord.y) - face) / min(size.x, size.y);
  float turn = atan(p.y, p.x);
  // the rings are a little uneven, and slowly change shape
  float bend = 0.014 * sin(turn * 3. + time * .5) + 0.01 * sin(turn * 5. - time * .37 + 1.7) + 0.03 * sin(p.x * 4.1 + time * .31) * sin(p.y * 3.7 - time * .27);
  float d = length(p), r = d + bend * smoothstep(.05, .6, d);
  float w = (r - travel) * 6.2832;
  // a crest, soft in front and softer behind, and a second, slower swell so that no two rings are the same
  float crest = pow(.5 + .5 * sin(w * 7. + .7 * sin(w)), 2.4);
  float swell = .5 + .5 * sin(w * 2. + 1.3);
  // the loudness from a moment ago is further out by now
  float at = clamp(r * 22., 0., 30.); int i = int(at);
  float loud = mix(past[i], past[i + 1], fract(at));
  float ring = flash < 2.5 ? exp(-pow((r - flash * .75) * 7., 2.)) * (1. - flash / 2.5) : 0.;
  float near = exp(-d * 1.7) * smoothstep(.02, .22, d);
  float s = power * (near * (crest * (.42 + .8 * loud) * (.55 + .45 * swell) + .1) + .16 * exp(-d * d * 7.)) + ring * .5 * power;
  vec3 c = mix(a, b, clamp(d * 1.1 + .25 * sin(w * 2.), 0., 1.));
  float grain = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5;  // no bands in the soft parts
  float o = clamp(s + grain / 160., 0., .85);
  colour = vec4(c * o, o * mix(1., .45, dark));  // on a dark page it is light added, on a light page it is ink
}`;

function wvStart() {
  const cv = document.createElement("canvas"); cv.id = "waves"; cv.setAttribute("aria-hidden", "true");
  const gl = cv.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, powerPreference: "low-power" });
  if (!gl) return false;
  const pr = gl.createProgram();
  for (const [kind, text] of [[gl.VERTEX_SHADER, "#version 300 es\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0.,1.);}"], [gl.FRAGMENT_SHADER, WV_PAINT]]) {
    const s = gl.createShader(kind); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(pr, s);
  }
  gl.linkProgram(pr);
  if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) return false;
  gl.useProgram(pr);
  for (const n of ["size", "face", "a", "b", "power", "travel", "time", "flash", "dark", "past"]) WV.uni[n] = gl.getUniformLocation(pr, n);
  cv.addEventListener("webglcontextlost", (ev) => { ev.preventDefault(); cancelAnimationFrame(WV.raf); WV.raf = 0; cv.remove(); WV.gl = WV.canvas = null; });
  document.body.prepend(cv);
  WV.canvas = cv; WV.gl = gl;
  return true;
}
// what it shows now. phase: a name in WV_LOOK, or "" for nothing; level: 0 to 1, the loudness now
let wvOff = false;  // this browser cannot draw it
function wvShow(phase, level = 0) {
  const look = WV_LOOK[phase];
  WV.level = level;
  if (look !== WV.want) { WV.want = look; if (phase === "answered") WV.flash = 0; }
  if (!look || look.power === 0) { if (!WV.raf) return; }
  if (WV.raf || wvOff) return;
  if (!WV.gl && !wvStart()) { wvOff = true; return; }
  WV.canvas.hidden = false; WV.last = performance.now(); WV.raf = requestAnimationFrame(wvFrame);
}
function wvFrame(t) {
  WV.raf = requestAnimationFrame(wvFrame);
  const dt = Math.min(0.1, (t - WV.last) / 1000);
  if (dt < 0.028) return;  // about 30 pictures a second is enough for something this soft
  WV.last = t;
  const n = WV.now, w = WV.want || { ...WV_LOOK.idle, a: n.a, b: n.b }, k = 1 - Math.exp(-dt * 3.2), gl = WV.gl, cv = WV.canvas;
  const lit = n.power > 0.01;  // from dark, it starts in the right colour
  for (let i = 0; i < 3; i++) { n.a[i] += (w.a[i] - n.a[i]) * (lit ? k : 1); n.b[i] += (w.b[i] - n.b[i]) * (lit ? k : 1); }
  n.power += (w.power - n.power) * k; n.speed += (w.speed - n.speed) * k;
  if (w.power === 0 && n.power < 0.004) { cancelAnimationFrame(WV.raf); WV.raf = 0; n.power = 0; cv.hidden = true; return; }
  const still = WV.still.matches;
  if (!still) {
    n.travel += n.speed * dt * (1 + WV.level * 0.5); WV.flash += dt;
    for (WV.step += dt; WV.step > 0.05; WV.step -= 0.05) { WV.past.copyWithin(1, 0); WV.past[0] = WV.level; }
    WV.past[0] += (WV.level - WV.past[0]) * 0.5;
  } else { WV.past.fill(0.3); WV.flash = 9; }
  const small = Math.min(1, 560 / Math.max(innerWidth, innerHeight)), W = Math.max(2, Math.round(innerWidth * small)), H = Math.max(2, Math.round(innerHeight * small));
  if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; gl.viewport(0, 0, W, H); }
  const face = document.getElementById("av-canvas").getBoundingClientRect(), u = WV.uni;
  if (face.width) { WV.x = (face.left + face.width / 2) * small; WV.y = (face.top + face.height * 0.42) * small; }
  gl.uniform2f(u.size, W, H); gl.uniform2f(u.face, WV.x || W / 2, WV.y || H / 2);
  gl.uniform3fv(u.a, n.a); gl.uniform3fv(u.b, n.b);
  gl.uniform1f(u.power, n.power); gl.uniform1f(u.travel, n.travel % 10); gl.uniform1f(u.time, still ? 0 : (t / 1000) % 6283);
  gl.uniform1f(u.flash, WV.flash); gl.uniform1f(u.dark, matchMedia("(prefers-color-scheme: dark)").matches ? 1 : 0);
  gl.uniform1fv(u.past, WV.past);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
}
