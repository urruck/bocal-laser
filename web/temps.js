// Boc@l Laser : temps d'usage réel des lasers, sessions des usagers, minutes entamées.
// Le chronométrage se fait côté serveur (chrono.py) : ici, l'affichage et les réglages.
"use strict";

const NOMS_MACHINES_TEMPS = { P2: "xTool P2", F1U: "xTool F1 Ultra", RS: "Robotseed" };
const STATUTS_EN_COURS = { attente: "En attente du lancement", travail: "Laser en marche", pause: "En pause" };
const temps = { session: null, total: 0, parMachine: {}, travaux: [], enCours: [], chrono: null, dernierTermine: 0 };

function chronoTexte(s) {
  s = Math.max(0, Math.round(s || 0));
  if (s < 60) return `${s} s`;
  const h = Math.floor(s / 3600), mn = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h} h ${String(mn).padStart(2, "0")} min` : `${mn} min ${String(sec).padStart(2, "0")} s`;
}
// Minutes comptées : temps arrondi à la minute entamée (même règle que chrono.py)
const minutesEntamees = (s) => (s > 0 ? Math.max(1, Math.ceil((s - 1) / 60)) : 0);
const minTexte = (n) => `${n} min`;

// Minutes comptées pour des lignes du journal : par session (un travail hors session compte seul)
function minutesLignes(lignes) {
  const groupes = new Map();
  for (const l of lignes) {
    const cle = l.Session || `${l.Poste}|${l.Date}|${l["Début"]}`;
    groupes.set(cle, (groupes.get(cle) || 0) + (l.secondes || 0));
  }
  return [...groupes.values()].reduce((a, s) => a + minutesEntamees(s), 0);
}
const nbSessions = (lignes) => new Set(lignes.map((l) => l.Session || `${l.Poste}|${l.Date}|${l["Début"]}`)).size;

async function majSession(r) {
  try { r = r || await api("session"); } catch (_) { return null; }
  temps.session = r.session || null;
  temps.total = r.total || 0;
  temps.parMachine = r.par_machine || {};
  temps.travaux = r.travaux || [];
  temps.enCours = r.en_cours || [];
  afficherPuceSession();
  return r;
}

function afficherPuceSession() {
  const p = $("#puce-session");
  if (!p) return;
  const c = temps.chrono;
  $("#session-nom").textContent = temps.session ? temps.session.usager : "Aucune session";
  $("#session-detail").textContent =
    c && c.etat === "travail" ? `Laser en marche · ${chronoTexte(c.usage)}`
      : c && c.etat === "pause" ? `En pause · ${chronoTexte(c.usage)}`
        : c && c.etat === "attente" ? "En attente du lancement"
          : temps.session ? `${chronoTexte(temps.total)} de laser · ${minTexte(minutesEntamees(temps.total))}`
            : "Qui utilise la laser ?";
  p.classList.toggle("active", !!temps.session);
  p.classList.toggle("en-marche", c?.etat === "travail" || c?.etat === "pause");
}

// Appelé à chaque relevé de l'état de la machine (sonderEtat)
function suivreChrono(r) {
  temps.chrono = r.chrono || null;
  let fini = false;
  for (const t of r.termines || []) {
    if (t.n <= temps.dernierTermine) continue;
    temps.dernierTermine = t.n;
    fini = true;
    const qui = t.usager ? `, ajoutés à la session de ${t.usager}` : "";
    toast(`${t.nom_machine} : travail ${t.statut} · ${chronoTexte(t.usage)} de laser${qui}`, t.statut.startsWith("terminé") ? "ok" : "", 9000);
    if (t.erreur) toast(`Journal des temps inaccessible (${t.erreur}) : ligne copiée dans temps-laser-secours.csv`, "erreur", 9000);
  }
  if (fini) majSession(); else afficherPuceSession();
}

// --- Fenêtre de la session -----------------------------------------------------------------

async function usagersRecents() {
  try {
    const r = await api("journal");
    return [...new Set(r.lignes.map((l) => l.Usager).filter(Boolean).reverse())].slice(0, 60);
  } catch (_) { return []; }
}

function champUsager(noms, valeur = "") {
  return `<div class="ligne-champ"><label for="usager">Prénom de l'usager</label><input id="usager" class="champ-usager" list="usagers-recents" autocomplete="off" maxlength="40" value="${esc(valeur)}" placeholder="Prénom"></div>` +
    `<p class="aide-temps">Le prénom seul suffit (pas de nom de famille) ; en cas de doublon, ajoutez une initiale : « Marie D. ».</p>` +
    `<datalist id="usagers-recents">${noms.map((n) => `<option value="${esc(n)}">`).join("")}</datalist>`;
}

