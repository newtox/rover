import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tuxdeck.config import Deck, normalize  # noqa: E402


@pytest.fixture
def deck():
    return Deck(normalize({}), save=lambda cfg: None)
