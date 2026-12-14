// Onglet « Revue » : l'utilisateur regarde une vidéo, touche l'image (point) ou y dessine une zone (rectangle, ellipse,
// pinceau) ou un croquis en couleurs (mode Dessin), pour la mettre en pause et poser un post-it (lieu + instant), puis envoie ses retours. Données : /api/revues (serveur), vidéos : /media-revue/<fichier>.
// Aucune dépendance ; tout le texte est inséré avec textContent.
(() => {
  'use strict';
  const racine = document.getElementById('revue');
  if (!racine) return;
  const $ = (id) => document.getElementById(id);
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const MO = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
  const quand = (s) => { const m = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)/.exec(String(s || '')); return m ? (+m[3]) + ' ' + MO[+m[2] - 1] + ' à ' + (+m[4]) + ' h ' + m[5] : ''; };
  const tc = (t) => { t = Math.max(0, +t || 0); const m = Math.floor(t / 60), s = t - m * 60; return m + ':' + (s < 10 ? '0' : '') + s.toFixed(1).replace('.', ','); };
  const IPS = 60; // cadence des exports : le code temps et le pas image par image se comptent à 60 i/s
  const image = (t) => Math.floor((+t || 0) * IPS + 0.001);
  const deux = (v) => String(v).padStart(2, '0');
  const tci = (t) => { const f = Math.max(0, image(t)), s = Math.floor(f / IPS); return deux(Math.floor(s / 60)) + ':' + deux(s % 60) + ':' + deux(f % IPS); };
  const api = async (methode, url, corps) => {
    const o = {method: methode, cache: 'no-store', headers: {Accept: 'application/json'}};
    if (corps !== undefined) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(corps); }
    const r = await fetch(url, o); let j = null; try { j = await r.json(); } catch (e) { /* vide */ }
    if (!r.ok) throw new Error((j && j.erreur) || ('erreur ' + r.status));
    return j;
  };

  const LISTE = $('rvw-liste'), VUE = $('rvw-vue'), VIDEO = $('rvw-video'), CALQUE = $('rvw-calque'), CADRE = $('rvw-cadre');
  const BJOUE = $('rvw-joue'), LIGNE = $('rvw-ligne'), RAIL = $('rvw-rail'), REPERES = $('rvw-reperes');
  const COMPO = $('rvw-compo'), CTEXTE = $('rvw-ctexte'), CQUAND = $('rvw-cquand'), NOTES = $('rvw-notes');
  const BENV = $('rvw-envoyer'), ETAT = $('rvw-etat'), ERR = $('rvw-err'), TITRE = $('rvw-titre'), BRET = $('rvw-retour');
  let ITEMS = [], COUR = null, BROUILLON = null, EDITE = 0, FOCUS = 0, VERS = '', sonde = 0, glisse = null;   // null = aucun glissé (sous Firefox, la souris a le pointerId 0)
  let MODE = 'point', GESTE = null, AFFICHES = '', boucle = 0;
  const FENETRE = 0.25; // un post-it reste affiché 0,5 s en tout : 0,25 s avant et après son instant
  const MODES = $('rvw-mode');
  const NOMS = {rect: 'rectangle', ellipse: 'ellipse', trait: 'pinceau', dessin: 'dessin'};
  const OUTILS = $('rvw-outils');
  const ENCRE = {jaune: '#ffcc00', rouge: '#ff3b30', bleu: '#007aff', noir: '#1d1d1f', blanc: '#fff'};
  let CRAYON = 'jaune', GOMME = false, HIST = []; // HIST = états précédents du croquis, pour « Défaire »
  const estDessin = () => !!BROUILLON && BROUILLON.forme === 'dessin';
  const dessinEnCours = () => estDessin() && (BROUILLON.traits.length > 0 || HIST.length > 0);
  const ici = () => VIDEO.paused && Math.abs((VIDEO.currentTime || 0) - BROUILLON.t) <= FENETRE;
  const abandon = () => !(estDessin() && BROUILLON.traits.length) || confirm('Abandonner le dessin en cours ?');
  const arrondi = (v) => Math.round(v * 1000) / 1000;

  const notesActives = (r) => (r && r.notes ? r.notes.filter((n) => !n.supprime_le) : []);
  const erreur = (msg) => { ERR.textContent = msg ? 'Ça n’a pas marché : ' + msg : ''; ERR.hidden = !msg; };

  // ---------- liste des vidéos à revoir
  function dessineListe() {
    LISTE.replaceChildren();
    const vis = ITEMS.filter((r) => r.statut !== 'archivee').sort((a, b) => (a.statut === 'a_revoir' ? 0 : 1) - (b.statut === 'a_revoir' ? 0 : 1) || (b.cree > a.cree ? 1 : -1));
    const nav = document.querySelector('.rv-nav [data-page="revue"] .rv-navn'); if (nav) { nav.dataset.videos = vis.filter((r) => r.statut === 'a_revoir' && !r.finale_le).length; nav.textContent = (+nav.dataset.videos + +(nav.dataset.scripts || 0)) || ''; }
    if (!vis.length) { LISTE.appendChild(mk('p', 'rv-cav', 'Aucune vidéo à revoir pour l’instant.')); return; }
    vis.forEach((r) => {
      const b = mk('button', 'rvw-item'); b.type = 'button';
      const t = mk('span', 'rvw-item-t', r.titre);
      const s = mk('span', 'rvw-item-s', (r.nb_notes ? r.nb_notes + ' post-it' + (r.nb_notes > 1 ? 's' : '') : 'aucun post-it') + (r.duree ? ' · ' + tc(r.duree).replace(/,\d$/, '') : '') + ' · ajoutée le ' + quand(r.cree));
      const p = mk('span', 'rv-pill ' + (r.finale_le ? 's-final' : r.statut === 'envoyee' && !r.modifie_apres_envoi ? 's-fait' : 's-user'),
        r.finale_le ? 'Version finale ✓' : r.statut === 'envoyee' ? (r.modifie_apres_envoi ? 'Modifiée' : 'Envoyée ✓') : 'À revoir');
      b.append(t, p, s); b.addEventListener('click', () => ouvre(r.id, true)); LISTE.appendChild(b);
    });
  }

  // ---------- une revue
  function ouvre(id, lien) {
    const r = ITEMS.find((x) => x.id === id); if (!r) return ferme(lien);
    const change = !COUR || COUR.id !== id; COUR = r; if (change) { $('rvw-modele').value = r.modele || ''; $('rvw-effort').value = r.effort || ''; } BROUILLON = null; GESTE = null; EDITE = 0; HIST = []; erreur('');
    $('rvw-accueil').hidden = true; VUE.hidden = false; TITRE.textContent = r.titre;
    if (change) { VIDEO.src = '/media-revue/' + encodeURIComponent(r.fichier); VIDEO.load(); majTemps();
      let dl = $('rvw-dl'); if (!dl) { dl = document.createElement('a'); dl.id = 'rvw-dl'; dl.className = 'rv-dl'; dl.textContent = 'Télécharger'; document.querySelector('.rvw-head').appendChild(dl); }
      dl.href = VIDEO.src; dl.setAttribute('download', r.fichier); }
    if (lien) history.replaceState(null, '', '#revue-' + id);
    dessineVue(); window.scrollTo(0, 0);
  }
  function ferme(lien) {
    if (!VIDEO.paused) VIDEO.pause(); COUR = null; BROUILLON = null; GESTE = null; EDITE = 0; HIST = [];
    VUE.hidden = true; $('rvw-accueil').hidden = false; VIDEO.removeAttribute('src'); VIDEO.load();
    if (lien) history.replaceState(null, '', '#revue'); dessineListe();
  }
  BRET.addEventListener('click', () => { if (abandon()) ferme(true); });

  function dessineVue() {
    if (!COUR) return;
    dessineCalque(); dessineReperes(); dessineNotes(); dessineEnvoi();
    COMPO.hidden = !BROUILLON || (estDessin() && !BROUILLON.traits.length);
    OUTILS.hidden = MODE !== 'dessin';
    OUTILS.querySelector('[data-o="defaire"]').disabled = !HIST.length;
    OUTILS.querySelector('[data-o="fond"]').setAttribute('aria-pressed', String(estDessin() && BROUILLON.fond === 'blanc'));
    OUTILS.querySelector('[data-o="gomme"]').setAttribute('aria-pressed', String(GOMME));
    OUTILS.querySelectorAll('[data-c]').forEach((b) => b.setAttribute('aria-pressed', String(!GOMME && b.dataset.c === CRAYON)));
    if (BROUILLON) CQUAND.textContent = 'Post-it ' + (BROUILLON.forme ? '(' + NOMS[BROUILLON.forme] + ') ' : '') + 'à ' + tci(BROUILLON.t);
  }
  function dessineEnvoi() {
    const r = COUR, n = notesActives(r).length;
    if (r.statut === 'envoyee' && !r.modifie_apres_envoi) {
      ETAT.textContent = 'Retours envoyés le ' + quand(r.envoye_le) + ' ✓'; ETAT.hidden = false; BENV.textContent = 'Renvoyer mes retours';
    } else if (r.statut === 'envoyee') {
      ETAT.textContent = 'Modifiée depuis l’envoi du ' + quand(r.envoye_le) + '.'; ETAT.hidden = false; BENV.textContent = 'Renvoyer mes retours';
    } else { ETAT.hidden = true; BENV.textContent = 'Envoyer mes retours'; }
    BENV.disabled = n === 0 && r.statut !== 'envoyee';
    const BF = $('rvw-finale'); BF.disabled = false; BF.setAttribute('aria-pressed', !!r.finale_le); BF.textContent = r.finale_le ? '✓ Version finale, à poster (annuler)' : 'Marquer comme version finale à poster';
    $('rvw-nbnotes').textContent = n ? n + ' post-it' + (n > 1 ? 's' : '') : (MODE === 'point' ? 'Touche la vidéo pour poser un post-it' : MODE === 'dessin' ? 'Dessine sur la vidéo' : 'Glisse sur la vidéo pour dessiner la zone');
  }

  // post-its visibles à l'instant courant (t ± FENETRE, ou celui choisi dans la liste) + le tracé ou le brouillon
  function visibles() {
    const t = VIDEO.currentTime || 0;
    return notesActives(COUR).filter((n) => Math.abs(t - n.t) <= FENETRE || n.id === FOCUS);
  }
  const signature = () => visibles().map((n) => n.id).join(',') + '|' + FOCUS + '|' + (estDessin() && ici());
  function dessineCalque() {
    CALQUE.replaceChildren(); if (!COUR) return;
    AFFICHES = signature();
    visibles().forEach((n) => marque(n, n.texte, n.id === FOCUS ? ' rvw-pi-on' : ''));
    if (estDessin()) { if (ici()) CALQUE.appendChild(forme(BROUILLON, ' rvw-pi-draft')); } // le croquis reste lié à son image
    else if (GESTE) { if (GESTE.zone) CALQUE.appendChild(forme(GESTE.zone, ' rvw-pi-draft')); }
    else if (BROUILLON) marque(BROUILLON, CTEXTE.value.trim() || '…', ' rvw-pi-draft');
  }
  // pendant la lecture : on ne redessine que si la liste des post-its visibles change
  const majCalque = () => { if (COUR && signature() !== AFFICHES) dessineCalque(); };
  function marque(n, texte, cls) {
    if (!n.forme) { CALQUE.appendChild(postit(n.x, n.y, texte, cls)); return; }
    CALQUE.appendChild(forme(n, cls));
    // bulle au-dessus de la zone ; sous la zone si elle touche le haut
    const haut = n.y >= 0.15 || n.y + n.h > 0.85;
    const b = postit(n.x + n.w / 2, haut ? n.y : n.y + n.h, texte, cls + ' rvw-pi-zone');
    b.classList.toggle('rvw-pi-bas', n.y < 0.15);
    CALQUE.appendChild(b);
  }
  function forme(z, cls) {
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('class', 'rvw-zn rvw-f-' + z.forme + cls);
    svg.setAttribute('viewBox', '0 0 100 100'); svg.setAttribute('preserveAspectRatio', 'none');
    const c = (v) => (v * 100).toFixed(2);
    if (z.forme === 'dessin') {
      const ajoute = (nom, at) => { const el = document.createElementNS(NS, nom); Object.keys(at).forEach((k) => el.setAttribute(k, at[k])); svg.appendChild(el); return el; };
      if (z.fond === 'blanc') ajoute('rect', {class: 'rvw-blanc', x: 0, y: 0, width: 100, height: 100});
      z.traits.forEach((tr) => {
        const pts = tr.pts.length > 1 ? tr.pts : [tr.pts[0], tr.pts[0]]; // un seul point = une pastille
        ajoute('polyline', {points: pts.map((p) => c(p[0]) + ',' + c(p[1])).join(' ')}).style.stroke = ENCRE[tr.c] || ENCRE.jaune;
      });
      return svg;
    }
    ['rvw-l1', 'rvw-l2'].forEach((couche) => {
      let e, at;
      if (z.forme === 'trait') { e = 'polyline'; at = {points: z.pts.map((p) => c(p[0]) + ',' + c(p[1])).join(' ')}; }
      else if (z.forme === 'ellipse') { e = 'ellipse'; at = {cx: c(z.x + z.w / 2), cy: c(z.y + z.h / 2), rx: c(z.w / 2), ry: c(z.h / 2)}; }
      else { e = 'rect'; at = {x: c(z.x), y: c(z.y), width: c(z.w), height: c(z.h)}; }
      const el = document.createElementNS(NS, e); el.setAttribute('class', couche);
      Object.keys(at).forEach((k) => el.setAttribute(k, at[k]));
      svg.appendChild(el);
    });
    return svg;
  }
  function postit(x, y, texte, cls) {
    const e = mk('div', 'rvw-pi' + cls); e.style.left = (x * 100) + '%'; e.style.top = (y * 100) + '%';
    e.classList.add(x > 0.62 ? 'rvw-pi-g' : x < 0.38 ? 'rvw-pi-d' : 'rvw-pi-c'); if (y < 0.3) e.classList.add('rvw-pi-bas');
    e.appendChild(mk('span', 'rvw-pi-t', texte.length > 90 ? texte.slice(0, 88) + '…' : texte)); return e;
  }
  function dessineReperes() {
    REPERES.replaceChildren(); const d = VIDEO.duration || (COUR && COUR.duree) || 0; if (!d) return;
    notesActives(COUR).forEach((n) => { const i = mk('i'); i.style.left = Math.min(100, 100 * n.t / d) + '%'; REPERES.appendChild(i); });
  }
  function dessineNotes() {
    NOTES.replaceChildren();
    // les plus récents en haut (l'identifiant croît à chaque post-it posé)
    notesActives(COUR).slice().sort((a, b) => b.id - a.id).forEach((n) => {
      const li = mk('li', 'rvw-n' + (n.id === FOCUS ? ' rvw-n-on' : '')); li.id = 'rvw-n-' + n.id;
      const tps = mk('button', 'rvw-tc', tci(n.t)); tps.type = 'button'; tps.setAttribute('aria-label', 'Aller à ' + tci(n.t));
      tps.addEventListener('click', () => vaA(n));
      li.appendChild(tps);
      if (EDITE === n.id) {
        const f = mk('form', 'rvw-edit'); const ta = mk('textarea', 'rv-area'); ta.value = n.texte; ta.maxLength = 500; ta.rows = 3;
        const ok = mk('button', 'rvw-b rvw-b-ok', 'Enregistrer'); ok.type = 'submit';
        const no = mk('button', 'rvw-b', 'Annuler'); no.type = 'button'; no.addEventListener('click', () => { EDITE = 0; dessineNotes(); });
        f.addEventListener('submit', async (ev) => { ev.preventDefault(); const v = ta.value.trim(); if (!v) return;
          try { await api('PATCH', '/api/revues/' + COUR.id + '/notes/' + n.id, {texte: v}); EDITE = 0; erreur(''); await recharge(); } catch (e) { erreur(e.message); } });
        const acts = mk('div', 'rvw-acts'); acts.append(no, ok); f.append(ta, acts); li.appendChild(f);
        setTimeout(() => ta.focus(), 0);
      } else {
        const tx = mk('p', 'rvw-n-t', n.texte); tx.addEventListener('click', () => vaA(n)); li.appendChild(tx);
        const acts = mk('div', 'rvw-acts');
        const ed = mk('button', 'rvw-b', 'Modifier'); ed.type = 'button'; ed.addEventListener('click', () => { EDITE = n.id; dessineNotes(); });
        const del = mk('button', 'rvw-b rvw-b-del', 'Supprimer'); del.type = 'button';
        del.addEventListener('click', async () => { if (!confirm('Supprimer ce post-it ?')) return;
          try { await api('DELETE', '/api/revues/' + COUR.id + '/notes/' + n.id); if (FOCUS === n.id) FOCUS = 0; erreur(''); await recharge(); } catch (e) { erreur(e.message); } });
        acts.append(ed, del); li.appendChild(acts);
      }
      NOTES.appendChild(li);
    });
  }
  function vaA(n) {
    if (!abandon()) return;
    BROUILLON = null; GESTE = null; HIST = []; FOCUS = n.id; VIDEO.pause();
    VIDEO.currentTime = n.t; dessineVue(); CADRE.scrollIntoView({behavior: 'smooth', block: 'start'});
  }

  // ---------- lecture et montage : transport, timeline, clavier
  const duree = () => VIDEO.duration || (COUR && COUR.duree) || 0;
  const majJoue = () => { BJOUE.textContent = VIDEO.paused ? '▶︎' : '❚❚'; BJOUE.setAttribute('aria-label', VIDEO.paused ? 'Lire' : 'Pause'); };
  function majTemps() {
    const t = VIDEO.currentTime || 0, d = duree(), pc = d ? Math.min(100, 100 * t / d) + '%' : '0%';
    $('rvw-t').textContent = tci(t); $('rvw-d').textContent = tci(d);
    $('rvw-tete').style.left = pc; $('rvw-fait').style.width = pc;
    LIGNE.setAttribute('aria-valuemax', d.toFixed(2)); LIGNE.setAttribute('aria-valuenow', t.toFixed(2)); LIGNE.setAttribute('aria-valuetext', tci(t));
  }
  function bascule() {
    if (!VIDEO.paused) { VIDEO.pause(); return; }
    if (!dessinEnCours()) BROUILLON = null; // un croquis commencé n'est jamais perdu en relisant
    FOCUS = 0; dessineVue(); const p = VIDEO.play(); if (p && p.catch) p.catch(() => {});
  }
  function va(t) { FOCUS = 0; VIDEO.currentTime = Math.min(duree(), Math.max(0, t)); majTemps(); majCalque(); }
  function pasImage(sens) {
    VIDEO.pause();
    const derniere = Math.max(0, Math.ceil(duree() * IPS - 0.001) - 1);
    va((Math.min(derniere, Math.max(0, image(VIDEO.currentTime) + sens)) + 0.5) / IPS); // milieu de l'image : pas d'arrondi vers la voisine
  }
  BJOUE.addEventListener('click', bascule);
  document.querySelector('#rvw-vue .rvw-boutons').addEventListener('click', (ev) => {
    const b = ev.target.closest('button'); if (!b || !COUR) return;
    if (b.dataset.img) pasImage(+b.dataset.img); else if (b.dataset.sec) va(VIDEO.currentTime + +b.dataset.sec);
  });

  // toucher ou glisser n'importe où sur la timeline = aller à cet instant (la lecture s'arrête)
  const vaDoigt = (ev) => { const b = RAIL.getBoundingClientRect(); if (b.width) va(duree() * (ev.clientX - b.left) / b.width); };
  LIGNE.addEventListener('pointerdown', (ev) => {
    if (!COUR || glisse !== null || ev.button !== 0) return;
    ev.preventDefault(); glisse = ev.pointerId;
    try { LIGNE.setPointerCapture(ev.pointerId); } catch (e) { /* pointeur déjà parti */ }
    VIDEO.pause(); vaDoigt(ev);
  });
  LIGNE.addEventListener('pointermove', (ev) => { if (ev.pointerId !== glisse) return;
    if (ev.pointerType === 'mouse' && !(ev.buttons & 1)) { glisse = null; return; }   // bouton déjà relâché
    vaDoigt(ev); });
  const lache = (ev) => { if (ev.pointerId === glisse) glisse = null; };
  LIGNE.addEventListener('pointerup', lache); LIGNE.addEventListener('pointercancel', lache); LIGNE.addEventListener('lostpointercapture', lache);

  // Glisser le doigt sur la timeline ou dessiner ne doit déclencher aucun geste du navigateur : sinon l'élan
  // du glissement « mange » le toucher suivant sur un bouton (pas de clic).
  const sansGeste = (zone, actif) => ['touchstart', 'touchmove'].forEach((t) => zone.addEventListener(t, (ev) => { if (actif() && ev.cancelable) ev.preventDefault(); }, {passive: false}));
  sansGeste(LIGNE, () => true);
  sansGeste(CALQUE, () => MODE !== 'point');

  // clavier : espace = lecture/pause, flèches = 1 image, Maj + flèches = 5 s
  const clavier = (ev) => {
    if (!COUR || racine.hidden || ev.ctrlKey || ev.metaKey || ev.altKey || ev.target.closest('textarea, input, select')) return;
    const sens = ev.key === 'ArrowRight' ? 1 : ev.key === 'ArrowLeft' ? -1 : 0;
    if (ev.key !== ' ' && !sens) return;
    ev.preventDefault(); // y compris au relâchement d'espace : sinon le bouton qui a le focus serait aussi actionné
    if (ev.type === 'keyup') return;
    if (sens) { if (ev.shiftKey) va(VIDEO.currentTime + 5 * sens); else pasImage(sens); } else if (!ev.repeat) bascule();
  };
  document.addEventListener('keydown', clavier); document.addEventListener('keyup', clavier);

  // timeupdate n'arrive que ~4 fois par seconde : trop lent pour 0,5 s et pour le code temps, d'où la boucle image par image
  const suit = () => { majTemps(); majCalque(); if (!VIDEO.paused) boucle = requestAnimationFrame(suit); };
  VIDEO.addEventListener('play', () => { majJoue(); FOCUS = 0; cancelAnimationFrame(boucle); suit(); });
  VIDEO.addEventListener('pause', () => { majJoue(); majTemps(); });
  VIDEO.addEventListener('loadedmetadata', () => { dessineReperes(); majTemps(); });
  VIDEO.addEventListener('timeupdate', () => { majTemps(); majCalque(); });
  VIDEO.addEventListener('seeked', () => { majTemps(); dessineCalque(); });

  // position du doigt ou de la souris, relative à l'image (0..1)
  function position(ev) {
    const b = CALQUE.getBoundingClientRect(); if (!b.width || !b.height) return null;
    const borne = (v) => arrondi(Math.min(1, Math.max(0, v)));
    return [borne((ev.clientX - b.left) / b.width), borne((ev.clientY - b.top) / b.height)];
  }
  function brouillon(lieu, t) {
    BROUILLON = Object.assign({t}, lieu);
    CTEXTE.value = ''; dessineVue(); erreur('');
    setTimeout(() => { CTEXTE.focus({preventScroll: true}); COMPO.scrollIntoView({behavior: 'smooth', block: 'nearest'}); }, 30);
  }
  const pause = () => { VIDEO.pause(); FOCUS = 0; return arrondi(VIDEO.currentTime || 0); };

  MODES.addEventListener('click', (ev) => {
    const btn = ev.target.closest('[data-mode]'); if (!btn) return;
    if (btn.dataset.mode !== MODE) {
      if (MODE === 'dessin' && !abandon()) return;
      if (MODE === 'dessin' || btn.dataset.mode === 'dessin') { if (!BROUILLON) CTEXTE.value = ''; BROUILLON = null; HIST = []; }
    }
    MODE = btn.dataset.mode; GESTE = null;
    if (MODE === 'dessin' && COUR) VIDEO.pause();
    MODES.querySelectorAll('[data-mode]').forEach((b) => b.setAttribute('aria-selected', String(b === btn)));
    CALQUE.classList.toggle('rvw-dessin', MODE !== 'point'); // bloque le défilement pendant le dessin
    if (COUR) dessineVue();
  });

  // ---------- croquis
  // le croquis en cours, créé sur l'image affichée ; tant qu'il est vide il suit la vidéo
  function croquis() {
    const t = pause();
    if (!estDessin()) { BROUILLON = {t, forme: 'dessin', fond: 'image', traits: []}; HIST = []; }
    else if (!dessinEnCours()) BROUILLON.t = t;
    else if (Math.abs(t - BROUILLON.t) > FENETRE) va(BROUILLON.t); // on continue sur la même image
    return BROUILLON;
  }
  // gomme : retire les traits qui passent sous le doigt (distance mesurée en largeurs d'image)
  function gomme(d, p) {
    const q = (a) => [a[0], a[1] * 16 / 9], m = q(p);
    const loin = (a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], l = dx * dx + dy * dy, k = l ? Math.min(1, Math.max(0, ((m[0] - a[0]) * dx + (m[1] - a[1]) * dy) / l)) : 0;
      return Math.hypot(m[0] - a[0] - k * dx, m[1] - a[1] - k * dy) > 0.035; };
    d.traits = d.traits.filter((tr) => tr.pts.every((a, i) => loin(q(a), q(tr.pts[i + 1] || a))));
  }
  function commenceTrait(ev, p) {
    const d = croquis();
    GESTE = {id: ev.pointerId, dessin: true, avant: d.traits.slice(), pts: [p]};
    if (GOMME) gomme(d, p);
    else if (d.traits.length >= 100 || d.traits.reduce((n, tr) => n + tr.pts.length, 0) >= 2700) { GESTE = null; erreur('dessin trop chargé : pose ce post-it'); return; }
    else d.traits = d.traits.concat({c: CRAYON, pts: GESTE.pts});
    dessineVue();
  }
  function suiteTrait(p) {
    if (GOMME) { gomme(BROUILLON, p); dessineCalque(); return; }
    const pts = GESTE.pts, d = pts[pts.length - 1];
    if (Math.hypot(p[0] - d[0], p[1] - d[1]) < 0.006) return;
    pts.push(p);
    if (pts.length >= 300) { for (let i = pts.length - 2; i > 0; i -= 2) pts.splice(i, 1); } // limite du serveur
    dessineCalque();
  }
  function finTrait(annule) {
    const g = GESTE; GESTE = null;
    if (annule) BROUILLON.traits = g.avant;
    else if (BROUILLON.traits.length !== g.avant.length || !GOMME) HIST.push(g.avant);
    dessineVue();
  }
  OUTILS.addEventListener('click', (ev) => {
    const b = ev.target.closest('button'); if (!b || !COUR || GESTE) return;
    const o = b.dataset.o;
    if (b.dataset.c) { CRAYON = b.dataset.c; GOMME = false; }
    else if (o === 'gomme') GOMME = !GOMME;
    else if (o === 'fond') { const d = croquis(); d.fond = d.fond === 'blanc' ? 'image' : 'blanc'; }
    else if (estDessin() && o === 'defaire' && HIST.length) BROUILLON.traits = HIST.pop();
    else if (estDessin() && o === 'effacer' && BROUILLON.traits.length) { HIST.push(BROUILLON.traits); BROUILLON.traits = []; }
    dessineVue();
  });

  // mode point : toucher la vidéo = pause + post-it à cet endroit et à cet instant
  CALQUE.addEventListener('click', (ev) => {
    if (!COUR || MODE !== 'point') return;
    const p = position(ev); if (p) brouillon({x: p[0], y: p[1]}, pause());
  });

  // modes zone : on dessine en glissant (doigt ou souris)
  function zone(g) {
    if (MODE === 'trait') {
      const xs = g.pts.map((p) => p[0]), ys = g.pts.map((p) => p[1]), x = Math.min(...xs), y = Math.min(...ys);
      return {forme: MODE, pts: g.pts, x, y, w: arrondi(Math.max(...xs) - x), h: arrondi(Math.max(...ys) - y)};
    }
    const a = g.pts[0], b = g.fin;
    return {forme: MODE, x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), w: arrondi(Math.abs(a[0] - b[0])), h: arrondi(Math.abs(a[1] - b[1]))};
  }
  function ajoutePoint(g, p) {
    g.fin = p;
    const d = g.pts[g.pts.length - 1];
    if (MODE !== 'trait' || Math.hypot(p[0] - d[0], p[1] - d[1]) < 0.01) return; // trait compact
    g.pts.push(p);
    if (g.pts.length >= 300) g.pts = g.pts.filter((_, i) => i % 2 === 0 || i === g.pts.length - 1); // limite du serveur
  }
  CALQUE.addEventListener('pointerdown', (ev) => {
    if (!COUR || MODE === 'point' || GESTE || ev.button !== 0) return;
    const p = position(ev); if (!p) return;
    ev.preventDefault();
    try { CALQUE.setPointerCapture(ev.pointerId); } catch (e) { /* pointeur déjà parti */ }
    if (MODE === 'dessin') { commenceTrait(ev, p); return; }
    GESTE = {id: ev.pointerId, t: pause(), pts: [p], fin: p, zone: null};
    dessineCalque();
  });
  CALQUE.addEventListener('pointermove', (ev) => {
    if (!GESTE || ev.pointerId !== GESTE.id) return;
    const p = position(ev); if (!p) return;
    if (GESTE.dessin) { suiteTrait(p); return; }
    ajoutePoint(GESTE, p); GESTE.zone = zone(GESTE); dessineCalque();
  });
  CALQUE.addEventListener('pointerup', (ev) => {
    if (!GESTE || ev.pointerId !== GESTE.id) return;
    if (GESTE.dessin) { const q = position(ev); if (q) suiteTrait(q); finTrait(false); return; }
    const g = GESTE, p = position(ev); GESTE = null;
    if (p) ajoutePoint(g, p);
    if (MODE === 'trait' && g.pts.length > 1 && p) g.pts[g.pts.length - 1] = p; // le trait finit sous le doigt
    const z = zone(g);
    // un simple toucher n'est pas une zone
    const assez = MODE === 'trait' ? Math.max(z.w, z.h) >= 0.02 : z.w >= 0.02 && z.h >= 0.02;
    if (assez) brouillon(z, g.t); else dessineCalque();
  });
  CALQUE.addEventListener('pointercancel', (ev) => { if (!GESTE || ev.pointerId !== GESTE.id) return; if (GESTE.dessin) finTrait(true); else { GESTE = null; dessineCalque(); } });
  CTEXTE.addEventListener('input', dessineCalque);
  $('rvw-cannule').addEventListener('click', () => { BROUILLON = null; HIST = []; CTEXTE.value = ''; dessineVue(); });
  COMPO.addEventListener('submit', async (ev) => {
    ev.preventDefault(); const v = CTEXTE.value.trim() || (estDessin() && BROUILLON.traits.length ? 'Dessin' : ''); if (!v || !BROUILLON || !COUR) return;
    const btn = $('rvw-cok'); btn.disabled = true;
    try { const n = await api('POST', '/api/revues/' + COUR.id + '/notes', Object.assign({texte: v}, BROUILLON));
      BROUILLON = null; HIST = []; FOCUS = n.id; CTEXTE.value = ''; erreur(''); await recharge(); }
    catch (e) { erreur(e.message); }
    btn.disabled = false;
  });
  $('rvw-finale').addEventListener('click', async () => {
    if (!COUR) return; const b = $('rvw-finale'); b.disabled = true;
    try { await api('POST', '/api/revues/' + COUR.id + '/finale', {finale: !COUR.finale_le}); erreur(''); await recharge(); } catch (e) { erreur(e.message); b.disabled = false; }
  });
  BENV.addEventListener('click', async () => {
    if (!COUR) return; BENV.disabled = true;
    try { await api('POST', '/api/revues/' + COUR.id + '/envoyer', {modele: $('rvw-modele').value, effort: $('rvw-effort').value}); erreur(''); await recharge(); } catch (e) { erreur(e.message); BENV.disabled = false; }
  });

  // ---------- données
  async function recharge() {
    const j = await api('GET', '/api/revues'); ITEMS = Array.isArray(j.items) ? j.items : [];
    if (COUR) { const r = ITEMS.find((x) => x.id === COUR.id); if (r) { COUR = r; dessineVue(); } else ferme(false); }
    dessineListe();
  }
  // Mise à jour en direct quand l'onglet est visible, sans toucher à une saisie en cours
  async function sonder() {
    if (document.hidden || racine.hidden) return;
    try { const v = await api('GET', '/api/version'); const p = (v.parts || {}).revues || '';
      if (VERS && p !== VERS && !BROUILLON && !GESTE && !EDITE) await recharge(); if (!BROUILLON && !GESTE && !EDITE) VERS = p; } catch (e) { /* réessaie */ }
  }
  function demarre() { clearInterval(sonde); if (!document.hidden && !racine.hidden) sonde = setInterval(sonder, 8000); }
  document.addEventListener('visibilitychange', demarre);

  // appelé par app.js quand l'onglet s'ouvre
  window.revueOuverte = async () => {
    try { await recharge(); erreur(''); } catch (e) { LISTE.replaceChildren(mk('p', 'rv-err', 'Liste indisponible. Réessaie.')); }
    const m = /^#revue-(\d+)$/.exec(location.hash); if (m && (!COUR || COUR.id !== +m[1])) ouvre(+m[1], false);
    demarre();
  };
  window.revuePause = () => { if (!VIDEO.paused) VIDEO.pause(); clearInterval(sonde); };
  // compteur dans le menu dès le chargement
  api('GET', '/api/revues').then((j) => { ITEMS = j.items || []; dessineListe(); }).catch(() => {});
})();
