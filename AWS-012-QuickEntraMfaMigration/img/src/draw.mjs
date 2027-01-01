#!/usr/bin/env node
// Draw the AWS-012 pictures as static SVG: Isometric Mono greens (same ramp as AWS-004) with a
// hand-drawn line from rough.js. rough.js runs here, offline, against a jsdom SVG element; the
// site ships only the SVG files, no JavaScript.
//
//   npm i roughjs@4 jsdom        (in any folder)
//   node draw.mjs                (writes ../*.svg next to this folder)
//
// Numbers come from ../../RESULTS.md. Made-up names only (contoso, 111122223333).
import rough from 'roughjs';
import { JSDOM } from 'jsdom';
import { writeFileSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';

const OUT = process.env.OUT_DIR || join(dirname(fileURLToPath(import.meta.url)), '..');
const INK = '#0f3d30', PAPER = '#fbf8f1', PALE = '#c9f3d6', MINT = '#8de8a6', MID = '#5cc58a',
  DEEP = '#2f9e6c', DARK = '#0b4a3a';
const MONO = 'ui-monospace, Menlo, Consolas, monospace';
const doc = new JSDOM('').window.document;
const svgEl = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
const rc = rough.svg(svgEl);
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const f = n => Math.round(n * 100) / 100;

// One picture = a list of SVG strings. Seeds are fixed so a rerun gives the same file.
class Pic {
  constructor(w, h, id, title, desc) {
    Object.assign(this, { w, h, id, title, desc, parts: [], seed: 7 });
  }
  add(s) { this.parts.push(s); }
  o(opts) { return { roughness: 0.9, bowing: 0.6, strokeWidth: 1.1, stroke: INK, seed: this.seed++, ...opts }; }
  poly(pts, opts = {}) { this.add(rc.polygon(pts, this.o({ fillStyle: 'solid', ...opts })).outerHTML); }
  line(x1, y1, x2, y2, opts = {}) { this.add(rc.line(x1, y1, x2, y2, this.o(opts)).outerHTML); }
  path(d, opts = {}) { this.add(rc.path(d, this.o(opts)).outerHTML); }
  ellipse(x, y, w, h, opts = {}) { this.add(rc.ellipse(x, y, w, h, this.o({ fillStyle: 'solid', ...opts })).outerHTML); }
  rrect(x, y, w, h, r, opts = {}) {
    const d = `M${x + r} ${y} H${x + w - r} Q${x + w} ${y} ${x + w} ${y + r} V${y + h - r} Q${x + w} ${y + h} ${x + w - r} ${y + h}` +
      ` H${x + r} Q${x} ${y + h} ${x} ${y + h - r} V${y + r} Q${x} ${y} ${x + r} ${y}Z`;
    this.path(d, { fillStyle: 'solid', roughness: 0.7, ...opts });
  }
  arrow(x1, y1, x2, y2, opts = {}) {
    const { color = DEEP, dash, width = 1.6 } = opts;
    this.line(x1, y1, x2, y2, { stroke: color, strokeWidth: width, strokeLineDash: dash });
    const a = Math.atan2(y2 - y1, x2 - x1), L = 9;
    const p = s => [x2 - L * Math.cos(a + s), y2 - L * Math.sin(a + s)];
    this.poly([[x2, y2], p(0.45), p(-0.45)], { fill: color, stroke: color, strokeWidth: 0.8, roughness: 0.4 });
  }
  text(x, y, s, { size = 13, weight = 400, color = INK, anchor = 'start', mono = false, halo = true } = {}) {
    this.add(`<text x="${f(x)}" y="${f(y)}" font-size="${size}" font-weight="${weight}" fill="${color}"` +
      ` text-anchor="${anchor}"${halo ? ' stroke="#ffffff" stroke-width="3" stroke-linejoin="round" paint-order="stroke"' : ''}${mono ? ` font-family="${MONO}"` : ''}>${esc(s)}</text>`);
  }
  lines(x, y, arr, opt = {}) { arr.forEach((s, i) => this.text(x, y + i * (opt.gap || 16), s, opt)); }
  group(opacity, fn) { this.add(`<g opacity="${opacity}">`); fn(); this.add('</g>'); }
  save(name) {
    const t = `${this.id}-t`, d = `${this.id}-d`;
    const s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${this.w} ${this.h}" width="${this.w}" height="${this.h}"` +
      ` font-family="Helvetica, Arial, sans-serif" role="img" aria-labelledby="${t} ${d}">\n` +
      `<title id="${t}">${esc(this.title)}</title>\n<desc id="${d}">${esc(this.desc)}</desc>\n` +
      `<rect x="0.5" y="0.5" width="${this.w - 1}" height="${this.h - 1}" rx="12" fill="#ffffff" stroke="${PALE}"/>\n` +
      this.parts.join('\n').replace(/(\d\.\d)\d+/g, '$1') + '\n</svg>\n';   // 0.1 px is enough
    writeFileSync(join(OUT, name), s);
    console.log('wrote', name, s.length, 'bytes');
  }
}

// ---------- isometric helpers (true isometric, light from upper left) ----------
const MAT = {
  light: [PAPER, MINT, MID], mid: [PAPER, MID, DEEP], deep: [DARK, MID, DEEP], pale: [PAPER, PALE, MINT],
};
function iso(cx, cy, s = 1) {
  return (x, y, z = 0) => [cx + (x - y) * 0.788 * s, cy + (x + y) * 0.455 * s - z * 0.91 * s];
}
function box(p, P, x0, x1, y0, y1, z0, z1, mat = MAT.light, opts = {}) {
  const [top, left, right] = mat;
  p.poly([P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)], { fill: left, ...opts });   // +y face
  p.poly([P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1)], { fill: right, ...opts });  // +x face
  p.poly([P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)], { fill: top, ...opts });    // top
}
function slab(p, P, hx, hy, h = 10) {
  // soft under-shadow, offset toward +x
  p.poly([P(-hx + 10, -hy + 14, -h - 6), P(hx + 10, -hy + 14, -h - 6), P(hx + 10, hy + 14, -h - 6), P(-hx + 10, hy + 14, -h - 6)],
    { fill: PALE, stroke: 'none', roughness: 0.3 });
  box(p, P, -hx, hx, -hy, hy, -h, 0, [PAPER, MINT, MID], { roughness: 0.6 });
  // inner rim
  const r = 7;
  p.poly([P(-hx + r, -hy + r), P(hx - r, -hy + r), P(hx - r, hy - r), P(-hx + r, hy - r)],
    { fill: 'none', fillStyle: 'hachure', stroke: MID, strokeWidth: 0.6, roughness: 0.5 });
}
function shadow(p, P, x, y, w, d) {
  p.poly([P(x, y), P(x + w + 10, y), P(x + w + 10, y + d), P(x, y + d)],
    { fill: MID, stroke: 'none', fillStyle: 'solid', roughness: 0.4 });
}

