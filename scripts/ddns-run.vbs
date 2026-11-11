' Y2W DDNS - launch the update script with NO console window.
' Run this from the Windows scheduled task (Y2W-DDNS) instead of powershell.exe directly,
' otherwise every 5-minute run flashes a black console window on the desktop.
' NOTE: keep this file pure ASCII.

Dim shell
Set shell = CreateObject("WScript.Shell")
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""D:\d-codehub\yu2026\agent-y2w-py\scripts\ddns-update.ps1""", 0, False
