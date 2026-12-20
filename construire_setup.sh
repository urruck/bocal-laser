#!/usr/bin/env bash
# Construit l'installateur Windows de Boc@l Laser, depuis Linux :
#   dist/BocalLaser-VERSION-setup.exe
# Il emballe la version portable (dist/BocalLaser-VERSION-windows.zip, construite
# par construire_windows.sh si elle manque) avec NSIS : installation sans droits
# administrateur, raccourcis menu Démarrer et Bureau, désinstallation par les
# Paramètres Windows.
# NSIS : la commande makensis si elle est installée, sinon les paquets Ubuntu
# nsis et nsis-common sont téléchargés et décompressés dans ~/.cache (sans sudo).
set -euo pipefail
VERSION="${1:-0.4.1}"
ICI="$(cd "$(dirname "$0")" && pwd)"
ZIP="$ICI/dist/BocalLaser-$VERSION-windows.zip"
SORTIE="$ICI/dist/BocalLaser-$VERSION-setup.exe"
[ -f "$ZIP" ] || "$ICI/construire_windows.sh" "$VERSION"

if command -v makensis >/dev/null; then
  MAKENSIS=(makensis)
else
  NSIS="${XDG_CACHE_HOME:-$HOME/.cache}/nsis"
  if [ ! -x "$NSIS/root/usr/bin/makensis" ]; then
    mkdir -p "$NSIS"
    (cd "$NSIS" && apt download nsis nsis-common && for d in nsis*.deb; do dpkg -x "$d" root; done)
  fi
  export NSISDIR="$NSIS/root/usr/share/nsis"
  MAKENSIS=("$NSIS/root/usr/bin/makensis")
fi

TRAVAIL="$(mktemp -d)"
trap 'rm -rf "$TRAVAIL"' EXIT
unzip -q "$ZIP" -d "$TRAVAIL"
TAILLE_KO=$(du -sk "$TRAVAIL/BocalLaser" | cut -f1)

"${MAKENSIS[@]}" -V2 -INPUTCHARSET UTF8 \
  -DVERSION="$VERSION" -DSOURCE="$TRAVAIL/BocalLaser" -DSORTIE="$SORTIE" -DTAILLE_KO="$TAILLE_KO" \
  "$ICI/installateur.nsi"
echo "Installateur Windows : $SORTIE ($(du -h "$SORTIE" | cut -f1))"
