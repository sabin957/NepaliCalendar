GET ALL THREE INSTALLERS (free, using GitHub)
1. Create a repository on github.com.
2. Unzip this kit and upload everything inside it, including the .github folder.
   If .github is hidden or skipped: Add file > Create new file, name it
   .github/workflows/build.yml and paste the contents of that file.
3. Open the Actions tab > Build installers > Run workflow.
4. When a job turns green, download its file from the bottom of the run page:
   windows-setup (.exe), linux-deb (.deb), android-apk (.apk).

BUILD ON YOUR OWN PC
Windows: install Python 3.12 and Inno Setup 6, then run desktop\build_windows.bat
Linux:   bash desktop/build_linux.sh, then sudo apt install ./desktop/output/*.deb

ANDROID DIFFERENCES
Separate touch interface. Birthdays are BS only and show when the app is open.
No music, tray icon or background notification. The APK is a debug build for
your own phone, not for the Play Store.