// A person-shaped pillar: user. kind: 'pw' (password user), 'fed' (federated), 'ghost' (deleted)
function user(p, P, x, y, kind, label, sub) {
  const mat = kind === 'fed' ? MAT.mid : MAT.light;
  const ghost = kind === 'ghost';
  const o = ghost ? { strokeLineDash: [4, 4], fill: '#ffffff' } : {};
  if (!ghost) p.group(0.35, () => shadow(p, P, x - 12, y - 12, 24, 24));
  box(p, P, x - 12, x + 12, y - 12, y + 12, 0, 30, ghost ? ['#ffffff', '#ffffff', '#ffffff'] : mat, o);
  // head
  const h = P(x, y, 44);
  p.ellipse(h[0], h[1], 20, 20, { fill: ghost ? '#ffffff' : (kind === 'fed' ? MID : MINT), ...o });
  // glyph on the +y face: key (password) or shield (federated)
  const [gx, gy] = P(x, y + 12, 15);
  if (kind === 'pw') {
    p.ellipse(gx - 5, gy, 7, 7, { fill: 'none', stroke: DARK, strokeWidth: 1.2 });
    p.line(gx - 1.5, gy, gx + 6, gy + 4, { stroke: DARK, strokeWidth: 1.3 });
    p.line(gx + 3.5, gy + 2.6, gx + 3.5, gy + 6, { stroke: DARK, strokeWidth: 1.2 });
  } else if (kind === 'fed') {
    p.poly([[gx - 6, gy - 6], [gx + 5, gy - 1], [gx + 5, gy + 5], [gx - 1, gy + 9], [gx - 6, gy + 3]],
      { fill: PALE, stroke: DARK, strokeWidth: 1 });
  } else {
    p.line(gx - 5, gy - 4, gx + 5, gy + 6, { stroke: DEEP, strokeWidth: 1.4 });
    p.line(gx + 5, gy - 4, gx - 5, gy + 6, { stroke: DEEP, strokeWidth: 1.4 });
  }
  const [lx, ly] = P(x + 12, y + 12, 0);
  p.text(lx - 10, ly + 20, label, { size: 13, weight: 700, anchor: 'middle' });
  if (sub) p.text(lx - 10, ly + 35, sub, { size: 11, anchor: 'middle', color: DEEP });
}

