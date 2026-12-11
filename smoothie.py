"""Laser CO2 Robotseed du Boc@l (carte Smoothieboard) pilotée par OctoPrint.

G-code au format de VisiCut avec les réglages du Boc@l
(Nextcloud Boc@l/MACHINES ET OUTILS/LASER/Logiciels/Visicut/config_laser_bocal.vcsettings,
appareil « Haum-Laser-Robotseed-6040 », pilote SmoothieBoard de liblasercut) :
- début  : G21, G90, M3, M106, G92 X0 Y0 Z0 -> l'origine est la position de la tête ;
- fin    : G0 X0 Y0 Z0, M5, G4 S60 (extraction encore 60 s), M107 ;
- origine en bas à gauche (axe Y retourné), plateau 1000 x 600 mm ;
- puissance S de 0 à 1 (fraction), vitesse F en mm/min, déplacements G0 à F10000 ;
- vitesse VisiCut 100 % = 6000 mm/min (100 mm/s).

L'envoi passe par l'API REST d'OctoPrint (clé obtenue avec le greffon
« Application Keys » : l'utilisateur accepte la demande dans OctoPrint).
"""
import io
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import numpy as np

MACHINE = {"nom": "Robotseed (Boc@l)", "zone": (1000.0, 600.0), "vitesse_max": 100.0}
F_DEPLACEMENT = 10000          # mm/min, comme VisiCut au Boc@l
ACCELERATION = 1000.0          # mm/s², config de la Smoothieboard
DEBUT = ["G21", "G90", "M3", "M106", "G92 X0 Y0 Z0"]
FIN = ["G0 X0 Y0 Z0", "M5", "G4 S60", "M107"]
# Séquence du Boc@l (Calibrage et outils/séquence_initialisation/zeroxyz.gcode) :
# prise d'origine sur les fins de course puis tête au coin avant gauche.
# Le fichier d'origine fait « G0 Y-600 » sans vitesse : la Smoothieboard prend
# alors default_seek_rate (2000 mm/min, 33 mm/s), d'où un retour très lent.
# On donne la vitesse des déplacements des travaux (F10000).
ORIGINE = ["G21", "G90", "G28 X Y Z", "G92 X0 Y0 Z0", f"G0 Y-600 F{F_DEPLACEMENT}", "G92 X0 Y0 Z0"]
# Hauteur focale : comme les fichiers de test du Boc@l (Calibrage et outils/grilles
# calibrage/test_focale_lentille100mm*.gcode), Z part de 0 au début du travail
# (G92 Z0) puis G0 Z<valeur> F100 ; retour à Z0 à la fin.
F_Z = 100
FOCALE_MAX = 80.0


def _n(v, d=4):
    s = f"{v:.{d}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _s(fraction):
    return _n(max(0.0, min(1.0, fraction)), 4)


# --- G-code -----------------------------------------------------------------

def _vers_machine(x, y, hauteur):
    """Coordonnées de l'écran (origine en haut à gauche, Y vers le bas) ->
    machine (origine en bas à gauche, Y vers le haut)."""
    return x, hauteur - y


def _vecteurs(chemins, puissance, vitesse, passes, hauteur):
    s, f = _s(puissance / 100), int(round(vitesse * 60))
    out = []
    for _ in range(passes):
        for pts in chemins:
            x, y = _vers_machine(*pts[0], hauteur)
            out.append(f"G0 X{_n(x)} Y{_n(y)} F{F_DEPLACEMENT}")
            premier = True
            for px, py in pts[1:]:
                x, y = _vers_machine(px, py, hauteur)
                if premier:
                    out.append(f"G1 X{_n(x)} Y{_n(y)} S{s} F{f}")
                    premier = False
                else:
                    out.append(f"G1 X{_n(x)} Y{_n(y)}")
    return out


def depassement(vitesse):
    """Élan (mm) laissé de chaque côté d'une ligne de gravure pour que la tête
    grave à vitesse constante : v²/2a avec 12,5 % de marge, entre 1 et 15 mm."""
    return min(15.0, max(1.0, 1.125 * vitesse * vitesse / (2 * ACCELERATION)))


