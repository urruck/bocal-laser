"""Temps d'usage réel des lasers, compté à la minute entamée.

Après chaque envoi d'un travail, un chronomètre interroge la machine toutes les
1,5 s (le mode de la xTool, l'état d'OctoPrint pour la Robotseed) :
  - l'attente du bouton de la machine n'est pas comptée ;
  - le temps compté commence au premier état « en travail » et s'arrête quand
    la machine redevient libre, s'arrête sur erreur ou est arrêtée ;
  - les pauses sont comprises (la machine reste occupée), et notées à part.
Chaque travail terminé est ajouté au journal, un fichier CSV par poste
(temps-laser-<poste>.csv) lisible dans un tableur, envoyé aussi sur Nextcloud
si un lien de partage est réglé (voir nuage.py).

Une « session » est le passage d'un usager au fablab : les travaux envoyés
pendant la session sont regroupés à son nom ; leur total est arrondi à la
minute entamée.
Les chronomètres en cours sont sauvegardés : si le logiciel est fermé pendant
un travail, le suivi reprend au lancement suivant.
"""
import csv
import io
import json
import math
import os
import socket
import threading
import time
import uuid

PAS = 1.5                      # secondes entre deux relevés
ATTENTE_MAX = 45 * 60          # travail jamais lancé : abandon du suivi
INJOIGNABLE_MAX = 10 * 60      # machine muette pendant un travail : suivi interrompu

TRAVAIL = {"P_WORKING", "P_ENGRAVING", "Printing", "Finishing"}
PAUSE = {"P_PAUSE", "Paused", "Pausing", "Resuming"}
ARRET = {"Cancelling"}
ERREUR = {"P_ERROR", "Error", "Offline after error"}
LIBRE = {"P_IDLE", "P_SLEEP", "P_WORK_DONE", "P_FINISH", "Operational"}

COLONNES = ["Date", "Début", "Fin", "Usager", "Machine", "Fichier", "Temps laser (min)", "Temps laser",
            "dont pauses (min)", "Durée estimée (min)", "Statut", "Session", "Poste"]
POSTE = socket.gethostname() or "poste"


def _minutes(s):
    return f"{s / 60:.2f}".replace(".", ",")


