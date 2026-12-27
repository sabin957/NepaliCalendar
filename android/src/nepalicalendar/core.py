import math
from functools import lru_cache
from datetime import datetime, date, timedelta, timezone
import nepali_datetime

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