async function commencerSession(nom) {
  if (!nom.trim()) { toast("Indiquez le prénom de l'usager.", "erreur"); return false; }
  await majSession(await api("session", { action: "ouvrir", usager: nom }));
  toast(`Session de ${temps.session.usager} commencée`, "ok");
  return true;
}

function tableTravaux(lignes, avecUsager = false) {
  if (!lignes.length) return `<p class="vide-temps">Aucun travail pour l'instant.</p>`;
  return `<div class="table-temps"><table><thead><tr><th>${avecUsager ? "Date" : "Heure"}</th>${avecUsager ? "<th>Usager</th>" : ""}<th>Machine</th><th>Fichier</th><th class="nb">Temps laser</th><th>Statut</th></tr></thead><tbody>` +
    lignes.map((l) => `<tr><td>${esc(avecUsager ? `${l.Date.split("-").reverse().join("/")} ${l["Début"].slice(0, 5)}` : l["Début"].slice(0, 5))}</td>` +
      (avecUsager ? `<td>${esc(l.Usager || "—")}</td>` : "") +
      `<td>${esc(l.Machine)}</td><td>${esc(l.Fichier || "—")}</td><td class="nb">${chronoTexte(l.secondes)}</td><td>${esc(l.Statut)}</td></tr>`).join("") +
    `</tbody></table></div>`;
}

async function ouvrirSession() {
  const r = await majSession();
  if (!r) return toast("Temps de découpe indisponibles.", "erreur");
  if (!temps.session) {
    const noms = await usagersRecents();
    const m = modale({
      titre: "Nouvelle session",
      corps: `<p>Le temps de laser de chaque travail envoyé sera compté au nom de l'usager, jusqu'à la fin de la session.</p>${champUsager(noms)}`,
      boutons: [
        { texte: "Historique des temps", icone: "chrono", action: ouvrirHistorique },
        { texte: "Annuler" },
        { texte: "Commencer la session", genre: "primaire", icone: "usager", action: async () => { if (await commencerSession($("#usager", m).value)) fermerModale(); } },
      ],
    });
    $("#usager", m).addEventListener("keydown", (e) => { if (e.key === "Enter") $("footer .primaire", m).click(); });
    return;
  }
  const s = temps.session;
  const parMachine = Object.entries(temps.parMachine).map(([nom, sec]) =>
    `<div class="stat"><span>${esc(nom)}</span><b>${chronoTexte(sec)}</b></div>`).join("");
  const enCours = temps.enCours.map((c) => `<div class="note info">${icone("chrono", 18)}<span>${esc(c.nom_machine)} · ${esc(c.fichier || "travail")} : ${STATUTS_EN_COURS[c.etat] || c.etat}${c.usage ? ` (${chronoTexte(c.usage)})` : ""}</span></div>`).join("");
  modale({
    titre: `Session de ${s.usager}`, large: true,
    corps: `<div class="stats"><div class="stat"><span>Début</span><b>${esc(s.debut.split(" ")[1])}</b></div>${parMachine}` +
      `<div class="stat"><span>Temps de laser</span><b>${chronoTexte(temps.total)}</b></div>` +
      `<div class="stat total"><span>Minutes comptées</span><b>${minTexte(minutesEntamees(temps.total))}</b></div></div>${enCours}` +
      `<h3 class="titre-temps">Travaux de la session</h3>${tableTravaux(temps.travaux)}` +
      `<p class="aide-temps">Le temps compté va du lancement sur la machine à la fin du travail, pauses comprises (l'attente du bouton ne compte pas). Le total de la session est arrondi à la minute entamée. Laissez Boc@l Laser ouvert pendant la découpe.</p>`,
    boutons: [
      { texte: "Historique des temps", icone: "chrono", action: ouvrirHistorique },
      { texte: "Fermer" },
      { texte: "Terminer la session", genre: "primaire", icone: "coche", action: terminerSession },
    ],
  });
}

async function terminerSession() {
  if (temps.enCours.some((c) => c.etat !== "attente") &&
      !(await confirmer("Travail en cours", "Un travail est encore en cours : son temps ne sera pas compté dans cette session.", "Terminer quand même"))) return;
  try {
    const r = await api("session", { action: "fermer" });
    await majSession({ session: null });
    modale({
      titre: "Session terminée",
      corps: `<div class="grand-etat"><h3>${esc(r.session.usager)}</h3>` +
        `<p class="gros-temps">Minutes comptées : <b>${minTexte(minutesEntamees(r.total || 0))}</b></p>` +
        `<p>${chronoTexte(r.total || 0)} de laser · ${(r.travaux || []).length} travail(s)${Object.keys(r.par_machine || {}).length ? " · " + Object.entries(r.par_machine).map(([n, s]) => `${esc(n)} : ${chronoTexte(s)}`).join(" · ") : ""}</p></div>`,
      boutons: [{ texte: "Fermer", genre: "primaire" }],
    });
  } catch (e) { toast(e.message, "erreur"); }
}

