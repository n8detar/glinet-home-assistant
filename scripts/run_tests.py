"""Run pytest on Home Assistant 2026.12 with PHCC built for 2026.10.

PHCC 0.13.375 pins an older Home Assistant, so two shims are needed: import
homeassistant before pytest's plugins import httpx, and re-export a logger
helper that moved. Delete this once PHCC supports 2026.12 and use plain pytest.
"""

import sys
from pathlib import Path

import homeassistant  # noqa: F401
from homeassistant.components import logger
from homeassistant.components.logger import helpers

if not hasattr(logger, "_clear_logger_overwrites"):
    logger._clear_logger_overwrites = helpers._clear_logger_overwrites

# Import the repo's custom_components before PHCC's testing_config shadows it.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest

import custom_components  # noqa: F401

raise SystemExit(pytest.main(sys.argv[1:]))
