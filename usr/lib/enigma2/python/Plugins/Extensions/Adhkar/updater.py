# -*- coding: utf-8 -*-
from __future__ import absolute_import, print_function

import io
import json
import os
import ssl
import threading
import time

try:
    from urllib.request import Request, urlopen
except ImportError:
    from urllib2 import Request, urlopen

from enigma import eConsoleAppContainer, eTimer
from Screens.MessageBox import MessageBox
from Screens.Standby import TryQuitMainloop

from . import PLUGIN_VERSION, get_update_feed_url

PLUGIN_PACKAGE = "enigma2-plugin-extensions-adhkar-mizou1984"
PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_IPK_PATH = "/tmp/enigma2-plugin-extensions-adhkar-mizou1984-update.ipk"


def parse_version_tuple(version_str):
    parts = []
    for chunk in str(version_str or "0.0.0").strip().lstrip("vV").split("."):
        digits = "".join([c for c in chunk if c.isdigit()])
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _get_opkg_installed_version():
    status_path = "/var/lib/opkg/status"
    if not os.path.exists(status_path):
        return ""
    try:
        with io.open(status_path, "r", encoding="utf-8", errors="ignore") as handle:
            in_pkg = False
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    in_pkg = False
                    continue
                if stripped == "Package: " + PLUGIN_PACKAGE:
                    in_pkg = True
                elif in_pkg and stripped.startswith("Version:"):
                    return stripped.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def _get_data_json_version():
    data_path = os.path.join(PLUGIN_DIR, "adhkar_data.json")
    if not os.path.exists(data_path):
        return ""
    try:
        with io.open(data_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict):
            return str(payload.get("version", "")).strip()
    except Exception:
        pass
    return ""


def _get_installed_version():
    best_ver = str(PLUGIN_VERSION or "0.0.0").strip()
    best_tuple = parse_version_tuple(best_ver)
    for candidate in (_get_opkg_installed_version(), _get_data_json_version()):
        if not candidate:
            continue
        cand_tuple = parse_version_tuple(candidate)
        if cand_tuple > best_tuple:
            best_ver = candidate
            best_tuple = cand_tuple
    return best_ver


def _safe_fetch_bytes(url, timeout=12):
    headers = {
        "User-Agent": "Enigma2-Adhkar-Updater/" + _get_installed_version(),
        "Cache-Control": "no-cache",
    }
    req = Request(url, headers=headers)
    try:
        ctx = ssl.create_default_context()
        resp = urlopen(req, timeout=timeout, context=ctx)
    except Exception:
        ctx = ssl._create_unverified_context()
        resp = urlopen(req, timeout=timeout, context=ctx)
    data = resp.read()
    resp.close()
    return data


