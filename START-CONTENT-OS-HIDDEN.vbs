Option Explicit

Const HEALTH_URL = "http://127.0.0.1:8765/api/health"

Dim shell, fso, root, pythonw, command
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)

Function IsHealthy()
  Dim healthCommand
  healthCommand = "cmd.exe /d /c curl.exe --silent --fail --max-time 3 " & HEALTH_URL & " >nul 2>&1"
  IsHealthy = (shell.Run(healthCommand, 0, True) = 0)
End Function

If IsHealthy() Then WScript.Quit 0

pythonw = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%\hermes\hermes-agent\venv\Scripts\pythonw.exe")
If Not fso.FileExists(pythonw) Then pythonw = "pythonw.exe"

shell.CurrentDirectory = root
command = Chr(34) & pythonw & Chr(34) & " " & Chr(34) & root & "\app.py" & Chr(34) & " serve --port 8765"
shell.Run command, 0, False
