; Instalador de San Esteban (Inno Setup 6: https://jrsoftware.org/isinfo.php).
; Se arma DESPUÉS de PyInstaller:
;   iscc escritorio\instalador.iss
; Resultado: dist\SanEsteban-Instalador.exe
;
; Instala el programa en "Archivos de programa". Los DATOS no van ahí: viven en
; %LOCALAPPDATA%\SanEsteban (base y registro) y Documentos\SanEsteban\copias. Por eso
; desinstalar o actualizar el programa NUNCA borra la base ni las copias.

#define Nombre "San Esteban"
#ifndef Version
  #define Version "1.0.0"
#endif

[Setup]
AppId={{6A1F3C2E-5B7D-4E8A-9C21-5E57EBA2026A}
AppName={#Nombre}
AppVersion={#Version}
AppPublisher=Lubricentro San Esteban
DefaultDirName={autopf}\SanEsteban
DefaultGroupName={#Nombre}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=SanEsteban-Instalador
SetupIconFile=recursos\sanesteban.ico
UninstallDisplayIcon={app}\SanEsteban.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
; Si el programa está abierto, el instalador pide cerrarlo antes de actualizar.
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "..\dist\SanEsteban\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#Nombre}"; Filename: "{app}\SanEsteban.exe"
Name: "{autodesktop}\{#Nombre}"; Filename: "{app}\SanEsteban.exe"; Tasks: escritorio

[Run]
Filename: "{app}\SanEsteban.exe"; Description: "Abrir {#Nombre}"; Flags: nowait postinstall skipifsilent
