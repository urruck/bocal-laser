#!/usr/bin/env python3
"""Boc@l Laser (anciennement Atelier Laser) : logiciel autonome pour les lasers xTool P2, F1 Ultra et la
Robotseed du Boc@l (Smoothieboard via OctoPrint), sous Linux et Windows.

L'interface (dossier web/) reprend la disposition de xTool Studio. Elle est
affichée dans une fenêtre GTK 4 + WebKit (Linux) ou pywebview + Edge WebView2
(Windows), ou à défaut dans le navigateur (option --navigateur). Le G-code, l'envoi, la caméra et le cadrage
réutilisent le code de l'extension Inkscape (xtool_common, xtool_raster).

  bocal_laser.py               ouvre la fenêtre
  bocal_laser.py --navigateur  ouvre l'interface dans le navigateur
"""
import base64
import concurrent.futures
import io
import ipaddress
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.realpath(__file__))
RACINE = ICI
sys.path.insert(0, RACINE)

import chrono  # noqa: E402
import nuage  # noqa: E402
import smoothie as sm  # noqa: E402
import xtool_common as xc  # noqa: E402
import xtool_studio  # noqa: E402

WEB = os.path.join(ICI, "web")
DOSSIER_CONFIG = os.path.join(
    os.environ.get("APPDATA") or os.path.expanduser("~") if os.name == "nt"
    else os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "bocal-laser")
WINDOWS = os.name == "nt"
ANCIEN_CONFIG = os.path.join(os.path.dirname(DOSSIER_CONFIG), "atelier-laser")
# materiaux.json est partagé avec l'extension Inkscape. Installé par le paquet
# .deb (dossier non modifiable), il est copié dans la configuration de
# l'utilisateur dès le premier matériau enregistré.
FICHIER_MATERIAUX = os.path.join(RACINE, "materiaux.json")
if not os.access(RACINE, os.W_OK):
    _copie = os.path.join(DOSSIER_CONFIG, "materiaux.json")
    if os.path.exists(_copie):
        FICHIER_MATERIAUX = _copie
FICHIER_REGLAGES = os.path.join(DOSSIER_CONFIG, "reglages.json")
FICHIER_SECOURS = os.path.join(DOSSIER_CONFIG, "secours.blaser")
FICHIER_MESURES = os.path.join(DOSSIER_CONFIG, "mesures.log")
# Recalage de la caméra de la P2 par 4 croix, par adresse de machine
FICHIER_CAMERA_P2 = os.path.join(DOSSIER_CONFIG, "camera-p2.json")
NOMS_MACHINES = {"P2": "xTool P2", "F1U": "xTool F1 Ultra", "RS": "Robotseed"}


def lire_mode(machine, ip):
    """Mode de la machine pour le chronomètre (None si elle ne répond pas)."""
    if machine == "RS":
        try:
            mode = sm.OctoPrint(ip).etat().get("mode")
        except (sm.ErreurOctoPrint, OSError, ValueError):
            return None
        return None if mode in (None, "Offline", "Closed") else mode
    return xc.mode_actuel(ip)


# Temps de découpe réel, sessions et journal (voir chrono.py)
JOURNAL = chrono.Journal(DOSSIER_CONFIG, lambda: lire_json(FICHIER_REGLAGES, {}).get("dossierJournal"), lire_mode)


def _reglages_nuage():
    r = lire_json(FICHIER_REGLAGES, {})
    return r.get("nuageLien") or "", r.get("nuageMdp") or ""


# Profils de lieu (profils/*.json, à côté du programme) : réglages des machines, lien
# Nextcloud, fichiers de configuration, proposés au premier lancement. Ils ne sont pas
# publiés (lien et clés propres au lieu) : ajoutés seulement aux versions du lieu.
DOSSIER_PROFILS = os.path.join(ICI, "profils")
FICHIERS_PROFIL = {"octoprint.json", "camera-robotseed.json", "camera-p2.json", "materiaux.json"}


def profils():
    try:
        noms = sorted(n for n in os.listdir(DOSSIER_PROFILS) if n.endswith(".json"))
    except OSError:
        return []
    return [{"fichier": n, "nom": lire_json(os.path.join(DOSSIER_PROFILS, n), {}).get("nom") or n[:-5]} for n in noms]


def appliquer_profil(fichier):
    if fichier not in {p["fichier"] for p in profils()}:
        raise ValueError("Profil introuvable.")
    p = lire_json(os.path.join(DOSSIER_PROFILS, fichier), {})
    # Une valeur vide du profil (ex. couleurs: {}) n'efface pas ce que le poste a déjà
    # réglé : un poste qui choisit son lieu après coup garde ses couleurs, etc.
    du_profil = {k: v for k, v in (p.get("reglages") or {}).items() if v not in ({}, [], "", None)}
    ecrire_json(FICHIER_REGLAGES, {**lire_json(FICHIER_REGLAGES, {}), **du_profil, "profil": p.get("nom")})
    for nom, contenu in (p.get("fichiers") or {}).items():
        if nom in FICHIERS_PROFIL:
            chemin = os.path.join(DOSSIER_CONFIG, nom)
            ecrire_json(chemin, contenu)
            if nom == "octoprint.json" and not WINDOWS:
                os.chmod(chemin, 0o600)   # clés d'API
    NUAGE.demander()
    return p.get("nom")


