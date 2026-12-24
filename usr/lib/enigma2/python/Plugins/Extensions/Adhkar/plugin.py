# -*- coding: utf-8 -*-
from __future__ import absolute_import, print_function

import io
import os
import re
import time
import traceback
from datetime import datetime

from enigma import addFont, eTimer, getDesktop
from Plugins.Plugin import PluginDescriptor
from Components.ActionMap import ActionMap
from Components.ConfigList import ConfigListScreen
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.config import (
    ConfigInteger,
    ConfigSelection,
    ConfigSubsection,
    config,
    configfile,
    getConfigListEntry,
)
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

try:
    from Tools.LoadPixmap import LoadPixmap as _LoadPixmap
except Exception:
    _LoadPixmap = None

from . import PLUGIN_NAME, PLUGIN_VERSION
from .adhkar_data import load_adhkar_data
from .updater import AdhkarAutoUpdater

LOG_PATH = "/tmp/adhkar_crash.log"


def _log_error(context, exc=None):
    try:
        with io.open(LOG_PATH, "a", encoding="utf-8") as handle:
            handle.write("\n--- [{0}] {1} ---\n".format(datetime.now().isoformat(), context))
            if exc is not None:
                handle.write(str(exc) + "\n")
            handle.write(traceback.format_exc() + "\n")
    except Exception:
        pass


# Optional legacy Arabic reshaper — ONLY used when user explicitly switches away from "native".
# IMPORTANT: In OpenType Arabic fonts (like bundled NotoNaskhArabic), GPOS mark/mkmk anchor tables
# live on standard Unicode codepoints (U+0621-U+064A). Legacy Presentation Forms-B produced by
# arabic_reshaper break those anchors and cause detached floating harakat!
_ARABIC_RESHAPER = None
_BIDI_GET_DISPLAY = None
try:
    from arabic_reshaper import ArabicReshaper
    from bidi.algorithm import get_display as _bidi_display

    _ARABIC_RESHAPER = ArabicReshaper(
        configuration={
            "delete_harakat": False,
            "support_ligatures": True,
            "shift_harakat_position": True,
            "use_unshaped_instead_of_isolated": False,
        }
    )
    _BIDI_GET_DISPLAY = _bidi_display
except Exception:
    _ARABIC_RESHAPER = None
    _BIDI_GET_DISPLAY = None

_HARAKAT_RE = re.compile(u"[\u064B-\u065F\u0670\u06D6-\u06ED]")

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))

THEME_PALETTES = {
    "emerald-gold": {
        "bg": "#0c1f1a",
        "cfg_bg": "#0e201b",
        "sel_bg": "#1d4236",
        "fg": "#f7f3e8",
        "fg_sel": "#ebd08b",
        "border": "#d6b264",
        "title": "#ebd08b",
        "body": "#f7f3e8",
        "meta": "#c0d4cb",
        "divider": "#2c5448",
    },
    "night-sapphire": {
        "bg": "#0d1726",
        "cfg_bg": "#0c1828",
        "sel_bg": "#1a3457",
        "fg": "#f3f6fc",
        "fg_sel": "#a8ccf4",
        "border": "#84aee4",
        "title": "#a8ccf4",
        "body": "#f3f6fc",
        "meta": "#adc2da",
        "divider": "#233a59",
    },
    "obsidian-minimal": {
        "bg": "#0b0e11",
        "cfg_bg": "#0e1217",
        "sel_bg": "#222a34",
        "fg": "#f6f8fa",
        "fg_sel": "#edd088",
        "border": "#d4b26a",
        "title": "#edd088",
        "body": "#f6f8fa",
        "meta": "#bcc6d0",
        "divider": "#262d35",
    },
    "warm-parchment": {
        "bg": "#f3ebd8",
        "cfg_bg": "#f0e8d4",
        "sel_bg": "#dfd0af",
        "fg": "#1d160e",
        "fg_sel": "#5c3f14",
        "border": "#8d6b32",
        "title": "#5c3f14",
        "body": "#1d160e",
        "meta": "#554632",
        "divider": "#a88a56",
    },
}

BOOL_CHOICES = [
    ("on", "مفعّل"),
    ("off", "متوقف"),
]


def _is_enabled(cfg_item):
    try:
        v = cfg_item.value
        return v is True or str(v).lower() in ("on", "true", "1", "yes")
    except Exception:
        return True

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

ARABIC_MODE_CHOICES = [
    ("native", "مباشر بخط Naskh المدمج (الأفضل للتشكيل)"),
    ("reshaper_clean", "معالجة للأجهزة القديمة (بدون حركات)"),
    ("reshaper_harakat", "معالجة مع الحركات (أجهزة قديمة جداً)"),
]


def _get_desktop_size():
    try:
        size = getDesktop(0).size()
        w = int(size.width())
        h = int(size.height())
        if w > 0 and h > 0:
            return w, h
    except Exception:
        pass
    return 2560, 1440


def _register_arabic_fonts():
    reg_candidates = [
        os.path.join(PLUGIN_DIR, "fonts", "NotoNaskhArabic-Regular.ttf"),
        os.path.join(PLUGIN_DIR, "fonts", "Amiri-Regular.ttf"),
        os.path.join(PLUGIN_DIR, "fonts", "ScheherazadeNew-Regular.ttf"),
        "/usr/share/fonts/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/Amiri-Regular.ttf",
        "/usr/share/fonts/ae_AlHor.ttf",
    ]
    bold_candidates = [
        os.path.join(PLUGIN_DIR, "fonts", "NotoNaskhArabic-Bold.ttf"),
        os.path.join(PLUGIN_DIR, "fonts", "Amiri-Bold.ttf"),
        os.path.join(PLUGIN_DIR, "fonts", "NotoNaskhArabic-Regular.ttf"),
        "/usr/share/fonts/NotoNaskhArabic-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
    ]
    reg_path = None
    bold_path = None
    for path in reg_candidates:
        if os.path.exists(path):
            try:
                addFont(path, "AdhkarFont", 100, False)
                reg_path = path
                break
            except Exception:
                pass
    for path in bold_candidates:
        if os.path.exists(path):
            try:
                addFont(path, "AdhkarFontBold", 100, False)
                bold_path = path
                break
            except Exception:
                pass
    return reg_path, bold_path


def _bind_timer(timer, callback):
    if timer is None:
        return None, "none"
    if hasattr(timer, "callback"):
        try:
            timer.callback.append(callback)
            return None, "callback"
        except Exception:
            pass
    try:
        conn = timer.timeout.connect(callback)
        return conn, "connect"
    except Exception:
        pass
    try:
        timer.timeout.get().append(callback)
        return callback, "timeout_get"
    except Exception:
        pass
    return None, "none"


def _stop_and_unbind_timer(timer, conn, mode, callback=None):
    if timer is None:
        return
    try:
        timer.stop()
    except Exception:
        pass
    try:
        if mode == "callback" and callback is not None and hasattr(timer, "callback"):
            if callback in timer.callback:
                timer.callback.remove(callback)
        elif mode == "timeout_get" and callback is not None:
            timer.timeout.get().remove(callback)
    except Exception:
        pass


REGISTERED_FONT, REGISTERED_FONT_BOLD = _register_arabic_fonts()
FONT_MAIN = "AdhkarFont" if REGISTERED_FONT else "Regular"
FONT_BOLD = "AdhkarFontBold" if REGISTERED_FONT_BOLD else FONT_MAIN


