# -*- coding: utf-8 -*-
from __future__ import absolute_import, print_function

import json
import os
import ssl
import threading

try:
    from urllib.request import Request, urlopen
except ImportError:
    from urllib2 import Request, urlopen

from enigma import eConsoleAppContainer, eTimer
from Screens.MessageBox import MessageBox
from Screens.Standby import TryQuitMainloop

from . import PLUGIN_VERSION, get_update_feed_url

TMP_IPK_PATH = "/tmp/enigma2-plugin-extensions-adhkar-mizou1984-update.ipk"


def parse_version_tuple(version_str):
    parts = []
    for chunk in str(version_str or "0.0.0").strip().lstrip("vV").split("."):
        digits = "".join([c for c in chunk if c.isdigit()])
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _safe_fetch_bytes(url, timeout=12):
    headers = {"User-Agent": "Enigma2-Adhkar-Updater/" + PLUGIN_VERSION}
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
            raw = _safe_fetch_bytes(self.update_url, timeout=10)
            payload = json.loads(raw.decode("utf-8"))
            remote_ver = str(payload.get("version", "0.0.0"))
            ipk_url = str(payload.get("ipk_url", "")).strip()
            changelog = payload.get("changelog_ar", "")
            has_update = parse_version_tuple(remote_ver) > parse_version_tuple(PLUGIN_VERSION)
            self._result = {
                "ok": True,
                "remote_version": remote_ver,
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

        if not res.get("has_update"):
            if not self.silent:
                msg = "أنت تستخدم أحدث إصدار من البلوجن: v" + PLUGIN_VERSION
                self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=6)
            return

        remote_ver = res.get("remote_version", "")
        changelog = res.get("changelog", "")
        self._pending_ipk_url = res.get("ipk_url", "")
        prompt = (
            "يتوفر تحديث جديد للبلوجن (v" + remote_ver + ")\n"
            "الإصدار الحالي: v" + PLUGIN_VERSION + "\n\n"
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
