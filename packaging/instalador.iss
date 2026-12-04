; Inno Setup: gera o instalador ContabilSN-Setup-X.Y.Z.exe
; Instala por usuário (não pede administrador). Rodar o instalador de novo
; atualiza o programa e mantém os dados em %APPDATA%\ContabilSN.
#ifndef Versao
  #define Versao "0.1.0"
#endif

[Setup]
AppId={{8C5B7C2E-3B1F-4F0E-9E4C-5A1D2B7C9E11}
AppName=Contábil SN
AppVersion={#Versao}
AppPublisher=Contábil SN
DefaultDirName={localappdata}\Programs\ContabilSN
DefaultGroupName=Contábil SN
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ContabilSN-Setup-{#Versao}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
UninstallDisplayIcon={app}\ContabilSN.exe

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; Flags: checkedonce
Name: "iniciarcomwindows"; Description: "Iniciar com o Windows"; Flags: unchecked

[Files]
Source: "..\backend\dist\ContabilSN\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Contábil SN"; Filename: "{app}\ContabilSN.exe"
Name: "{autodesktop}\Contábil SN"; Filename: "{app}\ContabilSN.exe"; Tasks: desktopicon
Name: "{userstartup}\Contábil SN"; Filename: "{app}\ContabilSN.exe"; Tasks: iniciarcomwindows

[Run]
Filename: "{app}\ContabilSN.exe"; Description: "Abrir o Contábil SN"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/IM ContabilSN.exe /F"; Flags: runhidden; RunOnceId: "Fechar"

[Code]
// Antes de copiar os arquivos, fecha qualquer Contábil SN aberto (mesmo sem janela),
// para que a versão nova substitua a antiga e seja ela que abra no navegador.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Codigo: Integer;
begin
  if not Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM ContabilSN.exe', '', SW_HIDE, ewWaitUntilTerminated, Codigo) then
    Codigo := -1;
  Sleep(1000);
  Result := '';
end;
