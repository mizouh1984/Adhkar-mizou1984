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
from Components.config import (
    ConfigEnableDisable,
    ConfigInteger,
    ConfigSelection,
    ConfigSubsection,
    config,
    configfile,
    getConfigListEntry,
)
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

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


# Arabic reshaper configured to KEEP ALL harakat / tashkeel accurately above/below letters
_ARABIC_RESHAPER = None
_BIDI_GET_DISPLAY = None
try:
    from arabic_reshaper import ArabicReshaper
    from bidi.algorithm import get_display as _bidi_display

    _ARABIC_RESHAPER = ArabicReshaper(
        configuration={
            "delete_harakat": False,
            "support_ligatures": True,
            "shift_harakat_position": False,
            "use_unshaped_instead_of_isolated": False,
        }
    )
    _BIDI_GET_DISPLAY = _bidi_display
except Exception:
    try:
        import arabic_reshaper as _legacy_reshaper
        from bidi.algorithm import get_display as _bidi_display

        _ARABIC_RESHAPER = _legacy_reshaper
        _BIDI_GET_DISPLAY = _bidi_display
    except Exception:
        _ARABIC_RESHAPER = None
        _BIDI_GET_DISPLAY = None

_HARAKAT_RE = re.compile(u"[\u064B-\u065F\u0670\u06D6-\u06ED]")

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))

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