// Avant un envoi sans session : demander qui utilise la laser. Renvoie false si on annule.
function demanderSession() {
  return new Promise(async (res) => {
    const noms = await usagersRecents();
    const m = modale({
      titre: "Qui utilise la laser ?",
      corps: `<p>Le temps de laser de ce travail et des suivants sera compté au nom de l'usager.</p>${champUsager(noms)}`,
      boutons: [
        { texte: "Annuler", action: () => { fermerModale(); res(false); } },
        { texte: "Continuer sans session", action: () => { fermerModale(); res(true); } },
        { texte: "Commencer la session", genre: "primaire", icone: "usager", action: async () => { if (await commencerSession($("#usager", m).value)) { fermerModale(); res(true); } } },
      ],
    });
    $("#usager", m).addEventListener("keydown", (e) => { if (e.key === "Enter") $("footer .primaire", m).click(); });
    $("[data-fermer]", m)?.addEventListener("click", () => res(false));
  });
}

// --- Historique, export et réglages ------------------------------------------------------------

async function ouvrirHistorique(_, moisChoisi) {
  let r;
  try { r = await api("journal"); } catch (e) { return toast(e.message, "erreur"); }
  const mois = [...new Set(r.lignes.map((l) => l.Date.slice(0, 7)))].sort().reverse();
  const courant = new Date().toISOString().slice(0, 7);
  if (!mois.includes(courant)) mois.unshift(courant);
  const choisi = moisChoisi && mois.includes(moisChoisi) ? moisChoisi : mois[0];
  const lignes = r.lignes.filter((l) => l.Date.startsWith(choisi));
  const parUsager = new Map();
  for (const l of lignes) { const u = l.Usager || "(sans session)"; if (!parUsager.has(u)) parUsager.set(u, []); parUsager.get(u).push(l); }
  const nomMois = (m) => new Date(m + "-15").toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
  const totalS = lignes.reduce((a, l) => a + l.secondes, 0);
  const resume = parUsager.size ? `<div class="table-temps court"><table><thead><tr><th>Usager</th><th class="nb">Sessions</th><th class="nb">Travaux</th><th class="nb">Temps laser</th><th class="nb">Minutes comptées</th></tr></thead><tbody>` +
    [...parUsager.entries()].sort((a, b) => a[0].localeCompare(b[0], "fr")).map(([u, ls]) =>
      `<tr><td>${esc(u)}</td><td class="nb">${nbSessions(ls)}</td><td class="nb">${ls.length}</td><td class="nb">${chronoTexte(ls.reduce((a, l) => a + l.secondes, 0))}</td><td class="nb">${minTexte(minutesLignes(ls))}</td></tr>`).join("") +
    `<tr class="total"><td>Total</td><td class="nb">${nbSessions(lignes)}</td><td class="nb">${lignes.length}</td><td class="nb">${chronoTexte(totalS)}</td><td class="nb">${minTexte(minutesLignes(lignes))}</td></tr></tbody></table></div>` : "";
  let n = {};
  try { n = await api("nuage"); } catch (_) { /* rien */ }
  const ligneNuage = !n.actif ? `<p class="aide-temps">Pour recevoir les temps dans un tableur sur Nextcloud : « Réglages ».</p>`
    : n.ok ? `<div class="note info">${icone("coche", 18)}<span>Tableur Nextcloud à jour (${esc(n.quand)})</span></div>`
      : n.ok === false ? `<div class="note attention">${icone("alerte", 18)}<span>Envoi Nextcloud en échec : ${esc(n.probleme || "")}. Nouvel essai toutes les 5 minutes.</span></div>` : "";
  const m = modale({
    titre: "Historique des temps de découpe", large: true,
    corps: `<div class="ligne-temps"><label>Mois <select id="mois-temps">${mois.map((x) => `<option value="${x}"${x === choisi ? " selected" : ""}>${nomMois(x)}</option>`).join("")}</select></label>` +
      `<small>Journal : ${esc(r.dossier)}</small></div>` +
      (resume || `<p class="vide-temps">Aucun travail en ${nomMois(choisi)}.</p>`) +
      (lignes.length ? `<h3 class="titre-temps">Détail</h3>${tableTravaux(lignes.slice().reverse(), true)}` : "") + ligneNuage,
    boutons: [
      { texte: "Réglages", icone: "reglages", action: reglagesTemps },
      ...(n.actif ? [{ texte: "Ouvrir sur Nextcloud", icone: "nuage", action: () => api("nuage", { action: "ouvrir" }).catch((e) => toast(e.message, "erreur")) }] : []),
      { texte: "Ouvrir le dossier", icone: "dossier", action: () => api("journal_dossier").catch((e) => toast(e.message, "erreur")) },
      { texte: "Exporter le mois", icone: "exporter", action: async () => {
        try { const x = await api("journal_exporter", { mois: choisi }); if (!x.annule) toast(`${x.n} ligne(s) exportée(s) : ${x.chemin}`, "ok", 7000); }
        catch (e) { toast(e.message, "erreur"); }
      } },
      { texte: "Fermer", genre: "primaire" },
    ],
  });
  $("#mois-temps", m).onchange = (e) => ouvrirHistorique(null, e.target.value);
}