def _balayage(s, x0, y0, resolution, vitesse, largeur, hauteur):
    """Gravure ligne par ligne, dans les deux sens, comme VisiCut
    (G0 au début de l'élan, G1 S0, suites de pixels de même puissance, G1 S0).
    s : tableau de puissances 0..1000 (ligne 0 = haut de l'image)."""
    pas = 1.0 / resolution
    sur = depassement(vitesse)
    f = int(round(vitesse * 60))
    out = []
    vers_droite = True
    for j in range(s.shape[0]):
        ligne = s[j]
        allumes = np.nonzero(ligne)[0]
        if allumes.size == 0:
            continue
        i_deb, i_fin = int(allumes[0]), int(allumes[-1]) + 1
        y = hauteur - (y0 + (j + 0.5) * pas)
        morceau = ligne[i_deb:i_fin]
        coupures = np.nonzero(np.diff(morceau))[0] + 1
        bornes = [0, *coupures.tolist(), len(morceau)]
        suites = [(i_deb + bornes[k], i_deb + bornes[k + 1], int(morceau[bornes[k]]))
                  for k in range(len(bornes) - 1)]
        xa, xb = x0 + i_deb * pas, x0 + i_fin * pas
        if vers_droite:
            out.append(f"G0 X{_n(max(0.0, xa - sur))} Y{_n(y)} F{F_DEPLACEMENT}")
            out.append(f"G1 X{_n(xa)} Y{_n(y)} S0 F{f}")
            for _, fin, p in suites:
                out.append(f"G1 X{_n(x0 + fin * pas)} S{_s(p / 1000)}")
            out.append(f"G1 X{_n(min(largeur, xb + sur))} S0")
        else:
            out.append(f"G0 X{_n(min(largeur, xb + sur))} Y{_n(y)} F{F_DEPLACEMENT}")
            out.append(f"G1 X{_n(xb)} Y{_n(y)} S0 F{f}")
            for deb, _, p in reversed(suites):
                out.append(f"G1 X{_n(x0 + deb * pas)} S{_s(p / 1000)}")
            out.append(f"G1 X{_n(max(0.0, xa - sur))} S0")
        vers_droite = not vers_droite
    return out


def gcode(calques, zone=MACHINE["zone"], focale=0.0):
    """calques : dicts vectoriels {chemins, puissance, vitesse, passes} ou
    gravés {s, x0, y0, res, vitesse, passes} dans l'ordre de traitement.
    focale : hauteur Z (mm) depuis la position de départ, 0 = Z ne bouge pas."""
    largeur, hauteur = zone
    focale = float(focale or 0)
    if not 0 <= focale <= FOCALE_MAX:
        raise ValueError(f"Hauteur focale hors limites ({focale:g} mm, de 0 à {FOCALE_MAX:g})")
    out = ["; Boc@l Laser - Robotseed du Boc@l (Smoothieboard)",
           "; origine = position de la tete au lancement (coin avant gauche)",
           f"; hauteur focale Z = {_n(focale)} mm"] + DEBUT
    if focale:
        out.append(f"G0 Z{_n(focale)} F{F_Z}")
    for c in calques:
        if "s" in c:
            corps = _balayage(c["s"], c["x0"], c["y0"], c["res"], c["vitesse"], largeur, hauteur)
            for _ in range(max(1, c.get("passes", 1))):
                out += corps
        else:
            out += _vecteurs(c["chemins"], c["puissance"], c["vitesse"], max(1, c.get("passes", 1)), hauteur)
    out += FIN
    return "\n".join(out) + "\n"