# Envoi des temps vers un dossier Nextcloud partagé par lien (voir nuage.py)
NUAGE = nuage.Nuage(_reglages_nuage, JOURNAL)
JOURNAL.apres_ligne = NUAGE.demander


def calibration_p2(ip):
    cal = lire_json(FICHIER_CAMERA_P2, {}).get(ip)
    return cal if cal and len(cal.get("image", [])) == 4 and len(cal.get("plateau", [])) == 4 else None


def photo_p2(ip, eclairage=True, corriger=True):
    """Photo de la P2 redressée par le calibrage d'usine (4 px/mm), puis, si la
    caméra a été recalée par 4 croix, corrigée pour que les croix tombent juste."""
    image = xc.redresser(xc.photo_brute(ip, eclairage), xc.calibration_camera(ip))
    cal = calibration_p2(ip) if corriger else None
    if cal:
        image = sm.corriger(image, cal["image"], cal["plateau"], image.size, xc.PX_PAR_MM, fond=(0, 0, 0))
    return image, cal

FENETRE = None  # fenêtre GTK (ou pywebview sous Windows), pour les boîtes de dialogue
# Sous Windows, pas de fenêtre console pour les programmes lancés (Inkscape)
SANS_CONSOLE = {"creationflags": 0x08000000} if os.name == "nt" else {}
MACHINES = {**xc.MACHINES, "RS": sm.MACHINE}


# --- G-code -------------------------------------------------------------------

def _image_depuis_data_url(url):
    from PIL import Image
    donnees = base64.b64decode(url.split(",", 1)[1])
    image = Image.open(io.BytesIO(donnees))
    image.load()
    return image


def construire_gcode(travail):
    """travail = {machine, epaisseur, laser, frequence, blocs:[...]}.
    Bloc vectoriel : {type: contour|couper, chemins, puissance, vitesse, passes, air}.
    Bloc gravé : {type: graver, png, x0, y0, res (px/mm), mode, image, puissance,
    puissance_min, vitesse, passes, air}. Renvoie (gcode, résumé)."""
    import numpy as np
    import xtool_raster as xr

    machine = travail.get("machine", "P2")
    if machine not in MACHINES:
        raise ValueError(f"Machine inconnue : {machine}")
    m = MACHINES[machine]
    larg, haut = m["zone"]
    epaisseur = float(travail.get("epaisseur", 3))
    support = travail.get("support", "plan")
    focale = float(travail["focale"]) if travail.get("focale") is not None else None
    z = xc.hauteur_p2(support, epaisseur, focale)[0] if machine == "P2" else 0
    calques, boites = [], []

    for n, b in enumerate(travail.get("blocs", []), start=1):
        p, v = float(b["puissance"]), float(b["vitesse"])
        nom = b.get("nom") or f"Bloc {n}"
        if not 0 < p <= 100:
            raise ValueError(f"{nom} : puissance hors limites ({p:g} %)")
        passes = max(1, int(b.get("passes", 1)))
        air = int(b.get("air", 100))
        if b["type"] == "graver":
            if machine == "F1U":
                raise ValueError("La gravure (images, remplissages) n'est pas encore disponible pour la F1 Ultra.")
            v_max = 600 if machine == "P2" else m["vitesse_max"]
            if not 0 < v <= v_max:
                raise ValueError(f"{nom} : vitesse hors limites ({v:g} mm/s, max {v_max:g})")
            image = _image_depuis_data_url(b["png"])
            res = float(b["res"])
            mode = b.get("mode", "tramage") if b.get("image") else "seuil"
            s = xr.puissances(image, mode, p, float(b.get("puissance_min", 0)))
            lignes_on, colonnes_on = np.nonzero(s)
            if lignes_on.size == 0:
                continue
            x0, y0 = float(b["x0"]), float(b["y0"])
            boites.append((x0 + colonnes_on.min() / res, y0 + lignes_on.min() / res,
                           x0 + (colonnes_on.max() + 1) / res, y0 + (lignes_on.max() + 1) / res))
            if machine == "RS":
                calques.append({"s": s, "x0": x0, "y0": y0, "res": res, "vitesse": v, "passes": passes})
                continue
            lignes = xr.bloc_p2(s, x0, y0, res, v, p, z, air,
                                type_="image" if b.get("image") else "remplissage",
                                mode=mode, x_max=larg, passes=passes)
            calques.append({"lignes": lignes, "puissance": p, "vitesse": v})
        else:
            if not 0 < v <= m["vitesse_max"]:
                raise ValueError(f"{nom} : vitesse hors limites ({v:g} mm/s, max {m['vitesse_max']:g})")
            chemins = [[(float(x), float(y)) for x, y in ch] for ch in b["chemins"] if len(ch) >= 2]
            if not chemins:
                continue
            pts = [q for ch in chemins for q in ch]
            boites.append((min(q[0] for q in pts), min(q[1] for q in pts),
                           max(q[0] for q in pts), max(q[1] for q in pts)))
            calques.append({"chemins": chemins, "puissance": p, "vitesse": v, "passes": passes, "air": air,
                            "type": "decoupe" if b["type"] == "couper" else "marquage"})

    if not calques:
        raise ValueError("Rien à traiter : aucun objet à graver, marquer ou couper.")
    xmin, ymin = min(b[0] for b in boites), min(b[1] for b in boites)
    xmax, ymax = max(b[2] for b in boites), max(b[3] for b in boites)
    if xmin < -0.01 or ymin < -0.01 or xmax > larg + 0.01 or ymax > haut + 0.01:
        raise ValueError(f"Le dessin dépasse la zone de la {m['nom']} ({larg:g} × {haut:g} mm) : "
                         f"X {xmin:.1f} à {xmax:.1f}, Y {ymin:.1f} à {ymax:.1f} mm.")
    if machine == "RS":
        z = float(travail.get("focale_z") or 0)
        gcode = sm.gcode(calques, (larg, haut), focale=z)
    elif machine == "P2":
        gcode = xc.gcode_p2(calques, epaisseur=epaisseur, support=support, focale=focale)
    else:
        gcode = xc.gcode_f1u(calques, laser=travail.get("laser", "bleu"),
                             frequence=int(travail.get("frequence", 30)))
    resume = {"zone": [round(xmin, 2), round(ymin, 2), round(xmax, 2), round(ymax, 2)],
              "duree": estimer_duree(gcode), "taille": len(gcode), "z": z}
    return gcode, resume


