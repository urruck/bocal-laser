; Installateur Windows de Boc@l Laser (NSIS 3), construit par construire_setup.sh.
; Installation pour l'utilisateur courant, sans droits administrateur,
; dans %LOCALAPPDATA%\Programs\BocalLaser, avec raccourcis et désinstallation.
; Paramètres : /DVERSION=x.y.z /DSOURCE=<dossier BocalLaser décompressé> /DSORTIE=<fichier .exe>

Unicode true
SetCompressor /SOLID lzma
RequestExecutionLevel user
ManifestDPIAware true

!define NOM "Boc@l Laser"
!define EDITEUR "FabLab Boc@l"
!define CLE_DESINSTALLATION "Software\Microsoft\Windows\CurrentVersion\Uninstall\BocalLaser"

Name "${NOM} ${VERSION}"
OutFile "${SORTIE}"
InstallDir "$LOCALAPPDATA\Programs\BocalLaser"
InstallDirRegKey HKCU "${CLE_DESINSTALLATION}" "InstallLocation"
BrandingText "${NOM} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1036 "ProductName" "${NOM}"
VIAddVersionKey /LANG=1036 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1036 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1036 "CompanyName" "${EDITEUR}"
VIAddVersionKey /LANG=1036 "FileDescription" "Installation de ${NOM}"
VIAddVersionKey /LANG=1036 "LegalCopyright" "Licence GPL v3"

!include "MUI2.nsh"
!define MUI_ICON "${SOURCE}\programme\bocal-laser.ico"
!define MUI_UNICON "${SOURCE}\programme\bocal-laser.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Logiciel de découpe et de gravure laser du fablab Boc@l : xTool P2, xTool F1 Ultra et Robotseed (OctoPrint).$\r$\n$\r$\nRien d'autre à installer : Python est fourni. L'installation se fait pour votre compte, sans droits administrateur.$\r$\n$\r$\nFermez Boc@l Laser s'il est ouvert, puis cliquez sur Suivant."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Lancer ${NOM}"
!define MUI_FINISHPAGE_RUN_FUNCTION Lancer

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${SOURCE}\programme\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "French"

Function Lancer
  SetOutPath "$INSTDIR\programme"
  Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\programme\bocal_laser.py"'
FunctionEnd

Section "Boc@l Laser" SecPrincipale
  SectionIn RO
  ; Une version précédente est remplacée entièrement (les réglages, dans %APPDATA%\bocal-laser, sont gardés)
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\programme"

  SetOutPath "$INSTDIR"
  File /r "${SOURCE}\python"
  File /r /x "installer.ps1" "${SOURCE}\programme"
  File "${SOURCE}\LISEZ-MOI.txt"
  File "${SOURCE}\Boc@l Laser (navigateur).cmd"

  ; Raccourcis : le dossier de travail est celui du programme
  SetOutPath "$INSTDIR\programme"
  CreateShortCut "$SMPROGRAMS\${NOM}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\programme\bocal_laser.py"' "$INSTDIR\programme\bocal-laser.ico" 0 SW_SHOWNORMAL "" "Découpe et gravure laser : xTool P2, F1 Ultra et Robotseed"
  CreateShortCut "$DESKTOP\${NOM}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\programme\bocal_laser.py"' "$INSTDIR\programme\bocal-laser.ico" 0 SW_SHOWNORMAL "" "Découpe et gravure laser : xTool P2, F1 Ultra et Robotseed"
  SetOutPath "$INSTDIR"

  WriteUninstaller "$INSTDIR\Desinstaller.exe"
  WriteRegStr HKCU "${CLE_DESINSTALLATION}" "DisplayName" "${NOM}"
  WriteRegStr HKCU "${CLE_DESINSTALLATION}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLE_DESINSTALLATION}" "Publisher" "${EDITEUR}"
  WriteRegStr HKCU "${CLE_DESINSTALLATION}" "DisplayIcon" "$INSTDIR\programme\bocal-laser.ico"
  WriteRegStr HKCU "${CLE_DESINSTALLATION}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CLE_DESINSTALLATION}" "UninstallString" '"$INSTDIR\Desinstaller.exe"'
  WriteRegStr HKCU "${CLE_DESINSTALLATION}" "QuietUninstallString" '"$INSTDIR\Desinstaller.exe" /S'
  WriteRegDWORD HKCU "${CLE_DESINSTALLATION}" "NoModify" 1
  WriteRegDWORD HKCU "${CLE_DESINSTALLATION}" "NoRepair" 1
  WriteRegDWORD HKCU "${CLE_DESINSTALLATION}" "EstimatedSize" ${TAILLE_KO}
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\${NOM}.lnk"
  Delete "$DESKTOP\${NOM}.lnk"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\programme"
  Delete "$INSTDIR\LISEZ-MOI.txt"
  Delete "$INSTDIR\Boc@l Laser (navigateur).cmd"
  Delete "$INSTDIR\Desinstaller.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${CLE_DESINSTALLATION}"
SectionEnd