function reglagesTemps() {
  const m = modale({
    titre: "Réglages des temps de découpe",
    corps: `<h3 class="titre-temps">Tableur sur Nextcloud</h3>` +
      `<p class="aide-temps">Dans Nextcloud, partagez par lien un classeur .xlsx (ou un dossier) en autorisant la modification, puis collez le lien ici. ` +
      `Après chaque travail, le classeur est mis à jour (par mois et par usager, sessions, travaux), avec les temps de tous les postes.</p>` +
      `<div class="ligne-champ"><label for="nuage-lien">Lien de partage</label><input id="nuage-lien" value="${esc(etat.nuageLien || "")}" placeholder="https://cloud.exemple.fr/s/AbCdEf123" spellcheck="false"></div>` +
      `<div class="ligne-champ"><label for="nuage-mdp">Mot de passe du lien</label><input id="nuage-mdp" type="password" value="${esc(etat.nuageMdp || "")}" placeholder="Facultatif" autocomplete="off"></div>` +
      `<div id="nuage-etat"></div>` +
      `<h3 class="titre-temps">Journal sur ce poste</h3>` +
      `<p class="aide-temps">Un fichier temps-laser-&lt;poste&gt;.csv par ordinateur, lisible dans un tableur. Il fait foi si Nextcloud est injoignable. Vide : dossier de configuration de Boc@l Laser.</p>` +
      `<div class="champ-ip"><input id="dossier-journal" value="${esc(etat.dossierJournal || "")}" placeholder="Dossier de configuration">` +
      `<button class="btn secondaire" id="choisir-dossier">${icone("dossier", 17)}Parcourir…</button></div>`,
    boutons: [
      { texte: "Annuler", action: () => ouvrirHistorique() },
      { texte: "Enregistrer et envoyer", genre: "primaire", action: async (b) => {
        etat.nuageLien = $("#nuage-lien", m).value.trim();
        etat.nuageMdp = $("#nuage-mdp", m).value;
        etat.dossierJournal = $("#dossier-journal", m).value.trim();
        await sauverReglages();   // le serveur relit ces réglages dans reglages.json
        await majSession();
        if (!etat.nuageLien) { toast("Réglages des temps enregistrés", "ok"); return ouvrirHistorique(); }
        b.disabled = true;
        $("#nuage-etat", m).innerHTML = `<div class="note info">${icone("nuage", 18)}<span>Envoi vers Nextcloud…</span></div>`;
        try {
          const r = await api("nuage", { action: "envoyer" });
          if (r.ok) { toast(`Tableur Nextcloud à jour (${r.travaux} ${r.travaux > 1 ? "travaux" : "travail"})`, "ok", 6000); return ouvrirHistorique(); }
          $("#nuage-etat", m).innerHTML = `<div class="note attention">${icone("alerte", 18)}<span>${esc(r.probleme || "Envoi impossible")}</span></div>`;
        } catch (e) { toast(e.message, "erreur"); }
        b.disabled = false;
      } },
    ],
  });
  $("#choisir-dossier", m).onclick = async () => {
    try {
      const r = await api("journal_dossier", { choisir: true });
      if (r.dossier) $("#dossier-journal", m).value = r.dossier;
      else if (!etat.avecFenetre) toast("Hors de la fenêtre Boc@l Laser : écrivez le chemin du dossier.", "", 5000);
    } catch (e) { toast(e.message, "erreur"); }
  };
}