def estimer_duree(gcode):
    """Durée approchée en secondes (distances / vitesses, sans accélérations)."""
    x = y = 0.0
    f1, f0 = 1000.0, 9600.0
    total = 0.0
    nombre = re.compile(r"([XYFZ])(-?[\d.]+)")
    for ligne in gcode.splitlines():
        if not ligne.startswith(("G0", "G1")) or ligne.startswith(("G0Z", "G0 Z")):
            continue
        rapide = ligne.startswith("G0") and not ligne.startswith("G0Q")
        nx, ny = x, y
        for lettre, val in nombre.findall(ligne):
            val = float(val)
            if lettre == "X":
                nx = val
            elif lettre == "Y":
                ny = val
            elif lettre == "F":
                if rapide:
                    f0 = val
                else:
                    f1 = val
        d = math.hypot(nx - x, ny - y)
        total += d / max(f0 if rapide else f1, 1) * 60
        x, y = nx, ny
    return round(total)


# --- Réseau : recherche des machines -------------------------------------------

def _ip_locale():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return None


def _essayer(ip):
    try:
        with urllib.request.urlopen(f"http://{ip}:{xc.PORT}/processing/print_type", timeout=0.8) as r:
            corps = r.read(2000).decode("utf-8", "replace")
        mode = json.loads(corps).get("data", {}).get("mode")
        if not mode:
            return None
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        return None
    info = {"ip": ip, "mode": mode}
    info.update(infos_machine(ip))
    return info


def rechercher():
    """Cherche les lasers xTool sur le réseau local (/24) : port 8080 qui répond
    à /processing/print_type."""
    locale = _ip_locale()
    if not locale:
        return []
    reseau = ipaddress.ip_network(f"{locale}/24", strict=False)
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        trouves = [r for r in pool.map(_essayer, (str(h) for h in reseau.hosts())) if r]
    return trouves


def infos_machine(ip):
    """Nom, modèle et n° de série si la machine les donne."""
    info = {}
    try:
        brut = json.loads(xc._get(ip, "/device/machineInfo", timeout=3))
        d = brut.get("data", brut) if isinstance(brut, dict) else {}
        for cle_src, cle in (("name", "nom"), ("deviceName", "nom"), ("sn", "serie"),
                             ("type", "modele"), ("deviceType", "modele"), ("firmware", "firmware")):
            if isinstance(d, dict) and d.get(cle_src) and cle not in info:
                info[cle] = str(d[cle_src])
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        pass
    serie = info.get("serie", "")
    if serie.startswith("MXPK"):
        info["machine"] = "P2"
    elif serie.startswith("MXFK"):
        info["machine"] = "F1U"
    return info


# --- Inkscape : texte en chemin ---------------------------------------------------

def _commande_inkscape():
    if shutil.which("inkscape"):
        return ["inkscape"]
    if WINDOWS:
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            for sous in ("Inkscape\\bin\\inkscape.exe", "Programs\\Inkscape\\bin\\inkscape.exe"):
                exe = base and os.path.join(base, sous)
                if exe and os.path.isfile(exe):
                    return [exe]
        return None
    if shutil.which("flatpak"):
        r = subprocess.run(["flatpak", "info", "org.inkscape.Inkscape"], capture_output=True)
        if r.returncode == 0:
            return ["flatpak", "run", "--filesystem=/tmp", "org.inkscape.Inkscape"]
    return None


def texte_en_chemin(svg):
    cmd = _commande_inkscape()
    if not cmd:
        raise RuntimeError("Inkscape est nécessaire pour convertir un texte en chemin.")
    dossier = tempfile.mkdtemp(prefix="bocal-laser-", dir="/tmp" if cmd[0] == "flatpak" else None)
    entree, sortie = os.path.join(dossier, "texte.svg"), os.path.join(dossier, "chemin.svg")
    with open(entree, "w", encoding="utf-8") as f:
        f.write(svg)
    r = subprocess.run(cmd + [entree, "--actions=select-all:all;object-to-path",
                              "--export-plain-svg", f"--export-filename={sortie}"],
                       capture_output=True, text=True, timeout=120, **SANS_CONSOLE)
    if not os.path.exists(sortie):
        raise RuntimeError(f"Conversion impossible : {r.stderr[-300:]}")
    with open(sortie, encoding="utf-8") as f:
        resultat = f.read()
    shutil.rmtree(dossier, ignore_errors=True)
    return resultat