def _register_arabic_font():
    candidates = [
        os.path.join(PLUGIN_DIR, "fonts", "Amiri-Regular.ttf"),
        os.path.join(PLUGIN_DIR, "fonts", "ScheherazadeNew-Regular.ttf"),
        "/usr/share/fonts/Amiri-Regular.ttf",
        "/usr/share/fonts/ScheherazadeNew-Regular.ttf",
        "/usr/share/fonts/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/ae_AlHor.ttf",
        "/usr/share/fonts/ae_AlMothnna.ttf",
        "/usr/share/fonts/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                addFont(path, "AdhkarFont", 100, False)
                return path
            except Exception:
                pass
    return None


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


REGISTERED_FONT = _register_arabic_font()
FONT_MAIN = "AdhkarFont" if REGISTERED_FONT else "Regular"


# Persistent Enigma2 configuration (WQHD 2560x1440 baseline, rock-solid ConfigInteger/Selection only — zero ConfigClock/ConfigText crashes)
config.plugins.adhkar = ConfigSubsection()
config.plugins.adhkar.enable_morning = ConfigEnableDisable(default=True)
config.plugins.adhkar.morning_hour = ConfigInteger(default=6, limits=(0, 23))
config.plugins.adhkar.morning_minute = ConfigInteger(default=30, limits=(0, 59))
config.plugins.adhkar.enable_evening = ConfigEnableDisable(default=True)
config.plugins.adhkar.evening_hour = ConfigInteger(default=17, limits=(0, 23))
config.plugins.adhkar.evening_minute = ConfigInteger(default=45, limits=(0, 59))
config.plugins.adhkar.enable_periodic = ConfigEnableDisable(default=True)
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
config.plugins.adhkar.show_tashkeel = ConfigEnableDisable(default=True)
config.plugins.adhkar.use_reshaper = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_clock = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_menu_hint = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_repeat = ConfigEnableDisable(default=True)
config.plugins.adhkar.show_source = ConfigEnableDisable(default=True)
config.plugins.adhkar.auto_update_check = ConfigEnableDisable(default=True)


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

    if is_dhikr and not config.plugins.adhkar.show_tashkeel.value:
        try:
            value = _HARAKAT_RE.sub("", value)
        except Exception:
            pass

    if config.plugins.adhkar.use_reshaper.value and _ARABIC_RESHAPER is not None and _BIDI_GET_DISPLAY is not None:
        try:
            reshaped = _ARABIC_RESHAPER.reshape(value)
            return _BIDI_GET_DISPLAY(reshaped)
        except Exception:
            return value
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
        "setup_bg": "#00" + theme["bg"].lstrip("#"),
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

    b_thick = max(2, _scaled(4, dw))
    pad = _scaled(52, dw)
    iw = max(260, w - pad * 2)
    t_size = max(18, _scaled(int(config.plugins.adhkar.title_font_size.value), dw))
    b_size = max(20, _scaled(int(config.plugins.adhkar.body_font_size.value), dw))
    m_size = max(14, _scaled(int(config.plugins.adhkar.meta_font_size.value), dw))
    hint_size = max(14, m_size - 2)
    t_h = max(40, int(t_size * 1.75))
    f_h = max(32, int(m_size * 1.95))
    top_pad = _scaled(22, dw)
    body_y = top_pad + t_h + _scaled(12, dw)
    body_h = max(84, h - body_y - f_h - _scaled(18, dw))
    footer_y = h - f_h - _scaled(14, dw)
    align = config.plugins.adhkar.text_align.value

    return """
    <screen name="AdhkarOverlay" position="{x},{y}" size="{w},{h}" flags="wfNoBorder" backgroundColor="{bg}">
        <eLabel position="0,0" size="{w},{bt}" backgroundColor="{border}" />
        <eLabel position="0,{h_b}" size="{w},{bt}" backgroundColor="{border}" />
        <eLabel position="0,0" size="{bt},{h}" backgroundColor="{border}" />
        <eLabel position="{w_r},0" size="{bt},{h}" backgroundColor="{border}" />
        <widget name="dhikr_title" position="{pad},{top_pad}" size="{title_w},{t_h}" font="{f_main};{t_size}" foregroundColor="{title_c}" halign="{align}" valign="center" transparent="1" />
        <widget name="dhikr_clock" position="{clock_x},{top_pad}" size="{clock_w},{t_h}" font="Regular;{m_size}" foregroundColor="{meta_c}" halign="left" valign="center" transparent="1" />
        <eLabel position="{pad},{div1_y}" size="{iw},2" backgroundColor="{divider}" />
        <widget name="dhikr_body" position="{pad},{body_y}" size="{iw},{body_h}" font="{f_main};{b_size}" foregroundColor="{body_c}" halign="{align}" valign="center" transparent="1" />
        <eLabel position="{pad},{div2_y}" size="{iw},2" backgroundColor="{divider}" />
        <widget name="dhikr_meta" position="{pad},{footer_y}" size="{meta_w},{f_h}" font="Regular;{m_size}" foregroundColor="{meta_c}" halign="right" valign="center" transparent="1" />
        <widget name="menu_hint" position="{hint_x},{footer_y}" size="{hint_w},{f_h}" font="Regular;{hint_size}" foregroundColor="{title_c}" halign="left" valign="center" transparent="1" />
    </screen>
    """.format(
        x=x, y=y, w=w, h=h, bt=b_thick, h_b=max(0, h - b_thick), w_r=max(0, w - b_thick),
        bg=c["bg"], border=c["border"], divider=c["divider"],
        title_c=c["title"], body_c=c["body"], meta_c=c["meta"],
        pad=pad, top_pad=top_pad, iw=iw, f_main=FONT_MAIN,
        title_w=int(iw * 0.74), clock_x=pad + int(iw * 0.76), clock_w=int(iw * 0.24),
        t_size=t_size, b_size=b_size, m_size=m_size, hint_size=hint_size,
        t_h=t_h, f_h=f_h, body_y=body_y, body_h=body_h, footer_y=footer_y,
        div1_y=top_pad + t_h + 4, div2_y=max(0, footer_y - 8),
        meta_w=int(iw * 0.56), hint_x=pad + int(iw * 0.58), hint_w=int(iw * 0.42),
        align=align,
    )


def build_dynamic_setup_skin():
    dw, dh = _get_desktop_size()
    c = _theme_colors()
    sw = min(_scaled(1820, dw), max(640, desktop_limit(dw)))
    sh = min(_scaled(1100, dw), max(480, desktop_limit(dh)))
    px = _scaled(64, dw)
    hdr_h = _scaled(108, dw)
    cfg_y = hdr_h + _scaled(30, dw)
    cfg_h = max(220, sh - cfg_y - _scaled(180, dw))
    status_y = cfg_y + cfg_h + _scaled(12, dw)
    div_y = status_y + _scaled(56, dw)
    btn_y = div_y + _scaled(18, dw)
    btn_h = _scaled(54, dw)
    bar_h = _scaled(36, dw)
    bar_w = max(8, _scaled(14, dw))
    iw = max(400, sw - px * 2)
    col_w = iw // 4
    f_hdr = max(22, _scaled(40, dw))
    f_meta = max(16, _scaled(26, dw))
    f_btn = max(16, _scaled(28, dw))

    return """
    <screen name="AdhkarSetup" position="center,center" size="{sw},{sh}" title="{title}" backgroundColor="{bg}">
        <eLabel position="0,0" size="{sw},{hdr_h}" backgroundColor="{divider}" />
        <widget name="header_title" position="{px},{hp}" size="{htw},{hh}" font="Regular;{f_hdr}" foregroundColor="{title_c}" halign="right" valign="center" transparent="1" />
        <widget name="header_version" position="{px},{vp}" size="{vw},{vh}" font="Regular;{f_meta}" foregroundColor="{meta_c}" halign="left" valign="center" transparent="1" />

        <widget name="config" position="{px},{cfg_y}" size="{iw},{cfg_h}" scrollbarMode="showOnDemand" />

        <widget name="status_bar" position="{px},{status_y}" size="{iw},{sh_bar}" font="Regular;{f_meta}" foregroundColor="{meta_c}" halign="center" valign="center" transparent="1" />

        <eLabel position="{px},{div_y}" size="{iw},2" backgroundColor="{divider}" />
        <eLabel position="{b0x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#00d9534f" />
        <widget name="key_red" position="{k0x},{btn_y}" size="{kw},{btn_h}" font="Regular;{f_btn}" foregroundColor="{body_c}" halign="left" valign="center" transparent="1" />

        <eLabel position="{b1x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#002ea06a" />
        <widget name="key_green" position="{k1x},{btn_y}" size="{kw},{btn_h}" font="Regular;{f_btn}" foregroundColor="{body_c}" halign="left" valign="center" transparent="1" />

        <eLabel position="{b2x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#00e0b248" />
        <widget name="key_yellow" position="{k2x},{btn_y}" size="{kw},{btn_h}" font="Regular;{f_btn}" foregroundColor="{body_c}" halign="left" valign="center" transparent="1" />

        <eLabel position="{b3x},{bbar_y}" size="{bar_w},{bar_h}" backgroundColor="#004a90d9" />
        <widget name="key_blue" position="{k3x},{btn_y}" size="{kw},{btn_h}" font="Regular;{f_btn}" foregroundColor="{body_c}" halign="left" valign="center" transparent="1" />
    </screen>
    """.format(
        sw=sw, sh=sh, title=PLUGIN_NAME, bg=c["setup_bg"], divider=c["divider"],
        title_c=c["title"], meta_c=c["meta"], body_c=c["body"],
        px=px, hdr_h=hdr_h, hp=_scaled(20, dw), htw=int(iw * 0.72), hh=_scaled(66, dw),
        vp=_scaled(30, dw), vw=int(iw * 0.28), vh=_scaled(46, dw),
        cfg_y=cfg_y, iw=iw, cfg_h=cfg_h,
        status_y=status_y, sh_bar=_scaled(46, dw), div_y=div_y,
        b0x=px, b1x=px + col_w, b2x=px + col_w * 2, b3x=px + col_w * 3,
        bbar_y=btn_y + max(2, (btn_h - bar_h) // 2), bar_w=bar_w, bar_h=bar_h,
        k0x=px + bar_w + 12, k1x=px + col_w + bar_w + 12,
        k2x=px + col_w * 2 + bar_w + 12, k3x=px + col_w * 3 + bar_w + 12,
        kw=max(100, col_w - bar_w - 20), btn_y=btn_y, btn_h=btn_h,
        f_hdr=f_hdr, f_meta=f_meta, f_btn=f_btn,
    )


def build_dynamic_browser_skin():
    dw, dh = _get_desktop_size()
    c = _theme_colors()
    sw = min(_scaled(1820, dw), desktop_limit(dw))
    sh = min(_scaled(1020, dw), desktop_limit(dh))
    px = _scaled(64, dw)
    hdr_h = _scaled(106, dw)
    iw = max(400, sw - px * 2)
    f_hdr = max(22, _scaled(40, dw))
    f_title = max(24, _scaled(44, dw))
    f_body = max(26, _scaled(int(config.plugins.adhkar.body_font_size.value) + 4, dw))
    f_meta = max(16, _scaled(28, dw))
    title_y = hdr_h + _scaled(40, dw)
    body_y = title_y + _scaled(92, dw)
    body_h = max(180, sh - body_y - _scaled(204, dw))
    ref_y = body_y + body_h + _scaled(22, dw)
    div_y = ref_y + _scaled(74, dw)
    hint_y = div_y + _scaled(18, dw)

    return """
    <screen name="AdhkarBrowserScreen" position="center,center" size="{sw},{sh}" title="{title}" backgroundColor="{bg}">
        <eLabel position="0,0" size="{sw},{hdr_h}" backgroundColor="{divider}" />
        <widget name="cat_title" position="{px},{hp}" size="{tw},{hh}" font="Regular;{f_hdr}" foregroundColor="{title_c}" halign="right" valign="center" transparent="1" />
        <widget name="counter" position="{px},{cp}" size="{cw},{ch}" font="Regular;{f_meta}" foregroundColor="{meta_c}" halign="left" valign="center" transparent="1" />

        <widget name="dhikr_title" position="{px},{title_y}" size="{iw},{th}" font="{f_main};{f_title}" foregroundColor="{accent}" halign="center" valign="center" transparent="1" />
        <widget name="dhikr_text" position="{px},{body_y}" size="{iw},{body_h}" font="{f_main};{f_body}" foregroundColor="{body_c}" halign="center" valign="center" transparent="1" />
        <widget name="dhikr_ref" position="{px},{ref_y}" size="{iw},{rh}" font="Regular;{f_meta}" foregroundColor="{meta_c}" halign="center" valign="center" transparent="1" />

        <eLabel position="{px},{div_y}" size="{iw},2" backgroundColor="{divider}" />
        <widget name="nav_hint" position="{px},{hint_y}" size="{iw},{hh_bot}" font="Regular;{f_meta}" foregroundColor="{title_c}" halign="center" valign="center" transparent="1" />
    </screen>
    """.format(
        sw=sw, sh=sh, title=PLUGIN_NAME, bg=c["setup_bg"], divider=c["divider"],
        title_c=c["title"], meta_c=c["meta"], body_c=c["body"], accent=c["accent"],
        px=px, hdr_h=hdr_h, hp=_scaled(20, dw), tw=int(iw * 0.72), hh=_scaled(64, dw),
        cp=_scaled(28, dw), cw=int(iw * 0.28), ch=_scaled(48, dw),
        title_y=title_y, iw=iw, th=_scaled(76, dw),
        body_y=body_y, body_h=body_h, ref_y=ref_y, rh=_scaled(60, dw),
        div_y=div_y, hint_y=hint_y, hh_bot=_scaled(58, dw),
        f_hdr=f_hdr, f_title=f_title, f_body=f_body, f_main=FONT_MAIN, f_meta=f_meta,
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

    def _render_current(self):
        if self._is_closed:
            return
        try:
            if not self.dhikr_list:
                self["dhikr_title"].setText(shape_ar(PLUGIN_NAME))
                self["dhikr_body"].setText(shape_ar("لا توجد أذكار مفعلة في هذا القسم."))
                self["dhikr_meta"].setText("")
                self["dhikr_clock"].setText("")
                self["menu_hint"].setText(shape_ar("MENU: الإعدادات"))
                return

            item = self.dhikr_list[self.dhikr_index % len(self.dhikr_list)]
            title_line = self._category_label() + " · " + item.get("title", "")
            self["dhikr_title"].setText(shape_ar(title_line, is_dhikr=True))
            self["dhikr_body"].setText(shape_ar(item.get("text", ""), is_dhikr=True))

            meta_parts = []
            if config.plugins.adhkar.show_source.value and item.get("reference"):
                meta_parts.append(item.get("reference"))
            if config.plugins.adhkar.show_repeat.value:
                meta_parts.append("التكرار: " + str(item.get("repeat", 1)))
            self["dhikr_meta"].setText(shape_ar("  ·  ".join(meta_parts), is_dhikr=True))

            if config.plugins.adhkar.show_clock.value:
                self["dhikr_clock"].setText(datetime.now().strftime("%H:%M"))
            else:
                self["dhikr_clock"].setText("")

            if config.plugins.adhkar.show_menu_hint.value:
                self["menu_hint"].setText(shape_ar("MENU: الإعدادات  ·  الأخضر: تحديث"))
            else:
                self["menu_hint"].setText("")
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
            ref_line = item.get("reference", "") + "  ·  التكرار: " + str(item.get("repeat", 1))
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

        self.list = [
            getConfigListEntry(shape_ar("تفعيل تنبيه أذكار الصباح"), self.cfg.enable_morning),
            getConfigListEntry(shape_ar("ساعة أذكار الصباح (0-23)"), self.cfg.morning_hour),
            getConfigListEntry(shape_ar("دقيقة أذكار الصباح (0-59)"), self.cfg.morning_minute),
            getConfigListEntry(shape_ar("تفعيل تنبيه أذكار المساء"), self.cfg.enable_evening),
            getConfigListEntry(shape_ar("ساعة أذكار المساء (0-23)"), self.cfg.evening_hour),
            getConfigListEntry(shape_ar("دقيقة أذكار المساء (0-59)"), self.cfg.evening_minute),
            getConfigListEntry(shape_ar("تفعيل الذكر الدوري التلقائي"), self.cfg.enable_periodic),
            getConfigListEntry(shape_ar("الفترة بين الأذكار الدورية (دقيقة)"), self.cfg.periodic_interval),
            getConfigListEntry(shape_ar("مدة عرض كل ذكر (ثانية)"), self.cfg.display_duration),
            getConfigListEntry(shape_ar("عدد الأذكار في كل تنبيه"), self.cfg.cycle_count),
            getConfigListEntry(shape_ar("مكان ظهور الأذكار على الشاشة"), self.cfg.position_preset),
            getConfigListEntry(shape_ar("إحداثي X للموضع المخصص"), self.cfg.pos_x),
            getConfigListEntry(shape_ar("إحداثي Y للموضع المخصص"), self.cfg.pos_y),
            getConfigListEntry(shape_ar("عرض نافذة الذكر (بكسل)"), self.cfg.box_width),
            getConfigListEntry(shape_ar("ارتفاع نافذة الذكر (بكسل)"), self.cfg.box_height),
            getConfigListEntry(shape_ar("حجم خط العنوان"), self.cfg.title_font_size),
            getConfigListEntry(shape_ar("حجم خط نص الذكر"), self.cfg.body_font_size),
            getConfigListEntry(shape_ar("حجم خط المصدر والساعة"), self.cfg.meta_font_size),
            getConfigListEntry(shape_ar("شفافية الخلفية (%)"), self.cfg.opacity),
            getConfigListEntry(shape_ar("سمة التصميم"), self.cfg.theme),
            getConfigListEntry(shape_ar("محاذاة النص العربي"), self.cfg.text_align),
            getConfigListEntry(shape_ar("إظهار التشكيل (الحركات فوق وتحت الكلمات)"), self.cfg.show_tashkeel),
            getConfigListEntry(shape_ar("معالجة ربط الحروف العربية"), self.cfg.use_reshaper),
            getConfigListEntry(shape_ar("إظهار الساعة داخل شاشة الذكر"), self.cfg.show_clock),
            getConfigListEntry(shape_ar("إظهار عدد التكرار"), self.cfg.show_repeat),
            getConfigListEntry(shape_ar("إظهار المصدر"), self.cfg.show_source),
            getConfigListEntry(shape_ar("إظهار تلميح زر MENU"), self.cfg.show_menu_hint),
            getConfigListEntry(shape_ar("فحص التحديث تلقائياً عند التشغيل"), self.cfg.auto_update_check),
        ]

        self.onChangedEntry = []
        ConfigListScreen.__init__(self, self.list, session=session)

        self["header_title"] = Label(shape_ar(PLUGIN_NAME + " — الإعدادات"))
        self["header_version"] = Label("v" + PLUGIN_VERSION + " · " + res_tag)
        self["status_bar"] = Label(shape_ar("الأخضر: حفظ · الأصفر: معاينة · الأزرق: تحديث تلقائي · MENU: الأذكار"))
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
        for entry in self.list:
            try:
                if entry and len(entry) > 1 and hasattr(entry[1], "save"):
                    entry[1].save()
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
        for entry in self.list:
            try:
                if entry and len(entry) > 1 and hasattr(entry[1], "cancel"):
                    entry[1].cancel()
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
        if config.plugins.adhkar.auto_update_check.value:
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
                config.plugins.adhkar.enable_morning.value
                and self.last_morning_date != today
                and now.hour == int(config.plugins.adhkar.morning_hour.value)
                and now.minute == int(config.plugins.adhkar.morning_minute.value)
            ):
                self.last_morning_date = today
                self.session.open(AdhkarOverlay, category="morning", auto_close=True)
                return

            if (
                config.plugins.adhkar.enable_evening.value
                and self.last_evening_date != today
                and now.hour == int(config.plugins.adhkar.evening_hour.value)
                and now.minute == int(config.plugins.adhkar.evening_minute.value)
            ):
                self.last_evening_date = today
                self.session.open(AdhkarOverlay, category="evening", auto_close=True)
                return

            if config.plugins.adhkar.enable_periodic.value:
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