// An asset tile: flat box with a glyph on top. t: 'db','an','set','src','sp','ai'
function asset(p, P, x, y, t, mat = MAT.light) {
  box(p, P, x - 9, x + 9, y - 9, y + 9, 0, 10, mat);
  const [cx, cy] = P(x, y, 10);
  const c = DARK;
  if (t === 'db') { [[-5, 2], [0, -2], [5, 1]].forEach(([dx, dy], i) => p.line(cx + dx, cy + 3, cx + dx, cy - 2 - i * 1.5 + dy, { stroke: c, strokeWidth: 2 })); }
  else if (t === 'src') { p.ellipse(cx, cy, 11, 6, { fill: MINT, stroke: c, strokeWidth: 0.9 }); }
  else if (t === 'set') { for (let i = -1; i <= 1; i++) p.line(cx - 7, cy + i * 2.5, cx + 7, cy + i * 2.5, { stroke: c, strokeWidth: 0.9 }); }
  else if (t === 'an') { p.path(`M${cx - 7} ${cy + 2} L${cx - 2} ${cy - 2} L${cx + 2} ${cy + 1} L${cx + 7} ${cy - 3}`, { stroke: c, strokeWidth: 1.2 }); }
  else if (t === 'sp') { p.poly([[cx - 6, cy], [cx, cy - 3.5], [cx + 6, cy], [cx, cy + 3.5]], { fill: MINT, stroke: c, strokeWidth: 0.9 }); }
  else if (t === 'ai') { p.text(cx, cy + 3, '*', { size: 13, weight: 700, anchor: 'middle', color: c }); }
}
function tick(p, x, y, color = DEEP) {
  p.path(`M${x - 6} ${y} L${x - 1.5} ${y + 5} L${x + 7} ${y - 6}`, { stroke: color, strokeWidth: 2.2, roughness: 0.5 });
}
function cross(p, x, y, color = DARK, r = 6) {
  p.line(x - r, y - r, x + r, y + r, { stroke: color, strokeWidth: 2.2 });
  p.line(x + r, y - r, x - r, y + r, { stroke: color, strokeWidth: 2.2 });
}