# --- Fichiers et réglages -------------------------------------------------------

def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire_json(chemin, donnees):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, chemin)


def enregistrer_materiau(mat):
    """Ajoute ou met à jour un matériau (même nom) dans materiaux.json."""
    global FICHIER_MATERIAUX
    donnees = lire_json(FICHIER_MATERIAUX, {"materiaux": []})
    liste = donnees.setdefault("materiaux", [])
    for existant in liste:
        if existant.get("nom") == mat["nom"]:
            existant.update(mat)
            break
    else:
        liste.append(mat)
    if not os.access(os.path.dirname(FICHIER_MATERIAUX), os.W_OK):
        FICHIER_MATERIAUX = os.path.join(DOSSIER_CONFIG, "materiaux.json")
    ecrire_json(FICHIER_MATERIAUX, donnees)
    return donnees


_cache_xtool = {"date": None, "liste": []}


def materiaux_xtool():
    """Matériaux officiels lus dans le cache de xTool Studio, relus s'il a changé."""
    try:
        date = max(os.path.getmtime(os.path.join(xtool_studio.DOSSIER_IDB, n))
                   for n in os.listdir(xtool_studio.DOSSIER_IDB))
    except (OSError, ValueError):
        return []
    if date != _cache_xtool["date"]:
        try:
            _cache_xtool["liste"] = xtool_studio.materiaux()
        except Exception as e:  # format inattendu : on continue sans ces matériaux
            print("Matériaux xTool Studio illisibles :", e, file=sys.stderr)
            _cache_xtool["liste"] = []
        _cache_xtool["date"] = date
    return _cache_xtool["liste"]


def _polices_windows():
    """Familles de polices déclarées dans le registre de Windows."""
    import winreg
    noms = set()
    for racine in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            cle = winreg.OpenKey(racine, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
        except OSError:
            continue
        with cle:
            for i in range(winreg.QueryInfoKey(cle)[1]):
                nom = winreg.EnumValue(cle, i)[0]
                if nom.startswith("@"):  # variantes verticales des polices asiatiques
                    continue
                nom = re.sub(r"\s*\(.*\)$", "", nom)
                for famille in nom.split(" & "):
                    famille = re.sub(r"\s+(Bold|Italic|Regular|Light|Medium|Black|Semibold|SemiBold|Oblique|Condensed|Thin)\b.*$", "", famille)
                    if famille:
                        noms.add(famille.strip())
    return noms


def polices():
    """Familles de polices installées (fc-list, ou registre sous Windows), triées."""
    if WINDOWS:
        try:
            noms = _polices_windows()
        except OSError:
            noms = set()
        return sorted(noms | {"Arial", "Times New Roman", "Courier New"}, key=str.lower)
    try:
        r = subprocess.run(["fc-list", "--format", "%{family[0]}\n"], capture_output=True, text=True, timeout=10)
        noms = {n.strip() for n in r.stdout.splitlines() if n.strip() and not n.startswith(".")}
    except (OSError, subprocess.SubprocessError):
        noms = set()
    return sorted(noms | {"Sans", "Serif", "Monospace"}, key=str.lower)


def _dialogue_webview(enregistrer, nom_defaut="", filtre_nom="", motif=""):
    """Boîtes Ouvrir / Enregistrer de pywebview (Windows)."""
    import webview
    genre = getattr(getattr(webview, "FileDialog", None), "SAVE" if enregistrer else "OPEN", None)
    if genre is None:
        genre = webview.SAVE_DIALOG if enregistrer else webview.OPEN_DIALOG
    types = (f"{filtre_nom} ({motif})",) if enregistrer else ("Projet Boc@l Laser (*.blaser;*.alaser)",)
    r = FENETRE.create_file_dialog(genre, directory=os.path.join(os.path.expanduser("~"), "Documents"),
                                   save_filename=nom_defaut, file_types=types)
    if not r:
        return None
    return r if isinstance(r, str) else r[0]


def demander_ouverture():
    """Boîte « Ouvrir » GTK pour un projet. Renvoie le chemin, None si annulé."""
    if getattr(FENETRE, "create_file_dialog", None):
        return _dialogue_webview(False)
    from gi.repository import Gio, GLib, Gtk

    fini = threading.Event()
    resultat = {}

    def ouvrir():
        dlg = Gtk.FileDialog(title="Ouvrir un projet")
        f = Gtk.FileFilter()
        f.set_name("Projet Boc@l Laser")
        f.add_pattern("*.blaser")
        f.add_pattern("*.alaser")
        filtres = Gio.ListStore.new(Gtk.FileFilter)
        filtres.append(f)
        dlg.set_filters(filtres)

        def fin(d, res):
            try:
                fichier = d.open_finish(res)
                resultat["chemin"] = fichier.get_path() if fichier else None
            except GLib.Error:
                resultat["chemin"] = None
            fini.set()

        dlg.open(FENETRE, None, fin)
        return False

    GLib.idle_add(ouvrir)
    fini.wait()
    return resultat.get("chemin")


def demander_chemin(nom_defaut, filtre_nom, motif):
    """Boîte « Enregistrer sous » GTK, appelée depuis un fil du serveur.
    Renvoie le chemin choisi, None si annulé. Sans fenêtre GTK : ~/Documents."""
    if FENETRE is None:
        dossier = os.path.join(os.path.expanduser("~"), "Documents", "Boc@l Laser")
        os.makedirs(dossier, exist_ok=True)
        return os.path.join(dossier, nom_defaut)
    if getattr(FENETRE, "create_file_dialog", None):
        return _dialogue_webview(True, nom_defaut, filtre_nom, motif)
    from gi.repository import Gio, GLib, Gtk

    fini = threading.Event()
    resultat = {}

    def ouvrir():
        dlg = Gtk.FileDialog(title="Enregistrer", initial_name=nom_defaut)
        f = Gtk.FileFilter()
        f.set_name(filtre_nom)
        f.add_pattern(motif)
        filtres = Gio.ListStore.new(Gtk.FileFilter)
        filtres.append(f)
        dlg.set_filters(filtres)

        def fin(d, res):
            try:
                fichier = d.save_finish(res)
                resultat["chemin"] = fichier.get_path() if fichier else None
            except GLib.Error:
                resultat["chemin"] = None
            fini.set()

        dlg.save(FENETRE, None, fin)
        return False

    GLib.idle_add(ouvrir)
    fini.wait()
    return resultat.get("chemin")


# --- Serveur HTTP -------------------------------------------------------------

TYPES_MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
              ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
              ".json": "application/json"}


