; PoE2 Exalt Overlay v2.0 — NSIS Installer Hooks
; Handles seamless migration from v1.x Inno Setup installs and silent relaunch after auto-update.

!include "FileFunc.nsh"

!macro NSIS_HOOK_PREINSTALL
  ; Detect legacy v1.47.0 Inno Setup installation (per-user HKCU).
  ; User data in %APPDATA%\PoE2ExaltOverlay\ is intentionally preserved.
  ReadRegStr $0 HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F4B9A2E-5C31-4E7D-B62A-9D14E3F07A19}_is1" "UninstallString"
  ${If} $0 != ""
    DetailPrint "Removing legacy v1.x Inno Setup installation (preserving settings)..."
    ExecWait '$0 /VERYSILENT /SUPPRESSMSGBOXES /NORESTART' $1
    Sleep 500
  ${EndIf}
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ; Support silent auto-updater relaunch: /RELAUNCH=1 /PREVVER=x.y.z
  ${GetParameters} $R0
  ${GetOptions} $R0 "/RELAUNCH=" $R1
  ${If} $R1 == "1"
    ${GetOptions} $R0 "/PREVVER=" $R2
    ${If} $R2 != ""
      Exec '"$INSTDIR\PoE2-Exalt-Overlay.exe" --updated-from=$R2'
    ${Else}
      Exec '"$INSTDIR\PoE2-Exalt-Overlay.exe"'
    ${EndIf}
  ${EndIf}
!macroend
