Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
rootDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = rootDir
pyw = rootDir & "\runtime\venv\Scripts\pythonw.exe"
If fso.FileExists(pyw) Then
    WshShell.Run """" & pyw & """ -m app.desktop", 0, False
Else
    WshShell.Run """" & rootDir & "\start.bat""", 0, False
End If
