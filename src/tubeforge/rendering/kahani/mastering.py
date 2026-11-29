"""Moved to ``tubeforge.media.mastering`` (shared by Story, Kahani and Docu). Kept as an alias so old imports and patches keep working.

This module *is* the new module (``sys.modules`` alias), so monkeypatching either name patches both.
"""
import sys

from tubeforge.media import mastering as _module

sys.modules[__name__] = _module
