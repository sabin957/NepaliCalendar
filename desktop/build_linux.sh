#!/bin/bash
# Run on Ubuntu/Debian. Creates output/nepali-calendar_1.5_<arch>.deb
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
. .venv/bin/activate
pip install PyQt5 nepali-datetime pyinstaller
pyinstaller --noconfirm --windowed --name NepaliCalendar --add-data "calendar_icon.png:." --collect-data nepali_datetime NepaliCalendar.py
ARCH=$(dpkg --print-architecture)
P=pkg
rm -rf $P
mkdir -p $P/DEBIAN $P/opt $P/usr/share/applications $P/usr/share/pixmaps output
cp -r dist/NepaliCalendar $P/opt/
cp calendar_icon.png $P/usr/share/pixmaps/nepali-calendar.png
cat > $P/usr/share/applications/nepali-calendar.desktop <<D
[Desktop Entry]
Type=Application
Name=Nepali Calendar
Exec=/opt/NepaliCalendar/NepaliCalendar
Icon=nepali-calendar
Categories=Office;Calendar;
D
cat > $P/DEBIAN/control <<D
Package: nepali-calendar
Version: 1.5
Architecture: $ARCH
Maintainer: Nepali Calendar <noreply@example.com>
Depends: libxcb-xinerama0, libxkbcommon-x11-0, fonts-noto-core
Recommends: gstreamer1.0-plugins-good, gstreamer1.0-libav
Description: Nepali calendar with tithi, holidays and birthdays
D
dpkg-deb --build --root-owner-group $P output/nepali-calendar_1.5_$ARCH.deb
