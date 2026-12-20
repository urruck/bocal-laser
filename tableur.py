"""Écriture d'un classeur .xlsx minimal, sans dépendance (zipfile + XML).

feuilles : liste de dict {"nom", "lignes", "largeurs", "totaux"} où
  - lignes : liste de listes (la première est l'en-tête) de str, int ou float ;
  - largeurs : largeur de chaque colonne (en caractères) ;
  - totaux : indices des lignes à mettre en gras.
Les nombres à virgule sont affichés avec deux décimales.
"""
import io
import zipfile
from xml.sax.saxutils import escape

_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
{feuilles}</Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="10"/><name val="Arial"/></font><font><b/><sz val="10"/><name val="Arial"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFE4ECF5"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="6">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="2" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _colonne(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _cellule(ref, v, gras, entete, texte_long):
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        v = str(v)
    if isinstance(v, (int, float)):
        decimal = isinstance(v, float) and not float(v).is_integer()
        s = (4 if gras else 3) if decimal else (2 if gras else 0)
        attr = ' s="%d"' % s if s else ""
        return f'<c r="{ref}"{attr}><v>{round(v, 4) if decimal else int(v)}</v></c>'
    s = 1 if entete else 2 if gras else 5 if texte_long else 0
    attr = ' s="%d"' % s if s else ""
    return (f'<c r="{ref}" t="inlineStr"{attr}><is><t xml:space="preserve">'
            f'{escape(str(v))}</t></is></c>')


def _feuille(f):
    lignes, largeurs = f["lignes"], f.get("largeurs") or []
    totaux, long_ = set(f.get("totaux") or []), f.get("texte_long", False)
    entete = f.get("entete", True)
    xml = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    if entete and len(lignes) > 1:
        xml.append('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
                   'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>')
    if largeurs:
        xml.append("<cols>" + "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>'
                                      for i, w in enumerate(largeurs)) + "</cols>")
    xml.append("<sheetData>")
    for n, ligne in enumerate(lignes):
        cells = "".join(_cellule(f"{_colonne(i)}{n + 1}", v, n in totaux, entete and n == 0, long_)
                        for i, v in enumerate(ligne))
        xml.append(f'<row r="{n + 1}">{cells}</row>')
    xml.append("</sheetData>")
    nb_col = max((len(l) for l in lignes), default=0)
    if entete and len(lignes) > 1 and nb_col:
        xml.append(f'<autoFilter ref="A1:{_colonne(nb_col - 1)}{len(lignes)}"/>')
    xml.append("</worksheet>")
    return "".join(xml)


def classeur(feuilles):
    """Renvoie le contenu (bytes) d'un fichier .xlsx."""
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _TYPES.format(feuilles="".join(
            f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
            for i in range(len(feuilles)))))
        z.writestr("_rels/.rels", _RELS)
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' +
                   "".join(f'<sheet name="{escape(f["nom"][:31])}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
                           for i, f in enumerate(feuilles)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
                   "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/'
                           f'2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                           for i in range(len(feuilles))) +
                   f'<Relationship Id="rId{len(feuilles) + 1}" Type="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", _STYLES)
        for i, f in enumerate(feuilles):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", _feuille(f))
    return tampon.getvalue()


# ---------------------------------------------------------------------------- lecture

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _indice_colonne(ref):
    n = 0
    for c in ref:
        if not c.isalpha():
            break
        n = n * 26 + ord(c.upper()) - 64
    return n - 1


def lire(donnees):
    """Contenu (bytes) d'un .xlsx -> {nom de feuille: lignes (listes de valeurs)}.

    Lit les textes (partagés ou en ligne) et les nombres ; ignore les styles."""
    import xml.etree.ElementTree as ET
    z = zipfile.ZipFile(io.BytesIO(donnees))
    noms = set(z.namelist())
    partages = []
    if "xl/sharedStrings.xml" in noms:
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(_NS + "si"):
            partages.append("".join(t.text or "" for t in si.iter(_NS + "t")))
    cibles = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    res = {}
    for f in ET.fromstring(z.read("xl/workbook.xml")).iter(_NS + "sheet"):
        cible = cibles.get(f.get(_NS_R + "id"), "")
        chemin = cible.lstrip("/") if cible.startswith("/") else "xl/" + cible
        if chemin not in noms:
            continue
        lignes = []
        for row in ET.fromstring(z.read(chemin)).iter(_NS + "row"):
            ligne = []
            for c in row.iter(_NS + "c"):
                i = _indice_colonne(c.get("r", "")) if c.get("r") else len(ligne)
                t, v = c.get("t"), c.find(_NS + "v")
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(_NS + "t"))
                elif t == "s" and v is not None:
                    val = partages[int(v.text)]
                elif t in ("str", "e") and v is not None:
                    val = v.text or ""
                elif v is not None and v.text is not None:
                    val = float(v.text)
                    if val.is_integer():
                        val = int(val)
                else:
                    val = ""
                ligne += [""] * (i - len(ligne)) + [val]
            lignes.append(ligne)
        res[f.get("name")] = lignes
    return res