class Gestionnaire(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _envoyer(self, code, corps, type_mime="application/json"):
        if isinstance(corps, (dict, list)):
            corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        elif isinstance(corps, str):
            corps = corps.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_mime)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def _erreur(self, message, code=400):
        self._envoyer(code, {"erreur": str(message)})

    def do_GET(self):
        chemin = self.path.split("?", 1)[0]
        if chemin.startswith("/api/"):
            return self._api(chemin, {})
        fichier = os.path.normpath(os.path.join(WEB, chemin.lstrip("/") or "index.html"))
        if not fichier.startswith(WEB) or not os.path.isfile(fichier):
            return self._envoyer(404, "introuvable", "text/plain")
        with open(fichier, "rb") as f:
            self._envoyer(200, f.read(), TYPES_MIME.get(os.path.splitext(fichier)[1], "application/octet-stream"))

    def do_POST(self):
        # requêtes de la page seulement (pas d'un autre site ouvert dans le navigateur)
        hote = self.headers.get("Host", "")
        origine = self.headers.get("Origin")
        if origine and origine != f"http://{hote}":
            return self._erreur("origine refusée", 403)
        longueur = int(self.headers.get("Content-Length") or 0)
        try:
            donnees = json.loads(self.rfile.read(longueur) or b"{}")
        except ValueError:
            return self._erreur("JSON invalide")
        self._api(self.path.split("?", 1)[0], donnees)

    @staticmethod
    def _chrono(d):
        """Chronomètre en cours sur cette machine et travaux terminés depuis le dernier relevé."""
        return {"chrono": JOURNAL.info((d.get("ip") or "").strip()),
                "termines": JOURNAL.nouveaux_termines(int(d.get("termines") or 0))}

    def _api_robotseed(self, chemin, d):
        """Requêtes pour la Robotseed (OctoPrint). Renvoie False si la requête
        n'est pas propre à cette machine."""
        hote = (d.get("ip") or "").strip()
        if chemin == "/api/autoriser":
            if not d.get("jeton"):
                return self._envoyer(200, {"jeton": sm.demander_autorisation(hote)})
            return self._envoyer(200, {"cle": bool(sm.suivre_autorisation(hote, d["jeton"]))})
        if chemin == "/api/calibration_camera":
            if d.get("image"):
                sm.enregistrer_calibration(d["image"], d["plateau"], d.get("taille_image"))
            return self._envoyer(200, {"calibration": sm.lire_calibration()})
        op = sm.OctoPrint(hote)
        if chemin == "/api/connecter":
            if not op.joignable():
                return self._envoyer(200, {"ip": hote, "autorisation": True})
            op.brancher_laser()
            return self._envoyer(200, {"ip": hote, "machine": "RS", "nom": sm.MACHINE["nom"], **op.etat()})
        if chemin == "/api/etat":
            try:
                return self._envoyer(200, {**op.etat(), **self._chrono(d)})
            except sm.ErreurOctoPrint:
                return self._envoyer(200, {"mode": None, **self._chrono(d)})
        if chemin == "/api/envoyer":
            if d.get("reperes"):
                gcode = sm.gcode_reperes(d["reperes"])
                resume = {"duree": estimer_duree(gcode)}
                nom = "bocal-laser_reperes-camera.gcode"
            else:
                gcode, resume = construire_gcode(d)
                base = unicodedata.normalize("NFKD", d.get("nom") or "travail").encode("ascii", "ignore").decode()
                nom = "bocal-laser_" + (re.sub(r"[^A-Za-z0-9_-]+", "-", base).strip("-") or "travail") + ".gcode"
            op.verifier_pret()
            op.televerser(nom, gcode)
            if not d.get("reperes"):    # les croix de recalage de la caméra ne sont pas facturées
                JOURNAL.demarrer("RS", NOMS_MACHINES["RS"], hote, d.get("nom") or nom, resume.get("duree"))
            return self._envoyer(200, {**resume, "fichier": nom})
        if chemin == "/api/travail":
            op.travail(d["action"])
            return self._envoyer(200, op.etat())
        if chemin == "/api/cadrer":
            x0, y0, x1, y1 = (float(v) for v in d["zone"])
            op.verifier_pret()
            op.commandes(sm.gcode_cadrage(x0, y0, x1, y1, vitesse=float(d.get("vitesse", 50)),
                                          tours=int(d.get("tours", 1))))
            return self._envoyer(200, {"ok": True})
        if chemin == "/api/origine":
            op.verifier_pret()
            op.commandes(sm.ORIGINE)
            return self._envoyer(200, {"ok": True})
        if chemin == "/api/photo":
            brut = op.photo()
            from PIL import Image
            taille = Image.open(io.BytesIO(brut)).size
            return self._envoyer(200, {"image": "data:image/jpeg;base64," + base64.b64encode(brut).decode("ascii"),
                                       "taille": list(taille), "calibration": sm.lire_calibration()})
        if chemin == "/api/camera":
            cal = sm.lire_calibration()
            if not cal:
                return self._envoyer(200, {"calibrer": True})
            image = sm.redresser(op.photo(), cal)
            tampon = io.BytesIO()
            image.save(tampon, "WEBP", quality=80)
            l, h = sm.MACHINE["zone"]
            return self._envoyer(200, {"image": "data:image/webp;base64," + base64.b64encode(tampon.getvalue()).decode("ascii"),
                                       "largeur": l, "hauteur": h})
        return False

    def _api(self, chemin, d):
        try:
            if d.get("machine") == "RS" and self._api_robotseed(chemin, d) is not False:
                return
            if chemin == "/api/materiaux":
                if d.get("materiau"):
                    enregistrer_materiau(d["materiau"])
                perso = lire_json(FICHIER_MATERIAUX, {"materiaux": []}).get("materiaux", [])
                return self._envoyer(200, {"materiaux": perso + materiaux_xtool()})
            if chemin == "/api/reglages":
                actuels = lire_json(FICHIER_REGLAGES, {})
                # Choix du lieu à proposer : premier lancement, ou poste installé avant les
                # profils de lieu (0.4.1) qui n'a jamais choisi de lieu ni réglé de tableur.
                # Sans cela, ce poste gardait ses temps pour lui, sans rien signaler.
                premiere = (not os.path.exists(FICHIER_REGLAGES)
                            or ("profil" not in actuels and not actuels.get("nuageLien")))
                if d:
                    avant = _reglages_nuage()
                    if "profil" not in d and "profil" in actuels:
                        d["profil"] = actuels["profil"]   # l'interface ne le renvoie pas toujours
                    ecrire_json(FICHIER_REGLAGES, d)
                    if _reglages_nuage() != avant:
                        NUAGE.demander()
                return self._envoyer(200, {**lire_json(FICHIER_REGLAGES, {}), "_fenetre": FENETRE is not None,
                                           "_premiere": premiere and not d, "_profils": profils()})
            if chemin == "/api/profil":
                return self._envoyer(200, {"nom": appliquer_profil(d.get("fichier"))})
            if chemin == "/api/polices":
                return self._envoyer(200, {"polices": polices()})
            if chemin == "/api/secours":
                if d.get("effacer"):
                    if os.path.exists(FICHIER_SECOURS):
                        os.remove(FICHIER_SECOURS)
                elif d.get("projet"):
                    ecrire_json(FICHIER_SECOURS, {"nom": d.get("nom"), "projet": d["projet"]})
                return self._envoyer(200, lire_json(FICHIER_SECOURS, {}))
            if chemin == "/api/ouvrir_projet":
                if FENETRE is None:
                    return self._erreur("Boîte d'ouverture indisponible hors de la fenêtre.")
                cible = demander_ouverture()
                if not cible:
                    return self._envoyer(200, {"annule": True})
                return self._envoyer(200, {"chemin": cible, "projet": lire_json(cible, {})})
            if chemin == "/api/rechercher":
                return self._envoyer(200, {"machines": rechercher()})
            if chemin == "/api/connecter":
                ip = d["ip"].strip()
                mode = xc.mode_actuel(ip)
                if mode is None:
                    return self._erreur(f"Aucune machine xTool ne répond à l'adresse {ip}.")
                return self._envoyer(200, {"ip": ip, "mode": mode, **infos_machine(ip)})
            if chemin == "/api/etat":
                return self._envoyer(200, {"mode": xc.mode_actuel(d["ip"]), **self._chrono(d)})
            if chemin == "/api/session":
                if d.get("action") == "ouvrir":
                    JOURNAL.ouvrir_session(d.get("usager"))
                elif d.get("action") == "fermer":
                    s = JOURNAL.session()
                    resume = JOURNAL.resume_session(s)
                    JOURNAL.fermer_session()
                    return self._envoyer(200, {**resume, "fermee": True})
                return self._envoyer(200, JOURNAL.resume_session())
            if chemin == "/api/journal":
                return self._envoyer(200, {"lignes": JOURNAL.lignes()[-3000:], "dossier": JOURNAL.dossier(),
                                           "fichier": JOURNAL.fichier(), "poste": chrono.POSTE})
            if chemin == "/api/journal_exporter":
                lignes = [l for l in JOURNAL.lignes() if l.get("Date", "").startswith(d.get("mois") or "")]
                cible = demander_chemin(f"temps-laser-{d.get('mois') or 'tout'}.csv", "Tableur CSV", "*.csv")
                if not cible:
                    return self._envoyer(200, {"annule": True})
                with open(cible, "w", encoding="utf-8", newline="") as f:
                    f.write(chrono.exporter_csv(lignes))
                return self._envoyer(200, {"chemin": cible, "n": len(lignes)})
            if chemin == "/api/nuage":
                if d.get("action") == "envoyer":
                    return self._envoyer(200, NUAGE.synchroniser())
                if d.get("action") == "ouvrir":
                    lien = _reglages_nuage()[0]
                    if lien:
                        webbrowser.open(lien.strip())
                return self._envoyer(200, NUAGE.etat)
            if chemin == "/api/journal_dossier":
                if d.get("choisir"):
                    choix = demander_dossier(JOURNAL.dossier())
                    return self._envoyer(200, {"dossier": choix} if choix else {"annule": True})
                ouvrir_dossier(JOURNAL.dossier())
                return self._envoyer(200, {"ok": True})
            if chemin in ("/api/camera", "/api/photo"):
                ip = d["ip"]
                xc.verifier_libre(ip)
                # /api/photo : sans la correction des 4 croix, pour les recliquer
                image, cal = photo_p2(ip, d.get("eclairage", True), corriger=chemin == "/api/camera")
                tampon = io.BytesIO()
                image.save(tampon, "JPEG", quality=88)
                rep = {"image": "data:image/jpeg;base64," + base64.b64encode(tampon.getvalue()).decode("ascii"),
                       "largeur": image.width / xc.PX_PAR_MM, "hauteur": image.height / xc.PX_PAR_MM}
                if chemin == "/api/photo":
                    rep.update(taille=list(image.size), px_par_mm=xc.PX_PAR_MM, calibration=calibration_p2(ip))
                elif cal:
                    rep["recalage"] = {"epaisseur": cal.get("epaisseur"), "date": cal.get("date")}
                return self._envoyer(200, rep)
            if chemin == "/api/calibration_camera":
                ip = d["ip"]
                toutes = lire_json(FICHIER_CAMERA_P2, {})
                if d.get("effacer"):
                    toutes.pop(ip, None)
                elif d.get("image"):
                    sm.verifier_reperes(d["image"], d["plateau"])
                    toutes[ip] = {"image": d["image"], "plateau": d["plateau"], "taille_image": d.get("taille_image"),
                                  "epaisseur": d.get("epaisseur"), "date": time.strftime("%Y-%m-%d %H:%M")}
                ecrire_json(FICHIER_CAMERA_P2, toutes)
                return self._envoyer(200, {"calibration": toutes.get(ip)})
            if chemin == "/api/mesurer":
                support = d.get("support", "plan")
                ep, details = xc.mesurer_epaisseur(d["ip"], float(d["x"]), float(d["y"]), support)
                # Journal des mesures, pour mettre au point la fonction sur la machine
                os.makedirs(DOSSIER_CONFIG, exist_ok=True)
                with open(FICHIER_MESURES, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"x": d["x"], "y": d["y"], "support": support, "epaisseur": ep, **details},
                                       ensure_ascii=False) + "\n")
                return self._envoyer(200, {"epaisseur": ep, "details": details})
            if chemin == "/api/apercu":
                _, resume = construire_gcode(d)
                return self._envoyer(200, resume)
            if chemin == "/api/envoyer":
                gcode, resume = construire_gcode(d)
                xc.verifier_libre(d["ip"])
                ok, rep = xc.envoyer(d["ip"], gcode)
                if not ok:
                    return self._erreur(f"Réponse inattendue de la machine : {rep[:300]}")
                machine = d.get("machine", "P2")
                JOURNAL.demarrer(machine, NOMS_MACHINES.get(machine, machine), d["ip"], d.get("nom"), resume.get("duree"))
                return self._envoyer(200, resume)
            if chemin == "/api/cadrer":
                if d.get("machine", "P2") != "P2":
                    return self._erreur("L'encadrement n'est disponible que pour la P2 pour l'instant.")
                x0, y0, x1, y1 = (float(v) for v in d["zone"])
                focale = float(d["focale"]) if d.get("focale") is not None else None
                gcode = xc.gcode_cadrage_p2(x0, y0, x1, y1, epaisseur=float(d.get("epaisseur", 3)),
                                            vitesse=float(d.get("vitesse", 50)), tours=int(d.get("tours", 2)),
                                            support=d.get("support", "plan"), focale=focale)
                xc.verifier_libre(d["ip"])
                ok, rep = xc.envoyer(d["ip"], gcode)
                if not ok:
                    return self._erreur(f"Réponse inattendue de la machine : {rep[:300]}")
                return self._envoyer(200, {"ok": True})
            if chemin == "/api/exporter":
                gcode, resume = construire_gcode(d)
                cible = demander_chemin(d.get("nom", "travail") + ".gcode", "G-code", "*.gcode")
                if not cible:
                    return self._envoyer(200, {"annule": True})
                with open(cible, "w", encoding="utf-8") as f:
                    f.write(gcode)
                return self._envoyer(200, {**resume, "chemin": cible})
            if chemin == "/api/sauver_projet":
                cible = d.get("chemin") or demander_chemin(d.get("nom", "projet") + ".blaser",
                                                            "Projet Boc@l Laser", "*.blaser")
                if not cible:
                    return self._envoyer(200, {"annule": True})
                if not cible.endswith((".blaser", ".alaser")):
                    cible += ".blaser"
                ecrire_json(cible, d["projet"])
                if os.path.exists(FICHIER_SECOURS):
                    os.remove(FICHIER_SECOURS)
                return self._envoyer(200, {"chemin": cible})
            if chemin == "/api/texte_en_chemin":
                return self._envoyer(200, {"svg": texte_en_chemin(d["svg"])})
            return self._erreur("requête inconnue", 404)
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError, ArithmeticError) as e:
            return self._erreur(e)


