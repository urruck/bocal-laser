"""Envoi des temps de découpe vers Nextcloud, par un lien de partage.

Dans Nextcloud, on partage par lien, avec le droit de modifier (mot de passe
facultatif), soit un classeur .xlsx, soit un dossier, et on colle ce lien dans
Boc@l Laser. Aucun compte Nextcloud n'est enregistré sur les postes du fablab.

Après chaque travail terminé, chaque poste :
  - lien vers un classeur : relit le classeur, remplace les lignes de son poste
    par son journal local, garde celles des autres postes et le réécrit ;
  - lien vers un dossier : dépose son journal dans journaux/temps-laser-<poste>.csv,
    relit les journaux de tous les postes et réécrit « Temps de découpe laser.xlsx ».
Le classeur (par mois et par usager, sessions, travaux) s'ouvre dans Nextcloud
Office, Excel ou LibreOffice.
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


class Verrouille(RuntimeError):
    """Fichier verrouillé (423) : ouvert dans l'éditeur en ligne de Nextcloud (ONLYOFFICE,
    Nextcloud Office). Le verrou tient tant qu'un onglet l'affiche, même sans le modifier."""


class Dav:
    """Accès WebDAV à un dossier partagé par lien public."""

    def __init__(self, lien, mot_de_passe=""):
        self.base, self.jeton = lire_lien(lien)
        self.mdp = mot_de_passe or ""
        self.racine = None
        self.auth = None
        self.est_fichier = False   # le lien partage un fichier (le classeur) et non un dossier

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
                _, corps = self._requete("PROPFIND", racine + "/", entetes={"Depth": "0"}, auth=auth)
                self.racine, self.auth = racine, auth
                self.est_fichier = next(ET.fromstring(corps).iter("{DAV:}collection"), None) is None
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
        hrefs = [h.text or "" for h in ET.fromstring(corps).iter("{DAV:}href")]
        # la première réponse est le dossier lui-même
        return [n for n in (urllib.parse.unquote(h.rstrip("/").rsplit("/", 1)[-1]) for h in hrefs[1:]) if n]

    def creer_dossier(self, dossier):
        try:
            self._requete("MKCOL", self._url(dossier), auth=self.auth)
        except urllib.error.HTTPError as e:
            if e.code != 405:   # 405 : existe déjà
                raise

    def lire(self, chemin):
        """chemin None : le fichier partagé lui-même."""
        return self._requete("GET", self._url(chemin) if chemin else self.racine, auth=self.auth)[1]

    def ecrire(self, chemin, donnees, type_mime="application/octet-stream"):
        try:
            self._requete("PUT", self._url(chemin) if chemin else self.racine, donnees, {"Content-Type": type_mime},
                          auth=self.auth)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError("Le partage Nextcloud est en lecture seule : autorisez la modification "
                                   "dans les réglages du lien.") from None
            if e.code == 423:
                raise Verrouille(f"« {chemin or 'Le classeur'} » est ouvert dans le navigateur (éditeur en ligne de "
                                 "Nextcloud), qui le verrouille : fermez l'onglet, l'envoi sera retenté dans 5 minutes. "
                                 "Pour seulement le consulter, ouvrez-le par un lien de partage en lecture seule.") from None
            raise


# ---------------------------------------------------------------------------- tableur

def _date_fr(d):
    return "/".join(reversed(d.split("-"))) if d else ""


def _date_iso(v):
    """« 18/12/2026 » ou numéro de série de tableur -> « 2026-12-18 »."""
    if isinstance(v, (int, float)):
        return time.strftime("%Y-%m-%d", time.gmtime((v - 25569) * 86400))
    p = str(v or "").strip().split("/")
    return f"{p[2]}-{p[1].zfill(2)}-{p[0].zfill(2)}" if len(p) == 3 else str(v or "")


def _heure(v):
    if isinstance(v, (int, float)):   # fraction de jour
        s = round((v % 1) * 86400)
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"
    return str(v or "")


def _min_texte(v):
    try:
        return f"{float(str(v).replace(',', '.')):.2f}".replace(".", ",") if str(v).strip() else ""
    except ValueError:
        return ""


def lignes_du_classeur(donnees):
    """Lignes du journal relues dans la feuille « Travaux » d'un classeur écrit par classeur()."""
    try:
        feuille = tableur.lire(donnees).get("Travaux") or []
    except Exception:   # noqa: BLE001 — classeur vide, abîmé ou d'un autre format
        return []
    if not feuille:
        return []
    entete = [str(x) for x in feuille[0]]
    res = []
    for brute in feuille[1:]:
        v = dict(zip(entete, brute + [""] * (len(entete) - len(brute))))
        if not v.get("Date"):
            continue
        l = {"Date": _date_iso(v["Date"]), "Début": _heure(v.get("Début")), "Fin": _heure(v.get("Fin")),
             "Usager": "" if v.get("Usager") == "(sans session)" else str(v.get("Usager") or ""),
             "Machine": str(v.get("Machine") or ""), "Fichier": str(v.get("Fichier") or ""),
             "Temps laser (min)": _min_texte(v.get("Temps laser (min)")), "Temps laser": str(v.get("Temps laser") or ""),
             "dont pauses (min)": _min_texte(v.get("dont pauses (min)")),
             "Durée estimée (min)": _min_texte(v.get("Durée estimée (min)")), "Statut": str(v.get("Statut") or ""),
             "Session": str(v.get("Session") or ""), "Poste": str(v.get("Poste") or "")}
        l["secondes"] = round(chrono.lire_minutes(l["Temps laser (min)"]) * 60)
        res.append(l)
    return res


