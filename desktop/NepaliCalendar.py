import sys
import os
import json
import sqlite3
from functools import lru_cache
from datetime import datetime, date, timedelta, timezone


from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QSystemTrayIcon, QMenu, QAction,
    QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLayout,
    QDialog, QLineEdit, QComboBox, QSpinBox, QListWidget, QListWidgetItem,
    QFileDialog, QMessageBox, QFormLayout, QDialogButtonBox, QSizePolicy
)
from PyQt5.QtGui import QIcon, QFont
from PyQt5.QtCore import Qt, QTimer, QEvent, QUrl
import nepali_datetime

# Qt Multimedia is used to play the birthday music selected by the user.
# If it is unavailable, the app still runs; music playback is simply disabled.
try:
    from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent, QMediaPlaylist
    HAS_AUDIO = True
except Exception:
    HAS_AUDIO = False
    QMediaPlayer = None
    QMediaContent = None
    QMediaPlaylist = None

# Nepal has no daylight saving, so a fixed offset works on every OS.
NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))

BS_MONTHS = [
    "Baishakh", "Jestha", "Ashadh", "Shrawan",
    "Bhadra", "Ashwin", "Kartik", "Mangsir",
    "Poush", "Magh", "Falgun", "Chaitra"
]
BS_MONTHS_NP = [
    "बैशाख", "जेठ", "असार", "श्रावण",
    "भाद्र", "आश्विन", "कार्तिक", "मंसिर",
    "पौष", "माघ", "फाल्गुन", "चैत्र"
]
# Python weekday(): Monday = 0
# Monday is column zero. Saturday and Sunday are weekly holidays.
WEEKDAYS_NP = ["सोमबार", "मंगलबार", "बुधबार", "बिहीबार", "शुक्रबार", "शनिबार", "आइतबार"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKLY_HOLIDAY_WEEKDAYS = {5, 6}  # Saturday and Sunday; Monday=0 ... Sunday=6


def np_digits(n):
    return str(n).translate(str.maketrans("0123456789", "०१२३४५६७८९"))


def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def data_dir():
    base = os.environ.get("APPDATA") if os.name == "nt" else os.path.expanduser("~/.config")
    path = os.path.join(base or os.path.expanduser("~"), "NepaliCalendar")
    os.makedirs(path, exist_ok=True)
    return path


SETTINGS_FILE = os.path.join(data_dir(), "settings.json")
DB_FILE = os.path.join(data_dir(), "calendar_events.db")


def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        default = {"launch_mode": "tray"}
        with open(SETTINGS_FILE, "w") as f:
            json.dump(default, f, indent=4)
        return default
    try:
        with open(SETTINGS_FILE, "r") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"launch_mode": "tray"}