class AdhkarAutoUpdater(object):
    """Checks for newer plugin versions and installs updates silently via opkg."""

    def __init__(self, session, silent=False):
        self.session = session
        self.update_url = get_update_feed_url().strip()
        self.silent = silent
        self.container = eConsoleAppContainer()
        try:
            self._app_closed_conn = self.container.appClosed.connect(self._on_install_finished)
        except Exception:
            self.container.appClosed.append(self._on_install_finished)
        self._result = None
        self._pending_ipk_url = ""
        self._timer_mode = "none"
        self._timer_conn = None
        self._timer = eTimer()
        if hasattr(self._timer, "callback"):
            try:
                self._timer.callback.append(self._handle_result_ui)
                self._timer_mode = "callback"
            except Exception:
                pass
        if self._timer_mode == "none":
            try:
                self._timer_conn = self._timer.timeout.connect(self._handle_result_ui)
                self._timer_mode = "connect"
            except Exception:
                pass

    def _stop_poll_timer(self):
        try:
            if self._timer is not None:
                self._timer.stop()
                if self._timer_mode == "callback" and hasattr(self._timer, "callback"):
                    if self._handle_result_ui in self._timer.callback:
                        self._timer.callback.remove(self._handle_result_ui)
        except Exception:
            pass
        self._timer_conn = None

    def start_check(self):
        if not self.update_url:
            if not self.silent:
                self.session.open(
                    MessageBox,
                    "خدمة التحديث غير مفعلة حالياً.",
                    MessageBox.TYPE_INFO,
                    timeout=5,
                )
            return
        self._result = None
        try:
            self._timer.start(250, False)
        except Exception:
            return
        thread = threading.Thread(target=self._worker_check)
        thread.daemon = True
        thread.start()

    def _worker_check(self):
        try:
            sep = "&" if "?" in self.update_url else "?"
            feed_url = self.update_url + sep + "t=" + str(int(time.time() // 60))
            raw = _safe_fetch_bytes(feed_url, timeout=10)
            payload = json.loads(raw.decode("utf-8"))
            remote_ver = str(payload.get("version", "0.0.0")).strip()
            local_ver = _get_installed_version()
            ipk_url = str(payload.get("ipk_url", "")).strip()
            changelog = payload.get("changelog_ar", "")
            has_update = parse_version_tuple(remote_ver) > parse_version_tuple(local_ver)
            self._result = {
                "ok": True,
                "remote_version": remote_ver,
                "local_version": local_ver,
                "ipk_url": ipk_url,
                "changelog": changelog,
                "has_update": has_update,
            }
        except Exception:
            self._result = {"ok": False}

    def _handle_result_ui(self):
        if self._result is None:
            return
        self._stop_poll_timer()
        res = self._result or {}
        if not res.get("ok"):
            if not self.silent:
                msg = "تعذر التحقق من التحديثات.\nتأكد من اتصال الرسيفر بالإنترنت ثم حاول مرة أخرى."
                self.session.open(MessageBox, msg, MessageBox.TYPE_WARNING, timeout=8)
            return

        local_ver = res.get("local_version") or _get_installed_version()
        if not res.get("has_update"):
            if not self.silent:
                msg = "أنت تستخدم أحدث إصدار من البلوجن: v" + local_ver
                self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=6)
            return

        remote_ver = res.get("remote_version", "")
        changelog = res.get("changelog", "")
        self._pending_ipk_url = res.get("ipk_url", "")
        prompt = (
            "يتوفر تحديث جديد للبلوجن (v" + remote_ver + ")\n"
            "الإصدار الحالي: v" + local_ver + "\n\n"
            + (changelog + "\n\n" if changelog else "")
            + "هل ترغب في تحميل التحديث وتثبيته الآن تلقائياً؟"
        )
        self.session.openWithCallback(self._on_confirm_update, MessageBox, prompt, MessageBox.TYPE_YESNO)

    def _on_confirm_update(self, confirmed):
        if not confirmed:
            return
        ipk_url = self._pending_ipk_url
        if not ipk_url or not ipk_url.startswith("https://"):
            self.session.open(
                MessageBox,
                "تعذر العثور على ملف التحديث.",
                MessageBox.TYPE_ERROR,
                timeout=6,
            )
            return

        try:
            data = _safe_fetch_bytes(ipk_url, timeout=30)
            if len(data) < 256:
                raise ValueError("Invalid update package")
            with open(TMP_IPK_PATH, "wb") as handle:
                handle.write(data)
        except Exception:
            self.session.open(
                MessageBox,
                "فشل تحميل التحديث. حاول مرة أخرى لاحقاً.",
                MessageBox.TYPE_ERROR,
                timeout=8,
            )
            return

        cmd = "opkg install --force-overwrite --force-reinstall " + TMP_IPK_PATH
        self.container.execute(cmd)

    def _on_install_finished(self, retval):
        try:
            if os.path.exists(TMP_IPK_PATH):
                os.remove(TMP_IPK_PATH)
        except Exception:
            pass

        if retval == 0:
            self.session.openWithCallback(
                self._on_restart_gui,
                MessageBox,
                "تم تثبيت التحديث الجديد بنجاح.\nهل تريد إعادة تشغيل واجهة إنيجما 2 الآن؟",
                MessageBox.TYPE_YESNO,
            )
        else:
            self.session.open(
                MessageBox,
                "حدث خطأ أثناء تثبيت التحديث (رمز: " + str(retval) + ").",
                MessageBox.TYPE_ERROR,
                timeout=8,
            )

    def _on_restart_gui(self, confirmed):
        if confirmed:
            self.session.open(TryQuitMainloop, 3)