def _skin_image_path(kind):
    theme_id = config.plugins.adhkar.theme.value
    p = os.path.join(PLUGIN_DIR, "images", "{0}_{1}.png".format(kind, theme_id))
    if os.path.exists(p):
        return p
    fallback = os.path.join(PLUGIN_DIR, "images", "{0}_emerald-gold.png".format(kind))
    return fallback if os.path.exists(fallback) else ""


def _dhikr_img_path(item_id):
    if not item_id:
        return ""
    safe_id = "".join([c for c in str(item_id) if c.isalnum() or c in ("-", "_")])
    if not safe_id:
        return ""
    is_light = config.plugins.adhkar.theme.value == "warm-parchment"
    prefix = "dhikr_l_" if is_light else "dhikr_"
    p = os.path.join(PLUGIN_DIR, "adhkar_img", "{0}{1}.png".format(prefix, safe_id))
    return p if os.path.exists(p) else ""


# Persistent Enigma2 configuration (WQHD 2560x1440 baseline, ConfigSelection on/off instead of blank ConfigEnableDisable!)
config.plugins.adhkar = ConfigSubsection()
config.plugins.adhkar.enable_morning = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.morning_hour = ConfigInteger(default=6, limits=(0, 23))
config.plugins.adhkar.morning_minute = ConfigInteger(default=30, limits=(0, 59))
config.plugins.adhkar.enable_evening = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.evening_hour = ConfigInteger(default=17, limits=(0, 23))
config.plugins.adhkar.evening_minute = ConfigInteger(default=45, limits=(0, 59))
config.plugins.adhkar.enable_periodic = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.periodic_interval = ConfigInteger(default=30, limits=(5, 240))
config.plugins.adhkar.display_duration = ConfigInteger(default=18, limits=(5, 120))
config.plugins.adhkar.cycle_count = ConfigInteger(default=3, limits=(1, 15))
config.plugins.adhkar.position_preset = ConfigSelection(default="bottom-center", choices=POSITION_CHOICES)
config.plugins.adhkar.pos_x = ConfigInteger(default=400, limits=(0, 1880))
config.plugins.adhkar.pos_y = ConfigInteger(default=986, limits=(0, 1200))
config.plugins.adhkar.box_width = ConfigInteger(default=1760, limits=(680, 2360))
config.plugins.adhkar.box_height = ConfigInteger(default=380, limits=(240, 820))
config.plugins.adhkar.title_font_size = ConfigInteger(default=44, limits=(26, 84))
config.plugins.adhkar.body_font_size = ConfigInteger(default=50, limits=(28, 96))
config.plugins.adhkar.meta_font_size = ConfigInteger(default=28, limits=(18, 48))
config.plugins.adhkar.opacity = ConfigInteger(default=88, limits=(45, 98))
config.plugins.adhkar.theme = ConfigSelection(default="emerald-gold", choices=THEME_CHOICES)
config.plugins.adhkar.text_align = ConfigSelection(default="center", choices=ALIGN_CHOICES)
config.plugins.adhkar.show_tashkeel = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.arabic_mode = ConfigSelection(default="native", choices=ARABIC_MODE_CHOICES)
config.plugins.adhkar.show_clock = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.show_menu_hint = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.show_repeat = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.show_source = ConfigSelection(default="on", choices=BOOL_CHOICES)
config.plugins.adhkar.auto_update_check = ConfigSelection(default="on", choices=BOOL_CHOICES)


def shape_ar(text, is_dhikr=False):
    if text is None:
        return ""
    try:
        if isinstance(text, bytes):
            value = text.decode("utf-8", "ignore")
        else:
            value = str(text)
    except Exception:
        return ""

    if is_dhikr and not _is_enabled(config.plugins.adhkar.show_tashkeel):
        try:
            value = _HARAKAT_RE.sub("", value)
        except Exception:
            pass

    mode = "native"
    try:
        mode = config.plugins.adhkar.arabic_mode.value
    except Exception:
        mode = "native"

    # Default "native": keep clean standard Unicode Arabic so OpenType GPOS mark/mkmk anchors
    # in bundled NotoNaskhArabic position every haraka precisely above/below its letter!
    if mode == "native":
        return value

    if _ARABIC_RESHAPER is None or _BIDI_GET_DISPLAY is None:
        return value

    if mode == "reshaper_clean":
        try:
            stripped = _HARAKAT_RE.sub("", value)
            return _BIDI_GET_DISPLAY(_ARABIC_RESHAPER.reshape(stripped))
        except Exception:
            return value

    # reshaper_harakat (legacy receivers without native Arabic shaping)
    try:
        return _BIDI_GET_DISPLAY(_ARABIC_RESHAPER.reshape(value))
    except Exception:
        return value


def _scaled(val, desktop_w):
    return max(1, int(round(val * (float(desktop_w) / float(2560)))))


def compute_overlay_geometry(desktop_w, desktop_h):
    w = _scaled(int(config.plugins.adhkar.box_width.value), desktop_w)
    h = _scaled(int(config.plugins.adhkar.box_height.value), desktop_w)
    w = min(w, max(400, desktop_w - 40))
    h = min(h, max(160, desktop_h - 40))
    preset = config.plugins.adhkar.position_preset.value
    mx = _scaled(84, desktop_w)
    my = _scaled(74, desktop_w)
    max_x = max(0, desktop_w - w)
    max_y = max(0, desktop_h - h)

    if preset == "top-right":
        return max(0, min(max_x, desktop_w - w - mx)), my, w, h
    if preset == "top-center":
        return (desktop_w - w) // 2, my, w, h
    if preset == "top-left":
        return mx, my, w, h
    if preset == "middle-right":
        return max(0, min(max_x, desktop_w - w - mx)), (desktop_h - h) // 2, w, h
    if preset == "center":
        return (desktop_w - w) // 2, (desktop_h - h) // 2, w, h
    if preset == "middle-left":
        return mx, (desktop_h - h) // 2, w, h
    if preset == "bottom-right":
        return max(0, min(max_x, desktop_w - w - mx)), max(0, min(max_y, desktop_h - h - my)), w, h
    if preset == "bottom-center":
        return (desktop_w - w) // 2, max(0, min(max_y, desktop_h - h - my)), w, h
    if preset == "bottom-left":
        return mx, max(0, min(max_y, desktop_h - h - my)), w, h

    x = max(0, min(max_x, _scaled(int(config.plugins.adhkar.pos_x.value), desktop_w)))
    y = max(0, min(max_y, _scaled(int(config.plugins.adhkar.pos_y.value), desktop_w)))
    return x, y, w, h


def _theme_colors():
    theme = THEME_PALETTES.get(config.plugins.adhkar.theme.value, THEME_PALETTES["emerald-gold"])
    opacity = int(config.plugins.adhkar.opacity.value)
    alpha = int(round(((100 - max(0, min(100, opacity))) / 100.0) * 255))
    return {
        "bg": "#{0:02x}{1}".format(alpha, theme["bg"].lstrip("#")),
        "setup_bg": "#00" + theme["cfg_bg"].lstrip("#"),
        "sel_bg": "#00" + theme["sel_bg"].lstrip("#"),
        "fg": "#00" + theme["fg"].lstrip("#"),
        "fg_sel": "#00" + theme["fg_sel"].lstrip("#"),
        "border": "#00" + theme["border"].lstrip("#"),
        "divider": "#00" + theme["divider"].lstrip("#"),
        "title": "#00" + theme["title"].lstrip("#"),
        "body": "#00" + theme["body"].lstrip("#"),
        "meta": "#00" + theme["meta"].lstrip("#"),
        "accent": "#00" + theme["border"].lstrip("#"),
    }


