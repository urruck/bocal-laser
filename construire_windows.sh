#!/usr/bin/env bash
# Construit la version Windows portable de Boc@l Laser, depuis Linux :
#   dist/BocalLaser-VERSION-windows.zip
# Le zip contient un Python embarqué (python.org) avec numpy, Pillow et pywebview :
# rien à installer sur le PC Windows (Windows 10 ou 11, 64 bits).
# Les téléchargements sont gardés dans ~/.cache/bocal-laser-windows.
set -euo pipefail
VERSION="${1:-0.4.1}"
PYTHON="3.12.10"
PYV="312"
ICI="$(cd "$(dirname "$0")" && pwd)"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/bocal-laser-windows"
SORTIE="$ICI/dist"
TRAVAIL="$(mktemp -d)"
trap 'rm -rf "$TRAVAIL"' EXIT
B="$TRAVAIL/BocalLaser"
mkdir -p "$CACHE" "$TRAVAIL/roues" "$B/python" "$B/programme/web" "$SORTIE"

# 1. Python embarqué officiel
ZIP_PY="$CACHE/python-$PYTHON-embed-amd64.zip"
[ -f "$ZIP_PY" ] || curl -fsSL -o "$ZIP_PY" "https://www.python.org/ftp/python/$PYTHON/python-$PYTHON-embed-amd64.zip"
unzip -q "$ZIP_PY" -d "$B/python"
# Activer site-packages et le dossier du programme
cat > "$B/python/python$PYV._pth" <<EOF
python$PYV.zip
.
Lib\\site-packages
..\\programme
import site
EOF

# 2. Modules (roues Windows 64 bits, sans compilation)
# Quelques dépendances purement Python n'existent qu'en sources : on en fait des
# roues universelles ici, puis pip prend tout le reste en roues Windows.
python3 -m pip wheel -q --no-deps --no-binary=:all: --wheel-dir "$TRAVAIL/roues" proxy_tools
python3 -m pip download -q --dest "$TRAVAIL/roues" --find-links "$TRAVAIL/roues" --only-binary=:all: \
  --platform win_amd64 --python-version "$PYV" --implementation cp --abi "cp$PYV" \
  numpy pillow "pywebview>=5" pythonnet