def setup_database():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, event TEXT, date TEXT
        )
    """)
    # A birthday repeats every year. We store month/day, calendar type and music path.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS birthdays (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name TEXT NOT NULL,
            calendar_type TEXT NOT NULL,
            birth_month INTEGER NOT NULL,
            birth_day INTEGER NOT NULL,
            music_path TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1
        )
    """)
    # Prevent the same birthday music from starting repeatedly during one day.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS birthday_play_log (
            birthday_id INTEGER NOT NULL,
            played_on TEXT NOT NULL,
            PRIMARY KEY (birthday_id, played_on)
        )
    """)
    conn.commit()
    conn.close()


def now_np():
    return datetime.now(NEPAL_TZ) if NEPAL_TZ else datetime.now()


def bs_days_in_month(y, m):
    for d in (32, 31, 30, 29, 28):
        try:
            nepali_datetime.date(y, m, d)
            return d
        except ValueError:
            continue
    return 30


# =====================================================
#  Tithi calculation (approximate astronomical reference)
# =====================================================
# A tithi is one 12-degree step in the Moon-Sun angular separation.
# This lightweight calculation is intended as a calendar reference, not
# as an official religious Panchanga. Official observance can differ.
TITHI_EN = ["Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami",
            "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
            "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi", "Purnima"]
TITHI_NP = ["प्रतिपदा", "द्वितीया", "तृतीया", "चतुर्थी", "पञ्चमी",
            "षष्ठी", "सप्तमी", "अष्टमी", "नवमी", "दशमी",
            "एकादशी", "द्वादशी", "त्रयोदशी", "चतुर्दशी", "पूर्णिमा"]


def _norm_angle(value):
    return value % 360.0


def _sun_moon_elongation(julian_day):
    """Return approximate Moon longitude minus Sun longitude, in degrees."""
    t = (julian_day - 2451545.0) / 36525.0
    sun_mean = _norm_angle(280.46646 + 36000.76983*t + 0.0003032*t*t)
    sun_anomaly = _norm_angle(357.52911 + 35999.05029*t - 0.0001537*t*t)
    import math
    rad = math.radians
    sun_correction = ((1.914602 - 0.004817*t - 0.000014*t*t) * math.sin(rad(sun_anomaly))
                      + (0.019993 - 0.000101*t) * math.sin(rad(2*sun_anomaly))
                      + 0.000289 * math.sin(rad(3*sun_anomaly)))
    sun_longitude = _norm_angle(sun_mean + sun_correction)

    moon_mean = _norm_angle(218.3164477 + 481267.88123421*t - 0.0015786*t*t)
    elongation = rad(_norm_angle(297.8501921 + 445267.1114034*t - 0.0018819*t*t))
    sun_anomaly_r = rad(_norm_angle(357.5291092 + 35999.0502909*t - 0.0001536*t*t))
    moon_anomaly = rad(_norm_angle(134.9633964 + 477198.8675055*t + 0.0087414*t*t))
    latitude_arg = rad(_norm_angle(93.2720950 + 483202.0175233*t - 0.0036539*t*t))
    moon_longitude = (moon_mean
        + 6.289*math.sin(moon_anomaly)
        + 1.274*math.sin(2*elongation-moon_anomaly)
        + 0.658*math.sin(2*elongation)
        + 0.214*math.sin(2*moon_anomaly)
        - 0.186*math.sin(sun_anomaly_r)
        - 0.114*math.sin(2*latitude_arg)
        + 0.059*math.sin(2*elongation-2*moon_anomaly)
        + 0.057*math.sin(2*elongation-sun_anomaly_r-moon_anomaly)
        + 0.053*math.sin(2*elongation+moon_anomaly)
        + 0.046*math.sin(2*elongation-sun_anomaly_r))
    return _norm_angle(moon_longitude - sun_longitude)


def _julian_day(utc_datetime):
    return utc_datetime.timestamp() / 86400.0 + 2440587.5


def _approx_kathmandu_sunrise(local_day):
    """Approximate Kathmandu sunrise using a compact NOAA sunrise equation."""
    import math
    day_number = local_day.timetuple().tm_yday
    longitude = 85.3240
    latitude = 27.7172
    lng_hour = longitude / 15.0
    t = day_number + ((6.0 - lng_hour) / 24.0)
    mean_anomaly = 0.9856*t - 3.289
    true_longitude = _norm_angle(mean_anomaly + 1.916*math.sin(math.radians(mean_anomaly))
                                 + 0.020*math.sin(math.radians(2*mean_anomaly)) + 282.634)
    right_ascension = _norm_angle(math.degrees(math.atan(0.91764*math.tan(math.radians(true_longitude)))))
    right_ascension += (math.floor(true_longitude/90)*90 - math.floor(right_ascension/90)*90)
    right_ascension /= 15.0
    sin_declination = 0.39782*math.sin(math.radians(true_longitude))
    cos_declination = math.cos(math.asin(sin_declination))
    cos_hour_angle = ((math.cos(math.radians(90.833)) - sin_declination*math.sin(math.radians(latitude))) /
                      (cos_declination*math.cos(math.radians(latitude))))
    cos_hour_angle = max(-1.0, min(1.0, cos_hour_angle))
    hour_angle = (360.0 - math.degrees(math.acos(cos_hour_angle))) / 15.0
    local_mean_time = hour_angle + right_ascension - 0.06571*t - 6.622
    utc_hours = (local_mean_time - lng_hour) % 24.0
    if utc_hours > 12:  # sunrise before 05:45 NPT falls on the previous UTC day
        utc_hours -= 24
    utc_midnight = datetime(local_day.year, local_day.month, local_day.day, tzinfo=timezone.utc)
    return utc_midnight + timedelta(hours=utc_hours)


@lru_cache(maxsize=500)
def tithi_for_day(local_day):
    """Tithi at approximate Kathmandu sunrise and estimated tithi end time."""
    sunrise_utc = _approx_kathmandu_sunrise(local_day)
    jd = _julian_day(sunrise_utc)
    elongation = _sun_moon_elongation(jd)
    index = int(elongation // 12) % 30
    # Find the next 12-degree tithi boundary by stepping and binary searching.
    next_boundary = ((index + 1) * 12.0) % 360.0
    low = sunrise_utc
    high = sunrise_utc + timedelta(hours=30)
    for _ in range(900):
        probe = low + timedelta(minutes=2)
        if probe >= high:
            break
        probe_angle = _sun_moon_elongation(_julian_day(probe))
        probe_index = int(probe_angle // 12) % 30
        if probe_index != index:
            high = probe
            break
        low = probe
    # Refine crossing to about one minute.
    left, right = low, high
    for _ in range(12):
        middle = left + (right-left)/2
        if int(_sun_moon_elongation(_julian_day(middle)) // 12) % 30 == index:
            left = middle
        else:
            right = middle
    end_local = right.astimezone(NEPAL_TZ).strftime("%H:%M") if NEPAL_TZ else (right + timedelta(hours=5, minutes=45)).strftime("%H:%M")
    paksha = "Shukla" if index < 15 else "Krishna"
    paksha_np = "शुक्ल" if index < 15 else "कृष्ण"
    name_index = index % 15
    if index == 14:
        en_name, np_name = "Purnima", "पूर्णिमा"
    elif index == 29:
        en_name, np_name = "Amavasya", "औंसी"
    else:
        en_name, np_name = TITHI_EN[name_index], TITHI_NP[name_index]
    return f"{paksha} {en_name}", f"{paksha_np} {np_name}", end_local


# 2083 BS public holidays from the Ministry of Home Affairs notice.
# Some entries are restricted to a region or community; the note is shown in tooltips.
HOLIDAYS_2083 = {
    (1, 1): ("Nepali New Year", "नेपाली नयाँ वर्ष", "National"),
    (1, 18): ("Labour Day / Buddha Jayanti / Ubhauli", "मजदुर दिवस / बुद्ध जयन्ती / उभौली", "National"),
    (2, 15): ("Republic Day", "गणतन्त्र दिवस", "National"),
    (5, 12): ("Rakshya Bandhan", "रक्षा बन्धन", "National"),
    (5, 13): ("Gai Jatra", "गाईजात्रा", "Kathmandu Valley and Newar community"),
    (5, 19): ("Krishna Janmashtami / Gaura", "कृष्ण जन्माष्टमी / गौरा पर्व", "National"),
    (5, 29): ("Haritalika Teej", "हरितालिका तीज", "Women observing the festival"),
    (6, 3): ("Constitution Day", "संविधान दिवस", "National"),
    (6, 9): ("Indra Jatra", "इन्द्रजात्रा", "Kathmandu Valley"),
    (6, 18): ("Jitiya Parwa", "जितिया पर्व", "Women observing the festival"),
    (6, 25): ("Ghatasthapana", "घटस्थापना", "National"),
    (6, 31): ("Dashain holiday", "दशैं बिदा", "National"),
    (7, 1): ("Dashain holiday", "दशैं बिदा", "National"),
    (7, 2): ("Dashain holiday", "दशैं बिदा", "National"),
    (7, 3): ("Dashain holiday", "दशैं बिदा", "National"),
    (7, 4): ("Dashain holiday", "दशैं बिदा", "National"),
    (7, 5): ("Dashain holiday", "दशैं बिदा", "National"),
    (7, 6): ("Dashain holiday", "दशैं बिदा", "National"),
    (7, 22): ("Tihar holiday", "तिहार बिदा", "National"),
    (7, 23): ("Tihar holiday", "तिहार बिदा", "National"),
    (7, 24): ("Tihar holiday", "तिहार बिदा", "National"),
    (7, 25): ("Tihar / Falgunand Jayanti", "तिहार / फाल्गुनन्द जयन्ती", "National / Kirat community"),
    (7, 26): ("Tihar holiday", "तिहार बिदा", "National"),
    (7, 29): ("Chhath Parwa", "छठ पर्व", "National"),
    (8, 17): ("International Day of Persons with Disabilities", "अपाङ्गता भएका व्यक्तिहरूको अन्तर्राष्ट्रिय दिवस", "Eligible employees"),
    (9, 9): ("Dhanya Purnima / Udhauli / Yomari Punhi", "धान्य पूर्णिमा / उधौली / योमरी पुन्हि", "National"),
    (9, 10): ("Christmas Day", "क्रिसमस", "National"),
    (9, 15): ("Tamu Lhosar", "तमु ल्होसार", "National"),
    (9, 27): ("Prithvi Jayanti", "पृथ्वी जयन्ती", "National"),
    (10, 1): ("Maghe Sankranti / Maghi", "माघे सङ्क्रान्ति / माघी", "National"),
    (10, 16): ("Martyrs' Day", "शहीद दिवस", "National"),
    (10, 24): ("Sonam Lhosar", "सोनाम ल्होसार", "National"),
    (10, 28): ("Basanta Panchami", "वसन्त पञ्चमी", "Educational institutions"),
    (11, 7): ("National Democracy Day", "राष्ट्रिय प्रजातन्त्र दिवस", "National"),
    (11, 22): ("Maha Shivaratri", "महाशिवरात्रि", "National"),
    (11, 24): ("International Women's Day", "अन्तर्राष्ट्रिय महिला दिवस", "Eligible employees"),
    (11, 25): ("Gyalpo Lhosar", "ग्याल्पो ल्होसार", "National"),
    (12, 7): ("Fagu Purnima / Holi", "फागु पूर्णिमा / होली", "Himalayan and Hilly districts"),
    (12, 8): ("Terai Holi", "तराई होली", "Terai districts"),
    (12, 23): ("Ghode Jatra", "घोडेजात्रा", "Kathmandu Valley"),
}


def holiday_for_bs(bs_date):
    """Return the holiday label for a BS date, if one is listed."""
    item = HOLIDAYS_2083.get((bs_date.month, bs_date.day)) if bs_date.year == 2083 else None
    return item


# =====================================================
#  Small popup: today's date and day (single click)
# =====================================================
class TodayPopup(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setMinimumWidth(300)
        self.setStyleSheet("QWidget { background-color: #202020; color: white; }")

        lay = QVBoxLayout(self)
        lay.setSizeConstraint(QLayout.SetFixedSize)
        self.np_date = QLabel();  self.np_date.setFont(QFont("Segoe UI", 18, QFont.Bold))
        self.np_day = QLabel();   self.np_day.setFont(QFont("Segoe UI", 13))
        self.bs_line = QLabel();  self.bs_line.setFont(QFont("Segoe UI", 11))
        self.ad_date = QLabel();  self.ad_date.setFont(QFont("Segoe UI", 12, QFont.Bold))
        self.ad_day = QLabel();   self.ad_day.setFont(QFont("Segoe UI", 11))
        self.tithi_line = QLabel(); self.tithi_line.setFont(QFont("Nirmala UI", 10))
        self.holiday_line = QLabel(); self.holiday_line.setFont(QFont("Nirmala UI", 10, QFont.Bold))
        self.bs_line.setStyleSheet("color: #bbbbbb;")
        self.ad_day.setStyleSheet("color: #bbbbbb;")
        for w in (self.np_date, self.np_day, self.bs_line, self.ad_date, self.ad_day, self.tithi_line, self.holiday_line):
            lay.addWidget(w)

    def refresh(self):
        now = now_np()
        bs = nepali_datetime.date.from_datetime_date(now.date())
        wd = now.weekday()
        self.np_date.setText(f"{np_digits(bs.year)} {BS_MONTHS_NP[bs.month - 1]} {np_digits(bs.day)}")
        self.np_day.setText(WEEKDAYS_NP[wd])
        self.bs_line.setText(f"{bs.year} {BS_MONTHS[bs.month - 1]} {bs.day}")
        self.ad_date.setText(now.strftime("%B %d, %Y"))
        self.ad_day.setText(now.strftime("%A"))
        en_tithi, np_tithi, end_time = tithi_for_day(now.date())
        self.tithi_line.setText(f"तिथि: {np_tithi}  |  Tithi: {en_tithi}  (ends ~{end_time})")
        holiday = holiday_for_bs(bs)
        weekly_off = now.weekday() in WEEKLY_HOLIDAY_WEEKDAYS
        if holiday:
            self.holiday_line.setText(f"बिदा: {holiday[1]}  |  {holiday[0]}")
        elif weekly_off:
            self.holiday_line.setText("साप्ताहिक बिदा / Weekly holiday")
        else:
            self.holiday_line.setText("")

    def show_popup(self):
        self.refresh()
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 10, screen.bottom() - self.height() - 10)
        self.show()
        self.raise_()
        self.activateWindow()

    def event(self, e):
        if e.type() == QEvent.WindowDeactivate:   # click elsewhere -> hide
            self.hide()
        return super().event(e)


# =====================================================
#  Full calendar window (double click)
# =====================================================
class CalendarApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Nepali Calendar v1.5")
        self.setWindowIcon(QIcon(resource_path("calendar_icon.png")))
        # Use the native Windows title bar. Qt/Windows draws the minimize,
        # maximize/restore and close buttons; do not use FramelessWindowHint.
        self.setWindowFlags(Qt.Window | Qt.WindowSystemMenuHint |
                            Qt.WindowMinimizeButtonHint |
                            Qt.WindowMaximizeButtonHint |
                            Qt.WindowCloseButtonHint)
        
        self.setStyleSheet("""
            QWidget { background-color: #202020; color: white; }
            QPushButton { background: transparent; border: none; font-size: 16px; padding: 4px 10px; }
            QPushButton:hover { background: #3a3a3a; }
        """)

        today = nepali_datetime.date.from_datetime_date(now_np().date())
        self.view_year, self.view_month = today.year, today.month

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(6)
        # Keep the window resizable so Qt layouts can adapt when maximized.
        self.setMinimumSize(680, 600)

        # Header (time + dates)
        self.time_label = QLabel(); self.time_label.setFont(QFont("Segoe UI", 26))
        self.bs_label = QLabel();   self.bs_label.setFont(QFont("Segoe UI", 12, QFont.Bold))
        self.ad_label = QLabel();   self.ad_label.setFont(QFont("Segoe UI", 10))
        self.ad_label.setStyleSheet("color: #bbbbbb;")
        self.tithi_label = QLabel(); self.tithi_label.setFont(QFont("Nirmala UI", 10))
        self.holiday_label = QLabel(); self.holiday_label.setFont(QFont("Nirmala UI", 10, QFont.Bold))
        root.addWidget(self.time_label)
        root.addWidget(self.bs_label)
        root.addWidget(self.ad_label)
        root.addWidget(self.tithi_label)
        root.addWidget(self.holiday_label)

        # Month navigation
        nav = QHBoxLayout()
        self.month_label = QLabel(); self.month_label.setFont(QFont("Segoe UI", 11, QFont.Bold))
        prev_btn, next_btn = QPushButton("▲"), QPushButton("▼")
        prev_btn.clicked.connect(lambda: self.change_month(-1))
        next_btn.clicked.connect(lambda: self.change_month(1))
        nav.addWidget(self.month_label, 1)
        prev_btn.setToolTip("Previous month")
        next_btn.setToolTip("Next month")
        nav.addWidget(prev_btn); nav.addWidget(next_btn)
        birthday_btn = QPushButton("🎂 Birthdays")
        birthday_btn.clicked.connect(self.open_birthday_manager)
        nav.addWidget(birthday_btn)
        root.addLayout(nav)

        # Grid
        self.grid = QGridLayout()
        self.grid.setSpacing(4)
        self.grid.setContentsMargins(4, 4, 4, 4)
        for column in range(7):
            self.grid.setColumnStretch(column, 1)
        for grid_row in range(1, 7):
            self.grid.setRowStretch(grid_row, 1)
        root.addLayout(self.grid, 1)

        # Small popup for single click
        self.popup = TodayPopup()

        # Single-click delay timer (waits to see if a double click follows)
        self.click_timer = QTimer(self)
        self.click_timer.setSingleShot(True)
        self.click_timer.timeout.connect(self.popup.show_popup)

        # Tray
        self.tray = QSystemTrayIcon(QIcon(resource_path("calendar_icon.png")), self)
        self.tray.setToolTip("Nepali Calendar")
        menu = self.menu = QMenu()  # keep a reference, or the menu is lost
        today_act = QAction("Show Today", self)
        show_act = QAction("Open Full Calendar", self)
        exit_act = QAction("Exit", self)
        today_act.triggered.connect(self.popup.show_popup)
        show_act.triggered.connect(self.show_and_raise)
        exit_act.triggered.connect(QApplication.instance().quit)
        menu.addAction(today_act)
        menu.addAction(show_act)
        menu.addAction(exit_act)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_tray_click)
        self.tray.show()

        # Birthday music player. It uses the music file selected by the user.
        self.player = QMediaPlayer(self) if HAS_AUDIO else None
        self.last_birthday_check = None

        # Clock timer (main thread, safe for Qt)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_header)
        self.timer.start(1000)

        self.update_header()
        self.build_grid()

    # ---------- tray clicks ----------
    def on_tray_click(self, reason):
        if reason == QSystemTrayIcon.Trigger:            # single click
            if self.popup.isVisible():
                self.popup.hide()
            else:
                self.click_timer.start(QApplication.doubleClickInterval())
        elif reason == QSystemTrayIcon.DoubleClick:      # double click
            self.click_timer.stop()
            self.popup.hide()
            self.show_and_raise()

    # ---------- header ----------
    def update_header(self):
        now = now_np()
        bs = nepali_datetime.date.from_datetime_date(now.date())
        self.time_label.setText(now.strftime("%I:%M:%S %p"))
        self.bs_label.setText(f"{bs.year} {BS_MONTHS[bs.month - 1]} {bs.day}, {now.strftime('%A')}")
        self.ad_label.setText(now.strftime("%A, %B %d, %Y"))
        en_tithi, np_tithi, end_time = tithi_for_day(now.date())
        self.tithi_label.setText(f"तिथि: {np_tithi} ({en_tithi})  |  समाप्ति ~ {end_time}")
        holiday = holiday_for_bs(bs)
        if holiday:
            self.holiday_label.setText(f"बिदा: {holiday[1]}  |  {holiday[0]} — {holiday[2]}")
            self.holiday_label.setStyleSheet("color: #ff8b8b;")
        elif now.weekday() in WEEKLY_HOLIDAY_WEEKDAYS:
            self.holiday_label.setText("साप्ताहिक बिदा / Weekly holiday")
            self.holiday_label.setStyleSheet("color: #ff8b8b;")
        else:
            self.holiday_label.setText("")
        self.check_birthdays(now, bs)

    def resizeEvent(self, event):
        """Keep date numbers legible at normal and maximized window sizes."""
        super().resizeEvent(event)
        # Scale gently with width; avoid oversized text on wide displays.
        scale = max(0.90, min(1.65, self.width() / 760.0))
        self.time_label.setFont(QFont("Segoe UI", max(22, int(28 * scale))))
        self.bs_label.setFont(QFont("Segoe UI", max(12, int(13 * scale)), QFont.Bold))
        self.ad_label.setFont(QFont("Segoe UI", max(10, int(11 * scale))))
        self.tithi_label.setFont(QFont("Nirmala UI", max(11, int(12 * scale))))
        self.holiday_label.setFont(QFont("Nirmala UI", max(10, int(11 * scale)), QFont.Bold))

        role_fonts = {
            "weekday": ("Nirmala UI", 10, QFont.Bold),
            "bsday": ("Segoe UI", 17, QFont.Bold),
            "adday": ("Segoe UI", 10, QFont.Normal),
            "tithi": ("Nirmala UI", 10, QFont.Normal),
            "holiday": ("Nirmala UI", 9, QFont.Bold),
        }
        for label in self.findChildren(QLabel):
            role = label.property("calendarRole")
            if role in role_fonts:
                family, base_size, weight = role_fonts[role]
                label.setFont(QFont(family, max(8, int(base_size * scale)), weight))

    # ---------- month grid ----------
    def change_month(self, delta):
        m = self.view_month + delta
        y = self.view_year
        if m > 12: m, y = 1, y + 1
        if m < 1:  m, y = 12, y - 1
        self.view_year, self.view_month = y, m
        self.build_grid()

    def build_grid(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w: w.deleteLater()

        y, m = self.view_year, self.view_month
        self.month_label.setText(f"{BS_MONTHS[m - 1]} {y}")

        for col, name in enumerate(WEEKDAYS):
            lbl = QLabel(name); lbl.setAlignment(Qt.AlignCenter)
            lbl.setProperty("calendarRole", "weekday")
            lbl.setFont(QFont("Nirmala UI", 9, QFont.Bold))
            if col in WEEKLY_HOLIDAY_WEEKDAYS:
                lbl.setStyleSheet("color: #ff7777; font-weight: bold;")
            else:
                lbl.setStyleSheet("color: #aaaaaa;")
            self.grid.addWidget(lbl, 0, col)

        first = nepali_datetime.date(y, m, 1)
        start_col = first.to_datetime_date().weekday()  # Monday = 0
        ndays = bs_days_in_month(y, m)
        today = nepali_datetime.date.from_datetime_date(now_np().date())

        # Stretch only the week rows actually used by this month. This avoids
        # wasting a full blank row in months that occupy only five weeks.
        week_count = (start_col + ndays + 6) // 7
        for grid_row in range(1, 7):
            self.grid.setRowStretch(grid_row, 1 if grid_row <= week_count else 0)

        row, col = 1, start_col
        for d in range(1, ndays + 1):
            ad = nepali_datetime.date(y, m, d).to_datetime_date()
            is_today = (y, m, d) == (today.year, today.month, today.day)
            cell = QWidget()
            cell.setAttribute(Qt.WA_StyledBackground, True)
            cell.setMinimumSize(58, 82)
            cell.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            v = QVBoxLayout(cell)
            v.setContentsMargins(3, 5, 3, 5)
            v.setSpacing(3)
            
            big = QLabel(str(d))
            big.setProperty("calendarRole", "bsday")
            big.setFont(QFont("Segoe UI", 17, QFont.Bold))
            big.setAlignment(Qt.AlignCenter)
            small = QLabel(str(ad.day))
            small.setProperty("calendarRole", "adday")
            small.setFont(QFont("Segoe UI", 10))
            small.setAlignment(Qt.AlignCenter)
            
            is_weekly_holiday = col in WEEKLY_HOLIDAY_WEEKDAYS
            holiday = holiday_for_bs(nepali_datetime.date(y, m, d))
            en_tithi, np_tithi, end_time = tithi_for_day(ad)
            tithi_lbl = QLabel(np_tithi)
            tithi_lbl.setProperty("calendarRole", "tithi")
            tithi_lbl.setFont(QFont("Nirmala UI", 10))
            tithi_lbl.setWordWrap(True)
            tithi_lbl.setAlignment(Qt.AlignCenter)
            tithi_lbl.setStyleSheet("background: transparent; color: #e7c46a;")
            big_color = "#ff7777" if (is_weekly_holiday or holiday) and not is_today else "white"
            big.setStyleSheet(f"background: transparent; color: {big_color};")
            small.setStyleSheet("background: transparent; color: #999999;")
            v.addWidget(big)
            v.addWidget(small)
            v.addWidget(tithi_lbl)

            if holiday:
                holiday_lbl = QLabel(holiday[1])
                holiday_lbl.setProperty("calendarRole", "holiday")
                holiday_lbl.setFont(QFont("Nirmala UI", 9, QFont.Bold))
                holiday_lbl.setAlignment(Qt.AlignCenter)
                holiday_lbl.setStyleSheet("background: transparent; color: #ff9999;")
                holiday_lbl.setWordWrap(True)
                v.addWidget(holiday_lbl)
                cell.setToolTip(f"{holiday[0]}\n{holiday[2]}\n{np_tithi} / {en_tithi} (ends about {end_time})")
            else:
                weekend_note = "\nWeekly holiday" if is_weekly_holiday else ""
                cell.setToolTip(f"{np_tithi} / {en_tithi} (ends about {end_time}){weekend_note}")

            if is_today:
                cell.setStyleSheet("background:#0078d4; border-radius:8px;")
            elif holiday:
                cell.setStyleSheet("background:#552b2b; border-radius:8px;")
            elif is_weekly_holiday:
                cell.setStyleSheet("background:#3b2929; border-radius:8px;")
            self.grid.addWidget(cell, row, col)
            col += 1
            if col == 7:
                col, row = 0, row + 1

    # ---------- birthday manager ----------
    def open_birthday_manager(self):
        dialog = BirthdayManager(self)
        dialog.exec_()

    def check_birthdays(self, now, bs_date):
        """Play each saved birthday's selected music once on its matching date."""
        today_key = now.date().isoformat()
        if self.last_birthday_check == today_key:
            return
        self.last_birthday_check = today_key
        conn = sqlite3.connect(DB_FILE)
        rows = conn.execute("""SELECT id, person_name, calendar_type, birth_month,
                              birth_day, music_path FROM birthdays WHERE enabled=1""").fetchall()
        music_files = []
        birthday_names = []
        for birthday_id, name, cal_type, month, day, music_path in rows:
            matches = (cal_type == "BS" and bs_date.month == month and bs_date.day == day)
            matches = matches or (cal_type == "AD" and now.month == month and now.day == day)
            if not matches:
                continue
            already_played = conn.execute(
                "SELECT 1 FROM birthday_play_log WHERE birthday_id=? AND played_on=?",
                (birthday_id, today_key)).fetchone()
            if already_played:
                continue
            birthday_names.append(name)
            if self.player and os.path.isfile(music_path):
                music_files.append(music_path)
            conn.execute("INSERT OR IGNORE INTO birthday_play_log VALUES (?, ?)", (birthday_id, today_key))
        conn.commit()
        conn.close()

        if birthday_names:
            names = ", ".join(birthday_names)
            self.tray.showMessage("Birthday reminder", f"Today is {names}'s birthday!", QSystemTrayIcon.Information, 10000)
        if self.player and music_files:
            self.player.stop()
            if QMediaPlaylist:
                playlist = QMediaPlaylist(self)
                for path in music_files:
                    playlist.addMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(path))))
                self.player.setPlaylist(playlist)
                self.player.play()
            else:
                self.player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(music_files[0]))))
                self.player.play()

    # ---------- show full calendar ----------
    def show_and_raise(self):
        today = nepali_datetime.date.from_datetime_date(now_np().date())
        self.view_year, self.view_month = today.year, today.month
        self.build_grid()
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - self.width() // 2,
                  screen.center().y() - self.height() // 2)
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()      # close button hides to tray
            self.hide()
        else:
            QApplication.instance().quit()


