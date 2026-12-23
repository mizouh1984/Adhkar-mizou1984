# -*- coding: utf-8 -*-
from __future__ import absolute_import, print_function

import io
import os
import time
from datetime import datetime

from enigma import addFont, eTimer
from Plugins.Plugin import PluginDescriptor
from Components.ActionMap import ActionMap
from Components.ConfigList import ConfigListScreen
from Components.Label import Label
from Components.config import (
    ConfigClock,
    ConfigEnableDisable,
    ConfigInteger,
    ConfigSelection,
    ConfigSubsection,
    ConfigText,
    config,
    configfile,
    getConfigListEntry,
)
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

from . import PLUGIN_NAME, PLUGIN_VERSION, UPDATE_CHECK_URL
from .adhkar_data import load_adhkar_data
from .updater import AdhkarAutoUpdater

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    HAS_ARABIC_SHAPER = True
except Exception:
    HAS_ARABIC_SHAPER = False

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
SKIN_PATH = os.path.join(PLUGIN_DIR, "skin_fhd.xml")

THEME_PALETTES = {
    "emerald-gold": {
        "bg": "#0c1f1a",
        "border": "#c8a25a",
        "title": "#e3c47d",
        "body": "#f6f2e8",
        "meta": "#b4c9c0",
        "divider": "#2c5448",
    },
    "night-sapphire": {
        "bg": "#0d1726",
        "border": "#7da5d9",
        "title": "#9cc0ef",
        "body": "#f1f5fb",
        "meta": "#9cb0c9",
        "divider": "#233a59",
    },
    "obsidian-minimal": {
        "bg": "#0b0e11",
        "border": "#59636e",
        "title": "#e8c982",
        "body": "#f5f7f9",
        "meta": "#a4aeb8",
        "divider": "#262d35",
    },
    "warm-parchment": {
        "bg": "#f3ebd8",
        "border": "#8d6b32",
        "title": "#6b4d1d",
        "body": "#1f1911",
        "meta": "#5e503d",
        "divider": "#d5c7a8",
    },
}

POSITION_CHOICES = [
    ("top-right", "أعلى اليمين"),
    ("top-center", "أعلى المنتصف"),
    ("top-left", "أعلى اليسار"),
    ("middle-right", "وسط اليمين"),
    ("center", "منتصف الشاشة"),
    ("middle-left", "وسط اليسار"),
    ("bottom-right", "أسفل اليمين"),
    ("bottom-center", "أسفل المنتصف"),
    ("bottom-left", "أسفل اليسار"),
    ("custom", "موضع مخصص (X / Y)"),
]

THEME_CHOICES = [
    ("emerald-gold", "زمردي ذهبي"),
    ("night-sapphire", "ليل كحلي"),
    ("obsidian-minimal", "أسود سينمائي"),
    ("warm-parchment", "رقّ دافئ"),
]

ALIGN_CHOICES = [
    ("center", "توسيط النص"),
    ("right", "محاذاة لليمين"),
]

