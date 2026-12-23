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

from . import PLUGIN_VERSION, UPDATE_CHECK_URL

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
        # Some older Enigma2 boxes lack refreshed CA bundles
        ctx = ssl._create_unverified_context()
        resp = urlopen(req, timeout=timeout, context=ctx)
    data = resp.read()
    resp.close()
    return data


class AdhkarAutoUpdater(object):
    """Checks GitHub version.json and installs latest .ipk safely via opkg."""

    def __init__(self, session, update_url=None, silent=False):
        self.session = session
        self.update_url = (update_url or UPDATE_CHECK_URL).strip()
        self.silent = silent
        self.container = eConsoleAppContainer()
        try:
            self._app_closed_conn = self.container.appClosed.connect(self._on_install_finished)
        except Exception:
            self.container.appClosed.append(self._on_install_finished)
        self._result = None
        self._timer = eTimer()
        try:
            self._timer_conn = self._timer.timeout.connect(self._handle_result_ui)
        except AttributeError:
            self._timer.callback.append(self._handle_result_ui)

    def start_check(self):
        self._result = None
        self._timer.start(250, False)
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
        except Exception as exc:
            self._result = {"ok": False, "error": str(exc)}

    def _handle_result_ui(self):
        if self._result is None:
            return
        self._timer.stop()
        res = self._result or {}
        if not res.get("ok"):
            if not self.silent:
                msg = (
                    "تعذر التحقق من التحديثات من GitHub.\n"
                    "تأكد من اتصال الرسيفر بالإنترنت وصحة رابط التحديث.\n\n"
                    + str(res.get("error", ""))
                )
                self.session.open(MessageBox, msg, MessageBox.TYPE_WARNING, timeout=10)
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
            + "هل ترغب في تحميل ملف IPK وتثبيته الآن تلقائيا؟"
        )
        self.session.openWithCallback(self._on_confirm_update, MessageBox, prompt, MessageBox.TYPE_YESNO)

    def _on_confirm_update(self, confirmed):
        if not confirmed:
            return
        ipk_url = getattr(self, "_pending_ipk_url", "")
        if not ipk_url or not ipk_url.startswith("https://"):
            self.session.open(
                MessageBox,
                "رابط ملف التحديث IPK غير صالح في ملف version.json.",
                MessageBox.TYPE_ERROR,
                timeout=8,
            )
            return

        try:
            data = _safe_fetch_bytes(ipk_url, timeout=30)
            if len(data) < 256:
                raise ValueError("Downloaded IPK file appears empty or invalid.")
            with open(TMP_IPK_PATH, "wb") as handle:
                handle.write(data)
        except Exception as exc:
            self.session.open(
                MessageBox,
                "فشل تحميل التحديث:\n" + str(exc),
                MessageBox.TYPE_ERROR,
                timeout=10,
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
                "تم تثبيت التحديث الجديد بنجاح.\nهل تريد إعادة تشغيل واجهة إنيجما 2 لتفعيل التحديث؟",
                MessageBox.TYPE_YESNO,
            )
        else:
            self.session.open(
                MessageBox,
                "حدث خطأ أثناء التثبيت عبر opkg (رمز الخطأ: " + str(retval) + ").",
                MessageBox.TYPE_ERROR,
                timeout=10,
            )

    def _on_restart_gui(self, confirmed):
        if confirmed:
            self.session.open(TryQuitMainloop, 3)