def classeur(lignes, maintenant=None, dossier=True):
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
                  "dont pauses (min)", "Durée estimée (min)", "Statut", "Poste", "Session"]]
    for l in reversed(lignes):
        t_travaux.append([_date_fr(l.get("Date")), l.get("Début", ""), l.get("Fin", ""), l.get("Usager") or "(sans session)",
                          l.get("Machine", ""), l.get("Fichier", ""), l.get("Temps laser", ""),
                          round(l["secondes"] / 60, 2), chrono.lire_minutes(l.get("dont pauses (min)")),
                          chrono.lire_minutes(l.get("Durée estimée (min)")) or "", l.get("Statut", ""),
                          l.get("Poste", ""), l.get("Session", "")])

    lire = [["Temps de découpe laser — Boc@l Laser"], [f"Mis à jour automatiquement le {maintenant}."], [],
            ["Temps laser : du début du travail sur la machine à sa fin, pauses comprises. L'attente avant "
             "l'appui sur le bouton de la machine n'est pas comptée."],
            ["Minutes comptées : temps laser de la session arrondi à la minute entamée (un travail hors session "
             "est arrondi seul)."],
            ["Une session est le passage d'un usager au fablab, ouverte dans Boc@l Laser."], [],
            ["Ce classeur est réécrit à chaque travail terminé : pour l'annoter, faites-en une copie."],
            ["Les journaux de chaque poste sont dans le dossier « journaux »." if dossier else
             "Chaque poste y remplace ses propres lignes par son journal : ne modifiez pas la feuille « Travaux »."]]
    return tableur.classeur([
        {"nom": "Par mois", "lignes": par_mois, "largeurs": [14, 28, 10, 10, 13, 17], "totaux": totaux},
        {"nom": "Sessions", "lignes": t_sessions, "largeurs": [12, 28, 8, 8, 26, 9, 12, 12, 17, 16]},
        {"nom": "Travaux", "lignes": t_travaux, "largeurs": [12, 10, 10, 26, 15, 30, 12, 16, 16, 18, 22, 16, 20]},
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
                dav._trouver_racine()
                if dav.est_fichier:
                    # Lien vers le classeur : lignes des autres postes + journal de ce poste
                    try:
                        autres = [l for l in lignes_du_classeur(dav.lire(None)) if l.get("Poste") != chrono.POSTE]
                    except urllib.error.HTTPError:
                        autres = []
                    lignes = sorted(autres + self.journal.lignes(tous_postes=False),
                                    key=lambda l: (l.get("Date", ""), l.get("Début", "")))
                    dav.ecrire(None, classeur(lignes, dossier=False),
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                    self.etat = {"actif": True, "ok": True, "quand": time.strftime("%d/%m/%Y %H:%M"),
                                 "probleme": None, "travaux": len(lignes)}
                    return self.etat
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
                try:
                    dav.ecrire(NOM_TABLEUR, classeur(lignes),
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                except Verrouille:
                    # Le journal du poste est déjà déposé dans journaux/ : rien n'est perdu.
                    # Seul le classeur attend qu'on le ferme (nouvel essai dans 5 minutes).
                    raise Verrouille(f"Temps déposés sur Nextcloud (journaux/{nom_local}), mais « {NOM_TABLEUR} » "
                                     "est ouvert dans le navigateur, qui le verrouille : il sera mis à jour quand "
                                     "l'onglet sera fermé (nouvel essai dans 5 minutes).") from None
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