// ---------- 1. the walkthrough: one scene, seven states ----------
const ASSETS = [[-6, 2, 'src'], [-6, 26, 'set'], [18, 2, 'an'], [18, 26, 'db'], [42, 2, 'sp'], [42, 26, 'ai']];
const STEPS = [
  ['1. A password user owns the work', 'test2 signs in to Quick with a password only, no MFA, and owns six kinds of asset.'],
  ['2. Entra app, SAML and MFA', 'Entra ID gets an enterprise app that sends SAML to AWS; per-user MFA is Enforced; IAM gets a SAML provider and the QuickFed role.'],
  ['3. The federated user signs in', 'fed1 signs in at Entra with MFA; Quick creates QuickFed/fed1 on first sign-in; it owns nothing and is in no group.'],
  ['4. Grant the new user what the old one had', 'move-all.sh copies groups, then grants fed1 the exact action set test2 holds on each asset.'],
  ['5. Compare before you delete', 'compare.sh checks, per asset, that every action of test2 is also held by fed1.'],
  ['6. Delete the old user by API', 'delete-user removes test2; every asset keeps fed1 as owner, co-owner or viewer.'],
  ['7. The password path is closed', 'With test2 gone, the enable-sso=0 password sign-in goes to the AWS sign-in page and cannot reach Quick.'],
];
function walkStep(n) {
  const [title, desc] = STEPS[n - 1];
  const p = new Pic(720, 360, `w${n}`, title, desc);
  const P = iso(360, 190, 1);
  p.text(24, 34, title, { size: 17, weight: 700 });
  slab(p, P, 160, 120);
  const act = k => (k ? 1 : 0.3);
  const showEntra = n >= 2, showFed = n >= 3, oldGone = n >= 6;
  const OLD = [-30, 92], NEW = [120, -6];

  // Entra tower + phone (back left), label to its left
  p.group(showEntra ? act(n === 2 || n === 3) : 0.14, () => {
    box(p, P, -140, -112, -40, -12, 0, 56, MAT.mid);
    for (let z = 12; z < 52; z += 7) { const u = P(-136, -12, z), v = P(-116, -12, z); p.line(u[0], u[1], v[0], v[1], { stroke: DARK, strokeWidth: 0.7, roughness: 0.4 }); }
    const t = P(-140, -12, 30);
    p.text(t[0] - 14, t[1] - 18, 'Entra ID', { size: 13, weight: 700, anchor: 'end' });
    box(p, P, -98, -82, -14, 10, 0, 3, MAT.deep);
    const ph = P(-90, -2, 3); tick(p, ph[0], ph[1], PALE);
    p.text(ph[0] + 22, ph[1] + 6, 'MFA', { size: 11, weight: 700, color: DEEP });
  });
  // IAM card: SAML provider + role (back right)
  p.group(showEntra ? act(n === 2) : 0.14, () => {
    box(p, P, -10, 40, -112, -88, 0, 14, MAT.pale);
    const c = P(15, -100, 14);
    p.text(c[0], c[1] + 4, 'IAM', { size: 11, weight: 700, anchor: 'middle' });
    const l = P(40, -112, 14);
    p.lines(l[0] + 14, l[1] - 6, ['SAML provider EntraID', 'role QuickFed'], { size: 11, mono: true, gap: 14 });
  });
  if (n === 2 || n === 3) {
    const a = P(-112, -36, 46), b = P(-10, -100, 10);
    p.arrow(a[0] + 4, a[1], b[0] - 4, b[1], { color: DEEP });
    p.text((a[0] + b[0]) / 2 - 6, (a[1] + b[1]) / 2 - 10, 'SAML', { size: 11, weight: 700, anchor: 'middle', color: DEEP });
  }
  if (n === 3) {
    const a = P(25, -88, 6), b = P(NEW[0] - 14, NEW[1] - 14, 20);
    p.arrow(a[0] + 10, a[1] + 4, b[0], b[1], { color: DEEP });
    p.text(b[0] + 6, b[1] - 34, 'first sign-in', { size: 11, weight: 700, color: DEEP });
    p.text(b[0] + 6, b[1] - 20, 'creates the user', { size: 11, color: DEEP });
  }

  // password door (left corner): open in 1-6, closed in 7
  p.group(act(n === 1 || n === 7), () => {
    box(p, P, -150, -134, 60, 104, 0, 44, MAT.mid);
    const a = P(-134, 68, 4), b = P(-134, 96, 4), c = P(-134, 96, 36), d = P(-134, 68, 36);
    p.poly([a, b, c, d], { fill: n === 7 ? DARK : PAPER, strokeWidth: 0.9 });
    if (n === 7) for (let i = 1; i < 5; i++) { const u = P(-134, 68 + i * 5.6, 4), v = P(-134, 68 + i * 5.6, 36); p.line(u[0], u[1], v[0], v[1], { stroke: MID, strokeWidth: 1.4 }); }
    const l = P(-150, 104, 0);
    p.text(l[0] + 6, l[1] + 24, 'password sign-in', { size: 11, anchor: 'middle', weight: 700 });
    p.text(l[0] + 6, l[1] + 38, n === 7 ? '?enable-sso=0 closed' : '?enable-sso=0', { size: 11, anchor: 'middle', mono: true, color: DEEP });
  });

  // assets in the middle
  const AS = [[10, 10, 'src'], [40, 10, 'set'], [70, 10, 'an'], [10, 40, 'db'], [40, 40, 'sp'], [70, 40, 'ai']];
  const owners = [];
  if (!oldGone) owners.push(OLD);
  if (n >= 4) owners.push(NEW);
  for (const o of owners) for (const [x, y] of AS) {
    const a = P(o[0], o[1], 10), b = P(x, y, 6), nw = o === NEW;
    p.line(a[0], a[1], b[0], b[1], { stroke: nw ? DEEP : MID, strokeWidth: nw ? 1.1 : 0.8, roughness: 1.1, strokeLineDash: nw && n === 4 ? [5, 4] : undefined });
  }
  for (const [x, y, t] of AS) asset(p, P, x, y, t, n >= 4 ? MAT.mid : MAT.light);
  if (n === 5) for (const [x, y] of AS) { const c = P(x, y, 22); tick(p, c[0], c[1]); }

  // users
  p.group(oldGone ? 0.6 : act(n !== 2 && n !== 3), () => user(p, P, OLD[0], OLD[1], oldGone ? 'ghost' : 'pw', 'test2', oldGone ? 'deleted by API' : 'password user'));
  if (showFed) p.group(1, () => user(p, P, NEW[0], NEW[1], 'fed', 'fed1', 'federated user'));
  const tagAt = ([x, y]) => { const c = P(x, y, 50); p.rrect(c[0] + 14, c[1] - 14, 42, 18, 5, { fill: PALE, strokeWidth: 0.9 }); p.text(c[0] + 35, c[1], 'grpA', { size: 10, mono: true, anchor: 'middle', weight: 700 }); };
  if (!oldGone && n !== 2) tagAt(OLD);
  if (n >= 4) tagAt(NEW);

  // side note per step
  const notes = {
    1: ['Password only.', 'Quick has no MFA setting', 'for these users.'],
    2: ['Per-user MFA: Enforced.', 'Conditional Access', 'not tested.'],
    3: ['New user, no assets,', 'no groups (C3).'],
    4: ['Owner stays owner,', 'viewer stays viewer.'],
    5: ['old <= new on every', 'asset, then delete.'],
    6: ['Not the console bin icon:', 'it deleted with no', 'transfer (C2).'],
    7: ['Goes to the AWS', 'sign-in page (C5).'],
  }[n];
  p.rrect(548, 270, 158, 22 + notes.length * 15, 8, { fill: PAPER, stroke: MID, strokeWidth: 0.9 });
  p.lines(560, 288, notes, { size: 11.5, gap: 15 });
  if (n === 7) { const c = P(-134, 82, 50); cross(p, c[0], c[1] - 8); }
  if (n === 6) { const c = P(OLD[0], OLD[1], 60); cross(p, c[0], c[1] - 14, DEEP, 8); }
  p.save(`walk-step-${n}.svg`);
}
for (let n = 1; n <= 7; n++) walkStep(n);