def gcode_cadrage(xmin, ymin, xmax, ymax, vitesse=50.0, tours=1, zone=MACHINE["zone"]):
    """Tour de la zone, laser éteint (G0 seulement : la Smoothieboard
    n'allume le laser que sur G1/G2/G3), puis retour à l'origine."""
    h = zone[1]
    f = int(round(vitesse * 60))
    coins = [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax), (xmin, ymin)]
    out = ["G21", "G90", "M5", "G92 X0 Y0 Z0"]
    for _ in range(max(1, tours)):
        for x, y in coins:
            mx, my = _vers_machine(x, y, h)
            out.append(f"G0 X{_n(mx)} Y{_n(my)} F{f}")
    out.append(f"G0 X0 Y0 F{F_DEPLACEMENT}")
    return out


def gcode_reperes(points, taille=10.0, puissance=20.0, vitesse=50.0, zone=MACHINE["zone"]):
    """Croix de repère gravées aux points donnés (mm, coordonnées de l'écran),
    pour recaler la caméra."""
    d = taille / 2
    chemins = []
    for x, y in points:
        chemins.append([(x - d, y), (x + d, y)])
        chemins.append([(x, y - d), (x, y + d)])
    return gcode([{"chemins": chemins, "puissance": puissance, "vitesse": vitesse, "passes": 1}], zone)


# --- OctoPrint --------------------------------------------------------------

_SSL = ssl.create_default_context()
_SSL.check_hostname = False
_SSL.verify_mode = ssl.CERT_NONE  # certificat auto-signé d'OctoPi sur le réseau local

DOSSIER_CONFIG = os.path.join(
    os.environ.get("APPDATA") or os.path.expanduser("~") if os.name == "nt"
    else os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "bocal-laser")
FICHIER_CLES = os.path.join(DOSSIER_CONFIG, "octoprint.json")
FICHIER_CAMERA = os.path.join(DOSSIER_CONFIG, "camera-robotseed.json")
NOM_APPLI = "Boc@l Laser"


class ErreurOctoPrint(RuntimeError):
    pass


def _base(hote):
    hote = hote.strip().rstrip("/")
    return hote if hote.startswith(("http://", "https://")) else "http://" + hote


def _requete(hote, chemin, cle=None, donnees=None, methode=None, corps=None, entetes=None, timeout=10):
    url = _base(hote) + chemin
    h = dict(entetes or {})
    if cle:
        h["X-Api-Key"] = cle
    if donnees is not None:
        corps = json.dumps(donnees).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=corps, headers=h, method=methode or ("POST" if corps is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
            brut = r.read()
            return r.status, brut
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, OSError) as e:
        raise ErreurOctoPrint(f"OctoPrint injoignable à l'adresse {hote} ({getattr(e, 'reason', e)}).")


def _json(brut):
    try:
        return json.loads(brut or b"{}")
    except ValueError:
        return {}


def lire_cles():
    try:
        with open(FICHIER_CLES, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def enregistrer_cle(hote, cle):
    cles = lire_cles()
    cles[hote] = cle
    os.makedirs(DOSSIER_CONFIG, exist_ok=True)
    tmp = FICHIER_CLES + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cles, f, indent=2)
    os.replace(tmp, FICHIER_CLES)


def demander_autorisation(hote):
    """Demande une clé (greffon Application Keys). Renvoie le jeton à suivre ;
    l'utilisateur accepte la demande dans l'interface d'OctoPrint."""
    code, _ = _requete(hote, "/plugin/appkeys/probe", timeout=5)
    if code != 204:
        raise ErreurOctoPrint("Ce serveur ne propose pas l'autorisation d'applications (greffon « Application Keys » d'OctoPrint).")
    code, brut = _requete(hote, "/plugin/appkeys/request", donnees={"app": NOM_APPLI})
    jeton = _json(brut).get("app_token")
    if code not in (200, 201) or not jeton:
        raise ErreurOctoPrint(f"Demande d'autorisation refusée par OctoPrint ({code}).")
    return jeton


def suivre_autorisation(hote, jeton):
    """None tant que la demande attend ; la clé une fois acceptée (et enregistrée)."""
    code, brut = _requete(hote, f"/plugin/appkeys/request/{urllib.parse.quote(jeton)}")
    if code == 202:
        return None
    if code == 200:
        cle = _json(brut).get("api_key")
        if cle:
            enregistrer_cle(hote, cle)
            return cle
    raise ErreurOctoPrint("La demande a été refusée dans OctoPrint, ou elle a expiré.")


