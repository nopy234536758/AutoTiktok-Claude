// Onglet « Créer » : l'utilisateur commande une vidéo. Le serveur la range dans commandes.json et ajoute une ligne à la to-do de Jarvis.
(() => {
  const f = document.getElementById('mk-form'); if (!f) return;
  const $ = (id) => document.getElementById(id);
  // Chaînes, voix et musiques : GET /api/config (variables CHANNELS, VOICES, MUSIC du serveur). Rien en dur.
  const opt = (sel, v, avant) => { const o = document.createElement('option'); o.value = v; o.textContent = v; sel.insertBefore(o, avant || null); };
  async function config() {
    let c = {channels: [], voices: [], music: []};
    try { c = await (await fetch('/api/config', {cache: 'no-store'})).json(); } catch (e) { /* valeurs vides */ }
    const fs = $('mk-chaines');
    if (c.channels && c.channels.length) c.channels.forEach((n) => { const l = document.createElement('label'); l.className = 'mk-puce';
      const i = document.createElement('input'); i.type = 'radio'; i.name = 'chaine'; i.value = n; i.required = true; const sp = document.createElement('span'); sp.textContent = n; l.append(i, sp); fs.appendChild(l); });
    else { const i = document.createElement('input'); i.className = 'rv-input'; i.name = 'chaine'; i.required = true; i.maxLength = 60; i.autocomplete = 'off'; i.placeholder = 'Nom de la chaîne'; fs.appendChild(i); }
    (c.voices || []).forEach((v) => opt($('mk-voix'), v, $('mk-voix').querySelector('option[value="ma-voix"]')));
    (c.music || []).forEach((v) => opt($('mk-musique'), v, $('mk-musique').querySelector('option[value="autre"]')));
  }
  const ETATS = {nouvelle: 'reçue', en_cours: 'en cours', livree: 'livrée', annulee: 'annulée'};
  const coche = (n) => (f.querySelector('input[name="' + n + '"]:checked') || f.querySelector('input[type="text"][name="' + n + '"], input:not([type])[name="' + n + '"]') || {}).value || '';
  const maj = () => { const k = coche('type') === 'kakashi'; $('mk-ref-bloc').hidden = !k; $('mk-sujet-bloc').hidden = k; $('mk-musique-autre').hidden = $('mk-musique').value !== 'autre'; };
  f.addEventListener('change', (ev) => {
    maj(); $('mk-ok').hidden = true; });
  async function liste() {
    try { const j = await (await fetch('/api/commandes', {cache: 'no-store'})).json(); const ul = $('mk-liste'); ul.replaceChildren();
      j.items.slice().reverse().slice(0, 12).forEach((c) => { const li = document.createElement('li'); li.className = 'rv-td ro';
        const b = document.createElement('div'); b.className = 'rv-td-b'; const t = document.createElement('span'); t.className = 'rv-td-t'; t.textContent = c.chaine + ' · ' + (c.type === 'kakashi' ? 'kakashi' : (c.sujet || 'sujet au choix'));
        const m = document.createElement('p'); m.className = 'rv-k-m'; m.textContent = '#' + c.id + ' · ' + (ETATS[c.statut] || c.statut) + (c.heure ? ' · voulue à ' + c.heure : ''); b.append(t, m); li.appendChild(b); ul.appendChild(li); });
      if (!j.items.length) { const li = document.createElement('li'); li.className = 'rv-empty'; li.textContent = 'Aucune commande pour l’instant.'; ul.appendChild(li); }
    } catch (e) { /* la liste se rechargera */ } }
  f.addEventListener('submit', async (ev) => { ev.preventDefault(); const b = $('mk-go'), err = $('mk-err'); err.hidden = true; b.disabled = true;
    const c = {chaine: coche('chaine'), type: coche('type')};
    ['reference', 'sujet', 'voix', 'musique', 'musique_autre', 'duree', 'modele', 'effort', 'style', 'clips', 'heure', 'note'].forEach((n) => { c[n] = f.elements[n].value.trim(); });
    c.valider_script = f.elements.valider_script.checked;
    try { const r = await fetch('/api/commandes', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(c)});
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.erreur || r.status); }
      f.reset(); maj(); $('mk-ok').hidden = false; await liste();
    } catch (e) { err.textContent = 'Pas envoyé : ' + e.message; err.hidden = false; }
    b.disabled = false; });
  config(); maj(); liste(); document.querySelector('.rv-nav [data-page="creer"]').addEventListener('click', liste);
})();
