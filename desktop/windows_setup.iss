[Setup]
AppName=Nepali Calendar
AppVersion=1.5
DefaultDirName={autopf}\NepaliCalendar
DefaultGroupName=Nepali Calendar
PrivilegesRequired=lowest
OutputDir=output
OutputBaseFilename=NepaliCalendar-Setup
SetupIconFile=calendar_icon.ico

[Files]
Source: "dist\NepaliCalendar\*"; DestDir: "{app}"; Flags: recursesubdirs

[Icons]
Name: "{group}\Nepali Calendar"; Filename: "{app}\NepaliCalendar.exe"
Name: "{userstartup}\Nepali Calendar"; Filename: "{app}\NepaliCalendar.exe"; Tasks: startup

[Tasks]
Name: startup; Description: "Start when I sign in"

[Run]
Filename: "{app}\NepaliCalendar.exe"; Description: "Open Nepali Calendar"; Flags: postinstall nowait