def build_dynamic_overlay_skin():
    dw, dh = _get_desktop_size()
    x, y, w, h = compute_overlay_geometry(dw, dh)
    c = _theme_colors()
    card_png = _skin_image_path("overlay")

    pad = _scaled(52, dw)
    iw = max(260, w - pad * 2)
    t_size = max(18, _scaled(int(config.plugins.adhkar.title_font_size.value), dw))
    b_size = max(20, _scaled(int(config.plugins.adhkar.body_font_size.value), dw))
    m_size = max(14, _scaled(int(config.plugins.adhkar.meta_font_size.value), dw))
    hint_size = max(14, m_size - 2)
    t_h = max(44, int(round(h * 0.19)))
    f_h = max(36, int(round(h * 0.145)))
    top_pad = max(10, int(round(h * 0.036)))
    body_y = top_pad + t_h + max(4, int(round(h * 0.02)))
    footer_y = h - f_h - max(8, int(round(h * 0.025)))
    body_h = max(84, footer_y - body_y - max(6, int(round(h * 0.025))))
    align = config.plugins.adhkar.text_align.value

    clock_w = max(80, int(iw * 0.12))
    title_x = pad + clock_w + _scaled(16, dw)
    title_w = max(180, iw - clock_w - _scaled(16, dw))

    badge_w = _scaled(102, dw)
    hint_ar_w = _scaled(148, dw)
    green_x = pad + badge_w + hint_ar_w + _scaled(14, dw)
    green_w = max(5, _scaled(7, dw))
    green_h = max(14, _scaled(22, dw))
    upd_x = green_x + green_w + _scaled(12, dw)
    upd_w = _scaled(148, dw)
    left_group_end = upd_x + upd_w + _scaled(16, dw)
    meta_w = max(180, (pad + iw) - left_group_end)

    if card_png:
        screen_bg = "#ff000000"
        bg_markup = '<ePixmap pixmap="{png}" position="0,0" size="{w},{h}" scale="1" alphatest="blend" zPosition="-2" />'.format(
            png=card_png, w=w, h=h
        )
    else:
        bt = max(2, _scaled(3, dw))
        screen_bg = c["bg"]
        bg_markup = (
            '<eLabel position="0,0" size="{w},{bt}" backgroundColor="{bd}" zPosition="-2" />'
            '<eLabel position="0,{hb}" size="{w},{bt}" backgroundColor="{bd}" zPosition="-2" />'
            '<eLabel position="0,0" size="{bt},{h}" backgroundColor="{bd}" zPosition="-2" />'
            '<eLabel position="{wr},0" size="{bt},{h}" backgroundColor="{bd}" zPosition="-2" />'
            '<eLabel position="{pad},{d1}" size="{iw},2" backgroundColor="{dv}" zPosition="-2" />'
            '<eLabel position="{pad},{d2}" size="{iw},2" backgroundColor="{dv}" zPosition="-2" />'
        ).format(
            w=w, h=h, bt=bt, hb=max(0, h - bt), wr=max(0, w - bt),
            bd=c["border"], dv=c["divider"], pad=pad, iw=iw,
            d1=body_y - 4, d2=footer_y - 6,
        )

    return """
    <screen name="AdhkarOverlay" position="{x},{y}" size="{w},{h}" flags="wfNoBorder" backgroundColor="{sbg}">
        {bg_markup}
        <eLabel position="{green_x},{green_y}" size="{green_w},{green_h}" backgroundColor="#002ea06a" zPosition="1" />
        <widget name="dhikr_img" position="0,0" size="{w},{h}" scale="1" alphatest="blend" zPosition="3" />

        <widget name="dhikr_clock" position="{pad},{top_pad}" size="{clock_w},{t_h}" font="Regular;{m_size}" foregroundColor="{meta_c}" halign="left" valign="center" transparent="1" zPosition="4" />
        <widget name="dhikr_title" position="{title_x},{title_y}" size="{title_w},{t_h}" font="{f_bold};{t_size}" foregroundColor="{title_c}" halign="right" valign="center" transparent="1" zPosition="4" />

        <widget name="dhikr_body" position="{pad},{body_y}" size="{iw},{body_h}" font="{f_main};{b_size}" foregroundColor="{body_c}" halign="{align}" valign="center" transparent="1" zPosition="4" />

        <widget name="menu_badge" position="{pad},{footer_y}" size="{badge_w},{f_h}" font="Regular;{hint_size}" foregroundColor="{title_c}" halign="left" valign="center" transparent="1" zPosition="4" />
        <widget name="menu_hint_ar" position="{hint_ar_x},{footer_y}" size="{hint_ar_w},{f_h}" font="{f_main};{hint_size}" foregroundColor="{title_c}" halign="left" valign="center" transparent="1" zPosition="4" />
        <widget name="update_hint_ar" position="{upd_x},{footer_y}" size="{upd_w},{f_h}" font="{f_main};{hint_size}" foregroundColor="{meta_c}" halign="left" valign="center" transparent="1" zPosition="4" />
        <widget name="dhikr_meta" position="{meta_x},{footer_y}" size="{meta_w},{f_h}" font="{f_main};{m_size}" foregroundColor="{meta_c}" halign="right" valign="center" transparent="1" zPosition="4" />
    </screen>
    """.format(
        x=x, y=y, w=w, h=h, sbg=screen_bg, bg_markup=bg_markup,
        pad=pad, top_pad=top_pad, title_y=max(4, top_pad - 2),
        clock_w=clock_w, title_x=title_x, title_w=title_w,
        iw=iw, f_main=FONT_MAIN, f_bold=FONT_BOLD,
        t_size=t_size, b_size=b_size, m_size=m_size, hint_size=hint_size,
        t_h=t_h, f_h=f_h, body_y=body_y, body_h=body_h, footer_y=footer_y,
        badge_w=badge_w, hint_ar_x=pad + badge_w + 4, hint_ar_w=hint_ar_w,
        green_x=green_x, green_y=footer_y + max(2, (f_h - green_h) // 2), green_w=green_w, green_h=green_h,
        upd_x=upd_x, upd_w=upd_w, meta_x=left_group_end, meta_w=meta_w,
        title_c=c["title"], body_c=c["body"], meta_c=c["meta"],
        align=align,
    )


def build_dynamic_setup_skin():
    dw, dh = _get_desktop_size()
    c = _theme_colors()
    card_png = _skin_image_path("setup")
    sw = min(_scaled(1820, dw), max(640, desktop_limit(dw)))
    sh = min(_scaled(1100, dw), max(480, desktop_limit(dh)))
    px = _scaled(64, dw)
    hdr_h = int(round(sh * 0.1127))
    ftr_h = int(round(sh * 0.1036))
    cfg_y = hdr_h + _scaled(18, dw)
    status_band = _scaled(64, dw)
    cfg_h = max(220, sh - cfg_y - ftr_h - status_band - _scaled(8, dw))
    iw = max(400, sw - px * 2)

    if card_png:
        # setup_<theme>.png already contains razor-sharp HarfBuzz-shaped header, status hint, and 4-color legend!
        # CRITICAL: zPosition="-2" keeps the glass frame strictly BEHIND the config list!
        return """
        <screen name="AdhkarSetup" position="center,center" size="{sw},{sh}" title="{title}" flags="wfNoBorder" backgroundColor="#ff000000">
            <ePixmap pixmap="{png}" position="0,0" size="{sw},{sh}" scale="1" alphatest="blend" zPosition="-2" />
            <widget name="config" position="{px},{cfg_y}" size="{iw},{cfg_h}" scrollbarMode="showOnDemand" backgroundColor="{cfg_bg}" foregroundColor="{fg}" backgroundColorSelected="{sel_bg}" foregroundColorSelected="{fg_sel}" zPosition="2" />
        </screen>
        """.format(
            sw=sw, sh=sh, title=PLUGIN_NAME, png=card_png,
            px=px, cfg_y=cfg_y, iw=iw, cfg_h=cfg_h,
            cfg_bg=c["setup_bg"], sel_bg=c["sel_bg"], fg=c["fg"], fg_sel=c["fg_sel"],
        )

    # Pure XML fallback if PNG assets were ever deleted
    status_h = _scaled(46, dw)
    status_y = cfg_y + cfg_h + _scaled(8, dw)
    btn_y = sh - ftr_h + max(10, (ftr_h - _scaled(54, dw)) // 2)
    btn_h = _scaled(54, dw)
    bar_h = _scaled(34, dw)
    bar_w = max(8, _scaled(12, dw))
    col_w = iw // 4
    f_hdr = max(22, _scaled(40, dw))
    f_meta = max(16, _scaled(26, dw))
    f_btn = max(16, _scaled(28, dw))

    return """
    <screen name="AdhkarSetup" position="center,center" size="{sw},{sh}" title="{title}" flags="wfNoBorder" backgroundColor="{cfg_bg}">
        <eLabel position="0,0" size="{sw},{hdr_h}" backgroundColor="{dv}" zPosition="-2" />
        <eLabel position="{px},{fy}" size="{iw},2" backgroundColor="{dv}" zPosition="-2" />
        <widget name="header_version" position="{px},{vp}" size="{vw},{vh}" font="Regular;{f_meta}" foregroundColor="{meta_c}" halign="left" valign="center" transparent="1" zPosition="4" />
        <widget name="header_title" position="{htx},{hp}" size="{htw},{hh}" font="{f_bold};{f_hdr}" foregroundColor="{title_c}" halign="right" valign="center" transparent="1" zPosition="4" />

        <widget name="config" position="{px},{cfg_y}" size="{iw},{cfg_h}" scrollbarMode="showOnDemand" backgroundColor="{cfg_bg}" foregroundColor="{fg}" backgroundColorSelected="{sel_bg}" foregroundColorSelected="{fg_sel}" zPosition="2" />

        <widget name="status_bar" position="{px},{status_y}" size="{iw},{status_h}" font="{f_main};{f_meta}" foregroundColor="{meta_c}" halign="center" valign="center" transparent="1" zPosition="4" />

        <widget name="key_red" position="{k0x},{btn_y}" size="{kw},{btn_h}" font="{f_main};{f_btn}" foregroundColor="{fg}" halign="right" valign="center" transparent="1" zPosition="4" />
        <eLabel position="{b0x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#00d9534f" zPosition="4" />
        <widget name="key_green" position="{k1x},{btn_y}" size="{kw},{btn_h}" font="{f_main};{f_btn}" foregroundColor="{fg}" halign="right" valign="center" transparent="1" zPosition="4" />
        <eLabel position="{b1x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#002ea06a" zPosition="4" />
        <widget name="key_yellow" position="{k2x},{btn_y}" size="{kw},{btn_h}" font="{f_main};{f_btn}" foregroundColor="{fg}" halign="right" valign="center" transparent="1" zPosition="4" />
        <eLabel position="{b2x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#00e0b248" zPosition="4" />
        <widget name="key_blue" position="{k3x},{btn_y}" size="{kw},{btn_h}" font="{f_main};{f_btn}" foregroundColor="{fg}" halign="right" valign="center" transparent="1" zPosition="4" />
        <eLabel position="{b3x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#004a90d9" zPosition="4" />
    </screen>
    """.format(
        sw=sw, sh=sh, title=PLUGIN_NAME, hdr_h=hdr_h, fy=sh - ftr_h, dv=c["divider"],
        cfg_bg=c["setup_bg"], sel_bg=c["sel_bg"], fg=c["fg"], fg_sel=c["fg_sel"],
        title_c=c["title"], meta_c=c["meta"],
        px=px, hp=max(8, (hdr_h - _scaled(68, dw)) // 2),
        vw=int(iw * 0.25), vh=_scaled(46, dw), vp=max(12, (hdr_h - _scaled(46, dw)) // 2),
        htx=px + int(iw * 0.26), htw=int(iw * 0.74), hh=_scaled(68, dw),
        cfg_y=cfg_y, iw=iw, cfg_h=cfg_h,
        status_y=status_y, status_h=status_h,
        b0x=px + col_w - bar_w - _scaled(26, dw), b1x=px + col_w * 2 - bar_w - _scaled(26, dw),
        b2x=px + col_w * 3 - bar_w - _scaled(26, dw), b3x=px + col_w * 4 - bar_w - _scaled(26, dw),
        bbar_y=btn_y + max(2, (btn_h - bar_h) // 2), bar_w=bar_w, bar_h=bar_h,
        k0x=px + _scaled(12, dw), k1x=px + col_w + _scaled(12, dw),
        k2x=px + col_w * 2 + _scaled(12, dw), k3x=px + col_w * 3 + _scaled(12, dw),
        kw=max(100, col_w - bar_w - _scaled(54, dw)), btn_y=btn_y, btn_h=btn_h,
        f_hdr=f_hdr, f_meta=f_meta, f_btn=f_btn, f_main=FONT_MAIN, f_bold=FONT_BOLD,
    )


def build_dynamic_browser_skin():
    dw, dh = _get_desktop_size()
    c = _theme_colors()
    card_png = _skin_image_path("browser")
    sw = min(_scaled(1820, dw), desktop_limit(dw))
    sh = min(_scaled(1020, dw), desktop_limit(dh))
    px = _scaled(64, dw)
    hdr_h = int(round(sh * 0.112))
    ftr_h = int(round(sh * 0.102))
    iw = max(400, sw - px * 2)
    f_hdr = max(22, _scaled(40, dw))
    f_title = max(24, _scaled(44, dw))
    f_body = max(26, _scaled(int(config.plugins.adhkar.body_font_size.value) + 4, dw))
    f_meta = max(16, _scaled(28, dw))
    title_y = hdr_h + _scaled(42, dw)
    body_y = title_y + _scaled(94, dw)
    hint_y = sh - ftr_h + max(10, (ftr_h - _scaled(58, dw)) // 2)
    ref_y = sh - ftr_h - _scaled(76, dw)
    body_h = max(180, ref_y - body_y - _scaled(24, dw))

    if card_png:
        screen_bg = "#ff000000"
        bg_markup = '<ePixmap pixmap="{png}" position="0,0" size="{sw},{sh}" scale="1" alphatest="blend" zPosition="-2" />'.format(
            png=card_png, sw=sw, sh=sh
        )
        nav_markup = ""
    else:
        screen_bg = c["setup_bg"]
        bg_markup = (
            '<eLabel position="0,0" size="{sw},{hdr_h}" backgroundColor="{dv}" zPosition="-2" />'
            '<eLabel position="{px},{fy}" size="{iw},2" backgroundColor="{dv}" zPosition="-2" />'
        ).format(sw=sw, hdr_h=hdr_h, px=px, fy=sh - ftr_h, iw=iw, dv=c["divider"])
        nav_markup = '<widget name="nav_hint" position="{px},{hint_y}" size="{iw},{hh_bot}" font="{f_main};{f_meta}" foregroundColor="{title_c}" halign="center" valign="center" transparent="1" zPosition="4" />'.format(
            px=px, hint_y=hint_y, iw=iw, hh_bot=_scaled(58, dw), f_main=FONT_MAIN, f_meta=f_meta, title_c=c["title"]
        )

    return """
    <screen name="AdhkarBrowserScreen" position="center,center" size="{sw},{sh}" title="{title}" flags="wfNoBorder" backgroundColor="{sbg}">
        {bg_markup}
        <widget name="counter" position="{px},{cp}" size="{cw},{ch}" font="Regular;{f_meta}" foregroundColor="{meta_c}" halign="left" valign="center" transparent="1" zPosition="4" />
        <widget name="cat_title" position="{tx},{hp}" size="{tw},{hh}" font="{f_bold};{f_hdr}" foregroundColor="{title_c}" halign="right" valign="center" transparent="1" zPosition="4" />

        <widget name="dhikr_title" position="{px},{title_y}" size="{iw},{th}" font="{f_bold};{f_title}" foregroundColor="{accent}" halign="center" valign="center" transparent="1" zPosition="4" />
        <widget name="dhikr_text" position="{px},{body_y}" size="{iw},{body_h}" font="{f_main};{f_body}" foregroundColor="{body_c}" halign="center" valign="center" transparent="1" zPosition="4" />
        <widget name="dhikr_ref" position="{px},{ref_y}" size="{iw},{rh}" font="{f_main};{f_meta}" foregroundColor="{meta_c}" halign="center" valign="center" transparent="1" zPosition="4" />
        {nav_markup}
    </screen>
    """.format(
        sw=sw, sh=sh, title=PLUGIN_NAME, sbg=screen_bg, bg_markup=bg_markup, nav_markup=nav_markup,
        title_c=c["title"], meta_c=c["meta"], body_c=c["body"], accent=c["accent"],
        px=px, hp=max(8, (hdr_h - _scaled(64, dw)) // 2), tx=px + int(iw * 0.28), tw=int(iw * 0.72), hh=_scaled(64, dw),
        cp=max(12, (hdr_h - _scaled(48, dw)) // 2), cw=int(iw * 0.26), ch=_scaled(48, dw),
        title_y=title_y, iw=iw, th=_scaled(76, dw),
        body_y=body_y, body_h=body_h, ref_y=ref_y, rh=_scaled(60, dw),
        f_hdr=f_hdr, f_title=f_title, f_body=f_body, f_main=FONT_MAIN, f_bold=FONT_BOLD, f_meta=f_meta,
    )


def desktop_limit(total):
    return max(320, int(total) - 60)


class AdhkarOverlay(Screen):
    """WQHD / FHD adaptive on-screen Adhkar overlay with MENU key bound to settings."""

    def __init__(self, session, category="morning", items=None, auto_close=True):
        self.skin = build_dynamic_overlay_skin()
        Screen.__init__(self, session)
        self.category = category
        self.adhkar_data = load_adhkar_data()
        # IMPORTANT: NEVER assign self.items (shadows dict.items() used by Screen.deleteGUIScreen!)
        self.dhikr_list = list(items) if items else list(self.adhkar_data.get(category) or self.adhkar_data.get("morning") or [])
        self.dhikr_index = 0
        self.auto_close = auto_close
        self.shown_count = 0
        self.max_cycle = int(config.plugins.adhkar.cycle_count.value)
        self._active_updater = None
        self._is_closed = False
        self._pixmap_cache = {}

        self["dhikr_img"] = Pixmap()
        self["dhikr_title"] = Label("")
        self["dhikr_clock"] = Label("")
        self["dhikr_body"] = Label("")
        self["dhikr_meta"] = Label("")
        self["menu_badge"] = Label("")
        self["menu_hint_ar"] = Label("")
        self["update_hint_ar"] = Label("")

        self["actions"] = ActionMap(
            ["OkCancelActions", "DirectionActions", "ColorActions", "MenuActions"],
            {
                "ok": self.next_dhikr,
                "right": self.next_dhikr,
                "left": self.prev_dhikr,
                "cancel": self.close_overlay,
                "red": self.close_overlay,
                "green": self.check_update,
                "yellow": self.switch_category,
                "blue": self.open_browser,
                "menu": self.open_settings,
            },
            0,
        )

        self.cycle_timer = eTimer()
        self._cycle_conn, self._cycle_mode = _bind_timer(self.cycle_timer, self._on_timer_tick)

        self.onLayoutFinish.append(self._render_current)
        self.onClose.append(self._cleanup_on_close)
        if self.auto_close and self.dhikr_list:
            duration_ms = int(config.plugins.adhkar.display_duration.value) * 1000
            try:
                self.cycle_timer.start(duration_ms, False)
            except Exception as exc:
                _log_error("AdhkarOverlay.timer_start", exc)

    def _stop_timer(self):
        try:
            _stop_and_unbind_timer(self.cycle_timer, self._cycle_conn, self._cycle_mode, self._on_timer_tick)
        except Exception:
            pass
        self._cycle_conn = None

    def _cleanup_on_close(self):
        self._is_closed = True
        self._stop_timer()
        self.cycle_timer = None
        self._active_updater = None

    def close_overlay(self):
        if self._is_closed:
            return
        self._is_closed = True
        self._stop_timer()
        try:
            self.close()
        except Exception as exc:
            _log_error("AdhkarOverlay.close_overlay", exc)

    def _category_label(self):
        if self.category == "morning":
            return "أَذْكَارُ الصَّبَاحِ"
        if self.category == "evening":
            return "أَذْكَارُ الْمَسَاءِ"
        return "أَذْكَارٌ مُتَفَرِّقَةٌ"

    def _show_dhikr_pixmap(self, img_path):
        try:
            widget = self["dhikr_img"]
            inst = getattr(widget, "instance", None)
            if inst is None:
                return False
            try:
                inst.setScale(1)
            except Exception:
                pass
            if _LoadPixmap is not None:
                pm = self._pixmap_cache.get(img_path)
                if pm is None:
                    pm = _LoadPixmap(img_path)
                    if pm is not None:
                        self._pixmap_cache[img_path] = pm
                if pm is None:
                    return False
                inst.setPixmap(pm)
            else:
                inst.setPixmapFromFile(img_path)
            widget.show()
            return True
        except Exception as exc:
            _log_error("AdhkarOverlay._show_dhikr_pixmap", exc)
            return False

    def _hide_dhikr_pixmap(self):
        try:
            self["dhikr_img"].hide()
        except Exception:
            pass

    def _render_current(self):
        if self._is_closed:
            return
        try:
            if not self.dhikr_list:
                self._hide_dhikr_pixmap()
                self["dhikr_title"].setText(shape_ar("أذكار اليوم والليلة"))
                self["dhikr_body"].setText(shape_ar("لا توجد أذكار مفعلة في هذا القسم."))
                self["dhikr_meta"].setText("")
                self["dhikr_clock"].setText("")
                self["menu_badge"].setText("MENU")
                self["menu_hint_ar"].setText(shape_ar("الإعدادات"))
                self["update_hint_ar"].setText(shape_ar("تحديث"))
                return

            item = self.dhikr_list[self.dhikr_index % len(self.dhikr_list)]

            if _is_enabled(config.plugins.adhkar.show_clock):
                self["dhikr_clock"].setText(datetime.now().strftime("%H:%M"))
            else:
                self["dhikr_clock"].setText("")

            # Primary path: crystal-clear HarfBuzz/Pango/Cairo pre-rendered PNG with PERFECT Arabic tashkeel!
            # Works identically on EGAMI X OS, OpenATV, OpenPLi, OpenBH, VTi, Pure2 regardless of system font!
            img_path = _dhikr_img_path(item.get("id", "")) if _is_enabled(config.plugins.adhkar.show_tashkeel) else ""
            if img_path and self._show_dhikr_pixmap(img_path):
                self["dhikr_title"].setText("")
                self["dhikr_body"].setText("")
                self["dhikr_meta"].setText("")
                self["menu_badge"].setText("")
                self["menu_hint_ar"].setText("")
                self["update_hint_ar"].setText("")
                return

            # Fallback path (custom user-added dhikr or when tashkeel is switched off)
            self._hide_dhikr_pixmap()
            item_title = item.get("title", "")
            title_line = self._category_label() + " : " + item_title if item_title else self._category_label()
            self["dhikr_title"].setText(shape_ar(title_line, is_dhikr=True))
            self["dhikr_body"].setText(shape_ar(item.get("text", ""), is_dhikr=True))

            meta_parts = []
            if _is_enabled(config.plugins.adhkar.show_source) and item.get("reference"):
                ref_clean = str(item.get("reference", "")).replace(" · ", "، ").replace("·", "،")
                meta_parts.append(ref_clean)
            if _is_enabled(config.plugins.adhkar.show_repeat):
                meta_parts.append("التكرار: " + str(item.get("repeat", 1)))
            self["dhikr_meta"].setText(shape_ar("، ".join(meta_parts), is_dhikr=True))

            if _is_enabled(config.plugins.adhkar.show_menu_hint):
                self["menu_badge"].setText("MENU")
                self["menu_hint_ar"].setText(shape_ar("الإعدادات"))
                self["update_hint_ar"].setText(shape_ar("تحديث"))
            else:
                self["menu_badge"].setText("")
                self["menu_hint_ar"].setText("")
                self["update_hint_ar"].setText("")
        except Exception as exc:
            _log_error("AdhkarOverlay._render_current", exc)

    def _on_timer_tick(self):
        if self._is_closed or not self.dhikr_list:
            return
        self.shown_count += 1
        if self.auto_close and self.shown_count >= self.max_cycle:
            self.close_overlay()
            return
        self.dhikr_index = (self.dhikr_index + 1) % len(self.dhikr_list)
        self._render_current()

    def next_dhikr(self):
        if not self._is_closed and self.dhikr_list:
            self.dhikr_index = (self.dhikr_index + 1) % len(self.dhikr_list)
            self._render_current()

    def prev_dhikr(self):
        if not self._is_closed and self.dhikr_list:
            self.dhikr_index = (self.dhikr_index - 1) % len(self.dhikr_list)
            self._render_current()

    def switch_category(self):
        if self._is_closed:
            return
        order = ["morning", "evening", "periodic"]
        next_idx = (order.index(self.category) + 1) % len(order) if self.category in order else 0
        self.category = order[next_idx]
        self.dhikr_list = list(self.adhkar_data.get(self.category) or [])
        self.dhikr_index = 0
        self._render_current()

    def open_settings(self):
        if self._is_closed:
            return
        self._stop_timer()
        try:
            self.session.openWithCallback(self._after_settings, AdhkarSetup)
        except Exception as exc:
            _log_error("AdhkarOverlay.open_settings", exc)
            try:
                self.session.open(MessageBox, shape_ar("تعذر فتح الإعدادات."), MessageBox.TYPE_ERROR, timeout=5)
            except Exception:
                pass

    def _after_settings(self, result=None):
        if self._is_closed:
            return
        try:
            self._render_current()
        except Exception as exc:
            _log_error("AdhkarOverlay._after_settings", exc)

    def open_browser(self):
        if self._is_closed:
            return
        self._stop_timer()
        try:
            self.session.open(AdhkarBrowserScreen, category=self.category)
        except Exception as exc:
            _log_error("AdhkarOverlay.open_browser", exc)

    def check_update(self):
        if self._is_closed:
            return
        try:
            self._active_updater = AdhkarAutoUpdater(self.session, silent=False)
            self._active_updater.start_check()
        except Exception as exc:
            _log_error("AdhkarOverlay.check_update", exc)


class AdhkarBrowserScreen(Screen):
    """Full-screen WQHD / FHD browser for morning, evening, and periodic Adhkar."""

    def __init__(self, session, category="morning"):
        self.skin = build_dynamic_browser_skin()
        Screen.__init__(self, session)
        self.data = load_adhkar_data()
        self.category = category
        self.index = 0

        self["cat_title"] = Label("")
        self["counter"] = Label("")
        self["dhikr_title"] = Label("")
        self["dhikr_text"] = Label("")
        self["dhikr_ref"] = Label("")
        if not _skin_image_path("browser"):
            self["nav_hint"] = Label(shape_ar("يمين أو يسار: التالي والسابق، الأصفر: تبديل القسم، القائمة: الإعدادات"))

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
            0,
        )
        self.onLayoutFinish.append(self._refresh)

    def _items(self):
        return self.data.get(self.category) or []

    def _refresh(self):
        try:
            cat_names = {
                "morning": "أَذْكَارُ الصَّبَاحِ",
                "evening": "أَذْكَارُ الْمَسَاءِ",
                "periodic": "أَذْكَارٌ مُتَفَرِّقَةٌ",
            }
            self["cat_title"].setText(shape_ar(cat_names.get(self.category, "الأذكار"), is_dhikr=True))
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
            self["dhikr_title"].setText(shape_ar(item.get("title", ""), is_dhikr=True))
            self["dhikr_text"].setText(shape_ar(item.get("text", ""), is_dhikr=True))
            ref_clean = str(item.get("reference", "")).replace(" · ", "، ").replace("·", "،")
            ref_line = ref_clean + "، التكرار: " + str(item.get("repeat", 1))
            self["dhikr_ref"].setText(shape_ar(ref_line, is_dhikr=True))
        except Exception as exc:
            _log_error("AdhkarBrowserScreen._refresh", exc)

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
        try:
            self.session.open(AdhkarSetup)
        except Exception as exc:
            _log_error("AdhkarBrowserScreen.open_setup", exc)


class AdhkarSetup(ConfigListScreen, Screen):
    """WQHD / FHD Settings Screen (100% crash-safe, zero ConfigClock/ConfigText/URL exposure)."""

    def __init__(self, session):
        self.skin = build_dynamic_setup_skin()
        Screen.__init__(self, session)
        self.setup_title = PLUGIN_NAME
        self.cfg = config.plugins.adhkar
        self._active_updater = None
        self._is_closed = False

        dw, dh = _get_desktop_size()
        res_tag = "WQHD" if dw >= 2400 else ("FHD" if dw >= 1800 else "HD")

        def _section_sep(label):
            return getConfigListEntry(
                shape_ar("━━  " + label + "  ━━"),
                ConfigSelection(default="sec", choices=[("sec", "")]),
            )

        self._editable_entries = [
            self.cfg.enable_morning,
            self.cfg.morning_hour,
            self.cfg.morning_minute,
            self.cfg.enable_evening,
            self.cfg.evening_hour,
            self.cfg.evening_minute,
            self.cfg.enable_periodic,
            self.cfg.periodic_interval,
            self.cfg.display_duration,
            self.cfg.cycle_count,
            self.cfg.theme,
            self.cfg.position_preset,
            self.cfg.pos_x,
            self.cfg.pos_y,
            self.cfg.box_width,
            self.cfg.box_height,
            self.cfg.title_font_size,
            self.cfg.body_font_size,
            self.cfg.meta_font_size,
            self.cfg.opacity,
            self.cfg.text_align,
            self.cfg.show_tashkeel,
            self.cfg.arabic_mode,
            self.cfg.show_clock,
            self.cfg.show_repeat,
            self.cfg.show_source,
            self.cfg.show_menu_hint,
            self.cfg.auto_update_check,
        ]

        self.list = [
            _section_sep("أوقات التنبيهات والجدولة"),
            getConfigListEntry(shape_ar("تفعيل تنبيه أذكار الصباح"), self.cfg.enable_morning),
            getConfigListEntry(shape_ar("ساعة أذكار الصباح (0 حتى 23)"), self.cfg.morning_hour),
            getConfigListEntry(shape_ar("دقيقة أذكار الصباح (0 حتى 59)"), self.cfg.morning_minute),
            getConfigListEntry(shape_ar("تفعيل تنبيه أذكار المساء"), self.cfg.enable_evening),
            getConfigListEntry(shape_ar("ساعة أذكار المساء (0 حتى 23)"), self.cfg.evening_hour),
            getConfigListEntry(shape_ar("دقيقة أذكار المساء (0 حتى 59)"), self.cfg.evening_minute),
            getConfigListEntry(shape_ar("تفعيل الذكر الدوري التلقائي"), self.cfg.enable_periodic),
            getConfigListEntry(shape_ar("الفترة بين الأذكار الدورية (دقيقة)"), self.cfg.periodic_interval),
            getConfigListEntry(shape_ar("مدة عرض كل ذكر (ثانية)"), self.cfg.display_duration),
            getConfigListEntry(shape_ar("عدد الأذكار في كل تنبيه"), self.cfg.cycle_count),

            _section_sep("المظهر والموضع والخطوط"),
            getConfigListEntry(shape_ar("سمة التصميم الزجاجي"), self.cfg.theme),
            getConfigListEntry(shape_ar("مكان ظهور الأذكار على الشاشة"), self.cfg.position_preset),
            getConfigListEntry(shape_ar("إحداثي X للموضع المخصص"), self.cfg.pos_x),
            getConfigListEntry(shape_ar("إحداثي Y للموضع المخصص"), self.cfg.pos_y),
            getConfigListEntry(shape_ar("عرض نافذة الذكر (بكسل)"), self.cfg.box_width),
            getConfigListEntry(shape_ar("ارتفاع نافذة الذكر (بكسل)"), self.cfg.box_height),
            getConfigListEntry(shape_ar("حجم خط العنوان"), self.cfg.title_font_size),
            getConfigListEntry(shape_ar("حجم خط نص الذكر"), self.cfg.body_font_size),
            getConfigListEntry(shape_ar("حجم خط المصدر والساعة"), self.cfg.meta_font_size),
            getConfigListEntry(shape_ar("وضوح الخلفية (%)"), self.cfg.opacity),
            getConfigListEntry(shape_ar("محاذاة النص العربي"), self.cfg.text_align),

            _section_sep("التشكيل واللغة العربية"),
            getConfigListEntry(shape_ar("إظهار التشكيل الكامل (الشكل)"), self.cfg.show_tashkeel),
            getConfigListEntry(shape_ar("محرك عرض الحروف العربية (للنصوص المخصصة)"), self.cfg.arabic_mode),
            getConfigListEntry(shape_ar("إظهار الساعة داخل شاشة الذكر"), self.cfg.show_clock),
            getConfigListEntry(shape_ar("إظهار عدد التكرار"), self.cfg.show_repeat),
            getConfigListEntry(shape_ar("إظهار المصدر"), self.cfg.show_source),
            getConfigListEntry(shape_ar("إظهار تلميح زر الإعدادات"), self.cfg.show_menu_hint),

            _section_sep("النظام والتحديث التلقائي"),
            getConfigListEntry(shape_ar("فحص التحديث تلقائياً عند التشغيل"), self.cfg.auto_update_check),
        ]

        self.onChangedEntry = []
        ConfigListScreen.__init__(self, self.list, session=session)

        if not _skin_image_path("setup"):
            self["header_title"] = Label(shape_ar("إعدادات أذكار اليوم والليلة"))
            self["header_version"] = Label("v" + PLUGIN_VERSION + " | " + res_tag)
            self["status_bar"] = Label(shape_ar("الأخضر: حفظ، الأصفر: معاينة فورية، الأزرق: فحص التحديث"))
            self["key_red"] = Label(shape_ar("إلغاء"))
            self["key_green"] = Label(shape_ar("حفظ"))
            self["key_yellow"] = Label(shape_ar("معاينة فورية"))
            self["key_blue"] = Label(shape_ar("تحديث تلقائي"))

        # Keep priority 0 and DO NOT intercept OK/arrows/digits so ConfigListScreen handles editing natively
        self["setupActions"] = ActionMap(
            ["SetupActions", "ColorActions", "MenuActions"],
            {
                "cancel": self.close_without_save,
                "save": self.save_settings,
                "red": self.close_without_save,
                "green": self.save_settings,
                "yellow": self.preview_overlay,
                "blue": self.check_update_now,
                "menu": self.open_browser,
            },
            0,
        )

    def changedEntry(self):
        for cb in self.onChangedEntry:
            try:
                cb()
            except Exception:
                pass

    def getCurrentEntry(self):
        try:
            current = self["config"].getCurrent()
            return current[0] if current else ""
        except Exception:
            return ""

    def getCurrentValue(self):
        try:
            current = self["config"].getCurrent()
            return str(current[1].getText()) if current and len(current) > 1 else ""
        except Exception:
            return ""

    def keySave(self):
        self.save_settings()

    def keyCancel(self):
        self.close_without_save()

    def _save_all_safe(self):
        saved_ok = True
        for item in self._editable_entries:
            try:
                if item is not None and hasattr(item, "save"):
                    item.save()
            except Exception as exc:
                saved_ok = False
                _log_error("AdhkarSetup._save_all_safe.item", exc)
        try:
            configfile.save()
        except Exception as exc:
            saved_ok = False
            _log_error("AdhkarSetup._save_all_safe.configfile", exc)
        return saved_ok

    def save_settings(self):
        if getattr(self, "_is_closed", False):
            return
        try:
            ok = self._save_all_safe()
            msg = "تم حفظ الإعدادات بنجاح." if ok else "تم الحفظ مع وجود ملاحظة في السجل."
            self.session.openWithCallback(
                self._after_msg_close,
                MessageBox,
                shape_ar(msg),
                MessageBox.TYPE_INFO,
                timeout=2,
            )
        except Exception as exc:
            _log_error("AdhkarSetup.save_settings", exc)
            self._safe_close(False)

    def _safe_close(self, result=False):
        if getattr(self, "_is_closed", False):
            return
        self._is_closed = True
        try:
            self.close(result)
        except Exception as exc:
            _log_error("AdhkarSetup._safe_close", exc)

    def _after_msg_close(self, _res=None):
        self._safe_close(True)

    def close_without_save(self):
        if getattr(self, "_is_closed", False):
            return
        for item in self._editable_entries:
            try:
                if item is not None and hasattr(item, "cancel"):
                    item.cancel()
            except Exception:
                pass
        self._safe_close(False)

    def preview_overlay(self):
        self._save_all_safe()
        try:
            hour = datetime.now().hour
            cat = "morning" if 4 <= hour < 14 else "evening"
            self.session.open(AdhkarOverlay, category=cat, auto_close=False)
        except Exception as exc:
            _log_error("AdhkarSetup.preview_overlay", exc)
            self.session.open(
                MessageBox,
                shape_ar("تعذر فتح المعاينة الفورية."),
                MessageBox.TYPE_ERROR,
                timeout=4,
            )

    def open_browser(self):
        try:
            self.session.open(AdhkarBrowserScreen, category="morning")
        except Exception as exc:
            _log_error("AdhkarSetup.open_browser", exc)

    def check_update_now(self):
        self._save_all_safe()
        try:
            self._active_updater = AdhkarAutoUpdater(self.session, silent=False)
            self._active_updater.start_check()
        except Exception as exc:
            _log_error("AdhkarSetup.check_update_now", exc)


class AdhkarScheduler(object):
    """Background timer checking morning, evening, and periodic reminders."""

    def __init__(self, session):
        self.session = session
        self.last_morning_date = None
        self.last_evening_date = None
        self.last_periodic_ts = time.time()
        self.timer = eTimer()
        self._conn, self._timer_mode = _bind_timer(self.timer, self._tick)
        try:
            self.timer.start(30000, False)
        except Exception as exc:
            _log_error("AdhkarScheduler.timer_start", exc)

        self.boot_updater = None
        self.boot_timer = None
        self._boot_conn = None
        self._boot_mode = "none"
        if _is_enabled(config.plugins.adhkar.auto_update_check):
            self.boot_updater = AdhkarAutoUpdater(session, silent=True)
            self.boot_timer = eTimer()
            self._boot_conn, self._boot_mode = _bind_timer(self.boot_timer, self._run_boot_update)
            try:
                self.boot_timer.start(45000, True)
            except Exception as exc:
                _log_error("AdhkarScheduler.boot_timer_start", exc)

    def _run_boot_update(self):
        try:
            _stop_and_unbind_timer(self.boot_timer, self._boot_conn, self._boot_mode, self._run_boot_update)
        except Exception:
            pass
        self._boot_conn = None
        try:
            if self.boot_updater is not None:
                self.boot_updater.start_check()
        except Exception as exc:
            _log_error("AdhkarScheduler._run_boot_update", exc)

    def _tick(self):
        try:
            now = datetime.now()
            today = now.strftime("%Y-%m-%d")

            try:
                current = self.session.current_dialog
                if isinstance(current, (AdhkarOverlay, AdhkarSetup, AdhkarBrowserScreen)):
                    return
            except Exception:
                pass

            if (
                _is_enabled(config.plugins.adhkar.enable_morning)
                and self.last_morning_date != today
                and now.hour == int(config.plugins.adhkar.morning_hour.value)
                and now.minute == int(config.plugins.adhkar.morning_minute.value)
            ):
                self.last_morning_date = today
                self.session.open(AdhkarOverlay, category="morning", auto_close=True)
                return

            if (
                _is_enabled(config.plugins.adhkar.enable_evening)
                and self.last_evening_date != today
                and now.hour == int(config.plugins.adhkar.evening_hour.value)
                and now.minute == int(config.plugins.adhkar.evening_minute.value)
            ):
                self.last_evening_date = today
                self.session.open(AdhkarOverlay, category="evening", auto_close=True)
                return

            if _is_enabled(config.plugins.adhkar.enable_periodic):
                interval_sec = int(config.plugins.adhkar.periodic_interval.value) * 60
                if time.time() - self.last_periodic_ts >= interval_sec:
                    self.last_periodic_ts = time.time()
                    self.session.open(AdhkarOverlay, category="periodic", auto_close=True)
        except Exception as exc:
            _log_error("AdhkarScheduler._tick", exc)


_scheduler_instance = None


def autostart(reason, **kwargs):
    global _scheduler_instance
    if reason == 0 and "session" in kwargs and _scheduler_instance is None:
        try:
            _scheduler_instance = AdhkarScheduler(kwargs["session"])
        except Exception as exc:
            _log_error("autostart", exc)


def main(session, **kwargs):
    try:
        hour = datetime.now().hour
        default_cat = "morning" if 4 <= hour < 14 else "evening"
        session.open(AdhkarOverlay, category=default_cat, auto_close=False)
    except Exception as exc:
        _log_error("main", exc)
        session.open(MessageBox, shape_ar("حدث خطأ أثناء فتح البلوجن."), MessageBox.TYPE_ERROR, timeout=5)


def main_settings(session, **kwargs):
    try:
        session.open(AdhkarSetup)
    except Exception as exc:
        _log_error("main_settings", exc)
        session.open(MessageBox, shape_ar("حدث خطأ أثناء فتح الإعدادات."), MessageBox.TYPE_ERROR, timeout=5)


def menu_entry(menuid, **kwargs):
    if menuid == "mainmenu":
        return [(PLUGIN_NAME, main_settings, "adhkar_setup", 46)]
    return []


def Plugins(**kwargs):
    return [
        PluginDescriptor(
            name=PLUGIN_NAME,
            description="أذكار الصباح والمساء بدقة WQHD / Full HD مع التشكيل الكامل وزر MENU للإعدادات",
            where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU],
            icon="plugin.png",
            fnc=main,
        ),
        PluginDescriptor(
            name=PLUGIN_NAME + " (إعدادات)",
            description="ضبط أوقات التنبيهات وحجم الخطوط ومكان العرض والتحديث التلقائي",
            where=PluginDescriptor.WHERE_MENU,
            fnc=menu_entry,
        ),
        PluginDescriptor(
            where=PluginDescriptor.WHERE_SESSIONSTART,
            fnc=autostart,
        ),
    ]
