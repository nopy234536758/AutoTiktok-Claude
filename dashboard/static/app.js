/* Tableau de bord Jarvis — version autonome (sans le runtime des artifacts).
   Même logique que l'artifact : un mini moteur « dash » (sources → calculs → dessins) remplace dash.*,
   l'API locale remplace les jeux de données, et le graphique est dessiné en SVG sans d3. */
'use strict';
(() => {
// Devise affichée après les montants (variable CURRENCY du serveur, servie par /config.js).
const CUR = (window.DASH_CONFIG && window.DASH_CONFIG.currency) || '';
document.querySelectorAll('[data-cur]').forEach((e) => { e.textContent = CUR; });
// ---------------------------------------------------------------- mini moteur
const SRC = {revenus: '/api/revenus', encours: '/api/encours', todo: '/api/todo', videos: '/api/videos', reviews: '/api/reviews'};
const RAW = {};          // texte JSON reçu par source (pour ne redessiner que si ça change)
const DATA = {};         // {status, data, meta}
const CALCS = {};
const DRAWS = {};
const LOADERS = {};
const ONDATA = [];
let CACHE = {};
let PARAMS = {masquees: ''};
const dash = {
  calc(id, o) { CALCS[id] = o; },
  loader(id, o) { LOADERS[id] = o; },
  draw(name, fn) {
    if (fn) { DRAWS[name] = fn; return; }
    document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => { try { DRAWS[name](el); } catch (e) { console.error(e); } });
  },
  params() { return PARAMS; },
  setParams(p) { PARAMS = Object.assign({}, PARAMS, p); renderAll(); },
  onData(fn) { ONDATA.push(fn); },
  setLink(h) { try { history.replaceState(null, '', '#' + h); } catch (e) { /* rien */ } },
  data(id) {
    if (CACHE[id]) return CACHE[id];
    let g;
    if (CALCS[id]) {
      const ins = CALCS[id].inputs.map((i) => dash.data(i));
      const bad = ins.find((x) => x.status !== 'ok');
      if (bad) g = {status: bad.status};
      else { try { g = {status: 'ok', data: CALCS[id].fn(...ins.map((x) => x.data))}; } catch (e) { console.error(e); g = {status: 'error'}; } }
    } else g = DATA[id] || {status: 'loading'};
    CACHE[id] = g;
    return g;
  },
};
function renderAll() {
  CACHE = {};
  Object.keys(DRAWS).forEach((n) => dash.draw(n));
  ONDATA.forEach((f) => { try { f(); } catch (e) { console.error(e); } });
}
function transforme(id, j) {
  if (id === 'revenus') { majStructure(j.rows); majVue(); return j.rows; }
  if (id === 'todo' || id === 'videos' || id === 'reviews') return j.items;
  if (id === 'encours') { const rows = LOADERS.encours.fn({answer: j}); return rows; }
  return j;
}
async function charge(id) {
  try {
    const r = await fetch(SRC[id], {cache: 'no-store', headers: {Accept: 'application/json'}});
    if (!r.ok) throw new Error(r.status);
    const t = await r.text();
    if (RAW[id] === t && DATA[id] && DATA[id].status === 'ok') return false;
    const j = JSON.parse(t);
    RAW[id] = t;
    DATA[id] = {status: 'ok', data: transforme(id, j), meta: j};
    return true;
  } catch (e) {
    if (DATA[id] && DATA[id].status === 'ok') return false; // garde l'affichage en cas de coupure passagère
    DATA[id] = {status: 'error'};
    return true;
  }
}
async function rafraichit(ids) {
  const ch = await Promise.all((ids || Object.keys(SRC)).map(charge));
  if (ch.some(Boolean)) renderAll();
}

// ---------------------------------------------------------------- outils communs
const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const SVGNS = 'http://www.w3.org/2000/svg';
const sv = (tag, attrs) => { const e = document.createElementNS(SVGNS, tag); Object.keys(attrs || {}).forEach((k) => e.setAttribute(k, attrs[k])); return e; };
const MO = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const MOL = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const JS = ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'];

// ---------------------------------------------------------------- Argent : sélecteur de période façon « Temps d'écran »
// Jour | Semaine | Mois | Année | Total, puis un curseur défilant des périodes (la plus récente à droite).
// Tout est dérivé des dates du CSV : rien n'est codé en dur (semaine ISO lundi → dimanche, locale fr).
// Chaînes connues (ordre et couleurs fixes) : aucune par défaut, les chaînes apparaissent avec les données.
const CONNUES = [];
const COL_CONNUES = {};
const PALETTE = ['var(--c4)', 'var(--c5)', 'var(--c6)', 'var(--c7)', 'var(--c8)', 'var(--c9)'];
const GRANS = ['jour', 'semaine', 'mois', 'annee', 'total'];
let CH = CONNUES.slice();              // chaînes présentes, ordre stable
let MOIS = [];                         // 'AAAA-MM' présents (récap Total)
let KEYS = {jour: [], semaine: [], mois: [], annee: []};   // périodes proposées dans le curseur
let GRAN = 'mois';                     // granularité affichée
let PER = '';                          // clé de la période choisie ('' = la plus récente)
const hachage = (t) => { let h = 2166136261; for (const c of String(t)) { h ^= c.codePointAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
const COL = (c) => COL_CONNUES[c] || PALETTE[hachage(c) % PALETTE.length];
// Date du jour à Paris (window.__JOUR__ sert seulement aux tests).
const AUJ = (typeof window.__JOUR__ === 'string' && /^\d{4}-\d\d-\d\d$/.test(window.__JOUR__)) ? window.__JOUR__ : (() => {
  try { return new Intl.DateTimeFormat('fr-CA', {timeZone: (window.DASH_CONFIG && window.DASH_CONFIG.timezone) || undefined, year: 'numeric', month: '2-digit', day: '2-digit'}).format(new Date()); }
  catch (e) { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); } })();
const D = (s) => new Date(Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)));
const iso = (d) => d.toISOString().slice(0, 10);
const plus = (s, n) => { const d = D(s); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const lundi = (s) => plus(s, -((D(s).getUTCDay() + 6) % 7));
const finDuMois = (m) => new Date(Date.UTC(+m.slice(0, 4), +m.slice(5, 7), 0)).getUTCDate();
const cleDe = (g, d) => g === 'jour' ? d : g === 'semaine' ? lundi(d) : g === 'mois' ? d.slice(0, 7) : d.slice(0, 4);
function bornes(g, k) {
  if (g === 'jour') return [k, k];
  if (g === 'semaine') return [k, plus(k, 6)];
  if (g === 'mois') return [k + '-01', k + '-' + String(finDuMois(k)).padStart(2, '0')];
  return [k + '-01-01', k + '-12-31'];
}
function precedente(g, k) {
  if (g === 'jour') return plus(k, -1);
  if (g === 'semaine') return plus(k, -7);
  if (g === 'mois') { const y = +k.slice(0, 4), m = +k.slice(5, 7); return m === 1 ? (y - 1) + '-12' : y + '-' + String(m - 1).padStart(2, '0'); }
  return String(+k - 1);
}
function majStructure(rows) {
  const vues = new Set(), dates = new Set();
  rows.forEach((r) => { vues.add(r.chaine); if (/^\d{4}-\d\d-\d\d$/.test(r.date)) dates.add(r.date); });
  CH = CONNUES.filter((c) => vues.has(c)).concat([...vues].filter((c) => !CONNUES.includes(c)).sort((x, y) => x.localeCompare(y, 'fr')));
  const ds = [...dates].sort();
  MOIS = [...new Set(ds.map((d) => d.slice(0, 7)))];
  // périodes avec des données + la période courante (même vide, 0)
  ['jour', 'semaine', 'mois', 'annee'].forEach((g) => { AVEC[g] = new Set(ds.map((d) => cleDe(g, d))); KEYS[g] = [...new Set([...AVEC[g], cleDe(g, AUJ)])].sort(); });
}
const r2 = (v) => +(+v).toFixed(2);
const sum = (a, f) => a.reduce((s, x) => s + f(x), 0);
const fm = (v) => { const s = (+v).toFixed(2).split('.'); return s[0].replace(/\B(?=(\d{3})+(?!\d))/g, ' ') + ',' + s[1]; };
const JSC = ['dim.', 'lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.'];
const jour = (d) => { const n = +String(d).split('-')[2]; return n === 1 ? '1er' : String(n); };
const dj = (d) => { const p = String(d).split('-'); return jour(d) + ' ' + MO[+p[1] - 1]; };
const djl = (d) => JS[D(d).getUTCDay()] + ' ' + dj(d);
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const moisLong = (m) => cap(MOL[+m.slice(5, 7) - 1]) + ' ' + m.slice(0, 4);
const moisNom = (m) => MOL[+m.slice(5, 7) - 1];
function libSemaine(k, an) { const b = plus(k, 6), ma = k.slice(5, 7), mb = b.slice(5, 7), ya = k.slice(0, 4), yb = b.slice(0, 4);
  const fin = ' ' + MO[+mb - 1] + (an ? ' ' + yb : '');
  if (ya !== yb) return jour(k) + ' ' + MO[+ma - 1] + ' ' + ya + ' – ' + jour(b) + fin;
  return jour(k) + (ma !== mb ? ' ' + MO[+ma - 1] : '') + ' – ' + jour(b) + fin; }
// Libellé d'une période : complet (titre) ou court (pilule du curseur, relatif à aujourd'hui).
function libelle(g, k, court) {
  if (g === 'jour') {
    if (court) { if (k === AUJ) return 'Aujourd’hui'; if (k === plus(AUJ, -1)) return 'Hier'; }
    return JSC[D(k).getUTCDay()] + ' ' + jour(k) + ' ' + MO[+k.slice(5, 7) - 1] + (court && k.slice(0, 4) === AUJ.slice(0, 4) ? '' : ' ' + k.slice(0, 4)); }
  if (g === 'semaine') {
    if (court) { if (k === lundi(AUJ)) return 'Cette semaine'; if (k === plus(lundi(AUJ), -7)) return 'Semaine dernière'; }
    return libSemaine(k, !court || k.slice(0, 4) !== AUJ.slice(0, 4)); }
  if (g === 'mois') return moisLong(k);
  if (g === 'annee') return k;
  return 'Total';
}
const off = (prm) => String((prm && prm.masquees) || '').split(',').filter((c) => CH.includes(c));
let AVEC = {jour: new Set(), semaine: new Set(), mois: new Set(), annee: new Set()};   // périodes qui ont des données
// Par défaut : la période courante si elle a des données, sinon la plus récente qui en a (les gains arrivent avec un jour de retard).
const perActive = () => { const ks = KEYS[GRAN] || []; if (ks.includes(PER)) return PER; const c = cleDe(GRAN, AUJ);
  if (AVEC[GRAN] && AVEC[GRAN].has(c)) return c; const av = ks.filter((k) => AVEC[GRAN] && AVEC[GRAN].has(k)); return av.length ? av[av.length - 1] : ks[ks.length - 1]; };
const dansBornes = (rows, bs) => rows.filter((r) => r.date >= bs[0] && r.date <= bs[1]);
const du = (rows, k) => (k === 'all' || GRAN === 'total') && k === 'all' ? rows : (perActive() ? dansBornes(rows, bornes(GRAN, perActive())) : []);
function jours(rows, prm) {
  const o = off(prm), m = new Map();
  rows.forEach((r) => { if (!CH.includes(r.chaine)) return; let d = m.get(r.date); if (!d) { d = {date: r.date}; CH.forEach((c) => { d[c] = 0; }); m.set(r.date, d); } d[r.chaine] += (+r.eur || 0); });
  return [...m.values()].sort((a, b) => a.date < b.date ? -1 : 1).map((d) => { const x = {date: d.date}; CH.forEach((c) => { x[c] = r2(d[c]); }); x.total = r2(sum(CH.filter((c) => !o.includes(c)), (c) => d[c])); return x; });
}
function chaines(rows, prm) {
  const o = off(prm);
  const t = CH.map((c) => ({chaine: c, eur: r2(sum(rows.filter((r) => r.chaine === c), (r) => +r.eur || 0)), masquee: o.includes(c)}));
  const tot = sum(t.filter((x) => !x.masquee), (x) => x.eur);
  return t.map((x) => ({chaine: x.chaine, eur: x.eur, masquee: x.masquee, part: (x.masquee || !tot) ? 0 : Math.round(100 * x.eur / tot)})).sort((a, b) => (a.masquee - b.masquee) || (b.eur - a.eur));
}
const moy = (a) => a.length ? sum(a, (d) => d.total) / a.length : 0;
// Période en cours de remplissage : la dernière, si les données s'arrêtent avant sa fin.
function partielle(revenus) { if (GRAN === 'jour' || GRAN === 'total') return false; const k = perActive(); if (!k) return false;
  const bs = bornes(GRAN, k), ds = dansBornes(revenus, bs).map((r) => r.date).sort(); const fin = ds[ds.length - 1];
  return !!fin && fin < bs[1] && k === KEYS[GRAN][KEYS[GRAN].length - 1]; }
function kpis(rows, k, prm) {
  const j = jours(du(rows, k), prm); const ch = chaines(du(rows, k), prm)[0];
  const total = sum(j, (d) => d.total); const best = j.length ? j.reduce((a, d) => d.total > a.total ? d : a, j[0]) : null;
  let a = null, b = null, parJour = false;
  if (k === 'all') { if (j.length) { a = moy(j.slice(-7)); b = moy(j.slice(-14, -7)); } }
  else if (perActive()) { const pj = jours(dansBornes(rows, bornes(GRAN, precedente(GRAN, perActive()))), prm);
    parJour = partielle(rows);
    if (pj.length && j.length) { a = parJour ? moy(j) : total; b = parJour ? moy(pj) : sum(pj, (d) => d.total); } }
  return [{total: r2(total), jours: j.length, moyenne: j.length ? r2(total / j.length) : 0, leader: ch ? ch.chaine : '—', leader_eur: ch ? ch.eur : 0, leader_part: ch ? ch.part : 0,
    best_date: best ? best.date : '', best_total: best ? best.total : 0, tendance: b > 0 ? Math.round(100 * (a - b) / b) : null, par_jour: parJour}];
}
['m', 'all'].forEach((k) => {
  dash.calc('par_jour_' + k, {inputs: ['revenus'], fn: (revenus) => jours(du(revenus, k), dash.params())});
  dash.calc('par_chaine_' + k, {inputs: ['revenus'], fn: (revenus) => chaines(du(revenus, k), dash.params())});
  dash.calc('kpi_' + k, {inputs: ['revenus'], fn: (revenus) => kpis(revenus, k, dash.params())});
});
// Mois par mois (Total) : total, évolution vs mois précédent (par jour pour le mois en cours), cumul.
dash.calc('par_mois', {inputs: ['revenus'], fn: (revenus) => { let cumul = 0, avant = null;
  return MOIS.map((m) => { const j = jours(revenus.filter((r) => String(r.date).startsWith(m)), dash.params());
    const o = {mois: m, total: r2(sum(j, (d) => d.total)), jours: j.length};
    CH.forEach((c) => { o[c] = r2(sum(j, (d) => d[c])); });
    const fin = j.length ? j[j.length - 1].date : ''; o.partiel = m === MOIS[MOIS.length - 1] && fin !== '' && +fin.slice(8, 10) < finDuMois(m);
    o.moyenne = j.length ? o.total / j.length : 0;
    if (avant && avant.mois === precedente('mois', m)) { const base = o.partiel ? avant.moyenne : avant.total, val = o.partiel ? o.moyenne : o.total; o.evol = base > 0 ? Math.round(100 * (val - base) / base) : null; o.evol_par_jour = o.partiel; o.prec = avant.mois; }
    cumul += o.total; o.cumul = r2(cumul); avant = o; return o; }); }});
// Graphique de la période : barres par chaîne (jour), par jour (semaine, mois), par mois (année, total).
dash.calc('barres_m', {inputs: ['revenus'], fn: (revenus) => { const k = perActive(); if (!k) return [];
  const j = jours(dansBornes(revenus, bornes(GRAN, k)), dash.params()); const parDate = new Map(j.map((d) => [d.date, d]));
  const vide = () => { const x = {total: 0}; CH.forEach((c) => { x[c] = 0; }); return x; };
  if (GRAN === 'jour') { const d = parDate.get(k) || vide(); const o = off(dash.params());
    return CH.filter((c) => !o.includes(c)).map((c) => { const x = {lab: c.length > 9 ? c.slice(0, 8) + '…' : c, titre: c, total: d[c] || 0, seul: c}; CH.forEach((cc) => { x[cc] = cc === c ? (d[c] || 0) : 0; }); return x; }); }
  if (GRAN === 'semaine') return [0, 1, 2, 3, 4, 5, 6].map((i) => { const ds = plus(k, i); return Object.assign(vide(), parDate.get(ds) || {}, {lab: JSC[D(ds).getUTCDay()].slice(0, 3) + ' ' + (+ds.slice(8, 10)), titre: djl(ds)}); });
  if (GRAN === 'mois') return j.map((d) => Object.assign({}, d, {lab: String(+d.date.slice(8, 10)), titre: djl(d.date)}));
  return Array.from({length: 12}, (_, i) => { const m = k + '-' + String(i + 1).padStart(2, '0'); const x = vide();
    j.filter((d) => d.date.startsWith(m)).forEach((d) => { x.total += d.total; CH.forEach((c) => { x[c] += d[c]; }); });
    x.total = r2(x.total); return Object.assign(x, {lab: MO[i], titre: moisLong(m)}); }); }});

const PLAY = new Set();
const replay = () => { ['m', 'all'].forEach((k) => { PLAY.add('graph_' + k); PLAY.add('chaines_' + k); }); MOIS.forEach((m) => PLAY.add('mbar_' + m)); };
replay();
const vis = () => { const o = off(dash.params()); return CH.filter((c) => !o.includes(c)); };
function rowsOf(id, el) { const g = dash.data(id); if (el) el.classList.toggle('dash-skeleton', g.status === 'loading'); return g.status === 'ok' && Array.isArray(g.data) ? g.data : null; }
function word(name, id, f) { dash.draw(name, (el) => { const r = rowsOf(id); const v = r && r[0] ? f(r[0], el) : null; el.textContent = v == null ? '—' : v; }); }
const revenus = () => { const g = dash.data('revenus'); return g.status === 'ok' ? g.data : null; };

// Sélecteur Jour | Semaine | Mois | Année | Total (granularité gardée dans localStorage).
const LS_GRAN = 'jarvis.granularite';
try { const g = localStorage.getItem(LS_GRAN); if (GRANS.includes(g)) GRAN = g; } catch (e) { /* stockage indisponible */ }
const SEG = document.getElementById('granularite');
const RAIL = document.getElementById('curseur');
SEG.querySelectorAll('[data-gran]').forEach((b) => b.addEventListener('click', () => choisit(b.getAttribute('data-gran'), '', true)));
let RAIL_SIG = '';
function dessineSelecteur() {
  SEG.querySelectorAll('[data-gran]').forEach((b) => b.setAttribute('aria-selected', b.getAttribute('data-gran') === GRAN ? 'true' : 'false'));
  RAIL.hidden = GRAN === 'total';
  if (GRAN === 'total') return;
  const ks = KEYS[GRAN] || [], k = perActive();
  const sig = GRAN + '|' + ks.join(',') + '|' + AUJ;
  if (sig !== RAIL_SIG) { RAIL_SIG = sig; RAIL.replaceChildren();
    ks.forEach((key) => { const b = mk('button', 'rv-pil', libelle(GRAN, key, true)); b.type = 'button'; b.setAttribute('role', 'tab'); b.setAttribute('data-per', key);
      b.setAttribute('aria-label', libelle(GRAN, key, false)); b.addEventListener('click', () => choisit(GRAN, key, true)); RAIL.appendChild(b); }); }
  let sel = null;
  RAIL.querySelectorAll('[data-per]').forEach((b) => { const on = b.getAttribute('data-per') === k; b.setAttribute('aria-selected', on ? 'true' : 'false'); if (on) sel = b; });
  // la période choisie toujours au centre
  if (sel) requestAnimationFrame(() => { RAIL.scrollTo({left: sel.offsetLeft - (RAIL.clientWidth - sel.offsetWidth) / 2, behavior: 'instant'}); });
}
function choisit(g, k, link) {
  if (!GRANS.includes(g)) g = 'mois';
  if (g !== GRAN) { GRAN = g; try { localStorage.setItem(LS_GRAN, g); } catch (e) { /* rien */ } }
  PER = k && (KEYS[g] || []).includes(k) ? k : '';
  document.getElementById('vue-mois').hidden = GRAN === 'total';
  document.getElementById('vue-all').hidden = GRAN !== 'total';
  if (link) dash.setLink('vue-' + GRAN + (PER ? '-' + PER : ''));
  replay();
  const sec = document.getElementById(GRAN === 'total' ? 'vue-all' : 'vue-mois'); sec.style.animation = 'none'; void sec.offsetWidth; sec.style.animation = '';
  renderAll();
}
function go(m, link) { if (m === 'all') choisit('total', '', link); else choisit('mois', m, link); }
function majVue() {
  document.getElementById('vue-mois').hidden = GRAN === 'total';
  document.getElementById('vue-all').hidden = GRAN !== 'total';
}
// Chips des chaînes : générées d'après les données.
const CHIPS = document.getElementById('chaines');
let CHIPS_SIG = '';
function dessineChips() {
  const sig = CH.join('|');
  if (sig !== CHIPS_SIG) {
    CHIPS_SIG = sig; CHIPS.replaceChildren();
    CH.forEach((c) => { const b = mk('button', 'rv-chip', c); b.type = 'button'; b.setAttribute('data-ch', c); b.style.setProperty('--cc', COL(c));
      b.addEventListener('click', () => { let o = off(dash.params()); o = o.includes(c) ? o.filter((x) => x !== c) : o.concat(c); if (o.length >= CH.length) o = [];
        replay(); dash.setParams({masquees: o.join(',')}); });
      CHIPS.appendChild(b); });
  }
  const o = off(dash.params());
  CHIPS.querySelectorAll('[data-ch]').forEach((b) => { const h = o.includes(b.getAttribute('data-ch')); b.classList.toggle('off', h); b.setAttribute('aria-pressed', h ? 'false' : 'true'); });
}
document.querySelectorAll('.rv-reset').forEach((b) => { b.addEventListener('click', () => { replay(); dash.setParams({masquees: ''}); }); });
dash.onData(() => {
  majVue(); dessineSelecteur(); dessineChips();
  const o = off(dash.params());
  document.querySelectorAll('.rv-ctx-all').forEach((e) => { e.hidden = o.length > 0; });
  document.querySelectorAll('.rv-ctx-sans,.rv-reset').forEach((e) => { e.hidden = o.length === 0; });
});
dash.draw('sans', (el) => { el.textContent = off(dash.params()).join(' ni ') || '—'; });

// Textes de la période choisie.
const datesDe = (k) => { const r = revenus(); return r ? du(r, k).map((x) => x.date).sort() : []; };
dash.draw('lab_m', (el) => { if (GRAN === 'total' || !perActive()) return; const r = revenus();
  el.textContent = cap(libelle(GRAN, perActive(), false)) + (r && partielle(r) ? ' · en cours' : ''); });
dash.draw('per_m', (el) => { if (GRAN === 'total') return; const ds = datesDe('m');
  if (!ds.length) { el.textContent = 'aucun gain relevé sur cette période'; return; }
  if (GRAN === 'jour') { el.textContent = 'gains du ' + djl(ds[0]); return; }
  const a = ds[0], b = ds[ds.length - 1];
  el.textContent = a === b ? 'le ' + dj(a) : 'du ' + jour(a) + (a.slice(5, 7) !== b.slice(5, 7) ? ' ' + MO[+a.slice(5, 7) - 1] : '') + ' au ' + jour(b) + ' ' + moisNom(b); });
dash.draw('per_all', (el) => { const ds = datesDe('all'); if (!ds.length) return; const a = ds[0], b = ds[ds.length - 1];
  el.textContent = 'du ' + jour(a) + ' ' + moisNom(a) + (a.slice(0, 4) !== b.slice(0, 4) ? ' ' + a.slice(0, 4) : '') + ' au ' + jour(b) + ' ' + moisNom(b) + ' ' + b.slice(0, 4); });
const deLaPeriode = () => { const k = perActive(); if (!k) return ''; return GRAN === 'jour' ? 'du ' + jour(k) + ' ' + moisNom(k) : GRAN === 'semaine' ? 'de la semaine' : GRAN === 'mois' ? 'de ' + moisNom(k) : 'de ' + k; };
dash.draw('mname_m', (el) => { el.textContent = deLaPeriode(); });
dash.draw('say_m', (el) => { const r = rowsOf('kpi_m'); el.hidden = !(r && r[0] && r[0].total > 0); });
dash.draw('chname_m', (el) => { const k = perActive(); el.textContent = k ? libelle(GRAN, k, true).toLowerCase() : ''; });
dash.draw('gtitre_m', (el) => { el.textContent = GRAN === 'jour' ? 'Par chaîne' : GRAN === 'annee' ? 'Par mois' : 'Jour par jour'; });
dash.draw('tendl_m', (el) => { const k = perActive(); if (GRAN === 'total' || !k) return; const r = revenus();
  el.textContent = (r && partielle(r) ? 'par jour, ' : '') + 'contre ' + (GRAN === 'jour' ? 'la veille' : GRAN === 'semaine' ? 'la semaine d’avant' : GRAN === 'mois' ? moisNom(precedente('mois', k)) : precedente('annee', k)); });
// Tuiles : en vue Jour, « meilleur jour / par jour » n'ont pas de sens → meilleure chaîne / nombre de chaînes.
dash.draw('t1l_m', (el) => { el.textContent = GRAN === 'jour' ? 'Meilleure chaîne' : 'Meilleur jour'; });
dash.draw('t2l_m', (el) => { el.textContent = GRAN === 'jour' ? 'Chaînes' : 'Par jour'; });
word('best_m', 'kpi_m', (x) => GRAN === 'jour' ? fm(x.leader_eur) : (x.best_date ? fm(x.best_total) : null));
word('bestd_m', 'kpi_m', (x) => GRAN === 'jour' ? x.leader : (x.best_date ? dj(x.best_date) : null));
dash.draw('t1s_m', (el) => { el.textContent = GRAN === 'jour' ? '' : 'le '; });
word('moy_m', 'kpi_m', (x) => GRAN === 'jour' ? null : fm(x.moyenne));
dash.draw('t2v_m', (el) => { const r = rowsOf('par_chaine_m'); if (GRAN !== 'jour') { el.hidden = true; return; } el.hidden = false; el.textContent = r ? String(r.filter((c) => !c.masquee && c.eur > 0).length) : '—'; });
dash.draw('t2e_m', (el) => { el.hidden = GRAN === 'jour'; });
dash.draw('t2s_m', (el) => { const r = rowsOf('kpi_m'); el.replaceChildren(); if (GRAN === 'jour') { el.textContent = 'ont rapporté ce jour-là'; return; }
  el.append(document.createTextNode('en moyenne sur '), mk('b', '', r && r[0] ? String(r[0].jours) : '—'), document.createTextNode(' jours')); });
const nonReleve = (x) => /non relev/i.test(String(x.precision || ''));
dash.draw('cav_m', (el) => { const r = revenus(); el.hidden = true; if (!r || GRAN === 'total' || !perActive()) return;
  const rm = du(r, 'm'); const phr = [];
  CH.forEach((c) => { const rc = rm.filter((x) => x.chaine === c); const nr = rc.filter(nonReleve);
    if (rc.length && nr.length === rc.length) phr.push(c + ' n’a pas été relevé sur cette période : il compte pour 0 ' + CUR + '.');
    else if (nr.length) phr.push(c + ' n’a pas été relevé certains jours (' + nr.length + ' j, comptés 0 ' + CUR + ').'); });
  el.textContent = phr.join(' '); el.hidden = !phr.length; });
dash.draw('note_argent', (el) => { const r = revenus(); if (!r || !r.length) return;
  const t = ['Montants exacts, jour par jour, relevés sur les tableaux de bord des plateformes.'];
  const usd = r.filter((x) => String(x.devise).toUpperCase() === 'USD' && +x.montant_origine > 0);
  if (usd.length) { const noms = [...new Set(usd.map((x) => x.chaine))]; const taux = sum(usd, (x) => +x.eur) / sum(usd, (x) => +x.montant_origine);
    t.push(noms.join(' et ') + (noms.length > 1 ? ' sont payées' : ' est payée') + ' en dollars, convertie' + (noms.length > 1 ? 's' : '') + ' à environ ' + taux.toFixed(2).replace('.', ',') + ' ' + CUR + ' pour 1 $.'); }
  MOIS.forEach((m) => { CH.forEach((c) => { const rc = r.filter((x) => x.chaine === c && x.date.startsWith(m)); if (rc.length && rc.every(nonReleve)) t.push(c + ' n’a pas été relevé en ' + moisNom(m) + ' (compté 0 ' + CUR + '), donc les mois suivants paraissent plus forts qu’ils ne le sont vraiment.'); }); });
  const d0 = r.map((x) => x.date).sort()[0];
  t.push('Rien avant le ' + jour(d0) + ' ' + moisNom(d0) + ' sur ces chaînes. Les gains d’un jour apparaissent avec un jour de retard.');
  el.textContent = t.join(' '); });

// Mois par mois (Total)
dash.draw('mois_rows', (el) => { const r = rowsOf('par_mois'); el.replaceChildren(); if (!r) return;
  const max = Math.max(1e-9, ...r.map((m) => m.total));
  r.slice().reverse().forEach((x) => { const b = mk('button', 'rv-mrow'); b.type = 'button'; b.setAttribute('data-go', x.mois);
    b.addEventListener('click', () => { choisit('mois', x.mois, true); window.scrollTo({top: 0}); });
    const bw = mk('span', 'rv-mrow-b'); bw.setAttribute('aria-hidden', 'true');
    const bar = mk('span', 'rv-mbar' + (PLAY.delete('mbar_' + x.mois) ? ' rv-play' : '')); bar.style.width = Math.max(2, 100 * x.total / max) + '%';
    vis().forEach((c) => { if (!(x[c] > 0)) return; const i = mk('i'); i.style.flex = x[c] + ' 1 0'; i.style.background = COL(c); bar.appendChild(i); }); bw.appendChild(bar);
    const sub = mk('span', 'rv-mrow-s');
    if (x.evol != null) { sub.append(mk('b', x.evol > 0 ? 'rv-up' : x.evol < 0 ? 'rv-down' : '', (x.evol > 0 ? '+' : '') + x.evol + ' %'), document.createTextNode((x.evol_par_jour ? ' par jour' : '') + ' vs ' + MO[+x.prec.slice(5, 7) - 1])); }
    else sub.appendChild(document.createTextNode(x.prec ? '—' : 'premier mois'));
    if (x.partiel) sub.appendChild(document.createTextNode(' · en cours'));
    sub.appendChild(document.createTextNode(' · cumul ' + fm(x.cumul) + ' ' + CUR));
    b.append(mk('span', 'rv-mrow-n', cap(MO[+x.mois.slice(5, 7) - 1]) + ' ' + x.mois.slice(0, 4)), bw, mk('span', 'rv-mrow-v', fm(x.total) + ' ' + CUR), sub); el.appendChild(b); }); });

// Échelle « jolie » (même résultat que d3.scaleLinear().nice(3) / ticks(3)).
function pas(start, stop, count) {
  const step = (stop - start) / Math.max(0, count), power = Math.floor(Math.log10(step)), error = step / Math.pow(10, power);
  const f = error >= Math.sqrt(50) ? 10 : error >= Math.sqrt(10) ? 5 : error >= Math.sqrt(2) ? 2 : 1;
  return f * Math.pow(10, power);
}
function echelle(max) {
  let stop = max > 0 ? max : 1, prev;
  for (let i = 0; i < 10; i++) { const s = pas(0, stop, 3); if (s === prev) break; stop = Math.ceil(stop / s) * s; prev = s; }
  const s = pas(0, stop, 3), ticks = [];
  for (let v = 0; v <= stop + s * 1e-9; v += s) ticks.push(+v.toFixed(10));
  return {stop, ticks};
}

['m', 'all'].forEach((k) => {
  dash.draw('hero_' + k, (el) => { const r = rowsOf('kpi_' + k, el); el.replaceChildren(); if (!r || !r[0]) { el.textContent = '—'; return; }
    const s = fm(r[0].total).split(','); el.append(mk('span', '', s[0]), mk('span', 'rv-dec', ',' + s[1] + ' ' + CUR)); });
  word('leader_' + k, 'kpi_' + k, (x) => x.leader);
  word('lpart_' + k, 'kpi_' + k, (x) => String(x.leader_part));
  word('tend_' + k, 'kpi_' + k, (x, el) => { const t = x.tendance; el.classList.toggle('rv-up', t > 0); el.classList.toggle('rv-down', t < 0); return t == null ? null : (t > 0 ? '+' : '') + t + ' %'; });
  if (k === 'all') { word('best_all', 'kpi_all', (x) => fm(x.best_total)); word('bestd_all', 'kpi_all', (x) => dj(x.best_date));
    word('moy_all', 'kpi_all', (x) => fm(x.moyenne)); word('nj_all', 'kpi_all', (x) => String(x.jours)); }
  dash.draw('barre_' + k, (el) => { const r = rowsOf('par_chaine_' + k); el.replaceChildren(); if (!r) return;
    r.forEach((x) => { if (x.masquee || !(x.eur > 0)) return; const i = mk('i'); i.style.flex = x.eur + ' 1 0'; i.style.background = COL(x.chaine); el.appendChild(i); }); });
  dash.draw('chaines_' + k, (el) => { const g = dash.data('par_chaine_' + k); el.replaceChildren(); el.classList.remove('rv-play');
    if (g.status === 'error') { el.textContent = 'Les chaînes n’ont pas pu se charger.'; return; }
    const r = g.status === 'ok' && Array.isArray(g.data) ? g.data : null; if (!r) return;
    if (PLAY.delete('chaines_' + k)) { void el.offsetWidth; el.classList.add('rv-play'); }
    r.filter((x) => x.masquee || x.eur > 0).forEach((x) => { const row = mk('div', 'rv-ch' + (x.masquee ? ' off' : '')); row.style.setProperty('--cc', COL(x.chaine));
      const tr = mk('span', 'rv-tr'); const fl = mk('i', 'rv-fl'); fl.style.width = x.part + '%'; tr.appendChild(fl);
      row.append(mk('i', 'rv-sw'), mk('span', 'rv-ch-n', x.chaine), mk('span', 'rv-ch-p', x.masquee ? '' : x.part + ' %'), mk('b', 'rv-ch-v', x.masquee ? 'masquée' : fm(x.eur) + ' ' + CUR), tr); el.appendChild(row); }); });
  // Barres empilées par chaîne ; en Total une barre par mois + cumul en trait fin.
  dash.draw('graph_' + k, (el) => {
    const parMois = k === 'all';
    const g = dash.data(parMois ? 'par_mois' : 'barres_m'); el.classList.toggle('dash-skeleton', g.status === 'loading'); el.replaceChildren();
    if (g.status === 'error') { el.textContent = 'Le graphique n’a pas pu se charger.'; return; }
    let r = g.status === 'ok' && Array.isArray(g.data) ? g.data : null; if (!r || !r.some((d) => d.total > 0)) { if (g.status !== 'loading') el.appendChild(mk('p', 'rv-empty', 'Aucun gain sur cette période.')); return; }
    if (parMois) { const ans = r[0].mois.slice(0, 4) !== r[r.length - 1].mois.slice(0, 4);
      r = r.map((d) => Object.assign({}, d, {lab: MO[+d.mois.slice(5, 7) - 1] + (ans ? ' ' + d.mois.slice(2, 4) : ''), titre: moisLong(d.mois) + (d.partiel ? ' · en cours' : '')})); }
    if (el.offsetParent === null) return; // vue cachée : dessinée quand on l'ouvre (largeur connue)
    const v = vis(); const W = Math.max(240, el.clientWidth), H = 240, m = {t: 46, r: parMois ? 12 : 6, b: 24, l: 30};
    const play = PLAY.delete('graph_' + k);
    const label = parMois ? 'Revenus par mois, en euros, empilés par chaîne, avec le cumul en trait fin'
      : 'Revenus ' + (GRAN === 'jour' ? 'par chaîne' : GRAN === 'annee' ? 'par mois' : 'par jour') + ', ' + libelle(GRAN, perActive(), false) + ', en euros';
    const svg = sv('svg', {class: 'rv-svg' + (play ? ' rv-grow' : ''), width: W, height: H, viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': label});
    // bandes (d3.scaleBand, paddingInner .22, paddingOuter .12, align .5)
    const n = r.length, pi = 0.22, po = 0.12, span = (W - m.r) - m.l;
    const st = span / Math.max(1, n - pi + po * 2), bw = st * (1 - pi), x0 = m.l + (span - st * (n - pi)) / 2;
    const xa = (i) => x0 + st * i;
    const sc = echelle(Math.max(0, ...r.map((d) => d.total)));
    const y = (val) => (H - m.b) - (val / sc.stop) * ((H - m.b) - m.t);
    const gg = sv('g'), gt = sv('g'), gx = sv('g');
    sc.ticks.forEach((t) => { gg.appendChild(sv('line', {class: 'rv-grid', x1: m.l, x2: W - m.r, y1: y(t), y2: y(t)}));
      const tx = sv('text', {x: m.l - 6, y: y(t) + 4, 'text-anchor': 'end'}); tx.textContent = String(t); gt.appendChild(tx); });
    const larg = Math.max(...r.map((d) => String(d.lab).length)) * 6.5 + 8;
    const every = Math.ceil(r.length / Math.max(1, Math.floor((W - m.l - m.r) / Math.max(26, larg))));
    r.forEach((d, i) => { if (i % every) return; const tx = sv('text', {x: xa(i) + bw / 2, y: H - 7, 'text-anchor': 'middle'}); tx.textContent = d.lab; gx.appendChild(tx); });
    svg.append(gg, gt, gx);
    const gc = sv('g'); const cols = [];
    r.forEach((d, i) => { const c = sv('g', {class: 'rv-col'}); c.style.animationDelay = (i * 14) + 'ms'; let y0 = 0;
      v.forEach((ch) => { const val = d[ch]; if (!(val > 0)) return;
        const rc = sv('rect', {x: xa(i), width: bw, y: y(y0 + val), height: Math.max(0, y(y0) - y(y0 + val))}); rc.style.fill = COL(ch); c.appendChild(rc); y0 += val; });
      gc.appendChild(c); cols.push(c); });
    svg.appendChild(gc);
    if (bw >= 24) { const gv = sv('g'); r.forEach((d, i) => { if (!(d.total > 0)) return; const tx = sv('text', {class: 'rv-val', x: xa(i) + bw / 2, y: y(d.total) - 5, 'text-anchor': 'middle'}); tx.textContent = String(Math.round(d.total)); gv.appendChild(tx); }); svg.appendChild(gv); }
    if (parMois) {  // cumul : trait fin sur sa propre échelle
      const cmax = Math.max(1e-9, ...r.map((d) => d.cumul)); const yc = (val) => (H - m.b) - (val / cmax) * ((H - m.b) - (m.t - 26));
      const gl = sv('g', {class: 'rv-cumul'}); gl.appendChild(sv('polyline', {points: r.map((d, i) => (xa(i) + bw / 2).toFixed(1) + ',' + yc(d.cumul).toFixed(1)).join(' '), fill: 'none'}));
      r.forEach((d, i) => gl.appendChild(sv('circle', {cx: xa(i) + bw / 2, cy: yc(d.cumul), r: 2.5})));
      const last = r[r.length - 1]; const tl = sv('text', {class: 'rv-cumul-t', x: Math.min(W - 2, xa(r.length - 1) + bw / 2), y: yc(last.cumul) - 7, 'text-anchor': 'end'});
      tl.textContent = 'cumul ' + fm(last.cumul) + ' ' + CUR; gl.appendChild(tl); svg.appendChild(gl); }
    el.appendChild(svg);
    const tip = mk('div', 'rv-tip'); tip.hidden = true; el.appendChild(tip);
    const show = (i) => { const d = r[i]; cols.forEach((c, j) => c.classList.toggle('dim', j !== i));
      tip.replaceChildren(mk('div', 'rv-tip-d', d.titre), mk('div', 'rv-tip-t', fm(d.total) + ' ' + CUR));
      if (v.length > 1 && !d.seul) v.forEach((c) => { const l = mk('div', 'rv-tip-l'); const s = mk('i'); s.style.background = COL(c); l.append(s, mk('span', '', c), mk('b', '', fm(d[c] || 0) + ' ' + CUR)); tip.appendChild(l); });
      if (parMois) { const l = mk('div', 'rv-tip-l'); l.append(mk('i', 'rv-tip-cumul'), mk('span', '', 'cumul'), mk('b', '', fm(d.cumul) + ' ' + CUR)); tip.appendChild(l); }
      tip.hidden = false; const tw = tip.offsetWidth, th = tip.offsetHeight, cx = xa(i) + bw / 2;
      tip.style.left = Math.max(2, Math.min(W - tw - 2, cx - tw / 2)) + 'px'; tip.style.top = Math.max(0, y(d.total) - th - 8) + 'px'; };
    const at = (ev) => { const px = ev.clientX - svg.getBoundingClientRect().left; return Math.max(0, Math.min(r.length - 1, Math.floor((px - xa(0) + (st - bw) / 2) / st))); };
    svg.addEventListener('pointerdown', (ev) => show(at(ev)));
    svg.addEventListener('pointermove', (ev) => show(at(ev)));
    svg.addEventListener('pointerleave', (ev) => { if (ev.pointerType === 'mouse') { tip.hidden = true; cols.forEach((c) => c.classList.remove('dim')); } });
  });
});

// ---------------------------------------------------------------- pages, En cours, To-do (plus.js de l'artifact)
const quand = (s) => { const mm = /^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d))?/.exec(String(s || '')); if (!mm) return ''; return (+mm[3]) + ' ' + MO[+mm[2] - 1] + (mm[4] ? ' à ' + (+mm[4]) + ' h ' + mm[5] : ''); };
function page(p, link) {
  document.querySelectorAll('.rv-page').forEach((s) => { s.hidden = s.id !== p; });
  document.querySelectorAll('.rv-nav [data-page]').forEach((b) => { b.setAttribute('aria-selected', b.getAttribute('data-page') === p ? 'true' : 'false'); });
  if (link) dash.setLink(p);
  if (p === 'argent') renderAll();
  if (p === 'revue' && window.revueOuverte) window.revueOuverte();
  else if (window.revuePause) window.revuePause();
}
document.querySelectorAll('.rv-nav [data-page]').forEach((b) => { b.addEventListener('click', () => { page(b.getAttribute('data-page'), true); }); });

dash.loader('encours', {fn: ({answer}) => {
  const a = Array.isArray(answer) ? answer : (answer && Array.isArray(answer.rows) ? answer.rows : []); const t = (v) => (v == null ? '' : String(v).trim());
  return a.map((r, i) => ({video: t(r.video), compte: t(r.compte), ordre: +r.ordre || i + 1, tache: t(r.tache), statut: t(r.statut), agent: t(r.agent), lien: t(r.lien), mis_a_jour: t(r.mis_a_jour), livraison: t(r.livraison)})); }});
const st = (s) => { const v = String(s || '').toLowerCase().trim(); return v === 'fait' ? 'fait' : v === 'en cours' ? 'cours' : v === 'attend user' ? 'user' : (v === 'bloqué' || v === 'bloque') ? 'bloque' : 'afaire'; };
const LIB = {fait: 'fait', cours: 'en cours', user: 'attend ton avis', bloque: 'bloqué', afaire: 'à faire'};
dash.calc('encours_resume', {inputs: ['encours'], fn: (encours) => {
  const n = (k) => encours.filter((r) => st(r.statut) === k).length;
  return [{taches: encours.length, videos: new Set(encours.map((r) => r.video)).size, faites: n('fait'), en_cours: n('cours'), attend_user: n('user'), bloquees: n('bloque'), a_faire: n('afaire')}]; }});
const un = (name, id, field) => { dash.draw(name, (el) => { const g = dash.data(id); const r = g.status === 'ok' && Array.isArray(g.data) ? g.data[0] : null; el.textContent = r ? String(r[field]) : '—'; }); };
un('ec_faites', 'encours_resume', 'faites'); un('ec_total', 'encours_resume', 'taches'); un('ec_videos', 'encours_resume', 'videos'); un('ec_attend', 'encours_resume', 'attend_user');
dash.draw('note_encours', (el) => { const g = DATA.encours; el.hidden = !(g && g.status === 'ok' && g.meta && g.meta.exemple); });

let FILTRE = '';
// Heure de livraison estimée par l'agent (« HH:MM ») ; « en retard » si elle est passée et que tout n'est pas fait.
function livraisonEl(ts) {
  if (ts.every((t) => st(t.statut) === 'fait')) return mk('p', 'rv-eta ok', 'Livrée');
  const h = (ts.find((t) => t.livraison) || {}).livraison; const m = /(\d{1,2}):(\d\d)$/.exec(h || '');
  if (!m) return mk('p', 'rv-eta', 'Heure de livraison : pas encore estimée');
  const d = new Date(); const retard = d.getHours() * 60 + d.getMinutes() > +m[1] * 60 + +m[2];
  return mk('p', 'rv-eta' + (retard ? ' tard' : ''), 'Livraison estimée vers ' + (+m[1]) + ' h ' + m[2] + (retard ? ' (en retard)' : ''));
}
document.querySelectorAll('.rv-fchip[data-st]').forEach((b) => { b.addEventListener('click', () => { FILTRE = b.getAttribute('data-st');
  document.querySelectorAll('.rv-fchip[data-st]').forEach((o) => { o.setAttribute('aria-pressed', o === b ? 'true' : 'false'); }); dash.draw('encours'); }); });
dash.draw('encours', (el) => { const g = dash.data('encours'); el.classList.toggle('dash-skeleton', g.status === 'loading'); el.replaceChildren();
  if (g.status === 'error') { el.appendChild(mk('p', 'rv-empty', 'Les tâches n’ont pas pu se charger.')); return; }
  const r = g.status === 'ok' && Array.isArray(g.data) ? g.data : null; if (!r) return;
  const groups = new Map(); r.forEach((x) => { const k = x.video || 'Sans titre'; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(x); });
  let shown = 0;
  groups.forEach((all, name) => { const ts = all.slice().sort((a, b) => a.ordre - b.ordre); const vs = FILTRE ? ts.filter((t) => st(t.statut) === FILTRE) : ts; if (!vs.length || ts.every((t) => st(t.statut) === 'fait')) return; shown++;
    const card = mk('article', 'rv-g'); const done = ts.filter((t) => st(t.statut) === 'fait').length;
    const h = mk('div', 'rv-g-h'); h.append(mk('span', 'rv-g-n', name), mk('span', 'rv-g-x', done + '/' + ts.length + ' étapes'));
    const prog = mk('div', 'rv-prog'); prog.setAttribute('role', 'img'); prog.setAttribute('aria-label', done + ' étapes faites sur ' + ts.length);
    ts.forEach((t) => { prog.appendChild(mk('i', 's-' + st(t.statut))); });
    const ul = mk('ul', 'rv-ts');
    vs.forEach((t) => { const k = st(t.statut); const li = mk('li', 'rv-t s-' + k); li.append(mk('span', 'rv-t-n', t.tache), mk('span', 'rv-pill s-' + k, LIB[k]));
      const m = mk('span', 'rv-t-m'); const bits = [t.agent, quand(t.mis_a_jour)].filter(Boolean).join(' · '); if (bits) m.appendChild(document.createTextNode(bits));
      if (t.lien) { if (bits) m.appendChild(document.createTextNode(' · '));
        if (/^https:\/\//.test(t.lien)) { const a = mk('a', '', 'ouvrir'); a.href = t.lien; a.target = '_blank'; a.rel = 'noopener noreferrer'; m.appendChild(a); } else m.appendChild(mk('code', '', t.lien)); }
      if (m.childNodes.length) li.appendChild(m); ul.appendChild(li); });
    card.append(h, mk('span', 'rv-g-c', ts[0].compte), livraisonEl(ts), prog, ul); el.appendChild(card); });
  const nb = document.querySelector('[data-draw="nb_encours"]'); if (nb) { const n = [...groups.values()].filter((ts) => ts.some((t) => st(t.statut) !== 'fait')).length; nb.textContent = n ? String(n) : ''; }
  if (!shown) el.appendChild(mk('p', 'rv-empty', FILTRE ? 'Aucune étape avec ce statut.' : 'Rien en cours pour l’instant.'));
});

// To-do → En cours → Terminé. La page ajoute et supprime ; seul Jarvis change les statuts (jeton, todo_cli).
const statutDe = (x) => (x.statut === 'en_cours' || x.statut === 'termine') ? x.statut : (x.fait === true || x.fait === 'true') ? 'termine' : 'a_faire';
const txtDe = (x) => String(x.texte == null ? '' : x.texte);
async function enregistre(methode, url, corps) {
  let ok = true;
  try {
    const r = await fetch(url, {method: methode, headers: {'Content-Type': 'application/json', Accept: 'application/json'}, body: corps == null ? undefined : JSON.stringify(corps)});
    if (!r.ok) throw new Error(r.status);
  } catch (e) { ok = false; }
  document.querySelectorAll('#todo-err').forEach((p) => { p.hidden = ok; });
  if (ok) await rafraichit(['todo']);
  return ok;
}
dash.calc('todo_resume', {inputs: ['todo'], fn: (todo) => { const n = (k) => todo.filter((x) => x.pour !== 'user' && statutDe(x) === k).length;
  return [{a_faire: n('a_faire'), en_cours: n('en_cours'), faites: n('termine')}]; }});
un('td_reste', 'todo_resume', 'a_faire'); un('td_cours', 'todo_resume', 'en_cours'); un('td_fait', 'todo_resume', 'faites');
un('tc_nb', 'todo_resume', 'en_cours'); un('tt_nb', 'todo_resume', 'faites');
const pluriel = (name, field, suf) => { dash.draw(name, (el) => { const g = dash.data('todo_resume'); const r = g.status === 'ok' ? g.data[0] : null; el.textContent = r && r[field] < 2 ? '' : suf; }); };
pluriel('tc_s', 'en_cours', 's'); pluriel('tt_s', 'faites', 's'); pluriel('tt_s2', 'faites', 's');
// compteurs dans les onglets
[['nb_afaire', 'a_faire'], ['nb_termine', 'faites']].forEach(([name, f]) => {
  dash.draw(name, (el) => { const g = dash.data('todo_resume'); const r = g.status === 'ok' ? g.data[0] : null; el.textContent = r && r[f] ? String(r[f]) : ''; }); });

document.querySelectorAll('#todo-form').forEach((f) => { f.addEventListener('submit', (ev) => { ev.preventDefault();
  const inp = f.querySelector('input[name="texte"]'); if (!inp) return; const t = inp.value.trim().slice(0, 200); if (!t) return; inp.value = '';
  enregistre('POST', '/api/todo', {texte: t}).then((ok) => { if (!ok && !inp.value) inp.value = t; }); }); });

// Note : une ligne de contexte ; un lien https devient « ouvrir », un chemin s'affiche en code.
function noteEl(cls, note, bits) {
  const m = mk('p', cls); if (bits) m.appendChild(document.createTextNode(bits));
  const n = String(note || '');
  if (n) { if (bits) m.appendChild(document.createTextNode(' · '));
    const u = /^(.*?)(https:\/\/\S+)(.*)$/.exec(n);
    if (u) { if (u[1]) m.appendChild(document.createTextNode(u[1])); const a = mk('a', '', 'ouvrir'); a.href = u[2]; a.target = '_blank'; a.rel = 'noopener noreferrer'; m.appendChild(a); if (u[3]) m.appendChild(document.createTextNode(u[3])); }
    else if (/^[\w./~-]+\/[\w./~-]+$/.test(n)) m.appendChild(mk('code', '', n));
    else m.appendChild(document.createTextNode(n)); }
  return m.childNodes.length ? m : null;
}
function lesTodos(el) { const g = dash.data('todo'); el.classList.toggle('dash-skeleton', g.status === 'loading'); el.replaceChildren();
  if (g.status === 'error') { el.appendChild(mk(el.tagName === 'UL' ? 'li' : 'p', 'rv-empty', 'La liste n’a pas pu se charger.')); return null; }
  return g.status === 'ok' && Array.isArray(g.data) ? g.data : null; }

// La ta liste : ses cases à lui. Ce qu'il a coché aujourd'hui reste visible (barré) pour pouvoir décocher.
dash.draw('todo_user', (el) => { const r = lesTodos(el); if (!r) return;
  const d = new Date(); const auj = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  const rows = r.filter((x) => x.pour === 'user' && (statutDe(x) !== 'termine' || String(x.termine_le || '').slice(0, 10) === auj))
    .sort((a, b) => (statutDe(a) === 'termine') - (statutDe(b) === 'termine') || a.id - b.id);
  if (!rows.length) { el.appendChild(mk('li', 'rv-empty', 'Rien pour toi.')); return; }
  rows.forEach((x) => { const fait = statutDe(x) === 'termine'; const li = mk('li', 'rv-td' + (fait ? ' done' : ''));
    const lab = mk('label', 'rv-chk'); const box = mk('input'); box.type = 'checkbox'; box.checked = fait;
    box.addEventListener('change', () => { box.disabled = true; enregistre('PATCH', '/api/todo/' + encodeURIComponent(x.id), {fait: box.checked}).then((ok) => { if (!ok) { box.disabled = false; box.checked = fait; } }); });
    const body = mk('div', 'rv-td-b'); body.appendChild(mk('span', 'rv-td-t', txtDe(x))); const n = noteEl('rv-k-m', x.note, ''); if (n) body.appendChild(n);
    lab.append(box, body); li.appendChild(lab); el.appendChild(li); }); });

// À faire : texte + supprimer (en deux touches). Pas de case à cocher : Jarvis coche.
dash.draw('todo_afaire', (el) => { const r = lesTodos(el); if (!r) return;
  const rows = r.filter((x) => x.pour !== 'user' && statutDe(x) === 'a_faire').sort((a, b) => String(b.cree || '').localeCompare(String(a.cree || '')));
  if (!rows.length) { el.appendChild(mk('li', 'rv-empty', 'Rien à faire. Ajoute une ligne au-dessus.')); return; }
  rows.forEach((x) => { const txt = txtDe(x); const li = mk('li', 'rv-td nb');
    const body = mk('div', 'rv-td-b'); body.appendChild(mk('span', 'rv-td-t', txt)); const n = noteEl('rv-k-m', x.note, ''); if (n) body.appendChild(n);
    const del = mk('button', 'rv-del', '✕'); del.type = 'button'; del.setAttribute('aria-label', 'Supprimer : ' + txt);
    del.addEventListener('click', () => { if (!del.classList.contains('sur')) { del.classList.add('sur'); del.textContent = 'Supprimer ?'; setTimeout(() => { del.classList.remove('sur'); del.textContent = '✕'; }, 3000); return; }
      del.disabled = true; enregistre('DELETE', '/api/todo/' + encodeURIComponent(x.id)).then((ok) => { if (!ok) del.disabled = false; }); });
    li.append(body, del); el.appendChild(li); }); });

// En cours : une carte par tâche, en lecture seule.
dash.draw('todo_encours', (el) => { const r = lesTodos(el); if (!r) return;
  const rows = r.filter((x) => x.pour !== 'user' && statutDe(x) === 'en_cours').sort((a, b) => String(b.commence_le || b.mis_a_jour || '').localeCompare(String(a.commence_le || a.mis_a_jour || '')));
  if (!rows.length) { el.appendChild(mk('p', 'rv-empty', 'Aucune tâche en cours pour l’instant.')); return; }
  rows.forEach((x) => { const card = mk('article', 'rv-g');
    const h = mk('div', 'rv-g-h'); h.append(mk('p', 'rv-k-n', txtDe(x)), mk('span', 'rv-pill s-cours', 'en cours')); card.appendChild(h);
    const depuis = quand(x.commence_le || x.mis_a_jour); const n = noteEl('rv-k-m', x.note, depuis ? 'depuis le ' + depuis : ''); if (n) card.appendChild(n);
    el.appendChild(card); }); });

// Terminé : regroupé par jour (termine_le), plus récent en haut, lecture seule.
dash.draw('todo_termine', (el) => { const r = lesTodos(el); if (!r) return;
  const rows = r.filter((x) => x.pour !== 'user' && statutDe(x) === 'termine').sort((a, b) => String(b.termine_le || b.fait_le || '').localeCompare(String(a.termine_le || a.fait_le || '')));
  if (!rows.length) { el.appendChild(mk('p', 'rv-empty', 'Rien de terminé pour l’instant.')); return; }
  const jours = new Map(); rows.forEach((x) => { const k = String(x.termine_le || x.fait_le || '').slice(0, 10) || '?'; if (!jours.has(k)) jours.set(k, []); jours.get(k).push(x); });
  jours.forEach((items, k) => { const card = mk('section', 'rv-card rv-day'); const lab = /^\d{4}-\d\d-\d\d$/.test(k) ? djl(k) : 'Date inconnue';
    const h2 = mk('h2', 'rv-card-h', lab.charAt(0).toUpperCase() + lab.slice(1)); h2.appendChild(mk('span', '', items.length + (items.length > 1 ? ' tâches' : ' tâche'))); card.appendChild(h2);
    const ul = mk('ul', 'rv-todo');
    items.forEach((x) => { const li = mk('li', 'rv-td ro done'); const dot = mk('span', 'rv-dot s-termine', '✓'); dot.setAttribute('aria-hidden', 'true');
      const body = mk('div', 'rv-td-b'); body.appendChild(mk('span', 'rv-td-t', txtDe(x)));
      const hm = /T(\d\d):(\d\d)/.exec(String(x.termine_le || '')); const n = noteEl('rv-k-m', x.note, hm ? 'à ' + (+hm[1]) + ' h ' + hm[2] : ''); if (n) body.appendChild(n);
      const lv = lienLivraison(txtDe(x)); if (lv) body.appendChild(lv); li.append(dot, body); ul.appendChild(li); });
    card.appendChild(ul); el.appendChild(card); }); });

// ---------------------------------------------------------------- Vidéos livrées + avis
// L'utilisateur regarde, télécharge et écrit son avis ; il ne supprime jamais une vidéo (Jarvis seul, avec le jeton).
const LS_VU = 'jarvis.vu.';
const vu = (nom) => { try { return localStorage.getItem(LS_VU + nom) === '1'; } catch (e) { return false; } };
const marqueVu = (nom) => { try { localStorage.setItem(LS_VU + nom, '1'); } catch (e) { /* rien */ } ['avoir_nb', 'avoir_say', 'nb_avoir'].forEach((n) => dash.draw(n));
  document.querySelectorAll('.rv-liv[data-nom="' + CSS.escape(nom) + '"] .rv-new').forEach((e) => e.remove()); };
const lesVideos = () => { const g = dash.data('videos'); return g.status === 'ok' && Array.isArray(g.data) ? g.data : null; };
const lesAvis = () => { const g = dash.data('reviews'); return g.status === 'ok' && Array.isArray(g.data) ? g.data : null; };
// une entrée par vidéo (toutes ses versions), livraison la plus récente en haut
function groupesVideos() { const r = lesVideos(); if (!r) return null; const m = new Map();
  r.slice().sort((a, b) => String(b.date).localeCompare(String(a.date))).forEach((x) => { const k = x.video || x.nom; if (!m.has(k)) m.set(k, []); m.get(k).push(x); });
  return [...m.entries()].map(([video, versions]) => ({video, versions, derniere: versions[0]})); }
const ancre = (video) => 'liv-' + hachage(video).toString(36);
const taille = (o) => o >= 1048576 ? (o / 1048576).toFixed(o >= 104857600 ? 0 : 1).replace('.', ',') + ' Mo' : Math.max(1, Math.round(o / 1024)) + ' Ko';
const duree = (s) => { s = Math.round(+s || 0); return s ? Math.floor(s / 60) + ' min ' + String(s % 60).padStart(2, '0') : ''; };
function dansCombien(iso) { const t = Date.parse(iso); if (!t) return ''; const h = Math.ceil((t - Date.now()) / 3600000);
  return h <= 1 ? 'retirée dans moins d’1 h' : 'retirée dans ' + h + ' h'; }
const nonVues = () => { const gs = groupesVideos(); return gs ? gs.filter((g) => !vu(g.derniere.nom)).length : 0; };
dash.draw('nb_avoir', (el) => { const n = nonVues(); el.textContent = n ? String(n) : ''; el.setAttribute('aria-label', n ? n + ' vidéo' + (n > 1 ? 's' : '') + ' à voir' : ''); });
dash.draw('avoir_nb', (el) => { const gs = groupesVideos(); el.textContent = gs && gs.length ? String(gs.length) : ''; });
dash.draw('avoir_say', (el) => { const gs = groupesVideos(); el.replaceChildren();
  if (!gs) { el.textContent = dash.data('videos').status === 'error' ? 'Les vidéos n’ont pas pu se charger.' : '—'; return; }
  if (!gs.length) { el.textContent = 'Aucune vidéo à voir pour l’instant. Jarvis les dépose ici dès qu’un montage est prêt.'; return; }
  const n = nonVues(); el.append(mk('b', '', gs.length + ' vidéo' + (gs.length > 1 ? 's' : '') + ' à voir'), document.createTextNode(n ? ', dont ' + n + ' pas encore ouverte' + (n > 1 ? 's' : '') + '.' : ', toutes ouvertes.')); });

// Envoi d'un avis (texte ou vocal). `nom` = fichier livré : la vidéo passe « terminée » et quitte le site 24 h plus tard.
// Mise à jour optimiste : la carte « en cours » passe tout de suite à « fait » (même règle que le serveur pour
// les noms identiques ; le serveur confirme ensuite avec la carte qu'il a vraiment trouvée).
const cleNom = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
function marqueEtapeAvis(carte) {
  const g = DATA.encours; if (!carte || !g || g.status !== 'ok' || !Array.isArray(g.data)) return false;
  const t = g.data.filter((r) => r.video === carte).sort((a, b) => a.ordre - b.ordre).find((r) => cleNom(r.tache).split(' ').includes('avis'));
  if (!t || st(t.statut) === 'fait') return false;
  t.statut = 'fait'; t.agent = 'Moi'; t.mis_a_jour = new Date().toISOString().slice(0, 19); return true;
}
function avisOptimiste(corps, carteServeur) {
  let change = false;
  const g = DATA.encours; const cartes = g && g.status === 'ok' && Array.isArray(g.data) ? [...new Set(g.data.map((r) => r.video))] : [];
  const carte = carteServeur || (() => { const k = cleNom(corps.video); const hits = cartes.filter((c) => cleNom(c) === k); return hits.length === 1 ? hits[0] : ''; })();
  change = marqueEtapeAvis(carte) || change;
  const vs = lesVideos(); const vue = vs && corps.nom ? vs.find((x) => x.nom === corps.nom) : null;
  if (vue) { const q = new Date(); vs.forEach((x) => { if (x.video === vue.video && !x.termine_le) { x.termine_le = q.toISOString(); x.retrait_le = new Date(q.getTime() + 24 * 3600000).toISOString(); change = true; } }); }
  if (change) renderAll();
}
async function envoieAvis(corps, err) {
  let ok = true, it = null;
  try { const r = await fetch('/api/reviews', {method: 'POST', headers: {'Content-Type': 'application/json', Accept: 'application/json'}, body: JSON.stringify(corps)}); if (!r.ok) throw new Error(r.status); it = await r.json().catch(() => null); }
  catch (e) { ok = false; }
  if (err) err.hidden = ok;
  if (ok && it && it.carte) avisOptimiste(corps, it.carte);
  await rafraichit(['videos', 'reviews', 'encours']); return ok;
}
const EXT_AUDIO = {'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a', 'audio/aac': 'm4a', 'audio/webm': 'webm', 'audio/ogg': 'ogg', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'video/mp4': 'mp4', 'video/webm': 'webm'};
async function envoieVocal(blob, nomFichier, cible, err) {
  let ext = (/\.([a-z0-9]{2,4})$/i.exec(nomFichier || '') || [])[1]; ext = ext ? ext.toLowerCase() : EXT_AUDIO[String(blob.type).split(';')[0]] || '';
  if (ext === 'mp3' || !['m4a', 'mp4', 'webm', 'ogg', 'wav'].includes(ext)) { if (err) { err.textContent = 'Format audio refusé (m4a, mp4, webm, ogg ou wav).'; err.hidden = false; } return false; }
  if (blob.size > 15 * 1024 * 1024) { if (err) { err.textContent = 'Vocal trop lourd (15 Mo max).'; err.hidden = false; } return false; }
  const q = new URLSearchParams({ext}); if (cible.nom) q.set('nom', cible.nom); if (cible.video) q.set('video', cible.video);
  let ok = true, it = null;
  try { const r = await fetch('/api/reviews/audio?' + q, {method: 'POST', headers: {'Content-Type': blob.type || 'application/octet-stream'}, body: blob}); if (!r.ok) throw new Error(r.status); it = await r.json().catch(() => null); }
  catch (e) { ok = false; }
  if (err) { err.textContent = 'Le vocal n’a pas été envoyé. Réessaie.'; err.hidden = ok; }
  if (ok) { avisOptimiste({video: cible.video, nom: cible.nom}, it && it.carte); if (cible.nom) marqueVu(cible.nom); await rafraichit(['videos', 'reviews', 'encours']); } return ok;
}
// Vocal : micro du navigateur si contexte sécurisé (HTTPS ou localhost), sinon dictée du clavier + fichier Dictaphone.
function zoneVocale(cible, err, o) {
  const z = mk('div', 'rv-vocal');
  const peutEnregistrer = window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder;
  if (peutEnregistrer) {
    const b = mk('button', 'rv-mic', 'Vocal'); b.type = 'button'; b.setAttribute('aria-label', 'Enregistrer un avis vocal (3 min max)'); const t = mk('span', 'rv-k-m'); z.append(b, t);
    let rec = null, parts = [], minuteur = 0, debut = 0;
    const stop = () => { if (rec && rec.state !== 'inactive') rec.stop(); };
    b.addEventListener('click', async () => {
      if (rec && rec.state === 'recording') { stop(); return; }
      try { const flux = await navigator.mediaDevices.getUserMedia({audio: true});
        const type = ['audio/mp4', 'audio/webm;codecs=opus', 'audio/webm', 'audio/ogg'].find((x) => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(x)) || '';
        rec = new MediaRecorder(flux, type ? {mimeType: type} : undefined); parts = [];
        rec.ondataavailable = (e) => { if (e.data && e.data.size) parts.push(e.data); };
        rec.onstop = () => { clearInterval(minuteur); flux.getTracks().forEach((x) => x.stop()); b.classList.remove('on'); b.textContent = 'Vocal'; t.textContent = 'Envoi…';
          const blob = new Blob(parts, {type: (rec.mimeType || type || 'audio/webm').split(';')[0]}); envoieVocal(blob, '', cible, err).then((ok) => { t.textContent = ok ? 'Vocal envoyé.' : ''; if (ok && o) o.envoye(true); }); };
        rec.start(); debut = Date.now(); b.classList.add('on'); b.textContent = 'Stop';
        minuteur = setInterval(() => { const s = Math.floor((Date.now() - debut) / 1000); t.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') + ' / 3:00'; if (s >= 180) stop(); }, 250);
      } catch (e) { t.textContent = 'Micro refusé : utilise la dictée du clavier.'; } });
  } else z.appendChild(mk('p', 'rv-k-m rv-mic-off', 'Micro dispo après passage en HTTPS. En attendant, touche le micro du clavier pour dicter ton avis.'));
  // repli : un vocal déjà enregistré (Dictaphone, Mémos vocaux)
  const lab = mk('label', 'rv-file'); const inp = mk('input'); inp.type = 'file'; inp.accept = 'audio/*'; inp.setAttribute('capture', ''); inp.setAttribute('aria-label', 'Envoyer un fichier vocal');
  lab.append(document.createTextNode('Envoyer un vocal enregistré'), inp);
  inp.addEventListener('change', () => { const f = inp.files && inp.files[0]; if (f) envoieVocal(f, f.name, cible, err).then((ok) => { inp.value = ''; if (ok && o) o.envoye(true); }); });
  z.appendChild(lab);
  return z;
}
// Une carte par vidéo, construite une seule fois : lecteur, champ d'avis et formulaire ne sont jamais
// détachés du document (lecture, plein écran, clavier et brouillon intacts pendant les mises à jour en direct).
const NOEUDS = new Map();
function noeuds(video) {
  if (NOEUDS.has(video)) return NOEUDS.get(video);
  const lecteur = mk('video', 'rv-player'); lecteur.controls = true; lecteur.setAttribute('playsinline', ''); lecteur.preload = 'metadata';
  const area = mk('textarea', 'rv-area'); area.maxLength = 2000; area.rows = 4; area.setAttribute('aria-label', 'Avis sur ' + video);
  const PH = 'Ton avis sur cette vidéo… (le micro du clavier marche aussi)'; area.placeholder = PH;
  const card = mk('article', 'rv-g rv-liv'); card.id = ancre(video);
  const haut = mk('div', 'rv-liv-haut'); const acts = mk('div', 'rv-liv-acts'); const hist = mk('div', 'rv-liv-hist');
  const o = {lecteur, area, card, haut, acts, hist, cible: {nom: '', video}, derniere: ''};
  const f = mk('form', 'rv-liv-avis'); const err = mk('p', 'rv-err', 'Ça n’a pas été envoyé. Réessaie.'); err.hidden = true;
  const env = mk('button', 'rv-add', 'Envoyer'); env.type = 'submit';
  const etat = mk('p', 'rv-envoye', ''); etat.setAttribute('role', 'status'); etat.hidden = true;
  o.envoye = (oui) => { etat.textContent = oui ? 'Avis envoyé ✓' : ''; etat.hidden = !oui; area.placeholder = oui ? 'Avis envoyé ✓' : PH; };
  area.addEventListener('input', () => { if (area.value) o.envoye(false); });
  f.append(area, zoneVocale(o.cible, err, o), env, etat, err);
  f.addEventListener('submit', (ev) => { ev.preventDefault(); const t = area.value.trim(); if (!t) { area.focus(); return; } env.disabled = true;
    const corps = {video, nom: o.cible.nom, texte: t}; area.value = ''; o.envoye(true); avisOptimiste(corps);
    envoieAvis(corps, err).then((ok) => { env.disabled = false; if (ok) marqueVu(o.derniere); else { if (!area.value) area.value = t; o.envoye(false); } }); });
  lecteur.addEventListener('play', () => marqueVu(lecteur.dataset.nom));
  card.append(haut, lecteur, acts, hist, f);
  NOEUDS.set(video, o); return o;
}
dash.draw('livraisons', (el) => { const gs = groupesVideos(); if (!gs) { if (dash.data('videos').status === 'error') el.replaceChildren(); return; }
  const avis = lesAvis() || []; const voulues = [];
  gs.forEach(({video, versions, derniere}) => {
    const n = noeuds(video); const card = n.card; card.setAttribute('data-nom', derniere.nom); n.derniere = derniere.nom;
    const sel = n.choisie && versions.some((v) => v.nom === n.choisie) ? versions.find((v) => v.nom === n.choisie) : derniere;
    n.cible.nom = sel.nom;
    const h = mk('div', 'rv-g-h'); h.appendChild(mk('span', 'rv-g-n', video)); if (!vu(derniere.nom)) h.appendChild(mk('span', 'rv-new', 'Nouveau'));
    const bits = [h, mk('p', 'rv-k-m', [sel.version, duree(sel.duree), taille(sel.taille), quand(sel.date)].filter(Boolean).join(' · '))];
    if (derniere.termine_le) bits.push(mk('p', 'rv-retrait', 'Terminée · ' + dansCombien(derniere.retrait_le)));
    n.haut.replaceChildren(...bits);
    const src = '/media/' + encodeURIComponent(sel.nom);
    if (n.lecteur.getAttribute('src') !== src) n.lecteur.setAttribute('src', src);
    n.lecteur.dataset.nom = sel.nom;
    const acts = [];
    if (versions.length > 1) { const vs = mk('div', 'rv-vers'); vs.setAttribute('role', 'group'); vs.setAttribute('aria-label', 'Versions');
      versions.slice().reverse().forEach((v) => { const b = mk('button', 'rv-fchip', v.version || '?'); b.type = 'button'; b.setAttribute('aria-pressed', v.nom === sel.nom ? 'true' : 'false');
        b.addEventListener('click', () => { n.choisie = v.nom; dash.draw('livraisons'); }); vs.appendChild(b); }); acts.push(vs); }
    const dl = mk('a', 'rv-dl', 'Télécharger'); dl.href = src + '?dl=1'; dl.setAttribute('download', sel.nom); dl.addEventListener('click', () => marqueVu(sel.nom));
    acts.push(dl); n.acts.replaceChildren(...acts);
    // avis déjà envoyés sur cette vidéo
    n.hist.replaceChildren(...avis.filter((a) => a.video === video).sort((a, b) => String(b.cree).localeCompare(String(a.cree))).slice(0, 3).map((a) => ligneAvis(a, false)));
    voulues.push(card); });
  // réconciliation : on n'enlève que les cartes parties et on n'insère que là où l'ordre diffère
  [...el.children].forEach((c) => { if (!voulues.includes(c)) c.remove(); });
  voulues.forEach((c, i) => { if (el.children[i] !== c) el.insertBefore(c, el.children[i] || null); });
  NOEUDS.forEach((o, k) => { if (!o.card.isConnected) NOEUDS.delete(k); });
});

// Une ligne d'avis : date, version, statut (nouveau / lu / traité), texte ou vocal, réponse de Jarvis.
const ST_AVIS = {nouveau: 'nouveau', lu: 'lu', traite: 'traité'};
function ligneAvis(a, avecSuppr) {
  const li = mk('div', 'rv-avis s-' + (ST_AVIS[a.statut] ? a.statut : 'nouveau'));
  const h = mk('p', 'rv-avis-h'); h.appendChild(document.createTextNode([quand(a.cree), a.version].filter(Boolean).join(' · ')));
  h.appendChild(mk('span', 'rv-pill s-avis-' + (ST_AVIS[a.statut] ? a.statut : 'nouveau'), ST_AVIS[a.statut] || 'nouveau')); li.appendChild(h);
  if (a.audio) { li.appendChild(mk('p', 'rv-avis-t', a.texte_transcrit ? a.texte_transcrit : 'Message vocal (Jarvis le transcrit)')); }
  else li.appendChild(mk('p', 'rv-avis-t', a.texte));
  if (a.reponse) { const r = mk('p', 'rv-avis-r'); r.append(mk('b', '', 'Jarvis : '), document.createTextNode(a.reponse)); li.appendChild(r); }
  if (avecSuppr) { const del = mk('button', 'rv-del', '✕'); del.type = 'button'; del.setAttribute('aria-label', 'Supprimer cet avis');
    del.addEventListener('click', () => { if (!del.classList.contains('sur')) { del.classList.add('sur'); del.textContent = 'Supprimer ?'; setTimeout(() => { del.classList.remove('sur'); del.textContent = '✕'; }, 3000); return; }
      del.disabled = true; fetch('/api/reviews/' + encodeURIComponent(a.id), {method: 'DELETE'}).then((r) => { if (!r.ok) throw new Error(r.status); return rafraichit(['reviews']); }).catch(() => { del.disabled = false; }); });
    li.appendChild(del); }
  return li;
}
dash.draw('avis_nb', (el) => { const r = lesAvis(); el.textContent = r && r.length ? String(r.length) : ''; });
dash.draw('avis_liste', (el) => { const r = lesAvis(); el.replaceChildren();
  if (!r) { if (dash.data('reviews').status === 'error') el.appendChild(mk('p', 'rv-empty', 'Les avis n’ont pas pu se charger.')); return; }
  if (!r.length) { el.appendChild(mk('p', 'rv-empty', 'Aucun avis pour l’instant.')); return; }
  const m = new Map(); r.slice().sort((a, b) => String(b.cree).localeCompare(String(a.cree))).slice(0, 40).forEach((a) => { if (!m.has(a.video)) m.set(a.video, []); m.get(a.video).push(a); });
  m.forEach((items, video) => { const card = mk('article', 'rv-g'); const h = mk('div', 'rv-g-h'); h.append(mk('span', 'rv-g-n', video), mk('span', 'rv-g-x', items.length + ' avis')); card.appendChild(h);
    items.forEach((a) => card.appendChild(ligneAvis(a, true))); el.appendChild(card); }); });
// Sélecteur du formulaire « Nouvel avis » : vidéos livrées + vidéos suivies + Autre.
const AUTRE = '__autre__';
dash.draw('avis_choix', (el) => { const garde = el.dataset.choisi || ''; const noms = new Set();
  (groupesVideos() || []).forEach((g) => noms.add(g.video));
  const e = dash.data('encours'); if (e.status === 'ok' && Array.isArray(e.data) && !(DATA.encours.meta && DATA.encours.meta.exemple)) e.data.forEach((x) => { if (x.video) noms.add(x.video); });
  el.replaceChildren(); [...noms].forEach((v) => { const o = mk('option', '', v); o.value = v; el.appendChild(o); });
  const o = mk('option', '', 'Autre…'); o.value = AUTRE; el.appendChild(o);
  el.value = [...el.options].some((x) => x.value === garde) ? garde : el.options[0].value;
  document.getElementById('avis-autre').hidden = el.value !== AUTRE; });
(() => { const f = document.getElementById('avis-form'); if (!f) return; const sel = f.querySelector('#avis-video'), autre = f.querySelector('#avis-autre'), t = f.querySelector('#avis-texte'), err = f.querySelector('#avis-err');
  sel.addEventListener('change', () => { sel.dataset.choisi = sel.value; autre.hidden = sel.value !== AUTRE; if (!autre.hidden) autre.focus(); });
  f.addEventListener('submit', (ev) => { ev.preventDefault(); const video = (sel.value === AUTRE ? autre.value : sel.value).trim(); const texte = t.value.trim();
    if (!video) { autre.hidden = false; autre.focus(); return; } if (!texte) { t.focus(); return; }
    const g = (groupesVideos() || []).find((x) => x.video === video); const corps = {video, texte}; if (g) corps.nom = g.derniere.nom;
    const ok0 = f.querySelector('#avis-ok'); t.value = ''; if (ok0) ok0.hidden = false; t.placeholder = 'Avis envoyé ✓'; avisOptimiste(corps);
    envoieAvis(corps, err).then((ok) => { if (ok) autre.value = ''; else { if (!t.value) t.value = texte; if (ok0) ok0.hidden = true; } }); });
  t.addEventListener('input', () => { const ok0 = f.querySelector('#avis-ok'); if (ok0 && t.value) ok0.hidden = true; }); })();
// Lien vers la vidéo livrée depuis une carte (étapes en cours, tâches terminées).
function lienLivraison(nomVideo) { const gs = groupesVideos(); if (!gs || !nomVideo) return null; const low = cleNom(nomVideo);
  const g = gs.find((x) => cleNom(x.video) === low) || gs.find((x) => cleNom(x.video) && low.includes(cleNom(x.video)));
  if (!g) return null; const a = mk('a', 'rv-voir', '▶ ' + (g.derniere.version ? g.derniere.version + ' livrée' : 'vidéo livrée') + ' · regarder'); a.href = '#' + ancre(g.video);
  a.addEventListener('click', (ev) => { ev.preventDefault(); page('encours', true); const c = document.getElementById(ancre(g.video)); if (c) c.scrollIntoView({behavior: 'smooth', block: 'start'}); }); return a; }

// ---------------------------------------------------------------- démarrage
(() => { const h = String(location.hash || '').slice(1);
  if (h === 'creer' || h === 'encours' || h === 'todo') page(h, false);
  if (/^(revue(-\d+)?|script-\d+)$/.test(h)) window.addEventListener('load', () => page('revue', false));
  const mh = /^vue-(jour|semaine|mois|annee|total)(?:-([\d-]+))?$/.exec(h);
  if (mh) { GRAN = mh[1]; PER = mh[2] || ''; }
  // le lien #encours / #todo ouvre l'onglet sans faire défiler la page jusqu'à la section
  if (h) { if ('scrollRestoration' in history) history.scrollRestoration = 'manual'; window.addEventListener('load', () => window.scrollTo(0, 0)); } })();
renderAll();
// Mise à jour en direct : GET /api/version (quelques octets) toutes les 5 s quand la page est visible ;
// seules les sources dont l'empreinte a changé sont rechargées. Pause en arrière-plan, reprise immédiate au retour.
// Le défilement, l'onglet, la saisie et la lecture vidéo sont gardés (cartes vidéo jamais recréées).
let VERS = null, sonde = 0, enVol = false, dernierComplet = Date.now();
async function verifie() {
  if (enVol || document.hidden) return; enVol = true;
  try {
    const r = await fetch('/api/version', {cache: 'no-store', headers: {Accept: 'application/json'}}); if (!r.ok) throw new Error(r.status);
    const j = await r.json(); const parts = j.parts || {};
    const ids = VERS ? Object.keys(SRC).filter((k) => parts[k] !== VERS[k]) : [];
    VERS = parts;
    if (Date.now() - dernierComplet > 60000) { dernierComplet = Date.now(); await rafraichitGarde(); }   // comptes à rebours « retirée dans … »
    else if (ids.length) await rafraichitGarde(ids);
  } catch (e) { /* coupure passagère : on réessaie au prochain tour */ }
  enVol = false;
}
async function rafraichitGarde(ids) { const y = window.scrollY; await rafraichit(ids); if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y); }
function demarre() { clearInterval(sonde); if (document.hidden) return; verifie(); sonde = setInterval(verifie, 5000); }
window.__verifie = verifie;
rafraichit().then(demarre);
document.addEventListener('visibilitychange', demarre);
let rz = 0, lw = window.innerWidth;
window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { if (window.innerWidth === lw) return; lw = window.innerWidth; ['m', 'all'].forEach((k) => dash.draw('graph_' + k)); }, 150); });

})();