# Register preferred Arabic font if available on the receiver
def _register_arabic_font():
    candidates = [
        os.path.join(PLUGIN_DIR, "fonts", "Amiri-Regular.ttf"),
        "/usr/share/fonts/Amiri-Regular.ttf",
        "/usr/share/fonts/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/ae_AlHor.ttf",
        "/usr/share/fonts/ae_AlMothnna.ttf",
        "/usr/share/fonts/DejaVuSans.ttf",
        "/usr/share/fonts/LiberationSans-Regular.ttf",
        "/usr/share/fonts/OpenSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                addFont(path, "AdhkarTitle", 100, False)
                addFont(path, "AdhkarBody", 100, False)
                addFont(path, "AdhkarMeta", 100, False)
                return path
            except Exception:
                pass
    try:
        for root, _dirs, files in os.walk("/usr/share/fonts"):
            for fname in sorted(files):
                if fname.lower().endswith(".ttf") and (
                    "arabic" in fname.lower() or "amiri" in fname.lower() or "dejavu" in fname.lower() or "naskh" in fname.lower()
                ):
                    fpath = os.path.join(root, fname)
                    try:
                        addFont(fpath, "AdhkarTitle", 100, False)
                        addFont(fpath, "AdhkarBody", 100, False)
                        addFont(fpath, "AdhkarMeta", 100, False)
                        return fpath
                    except Exception:
                        continue
    except Exception:
        pass
    return None


REGISTERED_FONT = _register_arabic_font()
FONT_TITLE = "AdhkarTitle" if REGISTERED_FONT else "Regular"
FONT_BODY = "AdhkarBody" if REGISTERED_FONT else "Regular"
FONT_META = "AdhkarMeta" if REGISTERED_FONT else "Regular"


# Persistent Enigma2 configuration
config.plugins.adhkar = ConfigSubsection()
config.plugins.adhkar.enable_morning = ConfigEnableDisable(default=True)
config.plugins.adhkar.morning_time = ConfigClock(default=(6 * 3600 + 30 * 60))
config.plugins.adhkar.enable_evening = ConfigEnableDisable(default=True)
config.plugins.adhkar.evening_time = ConfigClock(default=(17 * 3600 + 45 * 60))
config.plugins.adhkar.enable_periodic = ConfigEnableDisable(default=True)
config.plugins.adhkar.periodic_interval = ConfigInteger(default=30, limits=(5, 240))
config.plugins.adhkar.display_duration = ConfigInteger(default=18, limits=(5, 120))
config.plugins.adhkar.cycle_count = ConfigInteger(default=3, limits=(1, 15))
config.plugins.adhkar.position_preset = ConfigSelection(default="bottom-center", choices=POSITION_CHOICES)
config.plugins.adhkar.pos_x = ConfigInteger(default=310, limits=(0, 1400))
config.plugins.adhkar.pos_y = ConfigInteger(default=756, limits=(0, 900))
config.plugins.adhkar.box_width = ConfigInteger(default=1300, limits=(520, 1760))
config.plugins.adhkar.box_height = ConfigInteger(default=268, limits=(180, 620))
config.plugins.adhkar.title_font_size = ConfigInteger(default=34, limits=(22, 64))
config.plugins.adhkar.body_font_size = ConfigInteger(default=38, limits=(24, 72))
config.plugins.adhkar.meta_font_size = ConfigInteger(default=21, limits=(16, 36))
config.plugins.adhkar.opacity = ConfigInteger(default=88, limits=(45, 98))
config.plugins.adhkar.theme = ConfigSelection(default="emerald-gold", choices=THEME_CHOICES)
config.plugins.adhkar.text_align = ConfigSelection(default="center", choices=ALIGN_CHOICES)
config.plugins.adhkar.use_reshaper = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_clock = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_menu_hint = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_repeat = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_source = ConfigEnableDisable(default=True)
config.plugins.adhkar.auto_update_check = ConfigEnableDisable(default=True)
config.plugins.adhkar.update_url = ConfigText(default="https://raw.githubusercontent.com/mizouh1984/Adhkar-mizou1984/main/version.json", fixed_size=False)


def shape_ar(text):
    if text is None:
        return ""
    value = str(text)
    if config.plugins.adhkar.use_reshaper.value and HAS_ARABIC_SHAPER:
        try:
            reshaped = arabic_reshaper.reshape(value)
            return get_display(reshaped)
        except Exception:
            return value
    return value


def compute_overlay_geometry():
    w = int(config.plugins.adhkar.box_width.value)
    h = int(config.plugins.adhkar.box_height.value)
    preset = config.plugins.adhkar.position_preset.value
    mx = 64
    my = 56
    max_x = max(0, 1920 - w)
    max_y = max(0, 1080 - h)

    if preset == "top-right":
        return max(0, min(max_x, 1920 - w - mx)), my, w, h
    if preset == "top-center":
        return (1920 - w) // 2, my, w, h
    if preset == "top-left":
        return mx, my, w, h
    if preset == "middle-right":
        return max(0, min(max_x, 1920 - w - mx)), (1080 - h) // 2, w, h
    if preset == "center":
        return (1920 - w) // 2, (1080 - h) // 2, w, h
    if preset == "middle-left":
        return mx, (1080 - h) // 2, w, h
    if preset == "bottom-right":
        return max(0, min(max_x, 1920 - w - mx)), max(0, min(max_y, 1080 - h - my)), w, h
    if preset == "bottom-center":
        return (1920 - w) // 2, max(0, min(max_y, 1080 - h - my)), w, h
    if preset == "bottom-left":
        return mx, max(0, min(max_y, 1080 - h - my)), w, h

    x = max(0, min(max_x, int(config.plugins.adhkar.pos_x.value)))
    y = max(0, min(max_y, int(config.plugins.adhkar.pos_y.value)))
    return x, y, w, h


def build_dynamic_overlay_skin():
    x, y, w, h = compute_overlay_geometry()
    theme = THEME_PALETTES.get(config.plugins.adhkar.theme.value, THEME_PALETTES["emerald-gold"])
    opacity = int(config.plugins.adhkar.opacity.value)
    alpha = int(round(((100 - max(0, min(100, opacity))) / 100.0) * 255))
    bg_argb = "#{0:02x}{1}".format(alpha, theme["bg"].lstrip("#"))
    border = "#00" + theme["border"].lstrip("#")
    divider = "#00" + theme["divider"].lstrip("#")
    title_c = "#00" + theme["title"].lstrip("#")
    body_c = "#00" + theme["body"].lstrip("#")
    meta_c = "#00" + theme["meta"].lstrip("#")

    pad = 38
    iw = max(300, w - pad * 2)
    t_size = int(config.plugins.adhkar.title_font_size.value)
    b_size = int(config.plugins.adhkar.body_font_size.value)
    m_size = int(config.plugins.adhkar.meta_font_size.value)
    t_h = max(46, int(t_size * 1.45))
    f_h = 40
    body_y = 22 + t_h + 12
    body_h = max(76, h - body_y - f_h - 16)
    footer_y = h - f_h - 12
    align = config.plugins.adhkar.text_align.value

    return """
    <screen name="AdhkarOverlay" position="{x},{y}" size="{w},{h}" flags="wfNoBorder" backgroundColor="{bg}" zPosition="99">
        <eLabel position="0,0" size="{w},3" backgroundColor="{border}" zPosition="2" />
        <eLabel position="0,{h_b}" size="{w},3" backgroundColor="{border}" zPosition="2" />
        <eLabel position="0,0" size="3,{h}" backgroundColor="{border}" zPosition="2" />
        <eLabel position="{w_r},0" size="3,{h}" backgroundColor="{border}" zPosition="2" />
        <widget name="dhikr_title" position="{pad},18" size="{title_w},{t_h}" font="{f_title};{t_size}" foregroundColor="{title_c}" backgroundColor="{bg}" halign="{align}" valign="center" transparent="1" zPosition="3" />
        <widget name="dhikr_clock" position="{clock_x},18" size="{clock_w},{t_h}" font="{f_meta};{m_size}" foregroundColor="{meta_c}" backgroundColor="{bg}" halign="left" valign="center" transparent="1" zPosition="3" />
        <eLabel position="{pad},{div1_y}" size="{iw},1" backgroundColor="{divider}" zPosition="2" />
        <widget name="dhikr_body" position="{pad},{body_y}" size="{iw},{body_h}" font="{f_body};{b_size}" foregroundColor="{body_c}" backgroundColor="{bg}" halign="{align}" valign="center" transparent="1" zPosition="3" />
        <eLabel position="{pad},{div2_y}" size="{iw},1" backgroundColor="{divider}" zPosition="2" />
        <widget name="dhikr_meta" position="{pad},{footer_y}" size="{meta_w},{f_h}" font="{f_meta};{m_size}" foregroundColor="{meta_c}" backgroundColor="{bg}" halign="right" valign="center" transparent="1" zPosition="3" />
        <widget name="menu_hint" position="{hint_x},{footer_y}" size="{hint_w},{f_h}" font="{f_meta};{hint_size}" foregroundColor="{title_c}" backgroundColor="{bg}" halign="left" valign="center" transparent="1" zPosition="3" />
    </screen>
    """.format(
        x=x, y=y, w=w, h=h, h_b=h - 3, w_r=w - 3,
        bg=bg_argb, border=border, divider=divider,
        title_c=title_c, body_c=body_c, meta_c=meta_c,
        pad=pad, iw=iw,
        f_title=FONT_TITLE, f_body=FONT_BODY, f_meta=FONT_META,
        title_w=int(iw * 0.72), clock_x=pad + int(iw * 0.74), clock_w=int(iw * 0.26),
        t_size=t_size, b_size=b_size, m_size=m_size, hint_size=max(16, m_size - 2),
        t_h=t_h, f_h=f_h, body_y=body_y, body_h=body_h, footer_y=footer_y,
        div1_y=22 + t_h, div2_y=footer_y - 6,
        meta_w=int(iw * 0.56), hint_x=pad + int(iw * 0.58), hint_w=int(iw * 0.42),
        align=align,
    )


def _load_static_skin_screen(name):
    try:
        with io.open(SKIN_PATH, "r", encoding="utf-8") as handle:
            content = handle.read()
        marker = '<screen name="' + name + '"'
        start = content.find(marker)
        if start == -1:
            return None
        end = content.find("</screen>", start)
        if end == -1:
            return None
        return content[start : end + len("</screen>")]
    except Exception:
        return None


class AdhkarOverlay(Screen):
    """Full HD on-screen Adhkar overlay with MENU button bound to settings."""

    def __init__(self, session, category="morning", items=None, auto_close=True):
        self.skin = build_dynamic_overlay_skin()
        Screen.__init__(self, session)
        self.category = category
        self.data = load_adhkar_data()
        self.items = items if items else (self.data.get(category) or self.data.get("morning") or [])
        self.index = 0
        self.auto_close = auto_close
        self.shown_count = 0
        self.max_cycle = int(config.plugins.adhkar.cycle_count.value)

        self["dhikr_title"] = Label("")
        self["dhikr_clock"] = Label("")
        self["dhikr_body"] = Label("")
        self["dhikr_meta"] = Label("")
        self["menu_hint"] = Label("")

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "MenuActions"],
            {
                "ok": self.next_dhikr,
                "right": self.next_dhikr,
                "left": self.prev_dhikr,
                "cancel": self.close,
                "red": self.close,
                "green": self.check_update,
                "yellow": self.switch_category,
                "blue": self.open_browser,
                "menu": self.open_settings,
            },
            -1,
        )

        self.cycle_timer = eTimer()
        try:
            self._cycle_conn = self.cycle_timer.timeout.connect(self._on_timer_tick)
        except AttributeError:
            self.cycle_timer.callback.append(self._on_timer_tick)

        self.onLayoutFinish.append(self._render_current)
        self.onClose.append(self.cycle_timer.stop)
        if self.auto_close and self.items:
            duration_ms = int(config.plugins.adhkar.display_duration.value) * 1000
            self.cycle_timer.start(duration_ms, False)

    def _category_label(self):
        if self.category == "morning":
            return "أذكار الصباح"
        if self.category == "evening":
            return "أذكار المساء"
        return "أذكار متفرقة"

    def _render_current(self):
        if not self.items:
            self["dhikr_title"].setText(shape_ar(PLUGIN_NAME))
            self["dhikr_body"].setText(shape_ar("لا توجد أذكار مفعلة في هذا القسم."))
            self["dhikr_meta"].setText("")
            self["dhikr_clock"].setText("")
            self["menu_hint"].setText(shape_ar("MENU للإعدادات"))
            return

        item = self.items[self.index % len(self.items)]
        title_line = self._category_label() + " · " + item.get("title", "")
        self["dhikr_title"].setText(shape_ar(title_line))
        self["dhikr_body"].setText(shape_ar(item.get("text", "")))

        meta_parts = []
        if config.plugins.adhkar.show_source.value and item.get("reference"):
            meta_parts.append(item.get("reference"))
        if config.plugins.adhkar.show_repeat.value:
            meta_parts.append("التكرار: " + str(item.get("repeat", 1)))
        self["dhikr_meta"].setText(shape_ar("  ·  ".join(meta_parts)))

        if config.plugins.adhkar.show_clock.value:
            self["dhikr_clock"].setText(datetime.now().strftime("%H:%M"))
        else:
            self["dhikr_clock"].setText("")

        if config.plugins.adhkar.show_menu_hint.value:
            self["menu_hint"].setText(shape_ar("MENU: الإعدادات  ·  الأخضر: تحديث"))
        else:
            self["menu_hint"].setText("")

    def _on_timer_tick(self):
        self.shown_count += 1
        if self.auto_close and self.shown_count >= self.max_cycle:
            self.cycle_timer.stop()
            self.close()
            return
        self.index = (self.index + 1) % len(self.items)
        self._render_current()

    def next_dhikr(self):
        if self.items:
            self.index = (self.index + 1) % len(self.items)
            self._render_current()

    def prev_dhikr(self):
        if self.items:
            self.index = (self.index - 1) % len(self.items)
            self._render_current()

    def switch_category(self):
        order = ["morning", "evening", "periodic"]
        next_idx = (order.index(self.category) + 1) % len(order) if self.category in order else 0
        self.category = order[next_idx]
        self.items = self.data.get(self.category) or []
        self.index = 0
        self._render_current()

    def open_settings(self):
        self.cycle_timer.stop()
        self.session.openWithCallback(self._after_settings, AdhkarSetup)

    def _after_settings(self, result=None):
        self.close()

    def open_browser(self):
        self.cycle_timer.stop()
        self.session.open(AdhkarBrowserScreen, category=self.category)

    def check_update(self):
        updater = AdhkarAutoUpdater(self.session, update_url=config.plugins.adhkar.update_url.value, silent=False)
        updater.start_check()