// ---------- 2. architecture overview ----------
{
  const p = new Pic(760, 470, 'ar', 'Architecture: Entra ID SAML with MFA into an IDENTITY_POOL Quick account',
    'A browser user signs in at Entra ID (enterprise app AWS Single-Account Access, per-user MFA Enforced). Entra posts a SAML assertion with Role, RoleSessionName, SessionDuration and PrincipalTag:Email to AWS sign-in. STS AssumeRoleWithSAML checks the IAM SAML provider EntraID and the trust of role QuickFed, which allows quicksight:CreateUser. Quick (us-east-1, Enterprise, IDENTITY_POOL) creates the federated user QuickFed/fed1@contoso.onmicrosoft.com on first sign-in. Password users still sign in with ?enable-sso=0 until deleted. An admin runs move-all.sh and compare.sh against the Quick APIs.');
  p.text(24, 34, 'Architecture: Entra ID SAML with MFA into the same Quick account', { size: 17, weight: 700 });
  // columns
  const card = (x, y, w, h, head, fill = PAPER) => { p.rrect(x, y, w, h, 10, { fill, stroke: MID, strokeWidth: 1 }); p.text(x + 14, y + 22, head, { size: 13.5, weight: 700, color: head.startsWith('AWS') ? DEEP : INK }); };
  // user
  card(24, 70, 130, 150, 'User');
  { const P = iso(89, 150, 0.9); user(p, P, 0, 0, 'fed', 'browser', 'myapps'); }
  // Entra
  card(180, 70, 190, 220, 'Microsoft Entra ID');
  p.lines(194, 116, ['tenant', 'contoso.onmicrosoft.com'], { size: 11.5, gap: 15 });
  p.rrect(194, 146, 162, 48, 7, { fill: PALE, strokeWidth: 0.9 });
  p.lines(204, 166, ['enterprise app', 'AWS Single-Account Access'], { size: 11, gap: 14 });
  p.rrect(194, 204, 162, 34, 7, { fill: DARK, strokeWidth: 0.9 });
  p.text(275, 226, 'per-user MFA: Enforced', { size: 11.5, weight: 700, anchor: 'middle', color: PALE, halo: false });
  p.text(194, 262, 'Conditional Access: not tested', { size: 11, color: DEEP });
  p.text(194, 278, '(no P1/P2 trial in the tenant)', { size: 11, color: DEEP });
  // AWS box
  p.rrect(396, 56, 340, 396, 12, { fill: 'none', stroke: DEEP, strokeWidth: 1.4 });
  p.text(410, 78, 'AWS account 111122223333, us-east-1', { size: 13.5, weight: 700, color: DEEP });
  card(412, 92, 308, 120, 'IAM and AWS sign-in', '#ffffff');
  p.lines(426, 134, ['SAML provider EntraID (Entra XML)', 'role QuickFed, trusts that provider', '  SAML:aud = signin.aws.amazon.com', 'policy: quicksight:CreateUser'], { size: 11, gap: 16, mono: true });
  card(412, 230, 308, 206, 'Amazon Quick, Enterprise, IDENTITY_POOL', '#ffffff');
  { const P = iso(500, 330, 0.75); user(p, P, 0, 0, 'fed', 'QuickFed/fed1', 'federated, IAM'); }
  { const P = iso(632, 330, 0.75); user(p, P, 0, 0, 'pw', 'test2', 'password user'); }
  p.text(566, 410, 'email from PrincipalTag:Email (email sync ON)', { size: 11, anchor: 'middle', color: DEEP });
  p.text(566, 426, 'SP-initiated SSO ON; ?enable-sso=0 skips it', { size: 11, anchor: 'middle', color: DEEP });
  // arrows
  p.arrow(154, 140, 180, 140);
  p.text(160, 60, '1 sign in + MFA', { size: 11, weight: 700 });
  p.line(167, 64, 167, 132, { stroke: MID, strokeWidth: 0.7, strokeLineDash: [3, 3] });
  p.arrow(370, 160, 412, 160);
  p.text(372, 150, '2', { size: 11, weight: 700 });
  p.lines(194, 312, ['2 SAML assertion: Role, RoleSessionName,', '  SessionDuration 3600, PrincipalTag:Email'], { size: 11, gap: 14 });
  p.arrow(566, 212, 566, 230);
  p.text(574, 224, '3 AssumeRoleWithSAML', { size: 11, weight: 700 });
  // admin
  card(24, 340, 250, 112, 'Admin laptop');
  p.lines(38, 382, ['move-all.sh listall / grantall', 'compare.sh', 'aws quicksight delete-user'], { size: 11.5, gap: 17, mono: true });
  p.arrow(274, 400, 412, 380, { dash: [6, 4] });
  p.text(282, 420, 'Quick APIs', { size: 11, color: DEEP });
  p.text(282, 434, '(Update*Permissions)', { size: 11, color: DEEP });
  p.save('arch-overview.svg');
}

