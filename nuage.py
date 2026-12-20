"""Envoi des temps de découpe vers un dossier Nextcloud partagé par lien.

Dans Nextcloud, on partage un dossier par lien avec le droit de modifier
(mot de passe facultatif) et on colle ce lien dans Boc@l Laser. Aucun compte
Nextcloud n'est enregistré sur les postes du fablab.

Après chaque travail terminé, chaque poste :
  1. dépose son journal dans journaux/temps-laser-<poste>.csv ;
  2. relit les journaux de tous les postes ;
  3. réécrit « Temps de découpe laser.xlsx » (par mois et par usager, sessions,
     travaux), qui s'ouvre dans Nextcloud Office, Excel ou LibreOffice.
L'envoi se fait par WebDAV (bibliothèque standard de Python). En cas d'échec
(pas de réseau…), il est retenté toutes les 5 minutes : le journal local fait foi.
"""
import base64
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import chrono
import tableur

NOM_TABLEUR = "Temps de découpe laser.xlsx"
DOSSIER_JOURNAUX = "journaux"
NOUVEL_ESSAI = 5 * 60


def lire_lien(lien):
    """« https://cloud.exemple.fr/s/AbC123 » -> ("https://cloud.exemple.fr", "AbC123")."""
    m = re.match(r"\s*(https?://[^?#\s]+?)/(?:index\.php/)?s/([A-Za-z0-9]+)/?(?:[?#].*)?\s*$", lien or "")
    if not m:
        raise ValueError("Lien de partage Nextcloud attendu, de la forme https://…/s/AbCdEf123")
    return m.group(1), m.group(2)


class Dav:
    """Accès WebDAV à un dossier partagé par lien public."""

    def __init__(self, lien, mot_de_passe=""):
        self.base, self.jeton = lire_lien(lien)
        self.mdp = mot_de_passe or ""
        self.racine = None
        self.auth = None

    def _requete(self, methode, url, donnees=None, entetes=None, auth=None):
        req = urllib.request.Request(url, data=donnees, method=methode)
        req.add_header("X-Requested-With", "XMLHttpRequest")
        req.add_header("User-Agent", "BocalLaser")
        if auth:
            req.add_header("Authorization", "Basic " + base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode())
        for k, v in (entetes or {}).items():
            req.add_header(k, v)
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()

    def _trouver_racine(self):
        """Point d'accès WebDAV public : récent (Nextcloud 29 et plus), puis ancien."""
        if self.racine:
            return
        essais = [(f"{self.base}/public.php/dav/files/{self.jeton}", ("anonymous", self.mdp) if self.mdp else None),
                  (f"{self.base}/public.php/webdav", (self.jeton, self.mdp))]
        derniere = None
        for racine, auth in essais:
            try:
                self._requete("PROPFIND", racine + "/", entetes={"Depth": "0"}, auth=auth)
                self.racine, self.auth = racine, auth
                return
            except urllib.error.HTTPError as e:
                derniere = e
                if e.code == 401:
                    raise RuntimeError("Nextcloud refuse l'accès : vérifiez le mot de passe du partage.") from None
                if e.code not in (404, 405, 501):
                    raise
        if derniere is not None and derniere.code == 404:
            raise RuntimeError("Partage Nextcloud introuvable : le lien a peut-être été supprimé.")
        raise RuntimeError(f"Nextcloud ne propose pas d'accès WebDAV à ce partage ({derniere}).")

    def _url(self, chemin):
        self._trouver_racine()
        return self.racine + "/" + urllib.parse.quote(chemin)

    def lister(self, dossier):
        try:
            _, corps = self._requete("PROPFIND", self._url(dossier) + "/", entetes={"Depth": "1"}, auth=self.auth)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        noms = []
        for rep in ET.fromstring(corps).iter("{DAV:}href"):
            nom = urllib.parse.unquote(rep.text.rstrip("/").rsplit("/", 1)[-1])
            if nom and nom != dossier:
                noms.append(nom)
        return noms

    def creer_dossier(self, dossier):
        try:
            self._requete("MKCOL", self._url(dossier), auth=self.auth)
        except urllib.error.HTTPError as e:
            if e.code != 405:   # 405 : existe déjà
                raise

    def lire(self, chemin):
        return self._requete("GET", self._url(chemin), auth=self.auth)[1]

    def ecrire(self, chemin, donnees, type_mime="application/octet-stream"):
        try:
            self._requete("PUT", self._url(chemin), donnees, {"Content-Type": type_mime}, auth=self.auth)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError("Le partage Nextcloud est en lecture seule : autorisez la modification "
                                   "dans les réglages du lien.") from None
            if e.code == 423:
                raise RuntimeError(f"« {chemin} » est verrouillé sur Nextcloud (ouvert en modification ?).") from None
            raise


