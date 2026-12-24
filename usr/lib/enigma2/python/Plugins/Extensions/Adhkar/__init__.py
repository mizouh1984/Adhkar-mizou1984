# -*- coding: utf-8 -*-
from __future__ import absolute_import

import base64

PLUGIN_VERSION = "1.0.7"
PLUGIN_NAME = "Adhkar-mizou1984"
_UPD_FEED = "aHR0cHM6Ly9yYXcuZ2l0aHVidXNlcmNvbnRlbnQuY29tL21pem91aDE5ODQvQWRoa2FyLW1pem91MTk4NC9tYWluL3ZlcnNpb24uanNvbg=="


def get_update_feed_url():
    try:
        return base64.b64decode(_UPD_FEED).decode("utf-8")
    except Exception:
        return ""
