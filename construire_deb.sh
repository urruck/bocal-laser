#!/usr/bin/env bash
# Construit le paquet Debian/Ubuntu d'Boc@l Laser : dist/bocal-laser_VERSION_all.deb
# Installation ensuite : sudo apt install ./dist/bocal-laser_VERSION_all.deb
set -euo pipefail
VERSION="${1:-0.4.2}"
ICI="$(cd "$(dirname "$0")" && pwd)"
RACINE="$ICI"
SORTIE="$RACINE/dist"
TRAVAIL="$(mktemp -d)"
trap 'rm -rf "$TRAVAIL"' EXIT
P="$TRAVAIL/bocal-laser"

# Programme : /usr/share/bocal-laser
install -d "$P/usr/share/bocal-laser/web"
install -m 644 "$ICI"/{xtool_common.py,xtool_raster.py,xtool_studio.py,smoothie.py,chrono.py,nuage.py,tableur.py,materiaux.json} "$P/usr/share/bocal-laser/"
install -m 755 "$ICI/bocal_laser.py" "$P/usr/share/bocal-laser/"
install -m 644 "$ICI"/web/* "$P/usr/share/bocal-laser/web/"
install -d "$P/usr/share/bocal-laser/profils"; install -m 644 "$ICI"/profils/*.json "$P/usr/share/bocal-laser/profils/"

install -d "$P/usr/bin"
cat > "$P/usr/bin/bocal-laser" <<'EOF'
#!/bin/sh
exec python3 /usr/share/bocal-laser/bocal_laser.py "$@"
EOF
chmod 755 "$P/usr/bin/bocal-laser"

install -d "$P/usr/share/applications" "$P/usr/share/icons/hicolor/scalable/apps"
install -m 644 "$ICI/web/icone.svg" "$P/usr/share/icons/hicolor/scalable/apps/bocal-laser.svg"
cat > "$P/usr/share/applications/fr.fablab.BocalLaser.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Boc@l Laser
GenericName=Découpe et gravure laser
Comment=Piloter les lasers du Boc@l : xTool P2, F1 Ultra et Robotseed
Exec=bocal-laser
Icon=bocal-laser
Terminal=false
Categories=Graphics;Engineering;
Keywords=laser;xtool;robotseed;octoprint;visicut;gravure;découpe;P2;F1;
StartupWMClass=fr.fablab.BocalLaser
EOF

chmod 644 "$P/usr/share/applications/fr.fablab.BocalLaser.desktop"

D="$P/usr/share/doc/bocal-laser"
install -d "$D"
install -m 644 "$ICI/README.md" "$D/"
cat > "$D/copyright" <<'EOF'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: bocal-laser

Files: *
Copyright: Yvan Godreau
License: GPL-3+
 Voir /usr/share/common-licenses/GPL-3.
EOF
printf 'bocal-laser (%s) unstable; urgency=low\n\n  * Version %s.\n\n -- Yvan Godreau <yvan.godreau@centresocial-chemille.asso.fr>  %s\n' \
  "$VERSION" "$VERSION" "$(date -R)" | gzip -9n > "$D/changelog.gz"
chmod 644 "$D"/*

install -d "$P/DEBIAN"
cat > "$P/DEBIAN/control" <<EOF
Package: bocal-laser
Version: $VERSION
Section: graphics
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-numpy, python3-pil, python3-gi, gir1.2-gtk-4.0, gir1.2-webkit-6.0
Suggests: inkscape
Installed-Size: $(du -sk "$P/usr" | cut -f1)
Maintainer: Yvan Godreau <yvan.godreau@centresocial-chemille.asso.fr>
Description: découpe et gravure avec les lasers du Boc@l (xTool, Robotseed)
 Logiciel autonome, en français, dont l'interface reprend celle de
 xTool Studio : dessin, import SVG et images, réglages par objet,
 caméra et encadrement, aperçu et envoi du travail par le réseau ;
 laser CO2 Robotseed (Smoothieboard) par OctoPrint, réglages repris de VisiCut.
EOF

install -d "$SORTIE"
dpkg-deb --root-owner-group --build "$P" "$SORTIE/bocal-laser_${VERSION}_all.deb"

# Archive Linux pour les autres distributions : décompresser puis lancer ./installer.sh
ARCH="$TRAVAIL/bocal-laser-$VERSION"
install -d "$ARCH/web"
install -m 644 "$ICI"/{xtool_common.py,xtool_raster.py,xtool_studio.py,smoothie.py,chrono.py,nuage.py,tableur.py,materiaux.json,README.md,LICENSE} "$ARCH/"
install -m 755 "$ICI"/{bocal_laser.py,installer.sh} "$ARCH/"
install -m 644 "$ICI"/web/* "$ARCH/web/"
install -d "$ARCH/profils"; install -m 644 "$ICI"/profils/*.json "$ARCH/profils/"
tar -C "$TRAVAIL" -czf "$SORTIE/bocal-laser-$VERSION-linux.tar.gz" "bocal-laser-$VERSION"
echo "Archive Linux : $SORTIE/bocal-laser-$VERSION-linux.tar.gz"