class BirthdayManager(QDialog):
    """Simple birthday editor. Birthday dates repeat every year."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Birthday Manager / जन्मदिन व्यवस्थापन")
        self.setMinimumWidth(520)
        self.setStyleSheet("QDialog { background:#202020; color:white; } QLabel { color:white; }")
        self.selected_id = None
        self.music_path = ""

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.calendar_combo = QComboBox(); self.calendar_combo.addItems(["BS", "AD"])
        self.month_spin = QSpinBox(); self.month_spin.setRange(1, 12)
        self.day_spin = QSpinBox(); self.day_spin.setRange(1, 32)
        date_row = QHBoxLayout(); date_row.addWidget(self.month_spin); date_row.addWidget(self.day_spin)
        date_widget = QWidget(); date_widget.setLayout(date_row)
        self.music_label = QLabel("No music selected")
        choose_music = QPushButton("Choose music file")
        choose_music.clicked.connect(self.choose_music)
        preview_music = QPushButton("Preview")
        preview_music.clicked.connect(self.preview_music)
        stop_music = QPushButton("Stop")
        stop_music.clicked.connect(self.stop_music)
        music_row = QHBoxLayout(); music_row.addWidget(self.music_label, 1)
        music_row.addWidget(choose_music); music_row.addWidget(preview_music); music_row.addWidget(stop_music)
        music_widget = QWidget(); music_widget.setLayout(music_row)
        self.enabled_combo = QComboBox(); self.enabled_combo.addItems(["Enabled", "Disabled"])
        form.addRow("Person's name:", self.name_edit)
        form.addRow("Calendar:", self.calendar_combo)
        form.addRow("Birthday month / day:", date_widget)
        form.addRow("Birthday music:", music_widget)
        form.addRow("Reminder:", self.enabled_combo)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.save_btn = QPushButton("Save birthday")
        self.save_btn.clicked.connect(self.save_birthday)
        self.new_btn = QPushButton("Clear form")
        self.new_btn.clicked.connect(self.clear_form)
        self.delete_btn = QPushButton("Delete selected")
        self.delete_btn.clicked.connect(self.delete_selected)
        buttons.addWidget(self.save_btn); buttons.addWidget(self.new_btn); buttons.addWidget(self.delete_btn)
        layout.addLayout(buttons)

        self.list_widget = QListWidget()
        self.list_widget.itemClicked.connect(self.load_selected)
        layout.addWidget(QLabel("Saved birthdays:"))
        layout.addWidget(self.list_widget)
        note = QLabel("Choose BS month/day for a Bikram Sambat birthday, or AD month/day for a Gregorian birthday. The reminder repeats every year.")
        note.setWordWrap(True); note.setStyleSheet("color:#bbbbbb;")
        layout.addWidget(note)
        self.refresh_list()

    def choose_music(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose birthday music", "", "Audio files (*.mp3 *.wav *.m4a *.aac *.ogg);;All files (*.*)")
        if path:
            self.music_path = path
            self.music_label.setText(os.path.basename(path))
            self.music_label.setToolTip(path)

    def preview_music(self):
        if not self.music_path or not os.path.isfile(self.music_path):
            QMessageBox.information(self, "Choose music", "Choose a music file first.")
            return
        player = getattr(self.parent(), "player", None)
        if not player:
            QMessageBox.warning(self, "Audio unavailable", "This build does not have Qt audio playback available.")
            return
        player.stop()
        player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(self.music_path))))
        player.play()

    def stop_music(self):
        player = getattr(self.parent(), "player", None)
        if player:
            player.stop()

    def refresh_list(self):
        self.list_widget.clear()
        conn = sqlite3.connect(DB_FILE)
        rows = conn.execute("SELECT id, person_name, calendar_type, birth_month, birth_day, enabled FROM birthdays ORDER BY person_name").fetchall()
        conn.close()
        for row in rows:
            birthday_id, name, cal_type, month, day, enabled = row
            status = "Enabled" if enabled else "Disabled"
            self.list_widget.addItem(QListWidgetItem(f"{name} — {cal_type} {month:02d}/{day:02d} — {status}"))
            self.list_widget.item(self.list_widget.count()-1).setData(Qt.UserRole, birthday_id)

    def load_selected(self, item):
        birthday_id = item.data(Qt.UserRole)
        conn = sqlite3.connect(DB_FILE)
        row = conn.execute("SELECT id, person_name, calendar_type, birth_month, birth_day, music_path, enabled FROM birthdays WHERE id=?", (birthday_id,)).fetchone()
        conn.close()
        if not row: return
        self.selected_id, name, cal_type, month, day, self.music_path, enabled = row
        self.name_edit.setText(name)
        self.calendar_combo.setCurrentText(cal_type)
        self.month_spin.setValue(month); self.day_spin.setValue(day)
        self.music_label.setText(os.path.basename(self.music_path) if self.music_path else "No music selected")
        self.enabled_combo.setCurrentIndex(0 if enabled else 1)
        self.save_btn.setText("Update birthday")

    def save_birthday(self):
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Please enter the person's name.")
            return
        month, day = self.month_spin.value(), self.day_spin.value()
        if self.calendar_combo.currentText() == "BS":
            # Check that this month/day exists in the currently installed BS date library.
            try:
                nepali_datetime.date(2083, month, day)
            except ValueError:
                QMessageBox.warning(self, "Invalid date", "That day does not exist in this BS month.")
                return
        else:
            try:
                date(2024, month, day)
            except ValueError:
                QMessageBox.warning(self, "Invalid date", "Please enter a valid AD month/day.")
                return
        if not self.music_path or not os.path.isfile(self.music_path):
            QMessageBox.warning(self, "Music not selected", "Please choose a music file for this birthday.")
            return
        enabled = 1 if self.enabled_combo.currentIndex() == 0 else 0
        conn = sqlite3.connect(DB_FILE)
        values = (name, self.calendar_combo.currentText(), month, day, self.music_path, enabled)
        if self.selected_id:
            conn.execute("UPDATE birthdays SET person_name=?, calendar_type=?, birth_month=?, birth_day=?, music_path=?, enabled=? WHERE id=?", values + (self.selected_id,))
        else:
            conn.execute("INSERT INTO birthdays (person_name, calendar_type, birth_month, birth_day, music_path, enabled) VALUES (?, ?, ?, ?, ?, ?)", values)
        conn.commit(); conn.close()
        self.clear_form(); self.refresh_list()
        # If a birthday was added for today while the app is already open,
        # allow the main window to check today's reminders again.
        if self.parent() is not None:
            self.parent().last_birthday_check = None
        QMessageBox.information(self, "Saved", "Birthday reminder has been saved.")

    def delete_selected(self):
        if not self.selected_id:
            QMessageBox.information(self, "Select birthday", "Select a birthday from the list first.")
            return
        answer = QMessageBox.question(self, "Delete birthday", "Delete this birthday reminder?", QMessageBox.Yes | QMessageBox.No)
        if answer == QMessageBox.Yes:
            conn = sqlite3.connect(DB_FILE)
            conn.execute("DELETE FROM birthdays WHERE id=?", (self.selected_id,))
            conn.execute("DELETE FROM birthday_play_log WHERE birthday_id=?", (self.selected_id,))
            conn.commit(); conn.close()
            self.clear_form(); self.refresh_list()

    def clear_form(self):
        self.selected_id = None
        self.music_path = ""
        self.name_edit.clear()
        self.month_spin.setValue(1); self.day_spin.setValue(1)
        self.calendar_combo.setCurrentIndex(0); self.enabled_combo.setCurrentIndex(0)
        self.music_label.setText("No music selected")
        self.save_btn.setText("Save birthday")


if __name__ == "__main__":
    setup_database()
    settings = load_settings()
    
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    win = CalendarApp()

    if settings.get("launch_mode") == "window" or not QSystemTrayIcon.isSystemTrayAvailable():
        win.show_and_raise()

    sys.exit(app.exec_())