def demander_dossier(depart):
    """Boîte « Choisir un dossier » (GTK ou pywebview). None si annulé ou sans fenêtre."""
    if FENETRE is None:
        return None
    if getattr(FENETRE, "create_file_dialog", None):
        import webview
        genre = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        r = FENETRE.create_file_dialog(genre, directory=depart)
        return (r if isinstance(r, str) else r[0]) if r else None
    from gi.repository import Gio, GLib, Gtk

    fini = threading.Event()
    resultat = {}

    def ouvrir():
        dlg = Gtk.FileDialog(title="Dossier du journal des temps de découpe")
        if os.path.isdir(depart):
            dlg.set_initial_folder(Gio.File.new_for_path(depart))

        def fin(dl, res):
            try:
                dossier = dl.select_folder_finish(res)
                resultat["chemin"] = dossier.get_path() if dossier else None
            except GLib.Error:
                resultat["chemin"] = None
            fini.set()

        dlg.select_folder(FENETRE, None, fin)
        return False

    GLib.idle_add(ouvrir)
    fini.wait()
    return resultat.get("chemin")


def ouvrir_dossier(chemin):
    """Ouvre un dossier dans le gestionnaire de fichiers."""
    os.makedirs(chemin, exist_ok=True)
    if WINDOWS:
        os.startfile(chemin)  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", chemin], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def demarrer_serveur():
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur, f"http://127.0.0.1:{serveur.server_address[1]}/"