class AdhkarBrowserScreen(Screen):
    """Full-screen browser for morning, evening, and periodic Adhkar."""

    def __init__(self, session, category="morning"):
        loaded_skin = _load_static_skin_screen("AdhkarBrowserScreen")
        if loaded_skin:
            self.skin = loaded_skin
        Screen.__init__(self, session)
        self.data = load_adhkar_data()
        self.category = category
        self.index = 0

        self["cat_title"] = Label("")
        self["counter"] = Label("")
        self["dhikr_title"] = Label("")
        self["dhikr_text"] = Label("")
        self["dhikr_ref"] = Label("")
        self["nav_hint"] = Label(shape_ar("يمين/يسار: الذكر التالي/السابق  ·  الأصفر: تبديل القسم  ·  MENU: الإعدادات"))

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "MenuActions"],
            {
                "ok": self.next_item,
                "right": self.next_item,
                "left": self.prev_item,
                "yellow": self.switch_cat,
                "menu": self.open_setup,
                "cancel": self.close,
                "red": self.close,
            },
            -1,
        )
        self.onLayoutFinish.append(self._refresh)

    def _items(self):
        return self.data.get(self.category) or []

    def _refresh(self):
        cat_names = {"morning": "أذكار الصباح", "evening": "أذكار المساء", "periodic": "أذكار متفرقة"}
        self["cat_title"].setText(shape_ar(cat_names.get(self.category, "الأذكار")))
        items = self._items()
        if not items:
            self["counter"].setText("0 / 0")
            self["dhikr_title"].setText("")
            self["dhikr_text"].setText(shape_ar("لا توجد أذكار في هذا القسم."))
            self["dhikr_ref"].setText("")
            return
        self.index = self.index % len(items)
        item = items[self.index]
        self["counter"].setText("{0} / {1}".format(self.index + 1, len(items)))
        self["dhikr_title"].setText(shape_ar(item.get("title", "")))
        self["dhikr_text"].setText(shape_ar(item.get("text", "")))
        ref_line = item.get("reference", "") + "  ·  التكرار: " + str(item.get("repeat", 1))
        self["dhikr_ref"].setText(shape_ar(ref_line))

    def next_item(self):
        items = self._items()
        if items:
            self.index = (self.index + 1) % len(items)
            self._refresh()

    def prev_item(self):
        items = self._items()
        if items:
            self.index = (self.index - 1) % len(items)
            self._refresh()

    def switch_cat(self):
        order = ["morning", "evening", "periodic"]
        self.category = order[(order.index(self.category) + 1) % len(order)]
        self.index = 0
        self._refresh()

    def open_setup(self):
        self.session.open(AdhkarSetup)


