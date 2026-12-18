"""CLI output formats and argument checks, offline with the fixtures."""

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from rdflib import Graph
from rdflib.compare import isomorphic

from events_etl.cli import main


def _parse(path: Path, fmt: str) -> Graph:
    return Graph().parse(path, format=fmt)


FIXED_NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_nt_suffix_writes_ntriples_isomorphic_to_turtle(tmp_path):
    ttl, nt = tmp_path / "data.ttl", tmp_path / "data.nt"
    # Both runs need the same harvest time: it ends up in sdDatePublished.
    with patch("events_etl.cli.datetime") as clock:
        clock.now.return_value = FIXED_NOW
        assert main(["--source", "fixtures", "--out", str(ttl)]) == 0
        assert main(["--source", "fixtures", "--out", str(nt)]) == 0
    expected, actual = _parse(ttl, "turtle"), _parse(nt, "nt")
    assert len(actual) > 0
    assert isomorphic(expected, actual)
    assert not nt.read_text(encoding="utf-8").lstrip().startswith("@prefix")


def test_explicit_format_overrides_suffix(tmp_path):
    out = tmp_path / "data.txt"
    assert main(["--source", "fixtures", "--format", "nt", "--out", str(out)]) == 0
    assert len(_parse(out, "nt")) > 0


def test_limit_caps_the_number_of_events(tmp_path):
    one, all_ = tmp_path / "one.nt", tmp_path / "all.nt"
    main(["--source", "fixtures", "--limit", "1", "--out", str(one)])
    main(["--source", "fixtures", "--out", str(all_)])
    assert 0 < len(_parse(one, "nt")) < len(_parse(all_, "nt"))


@pytest.mark.parametrize("args", [["--limit", "0"], ["--limit", "-1"], ["--delay", "-1"]])
def test_invalid_arguments_are_rejected(args):
    with pytest.raises(SystemExit) as exc:
        main(["--source", "fixtures", *args])
    assert exc.value.code == 2