def fenetre_gtk(url):
    global FENETRE
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Gtk, WebKit

    app = Gtk.Application(application_id="fr.fablab.BocalLaser")

    def activer(app):
        global FENETRE
        win = Gtk.ApplicationWindow(application=app, title="Boc@l Laser")
        win.set_default_size(1440, 900)
        win.set_icon_name("bocal-laser")
        vue = WebKit.WebView()
        reglages = vue.get_settings()
        reglages.set_enable_developer_extras(True)
        reglages.set_hardware_acceleration_policy(WebKit.HardwareAccelerationPolicy.ALWAYS)
        vue.load_uri(url)
        win.set_child(vue)
        win.maximize()
        win.present()
        FENETRE = win

    app.connect("activate", activer)
    app.run([])


def _webview2_installe():
    """Le moteur Edge WebView2 (fourni avec Windows 11 et Windows 10 à jour) est-il là ?"""
    import winreg
    guid = r"\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for racine, chemin in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients" + guid),
                           (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\EdgeUpdate\Clients" + guid),
                           (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\EdgeUpdate\Clients" + guid)):
        try:
            with winreg.OpenKey(racine, chemin) as cle:
                if winreg.QueryValueEx(cle, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def fenetre_windows(url):
    """Fenêtre pywebview avec le moteur Edge WebView2 (jamais l'ancien moteur d'Internet Explorer)."""
    global FENETRE
    if not _webview2_installe():
        raise ImportError("moteur Edge WebView2 absent")
    import webview
    FENETRE = webview.create_window("Boc@l Laser", url, width=1440, height=900, maximized=True,
                                    min_size=(1000, 650), text_select=True)
    webview.start(gui="edgechromium", private_mode=False)


def migrer_config():
    """Reprend la configuration d'Atelier Laser (ancien nom) au premier lancement :
    réglages, matériaux, clé OctoPrint, recalage de la caméra."""
    if os.path.isdir(ANCIEN_CONFIG) and not os.path.exists(DOSSIER_CONFIG):
        shutil.copytree(ANCIEN_CONFIG, DOSSIER_CONFIG)
        ancien = os.path.join(DOSSIER_CONFIG, "secours.alaser")
        if os.path.exists(ancien):
            os.replace(ancien, FICHIER_SECOURS)


def main():
    migrer_config()
    JOURNAL.reprendre()
    NUAGE.demander()   # envoie ce qui n'a pas pu l'être (pas de réseau…)
    serveur, url = demarrer_serveur()
    if "--navigateur" in sys.argv:
        print(f"Boc@l Laser : {url}  (Ctrl+C pour quitter)")
        webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        return
    try:
        (fenetre_windows if WINDOWS else fenetre_gtk)(url)
    except Exception as e:  # pas de fenêtre intégrée : le navigateur fait l'affaire
        FENETRE_ERREUR = f"{type(e).__name__}: {e}"
        print(f"Fenêtre intégrée indisponible ({FENETRE_ERREUR}), ouverture dans le navigateur : {url}")
        globals()["FENETRE"] = None
        webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
    serveur.shutdown()


if __name__ == "__main__":
    main()
