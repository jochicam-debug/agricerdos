' Primera vez con la base en Docker: crea tablas. Luego usá Abrir_Agricerdos_Docker.vbs.

Option Explicit
Dim sh, fso, scriptDir, cmdPath, q
q = Chr(34)
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
cmdPath = scriptDir & "\preparar_base_docker.cmd"

If Not fso.FileExists(cmdPath) Then
  MsgBox "No encuentro preparar_base_docker.cmd", vbCritical, "Agricerdos"
  WScript.Quit 1
End If

sh.Run "cmd.exe /k call " & q & cmdPath & q, 1, False