// ---------- 3. results: C1-C5 and the two delete paths ----------
{
  const p = new Pic(760, 470, 'rs', 'Results: C1 to C5, and what the two delete paths left',
    'C1 Entra sign-in with MFA: pass (per-user MFA). C2 console delete with transfer: fail. C3 groups must be re-added: pass. C4 scripted grant then delete: pass. C5 password sign-in with enable-sso=0 works before delete and is closed after: pass. Bars: after the console delete of test1, 0 of 4 assets moved to the new user, 2 orphaned (dataset, data source), 2 lost (dashboard, analysis). After the scripted move of test3, 4 of 4 moved and 0 lost. In the extended move of test2, 19 of 20 assets moved; the personal My Space cannot move.');
  p.text(24, 34, 'Results: what we expected, what happened', { size: 17, weight: 700 });
  const rows = [
    ['C1', 'Entra sign-in with MFA', 'works', 'pass', 'per-user MFA'],
    ['C2', 'Console delete offers transfer', 'assets move', 'FAIL', 'no prompt, 2 lost'],
    ['C3', 'Groups must be re-added', 'do not carry', 'pass', 're-added grpA'],
    ['C4', 'Script: grant, then delete', 'assets move', 'pass', '4 of 4, then 19 of 20'],
    ['C5', 'enable-sso=0 after delete', 'closed', 'pass', 'open before delete'],
  ];
  p.text(24, 70, 'Claim', { size: 12, weight: 700, color: DEEP });
  p.text(250, 70, 'Docs / plan said', { size: 12, weight: 700, color: DEEP });
  p.text(386, 70, 'Live result', { size: 12, weight: 700, color: DEEP });
  rows.forEach(([c, t, exp, res, note], i) => {
    const y = 84 + i * 36;
    p.text(24, y + 20, c, { size: 13, weight: 700, mono: true });
    p.text(60, y + 20, t, { size: 12.5 });
    p.rrect(250, y + 4, 112, 24, 6, { fill: PAPER, stroke: MID, strokeWidth: 0.8 });
    p.text(306, y + 20, exp, { size: 11.5, anchor: 'middle' });
    p.arrow(364, y + 16, 382, y + 16, { width: 1.2 });
    const fail = res === 'FAIL';
    p.rrect(386, y + 4, 70, 24, 6, { fill: fail ? DARK : MINT, stroke: INK, strokeWidth: 0.9, ...(fail ? {} : {}) });
    p.text(421, y + 21, res, { size: 12.5, weight: 700, anchor: 'middle', color: fail ? PALE : INK, halo: !fail });
    if (fail) cross(p, 470, y + 16, DARK, 5); else tick(p, 470, y + 16);
    p.text(486, y + 20, note, { size: 11.5, color: DEEP });
  });
  // bars
  const by = 290;
  p.text(24, by + 4, 'Assets of the old user after delete (dashboard, analysis, dataset, data source)', { size: 13, weight: 700 });
  const bars = [
    ['C2 console bin icon (test1): 0 moved', [[0, 'moved', MID], [2, 'orphaned', PALE], [2, 'lost', DARK]], 4],
    ['C4 grant, then delete-user (test3)', [[4, 'moved', MID], [0, 'orphaned', PALE], [0, 'lost', DARK]], 4],
    ['Extended move (test2), all types', [[19, 'moved', MID], [1, 'My Space: cannot move', PALE]], 20],
  ];
  bars.forEach(([label, segs, total], i) => {
    const y = by + 22 + i * 52, x0 = 250, W = 440;
    p.text(24, y + 20, label, { size: 12 });
    let x = x0;
    for (const [v, name, col] of segs) {
      if (!v) continue;
      const w = W * v / total;
      p.rrect(x, y + 4, w - 2, 26, 4, { fill: col, fillStyle: col === DARK ? 'cross-hatch' : 'solid', hachureGap: 4, strokeWidth: 0.9 });
      const small = w < 80;
      p.text(small ? x + w : x + w / 2, y + 44, `${v} ${name}`, { size: 11, anchor: small ? 'end' : 'middle', color: INK, weight: 700 });
      x += w;
    }
  });
  p.save('results-chart.svg');
}