class AdhkarSetup(ConfigListScreen, Screen):
    """Full HD Settings Screen opened with the MENU button (crash-safe static list)."""

    def __init__(self, session):
        loaded_skin = _load_static_skin_screen("AdhkarSetup")
        if loaded_skin:
            self.skin = loaded_skin
        Screen.__init__(self, session)
        self.setup_title = PLUGIN_NAME
        self.cfg = config.plugins.adhkar
        self._active_updater = None
        self.list = self._build_entries()
        ConfigListScreen.__init__(self, self.list, session=session)

        self["header_title"] = Label(shape_ar(PLUGIN_NAME + " — إعدادات البلوجن"))
        self["header_version"] = Label("v" + PLUGIN_VERSION + " · Full HD")
        self["status_bar"] = Label(shape_ar("الأخضر: حفظ · الأصفر: معاينة · الأزرق: تحديث تلقائي · MENU: الأذكار"))
        self["key_red"] = Label(shape_ar("إلغاء"))
        self["key_green"] = Label(shape_ar("حفظ"))
        self["key_yellow"] = Label(shape_ar("معاينة فورية"))
        self["key_blue"] = Label(shape_ar("تحديث تلقائي"))

        # Use priority -1 so ConfigListScreen receives Left/Right/Up/Down/OK cleanly
        self["actions"] = ActionMap(
            ["SetupActions", "ColorActions", "MenuActions"],
            {
                "cancel": self.close_without_save,
                "red": self.close_without_save,
                "green": self.save_settings,
                "yellow": self.preview_overlay,
                "blue": self.check_update_now,
                "menu": self.open_browser,
            },
            -1,
        )

    def _build_entries(self):
        return [
            getConfigListEntry(shape_ar("تفعيل تنبيه أذكار الصباح"), self.cfg.enable_morning),
            getConfigListEntry(shape_ar("وقت تنبيه أذكار الصباح"), self.cfg.morning_time),
            getConfigListEntry(shape_ar("تفعيل تنبيه أذكار المساء"), self.cfg.enable_evening),
            getConfigListEntry(shape_ar("وقت تنبيه أذكار المساء"), self.cfg.evening_time),
            getConfigListEntry(shape_ar("تفعيل الذكر الدوري التلقائي"), self.cfg.enable_periodic),
            getConfigListEntry(shape_ar("الفترة بين الأذكار الدورية (دقيقة)"), self.cfg.periodic_interval),
            getConfigListEntry(shape_ar("مدة عرض كل ذكر (ثانية)"), self.cfg.display_duration),
            getConfigListEntry(shape_ar("عدد الأذكار في كل تنبيه"), self.cfg.cycle_count),
            getConfigListEntry(shape_ar("مكان ظهور الأذكار على الشاشة"), self.cfg.position_preset),
            getConfigListEntry(shape_ar("إحداثي X للموضع المخصص (0-1400)"), self.cfg.pos_x),
            getConfigListEntry(shape_ar("إحداثي Y للموضع المخصص (0-900)"), self.cfg.pos_y),
            getConfigListEntry(shape_ar("عرض نافذة الذكر (بكسل)"), self.cfg.box_width),
            getConfigListEntry(shape_ar("ارتفاع نافذة الذكر (بكسل)"), self.cfg.box_height),
            getConfigListEntry(shape_ar("حجم خط العنوان"), self.cfg.title_font_size),
            getConfigListEntry(shape_ar("حجم خط نص الذكر"), self.cfg.body_font_size),
            getConfigListEntry(shape_ar("حجم خط المصدر والساعة"), self.cfg.meta_font_size),
            getConfigListEntry(shape_ar("شفافية الخلفية (%)"), self.cfg.opacity),
            getConfigListEntry(shape_ar("سمة التصميم (Full HD Skin)"), self.cfg.theme),
            getConfigListEntry(shape_ar("محاذاة النص العربي"), self.cfg.text_align),
            getConfigListEntry(shape_ar("معالجة ربط الحروف العربية"), self.cfg.use_reshaper),
            getConfigListEntry(shape_ar("إظهار الساعة داخل شاشة الذكر"), self.cfg.show_clock),
            getConfigListEntry(shape_ar("إظهار عدد التكرار"), self.cfg.show_repeat),
            getConfigListEntry(shape_ar("إظهار المصدر"), self.cfg.show_source),
            getConfigListEntry(shape_ar("إظهار تلميح زر MENU"), self.cfg.show_menu_hint),
            getConfigListEntry(shape_ar("فحص التحديث تلقائياً عند التشغيل"), self.cfg.auto_update_check),
            getConfigListEntry(shape_ar("رابط التحديث التلقائي (GitHub)"), self.cfg.update_url),
        ]

    def _save_entries(self):
        for entry in self.list:
            try:
                if len(entry) > 1 and hasattr(entry[1], "save"):
                    entry[1].save()
            except Exception:
                pass
        try:
            configfile.save()
        except Exception:
            pass

    def _after_save_msg(self, _res=None):
        self.close(True)

    def save_settings(self):
        self._save_entries()
        self.session.openWithCallback(
            self._after_save_msg,
            MessageBox,
            shape_ar("تم حفظ إعدادات بلوجن " + PLUGIN_NAME + " بنجاح."),
            MessageBox.TYPE_INFO,
            timeout=3,
        )

    def close_without_save(self):
        for entry in self.list:
            try:
                if len(entry) > 1 and hasattr(entry[1], "cancel"):
                    entry[1].cancel()
            except Exception:
                pass
        self.close(False)

    def preview_overlay(self):
        self._save_entries()
        try:
            hour = datetime.now().hour
            cat = "morning" if 4 <= hour < 14 else "evening"
            self.session.open(AdhkarOverlay, category=cat, auto_close=False)
        except Exception as exc:
            self.session.open(
                MessageBox,
                shape_ar("تعذر فتح المعاينة: ") + str(exc),
                MessageBox.TYPE_ERROR,
                timeout=6,
            )

    def open_browser(self):
        self.session.open(AdhkarBrowserScreen, category="morning")

    def check_update_now(self):
        self._save_entries()
        self._active_updater = AdhkarAutoUpdater(
            self.session,
            update_url=self.cfg.update_url.value,
            silent=False,
        )
        self._active_updater.start_check()


