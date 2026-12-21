import sys

import pytest

from o1evl import peakrss


def test_format_and_parse_round_trip():
    assert peakrss.parse_rss_line(peakrss.format_rss_line(123456)) == 123456


def test_parse_takes_last_value_and_ignores_noise():
    text = "max_rss_kb=1\nsome log line\n  max_rss_kb=42  \nother=7\n"
    assert peakrss.parse_rss_line(text) == 42


@pytest.mark.parametrize("text", ["", "nothing here", "max_rss_kb=", "max_rss_kb=abc", "rss=5"])
def test_parse_returns_none_without_valid_line(text):
    assert peakrss.parse_rss_line(text) is None


def test_ru_maxrss_units():
    assert peakrss.ru_maxrss_to_kb(2048, platform="linux") == 2048
    assert peakrss.ru_maxrss_to_kb(2048 * 1024, platform="darwin") == 2048


def test_main_requires_a_command():
    with pytest.raises(SystemExit):
        peakrss.main(["--"])


@pytest.mark.skipif(sys.platform == "win32", reason="resource module is Unix only")
def test_main_runs_child_and_writes_file(tmp_path):
    out = tmp_path / "run.rss"
    code = peakrss.main(
        ["--out", str(out), "--", sys.executable, "-c", "x = bytearray(20_000_000)"]
    )
    assert code == 0
    kb = peakrss.parse_rss_line(out.read_text())
    assert kb is not None and kb > 20_000  # the child touched ~20 MB


@pytest.mark.skipif(sys.platform == "win32", reason="resource module is Unix only")
def test_main_passes_through_exit_code():
    assert peakrss.main(["--", sys.executable, "-c", "raise SystemExit(3)"]) == 3