// ---------- 4. what moves, what does not ----------
{
  const p = new Pic(760, 520, 'mv', 'What moved from test2 to fed1, and what did not',
    '20 assets where test2 was owner, co-owner or viewer. 17 moved with the same role and work in the console. 2 moved by API but have a console gap: the flow opens read-only for the new owner, and the API-made HTTP action connector is not listed in Customize > Connectors. 1 cannot move: the personal My Space, which is deleted with the user.');
  p.text(24, 34, 'What moved (20 assets of one user), and what did not', { size: 17, weight: 700 });
  const A = [
    ['src-test2', 'data source', 'owner', 'src', 0], ['set-test2', 'dataset', 'owner', 'set', 0], ['set-test1', 'dataset', 'viewer*', 'set', 0],
    ['an-test2', 'analysis', 'owner', 'an', 0], ['an-test3', 'analysis', 'co-owner', 'an', 0], ['db-test2', 'dashboard', 'owner', 'db', 0],
    ['db-test3', 'dashboard', 'viewer', 'db', 0], ['sp-test2-ui', 'space', 'owner', 'sp', 0], ['sp-test2', 'space', 'owner', 'sp', 0],
    ['sp-fed3', 'space', 'co-owner', 'sp', 0], ['sp-fed3v', 'space', 'viewer', 'sp', 0], ['mcp-test2-ui', 'MCP connector', 'owner', 'ai', 0],
    ['agent-test2-ui', 'chat agent', 'owner', 'ai', 0], ['agent-test2', 'chat agent', 'owner', 'ai', 0], ['agent-fed3', 'chat agent', 'co-owner', 'ai', 0],
    ['topic-test2', 'topic v1', 'owner', 'an', 0], ['topic-test2-ui', 'topic v2', 'owner', 'an', 0],
    ['conn-test2', 'HTTP connector (API)', 'owner', 'ai', 1], ['Text summarizer', 'flow', 'owner', 'ai', 1], ['My Space', 'personal space', 'owner', 'sp', 2],
  ];
  const col = [['Moved, same role', 0, 24], ['Moved, console gap', 1, 430], ['Did not move', 2, 430]];
  p.rrect(16, 52, 400, 452, 10, { fill: PAPER, stroke: MID, strokeWidth: 1 });
  p.text(30, 76, `Moved, same role, works in the console: ${A.filter(a => !a[4]).length}`, { size: 13, weight: 700 });
  A.filter(a => !a[4]).forEach(([n, t, r, g], i) => {
    const x = 30 + (i % 2) * 192, y = 92 + Math.floor(i / 2) * 44;
    const P = iso(x + 16, y + 20, 1);
    asset(p, P, 0, 0, g, MAT.mid);
    p.text(x + 38, y + 16, n, { size: 11, mono: true, weight: 700 });
    p.text(x + 38, y + 30, `${t}, ${r}`, { size: 10.5, color: DEEP });
  });
  p.text(30, 494, '* fed1 already owned set-test1, so the viewer grant was skipped', { size: 10.5, color: DEEP });
  // gaps
  p.rrect(430, 52, 314, 250, 10, { fill: '#ffffff', stroke: MID, strokeWidth: 1 });
  p.text(444, 76, 'Moved by API, console gap: 2', { size: 13, weight: 700 });
  const gap = (y, g, name, lines) => {
    const P = iso(460, y + 18, 1.1); asset(p, P, 0, 0, g, MAT.light);
    p.text(484, y + 14, name, { size: 11.5, mono: true, weight: 700 });
    p.lines(484, y + 30, lines, { size: 11, gap: 14 });
  };
  gap(92, 'ai', 'Text summarizer (flow)', ['all 13 owner actions copied,', 'but the console stays read-only', 'for fed1. Ask the service team;', 'plan to recreate flows.']);
  gap(192, 'ai', 'conn-test2 (HTTP, made by API)', ['owner rights copied, not listed', 'in Customize > Connectors. Its', 'action set had no', 'ListActionConnectors.']);
  p.rrect(430, 316, 314, 104, 10, { fill: PALE, stroke: MID, strokeWidth: 1 });
  p.text(444, 340, 'Did not move: 1', { size: 13, weight: 700 });
  { const P = iso(460, 380, 1.1); asset(p, P, 0, 0, 'sp', MAT.light); const c = P(14, 0, 4); cross(p, c[0] + 4, c[1] + 12, DARK, 5); }
  p.lines(484, 366, ['My Space (personal): "Permission', 'changes are not allowed on personal', 'spaces". Deleted with the user.'], { size: 11, gap: 14 });
  p.rrect(430, 434, 314, 70, 10, { fill: '#ffffff', stroke: MID, strokeWidth: 1, strokeLineDash: [5, 4] });
  p.lines(444, 456, ['Also: delete-user leaves the old user\'s', 'ARN on most assets. Agents are under', 'Customize > Agents, not Discover.'], { size: 11, gap: 15 });
  p.save('what-moves.svg');
}

