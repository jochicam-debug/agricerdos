' Agricerdos con PostgreSQL en Docker (docker compose db). Docker Desktop en marcha.
' Primera vez / base vacia: antes ejecutar Preparar_Base_Docker.vbs (crea tablas).

Option Explicit
Dim sh, fso, scriptDir, cmdPath, q
q = Chr(34)
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
cmdPath = scriptDir & "\iniciar_agricerdos_docker.cmd"

If Not fso.FileExists(cmdPath) Then
  MsgBox "No encuentro iniciar_agricerdos_docker.cmd", vbCritical, "Agricerdos"
  WScript.Quit 1
End If

sh.Run "cmd.exe /k call " & q & cmdPath & q, 1, False
