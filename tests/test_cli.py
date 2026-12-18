"""CLI output formats and argument checks, offline with the fixtures."""

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from rdflib import Graph
from rdflib.compare import isomorphic

from website_etl.cli import FIXTURES_DIR, main
from website_etl.fixtures import load_fixture


def _parse(path: Path, fmt: str) -> Graph:
    return Graph().parse(path, format=fmt)


FIXED_NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_nt_suffix_writes_ntriples_isomorphic_to_turtle(tmp_path):
    ttl, nt = tmp_path / "data.ttl", tmp_path / "data.nt"
    # Both runs need the same harvest time: it ends up in sdDatePublished.
    with patch("website_etl.cli.datetime") as clock:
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


# --- completion manifest, with the web crawl replaced by the fixtures ---

def _fake_site(monkeypatch, *, fail=False, empty=False):
    pages = {} if empty else {
        f["url"]: f for f in (load_fixture(p) for p in sorted(FIXTURES_DIR.glob("*.html")))}

    def listing(**_):
        for url, f in pages.items():
            yield {"url": url, "thumbnail_url": f["thumbnail_url"]}
        if fail:
            raise ConnectionError("archive page 3 unreachable")

    monkeypatch.setattr("website_etl.cli.harvest.iter_event_listing_entries", listing)
    monkeypatch.setattr("website_etl.cli.harvest.fetch_event_html", lambda url, **_: pages[url]["html"])
    return pages


def _run_manifest(tmp_path, *args):
    manifest = tmp_path / "completion.json"
    assert main(["--source", "web", "--out", str(tmp_path / "data.nt"),
                 "--manifest", str(manifest), *args]) == 0
    return json.loads(manifest.read_text(encoding="utf-8"))


def test_full_crawl_is_complete(tmp_path, monkeypatch):
    pages = _fake_site(monkeypatch)
    m = _run_manifest(tmp_path)
    assert m["complete"] is True
    assert m["limited"] is False
    assert m["listed_events"] == m["event_count"] == len(pages)
    assert m["triples"] > 0


@pytest.mark.parametrize("args", [["--limit", "1"], ["--slug", "no-such-event"]])
def test_limit_or_slug_is_partial(tmp_path, monkeypatch, args):
    _fake_site(monkeypatch)
    m = _run_manifest(tmp_path, *args)
    assert m["complete"] is False
    assert m["limited"] is True


def test_crawl_without_events_is_not_complete(tmp_path, monkeypatch):
    _fake_site(monkeypatch, empty=True)
    assert _run_manifest(tmp_path)["complete"] is False


def test_fixtures_are_never_complete(tmp_path):
    manifest = tmp_path / "completion.json"
    main(["--source", "fixtures", "--out", str(tmp_path / "data.nt"), "--manifest", str(manifest)])
    assert json.loads(manifest.read_text(encoding="utf-8"))["complete"] is False


def test_failed_crawl_leaves_no_manifest(tmp_path, monkeypatch):
    _fake_site(monkeypatch, fail=True)
    manifest = tmp_path / "completion.json"
    manifest.write_text('{"complete": true}', encoding="utf-8")  # from an earlier run
    with pytest.raises(ConnectionError):
        main(["--source", "web", "--out", str(tmp_path / "data.nt"), "--manifest", str(manifest)])
    assert not manifest.exists()