// ---------- 5. script run order ----------
{
  const p = new Pic(760, 250, 'sf', 'Script run order: inventory, grant, compare, delete-user, compare again, console checks',
    'move-all.sh listall old lists every asset where the old user is owner, co-owner or viewer. move-all.sh grantall old new copies groups and grants the exact action set. compare.sh old new checks old is a subset of new. aws quicksight delete-user removes the old user. compare.sh runs again. The new user checks each asset in the console.');
  p.text(24, 34, 'Run order for one user', { size: 17, weight: 700 });
  const S = [
    ['1 inventory', 'move-all.sh', 'listall old', MAT.light],
    ['2 grant', 'move-all.sh', 'grantall old new', MAT.mid],
    ['3 compare', 'compare.sh', 'old new', MAT.light],
    ['4 delete', 'aws quicksight', 'delete-user', MAT.deep],
    ['5 compare', 'compare.sh', 'again', MAT.light],
    ['6 console', 'new user', 'opens each', MAT.pale],
  ];
  S.forEach(([h, a, b, m], i) => {
    const x = 70 + i * 122, P = iso(x, 118, 1);
    p.group(0.35, () => shadow(p, P, -14, -14, 28, 28));
    box(p, P, -16, 16, -16, 16, 0, 20, m);
    if (i === 2 || i === 4) { const c = P(0, 0, 20); tick(p, c[0], c[1]); }
    if (i === 3) { const c = P(0, 0, 20); cross(p, c[0], c[1], PALE, 5); }
    p.text(x, 170, h, { size: 12.5, weight: 700, anchor: 'middle' });
    p.text(x, 188, a, { size: 11, anchor: 'middle', mono: true });
    p.text(x, 203, b, { size: 11, anchor: 'middle', mono: true, color: DEEP });
    if (i < S.length - 1) p.arrow(x + 32, 112, x + 88, 112);
  });
  p.text(380, 234, 'Stop before step 4 if compare shows any asset with old <= new false.', { size: 11.5, anchor: 'middle', color: DEEP });
  p.save('script-flow.svg');
}
