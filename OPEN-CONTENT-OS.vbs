Option Explicit

Const HEALTH_URL = "http://127.0.0.1:8765/api/health"
Const PANEL_URL = "http://127.0.0.1:8765"

Dim shell, fso, root, starter, i
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
starter = root & "\START-CONTENT-OS-HIDDEN.vbs"

Function IsHealthy()
  Dim healthCommand
  healthCommand = "cmd.exe /d /c curl.exe --silent --fail --max-time 3 " & HEALTH_URL & " >nul 2>&1"
  IsHealthy = (shell.Run(healthCommand, 0, True) = 0)
End Function

If Not IsHealthy() Then
  shell.Run Chr(34) & shell.ExpandEnvironmentStrings("%SystemRoot%\System32\wscript.exe") & Chr(34) & " //B //NoLogo " & Chr(34) & starter & Chr(34), 0, True
End If

For i = 1 To 80
  If IsHealthy() Then Exit For
  WScript.Sleep 250
Next

If Not IsHealthy() Then
  MsgBox "O Content OS não respondeu. O watchdog continuará tentando a cada 5 minutos.", 16, "Content OS"
  WScript.Quit 1
End If

shell.Run PANEL_URL, 1, False
