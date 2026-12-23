# -*- coding: utf-8 -*-
from __future__ import absolute_import

import io
import json
import os

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_JSON_PATH = os.path.join(PLUGIN_DIR, "adhkar_data.json")


def load_adhkar_data():
    try:
        with io.open(DATA_JSON_PATH, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"morning": [], "evening": [], "periodic": []}