class OctoPrint:
    def __init__(self, hote, cle=None):
        self.hote = hote.strip()
        self.cle = cle or lire_cles().get(self.hote)

    def _appel(self, chemin, donnees=None, methode=None, attendu=(200, 201, 204), **kw):
        if not self.cle:
            raise ErreurOctoPrint("Boc@l Laser n'est pas encore autorisé dans OctoPrint.")
        code, brut = _requete(self.hote, chemin, self.cle, donnees=donnees, methode=methode, **kw)
        if code in (401, 403):
            raise ErreurOctoPrint("Clé OctoPrint refusée : reconnectez l'appareil pour autoriser Boc@l Laser à nouveau.")
        if code == 409:
            raise ErreurOctoPrint("OctoPrint refuse pour l'instant : la laser n'est pas prête (non connectée, ou travail en cours).")
        if code not in attendu:
            raise ErreurOctoPrint(f"Réponse inattendue d'OctoPrint ({code}) : {brut[:200].decode('utf-8', 'replace')}")
        return _json(brut)

    def joignable(self):
        """Vérifie qu'un OctoPrint répond à cette adresse (lève ErreurOctoPrint sinon)."""
        code, _ = _requete(self.hote, "/api/version", self.cle, timeout=5)
        if code not in (200, 401, 403):
            raise ErreurOctoPrint(f"Aucun OctoPrint ne répond à l'adresse {self.hote} (code {code}).")
        return code == 200

    def autorise(self):
        if not self.cle:
            return False
        code, _ = _requete(self.hote, "/api/version", self.cle, timeout=5)
        return code == 200

    def connexion(self):
        return self._appel("/api/connection").get("current", {})

    def brancher_laser(self):
        """Connecte OctoPrint à la Smoothieboard si ce n'est pas déjà fait."""
        etat = self.connexion().get("state", "")
        if etat in ("Closed", "Offline", "Error", "Offline after error") or etat.startswith(("Offline", "Error")):
            self._appel("/api/connection", {"command": "connect", "autoconnect": True})
            for _ in range(20):
                time.sleep(0.5)
                etat = self.connexion().get("state", "")
                if etat == "Operational":
                    break
        return etat

    def etat(self):
        """{mode, progression (%), reste (s), fichier}"""
        job = self._appel("/api/job")
        mode = job.get("state", "Offline") or "Offline"
        prog = job.get("progress") or {}
        return {"mode": mode.split(" (")[0] if mode.startswith("Offline after error") else mode,
                "progression": prog.get("completion"),
                "reste": prog.get("printTimeLeft"),
                "ecoule": prog.get("printTime"),
                "fichier": ((job.get("job") or {}).get("file") or {}).get("name")}

    def verifier_pret(self):
        mode = self.etat()["mode"]
        if mode != "Operational":
            raise ErreurOctoPrint({"Printing": "Un travail est en cours sur la laser.",
                                   "Paused": "Un travail est en pause sur la laser : terminez-le ou annulez-le d'abord.",
                                   }.get(mode, f"La laser n'est pas prête dans OctoPrint (état : {mode})."))

    def televerser(self, nom, texte):
        """Dépose le G-code dans OctoPrint et le sélectionne, sans le lancer."""
        borne = "----bocal-laser-" + uuid.uuid4().hex
        tampon = io.BytesIO()
        for champ, valeur in (("select", "true"), ("print", "false")):
            tampon.write(f"--{borne}\r\nContent-Disposition: form-data; name=\"{champ}\"\r\n\r\n{valeur}\r\n".encode())
        tampon.write(f"--{borne}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{nom}\"\r\n"
                     "Content-Type: application/octet-stream\r\n\r\n".encode())
        tampon.write(texte.encode("utf-8"))
        tampon.write(f"\r\n--{borne}--\r\n".encode())
        return self._appel("/api/files/local", corps=tampon.getvalue(), methode="POST", timeout=120,
                           entetes={"Content-Type": f"multipart/form-data; boundary={borne}"})

    def travail(self, action):
        if action == "demarrer":
            return self._appel("/api/job", {"command": "start"})
        if action == "pause":
            return self._appel("/api/job", {"command": "pause", "action": "pause"})
        if action == "reprendre":
            return self._appel("/api/job", {"command": "pause", "action": "resume"})
        if action == "arreter":
            r = self._appel("/api/job", {"command": "cancel"})
            try:  # laser coupé par sécurité
                self.commandes(["M5"])
            except ErreurOctoPrint:
                pass
            return r
        raise ValueError(f"action inconnue : {action}")

    def commandes(self, lignes):
        return self._appel("/api/printer/command", {"commands": list(lignes)})

    def photo(self):
        code, brut = _requete(self.hote, "/webcam/?action=snapshot", self.cle, timeout=8)
        if code != 200 or not brut.startswith(b"\xff\xd8"):
            raise ErreurOctoPrint("La caméra d'OctoPrint ne répond pas.")
        return brut