class AdhkarScheduler(object):
    """Background timer checking morning, evening, and periodic reminders."""

    def __init__(self, session):
        self.session = session
        self.last_morning_date = None
        self.last_evening_date = None
        self.last_periodic_ts = time.time()
        self.timer = eTimer()
        try:
            self._conn = self.timer.timeout.connect(self._tick)
        except AttributeError:
            self.timer.callback.append(self._tick)
        self.timer.start(30000, False)

        if config.plugins.adhkar.auto_update_check.value:
            self.boot_updater = AdhkarAutoUpdater(
                session,
                update_url=config.plugins.adhkar.update_url.value,
                silent=True,
            )
            self.boot_timer = eTimer()
            try:
                self._boot_conn = self.boot_timer.timeout.connect(self.boot_updater.start_check)
            except AttributeError:
                self.boot_timer.callback.append(self.boot_updater.start_check)
            self.boot_timer.start(45000, True)

    def _clock_matches(self, cfg_clock, now):
        val = cfg_clock.value
        return len(val) >= 2 and val[0] == now.hour and val[1] == now.minute

    def _tick(self):
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")

        try:
            current = self.session.current_dialog
            if isinstance(current, (AdhkarOverlay, AdhkarSetup, AdhkarBrowserScreen)):
                return
        except Exception:
            pass

        if (
            config.plugins.adhkar.enable_morning.value
            and self.last_morning_date != today
            and self._clock_matches(config.plugins.adhkar.morning_time, now)
        ):
            self.last_morning_date = today
            self.session.open(AdhkarOverlay, category="morning", auto_close=True)
            return

        if (
            config.plugins.adhkar.enable_evening.value
            and self.last_evening_date != today
            and self._clock_matches(config.plugins.adhkar.evening_time, now)
        ):
            self.last_evening_date = today
            self.session.open(AdhkarOverlay, category="evening", auto_close=True)
            return

        if config.plugins.adhkar.enable_periodic.value:
            interval_sec = int(config.plugins.adhkar.periodic_interval.value) * 60
            if time.time() - self.last_periodic_ts >= interval_sec:
                self.last_periodic_ts = time.time()
                self.session.open(AdhkarOverlay, category="periodic", auto_close=True)


