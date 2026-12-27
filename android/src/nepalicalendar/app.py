import json
import toga
from toga.style import Pack
from toga.style.pack import COLUMN, ROW
from .core import *


def text(value="", size=11, color="#ffffff", bg="#202020", **kw):
    return toga.Label(value, style=Pack(font_size=size, color=color, background_color=bg, **kw))


class NepaliCalendar(toga.App):
    def startup(self):
        self.paths.data.mkdir(parents=True, exist_ok=True)
        self.file = self.paths.data / "birthdays.json"
        try:
            self.birthdays = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.birthdays = []
        self.main_window = toga.MainWindow(title="Nepali Calendar")
        self.show_today_month()
        self.main_window.show()

    def today(self):
        return nepali_datetime.date.from_datetime_date(now_np().date())

    def show_today_month(self, widget=None):
        t = self.today()
        self.year, self.month = t.year, t.month
        self.draw()

    def move(self, delta):
        y, m = divmod(self.year * 12 + self.month - 1 + delta, 12)
        self.year, self.month = y, m + 1
        self.draw()

    def draw(self):
        now, today = now_np(), self.today()
        root = toga.Box(style=Pack(direction=COLUMN, padding=6, background_color="#202020"))
        en, np_name, end = tithi_for_day(now.date())
        root.add(text(f"{np_digits(today.year)} {BS_MONTHS_NP[today.month-1]} {np_digits(today.day)}, {WEEKDAYS_NP[now.weekday()]}", 18))
        root.add(text(now.strftime("%A, %B %d, %Y"), color="#bbbbbb"))
        root.add(text(f"तिथि: {np_name} (ends ~{end})", color="#e7c46a"))
        for person in self.birthdays_today():
            root.add(text(f"🎂 Today is {person}'s birthday!", 14, "#ffd166"))

        nav = toga.Box(style=Pack(direction=ROW))
        nav.add(toga.Button("◀", on_press=lambda w: self.move(-1)))
        nav.add(toga.Button(f"{BS_MONTHS[self.month-1]} {self.year}", on_press=self.show_today_month, style=Pack(flex=1)))
        nav.add(toga.Button("▶", on_press=lambda w: self.move(1)))
        root.add(nav)

        start = nepali_datetime.date(self.year, self.month, 1).to_datetime_date().weekday()
        cells = [None] * start + list(range(1, bs_days_in_month(self.year, self.month) + 1))
        cells += [None] * (-len(cells) % 7)
        header = toga.Box(style=Pack(direction=ROW))
        for i, name in enumerate(WEEKDAYS):
            header.add(text(name, 10, "#ff7777" if i >= 5 else "#aaaaaa", flex=1))
        root.add(header)
        notes = []
        for first in range(0, len(cells), 7):
            row = toga.Box(style=Pack(direction=ROW))
            for col, day in enumerate(cells[first:first+7]):
                if day is None:
                    row.add(text(flex=1))
                    continue
                bs = nepali_datetime.date(self.year, self.month, day)
                ad = bs.to_datetime_date()
                holiday = holiday_for_bs(bs)
                if holiday:
                    notes.append(f"{day}: {holiday[1]} ({holiday[2]})")
                bg = "#0078d4" if bs == today else "#552b2b" if holiday else "#3b2929" if col >= 5 else "#2b2b2b"
                tithi = tithi_for_day(ad)[1].split(" ", 1)[1]
                row.add(text(f"{np_digits(day)}\n{ad.day}\n{tithi}", 9, bg=bg, flex=1, padding=1))
            root.add(row)
        for note in notes:
            root.add(text(note, color="#ff9999"))

        root.add(text("Birthdays (BS)", 14, padding_top=12))
        self.name_input = toga.TextInput(placeholder="Name")
        self.month_input = toga.Selection(items=BS_MONTHS)
        self.day_input = toga.NumberInput(min=1, max=32, value=1)
        for w in (self.name_input, self.month_input, self.day_input, toga.Button("Save birthday", on_press=self.add)):
            root.add(w)
        for i, b in enumerate(self.birthdays):
            row = toga.Box(style=Pack(direction=ROW))
            row.add(text(f"{b['name']}: {BS_MONTHS[b['month']-1]} {b['day']}", flex=1))
            row.add(toga.Button("Delete", on_press=lambda w, i=i: self.delete(i)))
            root.add(row)
        self.main_window.content = toga.ScrollContainer(content=root, horizontal=False)

    def birthdays_today(self):
        t = self.today()
        return [b["name"] for b in self.birthdays if (b["month"], b["day"]) == (t.month, t.day)]

    def save(self):
        self.file.write_text(json.dumps(self.birthdays), encoding="utf-8")
        self.draw()

    def add(self, widget):
        name = self.name_input.value.strip()
        if name and self.day_input.value:
            self.birthdays.append({"name": name, "month": BS_MONTHS.index(self.month_input.value) + 1,
                                   "day": int(self.day_input.value)})
            self.save()

    def delete(self, index):
        del self.birthdays[index]
        self.save()


def main():
    return NepaliCalendar("Nepali Calendar", "com.nepalicalendar.nepalicalendar")
