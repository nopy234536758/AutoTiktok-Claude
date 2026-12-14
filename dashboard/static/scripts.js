// Onglet « Revue », scripts : l'utilisateur surligne un passage (souris ou doigt), y colle un post-it, puis envoie ses retours.
// Données : /api/scripts. Positions en caractères (points de code), comme côté serveur. Tout le texte passe par textContent.
(() => {
  'use strict';
  const racine = document.getElementById('revue');
  if (!racine) return;
  const $ = (id) => document.getElementById(id);
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const MO = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
  const quand = (s) => { const m = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)/.exec(String(s || '')); return m ? (+m[3]) + ' ' + MO[+m[2] - 1] + ' à ' + (+m[4]) + ' h ' + m[5] : ''; };
  const api = async (methode, url, corps) => {
    const o = {method: methode, cache: 'no-store', headers: {Accept: 'application/json'}};
    if (corps !== undefined) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(corps); }
    const r = await fetch(url, o); let j = null; try { j = await r.json(); } catch (e) { /* vide */ }
    if (!r.ok) throw new Error((j && j.erreur) || ('erreur ' + r.status));
    return j;
  };

  const LISTE = $('rvs-liste'), VUE = $('rvs-vue'), TEXTE = $('rvs-texte'), COTE = $('rvs-cote'), NOTES = $('rvs-notes');
  const COMPO = $('rvs-compo'), CTEXTE = $('rvs-ctexte'), BARRE = $('rvs-barre'), COLLER = $('rvs-coller');
  const BENV = $('rvs-envoyer'), ETAT = $('rvs-etat'), ERR = $('rvs-err');
  const LARGE = window.matchMedia('(min-width:900px)');
  let ITEMS = [], COUR = null, BROUILLON = null, SEL = null, EDITE = 0, FOCUS = 0, VERS = '', sonde = 0, oubli = 0;

  const notesActives = () => (COUR ? COUR.notes.filter((n) => !n.supprime_le) : []);
  const erreur = (msg) => { ERR.textContent = msg ? 'Ça n’a pas marché : ' + msg : ''; ERR.hidden = !msg; };
  const lieu = (n) => 'Paragraphe ' + (n.p + 1) + ('de' in COUR.paragraphes[n.p] ? ' · ' + n.langue.toUpperCase() : '');

  // ---------- liste
  function dessineListe() {
    LISTE.replaceChildren();
    const vis = ITEMS.filter((r) => r.statut !== 'archivee').sort((a, b) => (a.statut === 'a_revoir' ? 0 : 1) - (b.statut === 'a_revoir' ? 0 : 1) || b.id - a.id);
    const nav = document.querySelector('.rv-nav [data-page="revue"] .rv-navn');
    if (nav) { nav.dataset.scripts = vis.filter((r) => r.statut === 'a_revoir' && !r.final_le).length; nav.textContent = (+nav.dataset.scripts + +(nav.dataset.videos || 0)) || ''; }
    if (!vis.length) { LISTE.appendChild(mk('p', 'rv-cav', 'Aucun script à revoir pour l’instant.')); return; }
    vis.forEach((r) => {
      const b = mk('button', 'rvw-item'); b.type = 'button';
      const s = mk('span', 'rvw-item-s', (r.nb_notes ? r.nb_notes + ' post-it' + (r.nb_notes > 1 ? 's' : '') : 'aucun post-it') + ('de' in r.paragraphes[0] ? ' · allemand / français' : ' · français') + ' · ajouté le ' + quand(r.cree));
      const p = mk('span', 'rv-pill ' + (r.final_le ? 's-final' : r.statut === 'envoyee' && !r.modifie_apres_envoi ? 's-fait' : 's-user'),
        r.final_le ? 'Script final ✓' : r.statut === 'envoyee' ? (r.modifie_apres_envoi ? 'Modifié' : 'Envoyé ✓') : 'À revoir');
      b.append(mk('span', 'rvw-item-t', r.titre), p, s); b.addEventListener('click', () => ouvre(r.id, true)); LISTE.appendChild(b);
    });
  }

  // ---------- un script
  function ouvre(id, lien) {
    const r = ITEMS.find((x) => x.id === id); if (!r) return ferme(lien);
    if (!COUR || COUR.id !== id) { $('rvs-modele').value = r.modele || ''; $('rvs-effort').value = r.effort || ''; CTEXTE.value = ''; }
    COUR = r; BROUILLON = null; SEL = null; EDITE = 0; FOCUS = 0; erreur('');
    $('rvw-accueil').hidden = true; $('rvw-vue').hidden = true; VUE.hidden = false; $('rvs-titre').textContent = r.titre;
    if (lien) history.replaceState(null, '', '#script-' + id);
    dessine(); window.scrollTo(0, 0);
  }
  function ferme(lien) {
    COUR = null; BROUILLON = null; SEL = null; EDITE = 0; BARRE.hidden = true;
    VUE.hidden = true; $('rvw-accueil').hidden = false;
    if (lien) history.replaceState(null, '', '#revue'); dessineListe();
  }
  $('rvs-retour').addEventListener('click', () => { if (!BROUILLON || !CTEXTE.value.trim() || confirm('Abandonner ce post-it ?')) ferme(true); });

  function dessine() { dessineTexte(); dessineNotes(); dessineEnvoi(); }

  // découpe un paragraphe aux bords des passages ; deux passages peuvent se chevaucher
  function paragraphe(source, i, langue) {
    const e = mk('p', 'rvs-t'); e.lang = langue; e.dataset.p = i; e.dataset.l = langue;
    const car = Array.from(source);
    const ici = notesActives().filter((n) => n.p === i && n.langue === langue);
    const brouillon = BROUILLON && BROUILLON.p === i && BROUILLON.langue === langue ? BROUILLON : null;
    const zones = brouillon ? ici.concat(brouillon) : ici;
    const bords = Array.from(new Set([0, car.length].concat(...zones.map((z) => [z.debut, z.fin])))).sort((a, b) => a - b);
    for (let k = 0; k + 1 < bords.length; k++) {
      const a = bords[k], b = bords[k + 1], morceau = car.slice(a, b).join('');
      const ids = ici.filter((n) => n.debut <= a && n.fin >= b).map((n) => n.id);
      const essai = !!brouillon && brouillon.debut <= a && brouillon.fin >= b;
      if (!ids.length && !essai) { e.appendChild(document.createTextNode(morceau)); continue; }
      const m = mk('mark', essai ? 'rvs-brouillon' : '', morceau); if (ids.length) m.dataset.ids = ids.join(' '); e.appendChild(m);
    }
    return e;
  }
  function dessineTexte() {
    const saisie = document.activeElement === CTEXTE;
    TEXTE.replaceChildren();
    COUR.paragraphes.forEach((para, i) => {
      const s = mk('section', 'rvs-p'); s.appendChild(mk('span', 'rvs-n', String(i + 1)));
      const cols = mk('div', 'rvs-cols' + ('de' in para ? ' rvs-bi' : ''));
      ['de', 'fr'].forEach((l) => { if (l in para) cols.appendChild(paragraphe(para[l], i, l)); });
      s.appendChild(cols); TEXTE.appendChild(s);
    });
    placeCompo(); allume();
    if (saisie) CTEXTE.focus({preventScroll: true});
  }
  // grand écran : saisie dans la colonne de droite ; sinon juste sous le paragraphe surligné
  function placeCompo() {
    COMPO.hidden = !BROUILLON;
    const sous = BROUILLON && !LARGE.matches ? TEXTE.querySelectorAll('.rvs-p')[BROUILLON.p] : null;
    if (sous) sous.appendChild(COMPO); else COTE.prepend(COMPO);
    if (!BROUILLON) return;
    $('rvs-cquand').textContent = 'Post-it · ' + lieu(BROUILLON);
    $('rvs-ccite').textContent = BROUILLON.citation;
  }
  LARGE.addEventListener('change', () => { if (COUR) placeCompo(); });

  // surlignage et note choisis : uniquement des classes, pour ne pas perdre une sélection en cours
  function allume() {
    TEXTE.querySelectorAll('mark[data-ids]').forEach((m) => m.classList.toggle('rvs-on', m.dataset.ids.split(' ').includes(String(FOCUS))));
    NOTES.querySelectorAll('.rvw-n').forEach((li) => li.classList.toggle('rvw-n-on', li.id === 'rvs-n-' + FOCUS));
  }
  const montre = (e) => { if (e) e.scrollIntoView({behavior: 'smooth', block: 'center'}); };
  function vaA(n) { FOCUS = n.id; allume(); montre(TEXTE.querySelector('mark.rvs-on')); }
  TEXTE.addEventListener('click', (ev) => {
    const m = ev.target.closest('mark[data-ids]'); if (!m || !window.getSelection().isCollapsed) return;
    const ids = m.dataset.ids.split(' ').map(Number);
    FOCUS = ids[(ids.indexOf(FOCUS) + 1) % ids.length]; allume(); // passages superposés : chaque toucher passe au suivant
    montre($('rvs-n-' + FOCUS));
  });

  function dessineNotes() {
    NOTES.replaceChildren();
    notesActives().sort((a, b) => b.id - a.id).forEach((n) => {
      const li = mk('li', 'rvw-n'); li.id = 'rvs-n-' + n.id;
      const num = mk('button', 'rvw-tc', '§ ' + (n.p + 1)); num.type = 'button'; num.setAttribute('aria-label', 'Voir le passage, ' + lieu(n));
      num.addEventListener('click', () => vaA(n));
      const cite = mk('button', 'rvs-n-cite', ('de' in COUR.paragraphes[n.p] ? n.langue.toUpperCase() + ' · ' : '') + '« ' + n.citation + ' »'); cite.type = 'button';
      cite.addEventListener('click', () => vaA(n));
      li.append(num, cite);
      if (EDITE === n.id) {
        const f = mk('form', 'rvw-edit'); const ta = mk('textarea', 'rv-area'); ta.value = n.texte; ta.maxLength = 500; ta.rows = 3;
        const ok = mk('button', 'rvw-b rvw-b-ok', 'Enregistrer'); ok.type = 'submit';
        const no = mk('button', 'rvw-b', 'Annuler'); no.type = 'button'; no.addEventListener('click', () => { EDITE = 0; dessineNotes(); allume(); });
        f.addEventListener('submit', async (ev) => { ev.preventDefault(); const v = ta.value.trim(); if (!v) return;
          try { await api('PATCH', '/api/scripts/' + COUR.id + '/notes/' + n.id, {texte: v}); EDITE = 0; erreur(''); await recharge(); } catch (e) { erreur(e.message); } });
        const acts = mk('div', 'rvw-acts'); acts.append(no, ok); f.append(ta, acts); li.appendChild(f);
        setTimeout(() => ta.focus(), 0);
      } else {
        const tx = mk('p', 'rvw-n-t', n.texte); tx.addEventListener('click', () => vaA(n));
        const acts = mk('div', 'rvw-acts');
        const ed = mk('button', 'rvw-b', 'Modifier'); ed.type = 'button'; ed.addEventListener('click', () => { EDITE = n.id; dessineNotes(); allume(); });
        const del = mk('button', 'rvw-b rvw-b-del', 'Supprimer'); del.type = 'button';
        del.addEventListener('click', async () => { if (!confirm('Supprimer ce post-it ?')) return;
          try { await api('DELETE', '/api/scripts/' + COUR.id + '/notes/' + n.id); if (FOCUS === n.id) FOCUS = 0; erreur(''); await recharge(); } catch (e) { erreur(e.message); } });
        acts.append(ed, del); li.append(tx, acts);
      }
      NOTES.appendChild(li);
    });
  }
  function dessineEnvoi() {
    const r = COUR, n = notesActives().length;
    if (r.statut === 'envoyee') {
      ETAT.textContent = r.modifie_apres_envoi ? 'Modifié depuis l’envoi du ' + quand(r.envoye_le) + '.' : 'Retours envoyés le ' + quand(r.envoye_le) + ' ✓';
      ETAT.hidden = false; BENV.textContent = 'Renvoyer mes retours';
    } else { ETAT.hidden = true; BENV.textContent = 'Envoyer mes retours'; }
    BENV.disabled = n === 0 && r.statut !== 'envoyee';
    const BF = $('rvs-final'); BF.disabled = false; BF.setAttribute('aria-pressed', !!r.final_le); BF.textContent = r.final_le ? '✓ Script final (annuler)' : 'Marquer comme script final';
    $('rvs-nbnotes').textContent = n ? n + ' post-it' + (n > 1 ? 's' : '') : 'Surligne un passage';
  }

  // ---------- sélection
  // le passage sélectionné, limité au premier paragraphe (et à la première langue) touché
  function passage() {
    const s = window.getSelection();
    if (!COUR || VUE.hidden || !s.rangeCount || s.isCollapsed) return null;
    const r = s.getRangeAt(0);
    for (const el of TEXTE.querySelectorAll('.rvs-t')) {
      if (!r.intersectsNode(el)) continue;
      const x = document.createRange(); x.selectNodeContents(el);
      if (r.compareBoundaryPoints(Range.START_TO_START, x) > 0) x.setStart(r.startContainer, r.startOffset);
      if (r.compareBoundaryPoints(Range.END_TO_END, x) < 0) x.setEnd(r.endContainer, r.endOffset);
      const brut = x.toString(), net = brut.trim(); if (!net) continue;
      const avant = document.createRange(); avant.selectNodeContents(el); avant.setEnd(x.startContainer, x.startOffset);
      const debut = Array.from(avant.toString() + brut.slice(0, brut.length - brut.trimStart().length)).length;
      return {p: +el.dataset.p, langue: el.dataset.l, debut, fin: debut + Array.from(net).length, citation: net};
    }
    return null;
  }
  document.addEventListener('selectionchange', () => {
    const p = passage();
    clearTimeout(oubli);
    if (p) { SEL = p; BARRE.hidden = false; return; }
    // sur iOS, toucher le bouton efface la sélection avant le clic : on la garde un instant
    oubli = setTimeout(() => { SEL = null; BARRE.hidden = true; }, 500);
  });
  COLLER.addEventListener('pointerdown', (ev) => ev.preventDefault());
  COLLER.addEventListener('click', () => {
    const p = passage() || SEL; if (!p) return;
    BROUILLON = p; SEL = null; FOCUS = 0; BARRE.hidden = true; erreur('');
    window.getSelection().removeAllRanges();
    dessineTexte();
    CTEXTE.focus({preventScroll: true}); // dans le geste, sinon iOS n'ouvre pas le clavier
    COMPO.scrollIntoView({behavior: 'smooth', block: 'nearest'});
  });
  $('rvs-cannule').addEventListener('click', () => { BROUILLON = null; CTEXTE.value = ''; dessineTexte(); });
  COMPO.addEventListener('submit', async (ev) => {
    ev.preventDefault(); const v = CTEXTE.value.trim(); if (!v || !BROUILLON || !COUR) return;
    const btn = $('rvs-cok'); btn.disabled = true;
    const {p, langue, debut, fin} = BROUILLON;
    try { const n = await api('POST', '/api/scripts/' + COUR.id + '/notes', {p, langue, debut, fin, texte: v});
      BROUILLON = null; CTEXTE.value = ''; FOCUS = n.id; erreur(''); await recharge(); }
    catch (e) { erreur(e.message); }
    btn.disabled = false;
  });
  $('rvs-final').addEventListener('click', async () => {
    if (!COUR) return; const b = $('rvs-final'); b.disabled = true;
    try { await api('POST', '/api/scripts/' + COUR.id + '/final', {final: !COUR.final_le}); erreur(''); await recharge(); } catch (e) { erreur(e.message); b.disabled = false; }
  });
  BENV.addEventListener('click', async () => {
    if (!COUR) return; BENV.disabled = true;
    try { await api('POST', '/api/scripts/' + COUR.id + '/envoyer', {modele: $('rvs-modele').value, effort: $('rvs-effort').value}); erreur(''); await recharge(); }
    catch (e) { erreur(e.message); BENV.disabled = false; }
  });

  // ---------- données
  async function recharge() {
    const j = await api('GET', '/api/scripts'); ITEMS = Array.isArray(j.items) ? j.items : [];
    if (COUR) { const r = ITEMS.find((x) => x.id === COUR.id); if (r && r.statut !== 'archivee') { COUR = r; dessine(); } else ferme(false); }
    dessineListe();
  }
  const occupe = () => !!BROUILLON || !!EDITE || !!passage();
  async function sonder() {
    if (document.hidden || racine.hidden) return;
    try { const v = await api('GET', '/api/version'); const p = (v.parts || {}).scripts || '';
      if (occupe()) return;
      if (VERS && p !== VERS) await recharge(); VERS = p; } catch (e) { /* réessaie */ }
  }
  function demarre() { clearInterval(sonde); if (!document.hidden && !racine.hidden) sonde = setInterval(sonder, 8000); }
  document.addEventListener('visibilitychange', demarre);

  // app.js appelle revueOuverte / revuePause (définies par revue.js) : on les complète
  const ouverteVideos = window.revueOuverte, pauseVideos = window.revuePause;
  window.revueOuverte = async () => {
    const videos = ouverteVideos && ouverteVideos();
    try { if (!occupe()) await recharge(); } catch (e) { LISTE.replaceChildren(mk('p', 'rv-err', 'Liste indisponible. Réessaie.')); }
    const m = /^#script-(\d+)$/.exec(location.hash); if (m && (!COUR || COUR.id !== +m[1])) ouvre(+m[1], false);
    demarre(); await videos;
  };
  window.revuePause = () => { if (pauseVideos) pauseVideos(); clearInterval(sonde); BARRE.hidden = true; };
  api('GET', '/api/scripts').then((j) => { ITEMS = j.items || []; dessineListe(); }).catch(() => {});
})();