# ---------------------------------------------------------------------------- tableur

def _date_fr(d):
    return "/".join(reversed(d.split("-"))) if d else ""


def classeur(lignes, maintenant=None):
    """Classeur .xlsx des temps de découpe (toutes les lignes de tous les postes)."""
    sessions = chrono.sessions(lignes)
    maintenant = maintenant or time.strftime("%d/%m/%Y à %H:%M")

    # Par mois et par usager
    mois = {}
    for s in sessions:
        cle = (s["date"][:7], s["usager"])
        m = mois.setdefault(cle, {"sessions": 0, "travaux": 0, "secondes": 0, "minutes": 0})
        m["sessions"] += 1
        m["travaux"] += s["travaux"]
        m["secondes"] += s["secondes"]
        m["minutes"] += s["minutes"]
    par_mois = [["Mois", "Usager", "Sessions", "Travaux", "Temps laser", "Minutes comptées"]]
    totaux = []
    for m in sorted({k[0] for k in mois}, reverse=True):
        lignes_mois = sorted((k[1], v) for k, v in mois.items() if k[0] == m)
        libelle = _date_fr(m)
        for usager, v in lignes_mois:
            par_mois.append([libelle, usager, v["sessions"], v["travaux"], chrono.hms(v["secondes"]), v["minutes"]])
        totaux.append(len(par_mois))
        par_mois.append([f"Total {libelle}", "", sum(v["sessions"] for _, v in lignes_mois),
                         sum(v["travaux"] for _, v in lignes_mois),
                         chrono.hms(sum(v["secondes"] for _, v in lignes_mois)),
                         sum(v["minutes"] for _, v in lignes_mois)])

    t_sessions = [["Date", "Usager", "Début", "Fin", "Machines", "Travaux", "Temps laser", "dont pauses",
                   "Minutes comptées", "Poste"]]
    for s in reversed(sessions):
        t_sessions.append([_date_fr(s["date"]), s["usager"], s["debut"][:5], s["fin"][:5], ", ".join(s["machines"]),
                           s["travaux"], chrono.hms(s["secondes"]), chrono.hms(s["pauses"]), s["minutes"], s["poste"]])

    t_travaux = [["Date", "Début", "Fin", "Usager", "Machine", "Fichier", "Temps laser", "Temps laser (min)",
                  "dont pauses (min)", "Durée estimée (min)", "Statut", "Poste"]]
    for l in reversed(lignes):
        t_travaux.append([_date_fr(l.get("Date")), l.get("Début", ""), l.get("Fin", ""), l.get("Usager") or "(sans session)",
                          l.get("Machine", ""), l.get("Fichier", ""), l.get("Temps laser", ""),
                          round(l["secondes"] / 60, 2), chrono.lire_minutes(l.get("dont pauses (min)")),
                          chrono.lire_minutes(l.get("Durée estimée (min)")) or "", l.get("Statut", ""),
                          l.get("Poste", "")])

    lire = [["Temps de découpe laser — Boc@l Laser"], [f"Mis à jour automatiquement le {maintenant}."], [],
            ["Temps laser : du début du travail sur la machine à sa fin, pauses comprises. L'attente avant "
             "l'appui sur le bouton de la machine n'est pas comptée."],
            ["Minutes comptées : temps laser de la session arrondi à la minute entamée (un travail hors session "
             "est arrondi seul)."],
            ["Une session est le passage d'un usager au fablab, ouverte dans Boc@l Laser."], [],
            ["Ce classeur est réécrit à chaque travail terminé : pour l'annoter, faites-en une copie."],
            ["Les journaux de chaque poste sont dans le dossier « journaux »."]]
    return tableur.classeur([
        {"nom": "Par mois", "lignes": par_mois, "largeurs": [14, 28, 10, 10, 13, 17], "totaux": totaux},
        {"nom": "Sessions", "lignes": t_sessions, "largeurs": [12, 28, 8, 8, 26, 9, 12, 12, 17, 16]},
        {"nom": "Travaux", "lignes": t_travaux, "largeurs": [12, 10, 10, 26, 15, 30, 12, 16, 16, 18, 22, 16]},
        {"nom": "À lire", "lignes": lire, "largeurs": [110], "entete": False, "totaux": [0], "texte_long": True},
    ])


