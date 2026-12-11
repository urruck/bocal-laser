#!/usr/bin/env bash
# Installe Boc@l Laser pour l'utilisateur courant (sans sudo) :
# commande « bocal-laser » et raccourci dans le menu des applications.
# Retire l'ancienne installation « Atelier Laser » si elle existe.
set -euo pipefail
ICI="$(cd "$(dirname "$0")" && pwd)"
DONNEES="${XDG_DATA_HOME:-$HOME/.local/share}"

manque=()
python3 -c "import numpy" 2>/dev/null || manque+=(python3-numpy)
python3 -c "import PIL" 2>/dev/null || manque+=(python3-pil)
python3 -c "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('WebKit', '6.0')" 2>/dev/null \
  || manque+=(python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0)
if [ ${#manque[@]} -gt 0 ]; then
  echo "Paquets manquants. Installez-les avec :"
  echo "  sudo apt install ${manque[*]}"
  echo "(sans WebKit, Boc@l Laser s'ouvre dans le navigateur)"
fi

# Ancien nom
rm -f "$HOME/.local/bin/atelier-laser" "$DONNEES/applications/fr.fablab.AtelierLaser.desktop" \
      "$DONNEES/icons/hicolor/scalable/apps/atelier-laser.svg"

chmod +x "$ICI/bocal_laser.py"
mkdir -p "$HOME/.local/bin" "$DONNEES/applications" "$DONNEES/icons/hicolor/scalable/apps"
ln -sf "$ICI/bocal_laser.py" "$HOME/.local/bin/bocal-laser"
cp "$ICI/web/icone.svg" "$DONNEES/icons/hicolor/scalable/apps/bocal-laser.svg"
cat > "$DONNEES/applications/fr.fablab.BocalLaser.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Boc@l Laser
GenericName=Découpe et gravure laser
Comment=Piloter les lasers du Boc@l : xTool P2, F1 Ultra et Robotseed
Exec=python3 "$ICI/bocal_laser.py"
Icon=bocal-laser
Terminal=false
Categories=Graphics;Engineering;
Keywords=laser;xtool;robotseed;octoprint;visicut;gravure;découpe;P2;F1;
StartupWMClass=fr.fablab.BocalLaser
EOF
update-desktop-database "$DONNEES/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$DONNEES/icons/hicolor" 2>/dev/null || true
echo "Boc@l Laser installé : menu des applications, ou commande « bocal-laser »."