_scheduler_instance = None


def autostart(reason, **kwargs):
    global _scheduler_instance
    if reason == 0 and "session" in kwargs and _scheduler_instance is None:
        _scheduler_instance = AdhkarScheduler(kwargs["session"])


def main(session, **kwargs):
    hour = datetime.now().hour
    default_cat = "morning" if 4 <= hour < 14 else "evening"
    session.open(AdhkarOverlay, category=default_cat, auto_close=False)


def main_settings(session, **kwargs):
    session.open(AdhkarSetup)


def Plugins(**kwargs):
    return [
        PluginDescriptor(
            name=PLUGIN_NAME,
            description="أذكار الصباح والمساء على شاشة Full HD مع زر MENU للإعدادات والتحديث التلقائي",
            where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU],
            icon="plugin.png",
            fnc=main,
        ),
        PluginDescriptor(
            name=PLUGIN_NAME + " (إعدادات)",
            description="ضبط أوقات التنبيهات، حجم الخطوط، أماكن العرض والتحديث التلقائي",
            where=PluginDescriptor.WHERE_MENU,
            icon="plugin.png",
            fnc=lambda menuid, **kw: [(PLUGIN_NAME, main_settings, "adhkar_setup", 46)] if menuid == "mainmenu" else [],
        ),
        PluginDescriptor(
            where=PluginDescriptor.WHERE_SESSIONSTART,
            fnc=autostart,
        ),
    ]
