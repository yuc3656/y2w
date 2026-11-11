' Y2W certificate sync - launch the sync script with NO console window.
' Run this from the Windows scheduled task (Y2W-Cert-Sync) instead of powershell.exe directly,
' otherwise every hourly run flashes a black console window on the desktop.
' NOTE: keep this file pure ASCII.

Dim shell
Set shell = CreateObject("WScript.Shell")
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""D:\d-codehub\yu2026\agent-y2w-py\scripts\sync-cert.ps1""", 0, False