# --- Caméra : recalage de la vue en biais sur le plateau ------------------------

def homographie(src, dst):
    """Matrice 3x3 qui envoie les 4 points src sur les 4 points dst."""
    a, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b += [u, v]
    h = np.linalg.solve(np.array(a, float), np.array(b, float))
    return np.append(h, 1.0).reshape(3, 3)


def lire_calibration():
    try:
        with open(FICHIER_CAMERA, encoding="utf-8") as f:
            cal = json.load(f)
        if len(cal.get("image", [])) == 4 and len(cal.get("plateau", [])) == 4:
            return cal
    except (OSError, ValueError):
        pass
    return None


def enregistrer_calibration(points_image, points_plateau, taille_image):
    verifier_reperes(points_image, points_plateau)
    os.makedirs(DOSSIER_CONFIG, exist_ok=True)
    cal = {"image": points_image, "plateau": points_plateau, "taille_image": taille_image,
           "date": time.strftime("%Y-%m-%d %H:%M")}
    with open(FICHIER_CAMERA, "w", encoding="utf-8") as f:
        json.dump(cal, f, indent=2)
    return cal


def corriger(image, image_pts, plateau_mm, taille_px, px_par_mm, fond=(0, 0, 0, 0)):
    """Image PIL -> vue du plateau de taille_px, à px_par_mm, telle que les points
    plateau_mm (mm) tombent sur les points image_pts (pixels de l'image d'entrée)."""
    from PIL import Image
    plateau_px = [(x * px_par_mm, y * px_par_mm) for x, y in plateau_mm]
    m = homographie(plateau_px, image_pts)  # pixel du plateau -> pixel de l'image
    coeffs = (m / m[2, 2]).flatten()[:8]
    return image.transform(tuple(taille_px), Image.Transform.PERSPECTIVE, tuple(coeffs),
                           Image.Resampling.BICUBIC, fillcolor=fond)


def verifier_reperes(points_image, points_plateau):
    if len(points_image) != 4 or len(points_plateau) != 4:
        raise ValueError("Il faut exactement 4 repères.")
    try:
        homographie(points_plateau, points_image)
    except np.linalg.LinAlgError:
        raise ValueError("Repères inutilisables : 3 d'entre eux sont alignés ou confondus. Choisissez 4 points en rectangle.")


def redresser(jpeg, cal, zone=MACHINE["zone"], px_par_mm=1.0):
    """Photo en biais -> image du plateau vue de dessus (PNG/WebP avec transparence
    hors du champ de la caméra), à px_par_mm pixels par mm."""
    from PIL import Image
    photo = Image.open(io.BytesIO(jpeg)).convert("RGBA")
    return corriger(photo, cal["image"], cal["plateau"], (int(zone[0] * px_par_mm), int(zone[1] * px_par_mm)), px_par_mm)
