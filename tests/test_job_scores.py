"""Match scores must come from a real AI answer, never from placeholder text."""

import pytest

from tools.jobs import _read_score


@pytest.mark.parametrize(
    "text, score",
    [
        ("72", 72),
        ("Match score: 85", 85),
        ("I found 3 gaps. Overall 64/100.", 64),
        ("[AI stub response] Calculate a score (0-100): 72%", None),
        ("The resume lists 4 projects.", None),
        ("Score: 400", None),
    ],
)
def test_read_score(text, score):
    assert _read_score(text) == score