mkdir -p "$B/python/Lib/site-packages"
for r in "$TRAVAIL"/roues/*.whl; do
  unzip -q -o "$r" -d "$B/python/Lib/site-packages"
done
find "$B/python/Lib/site-packages" -name "*.pyi" -delete
find "$B/python/Lib/site-packages" -type d -name tests -prune -exec rm -rf {} +

# 3. Programme
install -m 644 "$ICI"/{bocal_laser.py,xtool_common.py,xtool_raster.py,xtool_studio.py,smoothie.py,chrono.py,nuage.py,tableur.py,materiaux.json} "$B/programme/"
install -m 644 "$ICI"/web/* "$B/programme/web/"
install -m 644 "$ICI/LICENSE" "$B/programme/"
# Profils de lieu, proposés au premier lancement
install -d "$B/programme/profils"; install -m 644 "$ICI"/profils/*.json "$B/programme/profils/"

# 4. Icône Windows (.ico) depuis l'icône SVG
convert -background none -density 384 "$ICI/web/icone.svg" -define icon:auto-resize=256,128,64,48,32,16 "$B/programme/bocal-laser.ico"

# 5. Lanceurs
# Lancement direct, sans fenêtre noire : pythonw.exe
printf '@echo off\r\nstart "" "%%~dp0python\\pythonw.exe" "%%~dp0programme\\bocal_laser.py" %%*\r\n' > "$B/Boc@l Laser.cmd"
printf '@echo off\r\nrem Ouvre Boc@l Laser dans le navigateur, avec les messages en cas de souci\r\n"%%~dp0python\\python.exe" "%%~dp0programme\\bocal_laser.py" --navigateur\r\npause\r\n' > "$B/Boc@l Laser (navigateur).cmd"
# Installation : copie dans le profil + raccourcis menu Démarrer et Bureau (sans droits administrateur)
cat > "$TRAVAIL/installer.ps1" <<'EOF'
$ErrorActionPreference = "Stop"
$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$cible = Join-Path $env:LOCALAPPDATA "Programs\BocalLaser"
Write-Host "Installation de Boc@l Laser dans $cible ..."
Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$cible*" } | Stop-Process -Force
if (Test-Path $cible) { Remove-Item -Recurse -Force $cible }
New-Item -ItemType Directory -Force -Path $cible | Out-Null
Copy-Item -Recurse -Force (Join-Path $source "python"), (Join-Path $source "programme") $cible
Copy-Item -Force (Join-Path $source "LISEZ-MOI.txt") $cible
$shell = New-Object -ComObject WScript.Shell
$menu = Join-Path ([Environment]::GetFolderPath("Programs")) "Boc@l Laser.lnk"
$bureau = Join-Path ([Environment]::GetFolderPath("Desktop")) "Boc@l Laser.lnk"
foreach ($lien in @($menu, $bureau)) {
  $r = $shell.CreateShortcut($lien)
  $r.TargetPath = Join-Path $cible "python\pythonw.exe"
  $r.Arguments = '"' + (Join-Path $cible "programme\bocal_laser.py") + '"'
  $r.WorkingDirectory = Join-Path $cible "programme"
  $r.IconLocation = (Join-Path $cible "programme\bocal-laser.ico") + ",0"
  $r.Description = "Découpe et gravure laser : xTool P2, F1 Ultra et Robotseed"
  $r.Save()
}
Write-Host "Boc@l Laser est installé : menu Démarrer et Bureau."
EOF
printf '@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%%~dp0programme\\installer.ps1"\r\npause\r\n' > "$B/Installer (menu Démarrer et Bureau).cmd"
# installer.ps1 cherche LISEZ-MOI.txt et les dossiers à côté de lui : on le lance depuis la racine
sed -i 's#\$source = Split-Path -Parent \$MyInvocation.MyCommand.Path#$source = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)#' "$TRAVAIL/installer.ps1"
iconv -f UTF-8 -t UTF-16LE "$TRAVAIL/installer.ps1" | { printf '\xff\xfe'; cat; } > "$B/programme/installer.ps1"

cat > "$TRAVAIL/lisez-moi.txt" <<EOF
Boc@l Laser $VERSION pour Windows 10 et 11 (64 bits)
=====================================================

Logiciel de découpe et de gravure laser du fablab Boc@l : xTool P2, xTool F1 Ultra
et Robotseed (via OctoPrint). Rien d'autre à installer : Python est fourni.

Essayer sans installer
  Décompressez le zip, puis double-cliquez sur « Boc@l Laser.cmd ».

Installer (raccourcis dans le menu Démarrer et sur le Bureau)
  Double-cliquez sur « Installer (menu Démarrer et Bureau).cmd ».
  Le programme est copié dans %LOCALAPPDATA%\\Programs\\BocalLaser, sans droits
  administrateur. Pour le désinstaller : supprimez ce dossier et les deux raccourcis.

Si la fenêtre ne s'ouvre pas
  Lancez « Boc@l Laser (navigateur).cmd » : l'interface s'ouvre dans le navigateur
  et la fenêtre noire affiche le message d'erreur.
  La fenêtre intégrée a besoin du moteur Microsoft Edge WebView2, présent dans
  Windows 11 et Windows 10 à jour. Sans lui, le navigateur prend le relais.

Pare-feu
  Au premier envoi vers une laser, Windows peut demander d'autoriser Python
  sur le réseau privé : acceptez, sinon la laser ne sera pas trouvée.

Réglages : %APPDATA%\\bocal-laser
Texte en chemin : nécessite Inkscape (installé dans Program Files).
EOF
sed 's/$/\r/' "$TRAVAIL/lisez-moi.txt" > "$B/LISEZ-MOI.txt"

rm -f "$SORTIE/BocalLaser-$VERSION-windows.zip"
(cd "$TRAVAIL" && zip -qr9 "$SORTIE/BocalLaser-$VERSION-windows.zip" BocalLaser)
echo "Version Windows : $SORTIE/BocalLaser-$VERSION-windows.zip ($(du -h "$SORTIE/BocalLaser-$VERSION-windows.zip" | cut -f1))"
