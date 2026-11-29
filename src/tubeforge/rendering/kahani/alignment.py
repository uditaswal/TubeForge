"""Moved to ``tubeforge.media.word_timing`` (shared by Story, Kahani and Docu). Kept as an alias so old imports and patches keep working.

This module *is* the new module (``sys.modules`` alias), so monkeypatching either name patches both.
"""
import sys

from tubeforge.media import word_timing as _module

sys.modules[__name__] = _module