# ---------------------------------------------------------------------------- envoi

class Nuage:
    """Envoi en arrière-plan, déclenché après chaque travail terminé.

    reglages : fonction qui renvoie (lien, mot_de_passe) ; journal : chrono.Journal
    """

    def __init__(self, reglages, journal):
        self.reglages = reglages
        self.journal = journal
        self.verrou = threading.Lock()
        self.evenement = threading.Event()
        self.etat = {"actif": False, "ok": None, "quand": None, "probleme": None}
        threading.Thread(target=self._boucle, daemon=True).start()

    def demander(self):
        self.evenement.set()

    def _boucle(self):
        while True:
            self.evenement.wait(NOUVEL_ESSAI if self.etat.get("ok") is False else None)
            self.evenement.clear()
            try:
                self.synchroniser()
            except Exception:   # noqa: BLE001 — l'état garde l'erreur, on réessaie plus tard
                pass

    def synchroniser(self):
        lien, mdp = self.reglages()
        if not (lien or "").strip():
            self.etat = {"actif": False, "ok": None, "quand": None, "probleme": None}
            return self.etat
        with self.verrou:
            try:
                dav = Dav(lien, mdp)
                dav.creer_dossier(DOSSIER_JOURNAUX)
                local = self.journal.fichier()
                nom_local = f"temps-laser-{chrono.POSTE}.csv"
                try:
                    with open(local, "rb") as f:
                        dav.ecrire(f"{DOSSIER_JOURNAUX}/{nom_local}", f.read(), "text/csv; charset=utf-8")
                except FileNotFoundError:
                    pass
                lignes = []
                for nom in sorted(dav.lister(DOSSIER_JOURNAUX) or []):
                    if nom.startswith("temps-laser-") and nom.endswith(".csv"):
                        lignes += chrono.lire_csv(dav.lire(f"{DOSSIER_JOURNAUX}/{nom}").decode("utf-8-sig", "replace"))
                lignes.sort(key=lambda l: (l.get("Date", ""), l.get("Début", "")))
                dav.ecrire(NOM_TABLEUR, classeur(lignes),
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.etat = {"actif": True, "ok": True, "quand": time.strftime("%d/%m/%Y %H:%M"), "probleme": None,
                             "travaux": len(lignes)}
            except Exception as e:   # noqa: BLE001
                if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError):
                    msg = f"Nextcloud injoignable ({e.reason})"
                elif isinstance(e, urllib.error.HTTPError):
                    msg = f"Nextcloud a répondu {e.code} {e.reason}"
                else:
                    msg = str(e) or e.__class__.__name__
                self.etat = {**self.etat, "actif": True, "ok": False, "probleme": msg,
                             "essai": time.strftime("%d/%m/%Y %H:%M")}
            return self.etat