def hms(s):
    s = int(round(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def lire_minutes(texte):
    try:
        return float(str(texte).replace(",", ".").strip() or 0)
    except ValueError:
        return 0.0


def prenom(texte):
    """Prénom seul (données personnelles réduites au minimum) : premier mot, plus une
    initiale éventuelle pour distinguer deux homonymes (« Marie D. »)."""
    mots = str(texte or "").split()
    if not mots:
        return ""
    res = (mots[0][:1].upper() + mots[0][1:])[:30]
    if len(mots) > 1 and len(mots[1].rstrip(".")) == 1:
        res += " " + mots[1][0].upper() + "."
    return res


def minutes_entamees(secondes):
    """Temps arrondi à la minute entamée (une seconde de tolérance)."""
    return max(1, math.ceil((secondes - 1) / 60)) if secondes > 0 else 0


def lire_csv(texte):
    """Texte d'un journal CSV -> lignes (dict), avec « secondes »."""
    res = []
    for l in csv.DictReader(io.StringIO(texte.lstrip("\ufeff")), delimiter=";"):
        if l.get("Date"):
            l["secondes"] = round(lire_minutes(l.get("Temps laser (min)")) * 60)
            res.append(l)
    return res


def sessions(lignes):
    """Regroupe les travaux par session (un travail hors session forme sa propre session).

    Renvoie, dans l'ordre chronologique : date, usager, début, fin, machines, travaux,
    secondes, pauses (s), minutes (arrondies à la minute entamée), poste.
    """
    groupes = {}
    for l in lignes:
        cle = l.get("Session") or f'{l.get("Poste")}|{l.get("Date")}|{l.get("Début")}'
        g = groupes.setdefault(cle, {"date": l.get("Date", ""), "usager": l.get("Usager") or "(sans session)",
                                     "debut": l.get("Début", ""), "fin": "", "machines": [], "travaux": 0,
                                     "secondes": 0, "pauses": 0, "poste": l.get("Poste", "")})
        g["travaux"] += 1
        g["secondes"] += l.get("secondes", 0)
        g["pauses"] += round(lire_minutes(l.get("dont pauses (min)")) * 60)
        g["fin"] = max(g["fin"], l.get("Fin", ""))
        if l.get("Machine") and l["Machine"] not in g["machines"]:
            g["machines"].append(l["Machine"])
    res = sorted(groupes.values(), key=lambda g: (g["date"], g["debut"]))
    for g in res:
        g["minutes"] = minutes_entamees(g["secondes"])
    return res


def _lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def _ecrire_json(chemin, donnees):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


class Journal:
    """Sessions, chronomètres en cours et journal CSV.

    dossier_config : configuration du logiciel (session et chronomètres en cours)
    dossier_journal : fonction qui renvoie le dossier du journal (réglage modifiable)
    lire_mode : fonction (machine, ip) -> mode, ou None si la machine ne répond pas
    """

    def __init__(self, dossier_config, dossier_journal, lire_mode):
        self.config = dossier_config
        self._dossier_journal = dossier_journal
        self.lire_mode = lire_mode
        self.verrou = threading.RLock()
        self.suivis = {}                 # ip -> dict (état d'un chronomètre)
        self.termines = []               # derniers travaux terminés, pour prévenir l'interface
        self.f_session = os.path.join(dossier_config, "session.json")
        self.f_suivis = os.path.join(dossier_config, "chronos-en-cours.json")
        self.apres_ligne = None          # appelé après chaque ligne ajoutée au journal (envoi Nextcloud)

    # ------------------------------------------------------------------ journal
    def dossier(self):
        d = (self._dossier_journal() or "").strip()
        return os.path.expanduser(d) if d else self.config

    def fichier(self):
        return os.path.join(self.dossier(), f"temps-laser-{POSTE}.csv")

    def _ajouter_ligne(self, ligne):
        chemin = self.fichier()
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        nouveau = not os.path.exists(chemin) or os.path.getsize(chemin) == 0
        # utf-8-sig et « ; » : le fichier s'ouvre tel quel dans Excel et LibreOffice
        with open(chemin, "a", encoding="utf-8-sig" if nouveau else "utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            if nouveau:
                w.writerow(COLONNES)
            w.writerow([ligne.get(c, "") for c in COLONNES])

    def lignes(self, tous_postes=True):
        """Toutes les lignes du journal (de tous les postes du dossier), les plus récentes en dernier."""
        d = self.dossier()
        try:
            noms = sorted(n for n in os.listdir(d) if n.startswith("temps-laser-") and n.endswith(".csv"))
        except OSError:
            return []
        if not tous_postes:
            noms = [n for n in noms if n == os.path.basename(self.fichier())]
        res = []
        for n in noms:
            try:
                with open(os.path.join(d, n), encoding="utf-8-sig", newline="") as f:
                    res += lire_csv(f.read())
            except (OSError, UnicodeDecodeError):
                continue
        res.sort(key=lambda l: (l.get("Date", ""), l.get("Début", "")))
        return res

    # ------------------------------------------------------------------ sessions
    def session(self):
        return _lire_json(self.f_session, None)

    def ouvrir_session(self, usager):
        usager = prenom(usager)
        if not usager:
            raise ValueError("Indiquez le prénom de l'usager.")
        s = {"id": time.strftime("%Y%m%d-%H%M-") + uuid.uuid4().hex[:4], "usager": usager,
             "debut": time.strftime("%Y-%m-%d %H:%M")}
        with self.verrou:
            _ecrire_json(self.f_session, s)
        return s

    def fermer_session(self):
        with self.verrou:
            s = self.session()
            if os.path.exists(self.f_session):
                os.remove(self.f_session)
        return s

    def resume_session(self, s=None):
        """Travaux d'une session (la session en cours par défaut) et total par machine."""
        s = s or self.session()
        if not s:
            return {"session": None}
        travaux = [l for l in self.lignes(tous_postes=False) if l.get("Session") == s["id"]]
        par_machine = {}
        for l in travaux:
            par_machine[l["Machine"]] = par_machine.get(l["Machine"], 0) + l["secondes"]
        with self.verrou:
            en_cours = [self._public(v) for v in self.suivis.values() if v.get("session") == s["id"]]
        total = sum(par_machine.values())
        return {"session": s, "travaux": travaux, "par_machine": par_machine,
                "total": total, "minutes": minutes_entamees(total), "en_cours": en_cours}

    # ------------------------------------------------------------------ chronomètres
    def demarrer(self, machine, nom_machine, ip, fichier, estime=None):
        """À appeler après l'envoi réussi d'un travail."""
        s = self.session() or {}
        suivi = {"id": uuid.uuid4().hex[:8], "machine": machine, "nom_machine": nom_machine, "ip": ip,
                 "fichier": fichier or "", "estime": estime, "session": s.get("id", ""),
                 "usager": s.get("usager", ""), "envoi": time.time(), "debut": None,
                 "travail": 0.0, "pause": 0.0, "etat": "attente", "vu": time.time(), "injoignable": 0.0}
        with self.verrou:
            self.suivis[ip] = suivi
            self._sauver()
        threading.Thread(target=self._suivre, args=(suivi,), daemon=True).start()
        return suivi["id"]

    def reprendre(self):
        """Au lancement : reprend les chronomètres laissés par une fermeture du logiciel."""
        for suivi in _lire_json(self.f_suivis, {}).values():
            suivi["repris"] = True
            with self.verrou:
                self.suivis[suivi["ip"]] = suivi
            threading.Thread(target=self._suivre, args=(suivi,), daemon=True).start()

    def info(self, ip):
        with self.verrou:
            v = self.suivis.get(ip)
            return self._public(v) if v else None

    def nouveaux_termines(self, depuis=0):
        with self.verrou:
            return [t for t in self.termines if t["n"] > depuis]

    @staticmethod
    def _public(v):
        d = {k: v.get(k) for k in ("id", "machine", "nom_machine", "fichier", "usager", "etat", "travail", "pause", "estime")}
        d["usage"] = (v.get("travail") or 0) + (v.get("pause") or 0)   # temps compté : pauses comprises
        return d

    def _sauver(self):
        _ecrire_json(self.f_suivis, {ip: v for ip, v in self.suivis.items()})

    def _suivre(self, v):
        ip, machine = v["ip"], v["machine"]
        precedent = v["etat"] if v.get("repris") else "attente"
        dernier = time.monotonic()
        # Logiciel fermé pendant le travail : le temps écoulé depuis le dernier relevé
        # est compté selon ce qu'on trouve au premier relevé (encore en travail : compté).
        trou = max(0.0, time.time() - v.get("vu", time.time())) if v.get("repris") else 0.0
        while True:
            with self.verrou:
                if self.suivis.get(ip) is not v:   # remplacé par un nouvel envoi
                    return
            mode = self.lire_mode(machine, ip)
            maintenant = time.monotonic()
            dt, dernier = maintenant - dernier, maintenant
            if trou:
                dt, trou = dt + (trou if mode in TRAVAIL else 0.0), 0.0
            # L'intervalle écoulé est attribué à l'état du relevé précédent
            if precedent == "travail":
                v["travail"] += dt
            elif precedent == "pause":
                v["pause"] += dt
            fin = None
            if mode is None:
                v["injoignable"] += dt
                if v["debut"] and v["injoignable"] > INJOIGNABLE_MAX:
                    self._retirer_injoignable(v, precedent)
                    fin = "interrompu : machine injoignable"
                elif not v["debut"] and time.time() - v["envoi"] > ATTENTE_MAX:
                    fin = "abandon"
                etat = precedent
            else:
                v["injoignable"] = 0.0
                if mode in TRAVAIL:
                    etat = "travail"
                    if not v["debut"]:
                        v["debut"] = time.time()
                elif mode in PAUSE and v["debut"]:
                    etat = "pause"
                elif v["debut"] and mode in ARRET:
                    etat, fin = "fin", "arrêté"
                elif v["debut"] and mode in ERREUR:
                    etat, fin = "fin", "erreur"
                elif v["debut"] and mode in LIBRE:
                    etat, fin = "fin", "terminé"
                elif v["debut"]:
                    # état inattendu pendant un travail (laser débranchée d'OctoPrint…) : comme muette
                    etat = precedent
                    v["injoignable"] += dt
                    if v["injoignable"] > INJOIGNABLE_MAX:
                        self._retirer_injoignable(v, precedent)
                        fin = "interrompu : machine injoignable"
                else:
                    etat = "attente"
                    if not v["debut"] and time.time() - v["envoi"] > ATTENTE_MAX:
                        fin = "abandon"
            v["etat"] = etat
            v["vu"] = time.time()
            with self.verrou:
                if fin or etat != precedent:
                    self._sauver()
            precedent = etat
            if fin:
                self._terminer(v, fin)
                return
            time.sleep(PAS)

    @staticmethod
    def _retirer_injoignable(v, precedent):
        """Le temps où la machine ne répondait plus n'est pas compté."""
        cle = "pause" if precedent == "pause" else "travail"
        v[cle] = max(0.0, v[cle] - v["injoignable"])

    def _terminer(self, v, statut):
        with self.verrou:
            if self.suivis.get(v["ip"]) is v:
                del self.suivis[v["ip"]]
            self._sauver()
            if statut == "abandon":       # jamais lancé : rien à facturer
                return
            if v.get("repris"):
                statut += " (logiciel fermé pendant le travail)"
            debut = v["debut"] or v["envoi"]
            ligne = {
                "Date": time.strftime("%Y-%m-%d", time.localtime(debut)),
                "Début": time.strftime("%H:%M:%S", time.localtime(debut)),
                "Fin": time.strftime("%H:%M:%S"),
                "Usager": v["usager"], "Machine": v["nom_machine"], "Fichier": v["fichier"],
                "Temps laser (min)": _minutes(v["travail"] + v["pause"]), "Temps laser": hms(v["travail"] + v["pause"]),
                "dont pauses (min)": _minutes(v["pause"]),
                "Durée estimée (min)": _minutes(v["estime"]) if v.get("estime") else "",
                "Statut": statut, "Session": v["session"], "Poste": POSTE,
            }
            try:
                self._ajouter_ligne(ligne)
                erreur = None
            except OSError as e:          # dossier du journal indisponible : copie de secours
                erreur = str(e)
                with open(os.path.join(self.config, "temps-laser-secours.csv"), "a", encoding="utf-8", newline="") as f:
                    csv.writer(f, delimiter=";").writerow([ligne.get(c, "") for c in COLONNES])
            n = (self.termines[-1]["n"] if self.termines else 0) + 1
            self.termines = (self.termines + [{"n": n, **self._public(v), "statut": statut, "erreur": erreur}])[-20:]
        if self.apres_ligne:
            self.apres_ligne()


def exporter_csv(lignes):
    """Lignes du journal -> texte CSV (pour « Exporter »)."""
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=";")
    w.writerow(COLONNES)
    for l in lignes:
        w.writerow([l.get(c, "") for c in COLONNES])
    return "﻿" + tampon.getvalue()
