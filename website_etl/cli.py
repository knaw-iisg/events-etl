"""Command-line entry point: ``python -m website_etl.cli``."""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from rdflib import Graph

from . import harvest
from .fixtures import load_fixture
from .parse import parse_event_page
from .pipeline import process_event
from .prefixes import DEFAULT_GRAPH, NAMESPACE_BINDINGS

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "static" / "events" / "sourceData"


def _iter_fixture_records(slug: str | None, harvested_at: datetime):
    for path in sorted(FIXTURES_DIR.glob("*.html")):
        if slug and path.stem != slug:
            continue
        fixture = load_fixture(path)
        record = parse_event_page(fixture["html"], fixture["url"], thumbnail_url=fixture["thumbnail_url"])
        record["harvested_at"] = harvested_at
        yield record


def _iter_web_records(slug: str | None, delay: float, harvested_at: datetime, stats: dict):
    session = requests.Session()
    for entry in harvest.iter_event_listing_entries(session=session, delay=delay):
        stats["listed_events"] = stats.get("listed_events", 0) + 1
        record_slug = entry["url"].rstrip("/").rsplit("/", 1)[-1]
        if slug and record_slug != slug:
            continue
        html = harvest.fetch_event_html(entry["url"], session=session)
        record = parse_event_page(html, entry["url"], thumbnail_url=entry["thumbnail_url"])
        record["harvested_at"] = harvested_at
        yield record
    # Only reached when the crawl ran out of archive pages; an error raises.
    stats["reached_end"] = True


def _counted(records, stats: dict):
    for record in records:
        stats["event_count"] = stats.get("event_count", 0) + 1
        yield record


def _write_manifest(path: Path, args, stats: dict, triples: int) -> None:
    limited = bool(args.limit or args.slug)
    complete = (args.source == "web" and not limited and stats.get("reached_end") is True
                and stats.get("event_count", 0) > 0)
    manifest = {
        "complete": complete,
        "source": args.source,
        "listed_events": stats.get("listed_events"),
        "event_count": stats.get("event_count", 0),
        "triples": triples,
        "limited": limited,
        "guard": "website-etl-web-v1",
    }
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def build_graph(records) -> Graph:
    g = Graph(identifier=DEFAULT_GRAPH)
    for prefix, ns in NAMESPACE_BINDINGS.items():
        g.bind(prefix, ns)
    for record in records:
        process_event(record, g)
    return g


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="IISG website ETL")
    parser.add_argument("--source", choices=["fixtures", "web"], default="fixtures")
    parser.add_argument("--slug", help="Only process the event whose URL slug matches this")
    parser.add_argument("--limit", type=int, help="Stop after this many events")
    parser.add_argument("--delay", type=float, default=0.5, help="Seconds between requests in --source web (default: 0.5)")
    parser.add_argument("--out", type=Path, help="Output file (stdout if omitted)")
    parser.add_argument("--format", choices=["turtle", "nt"],
                        help="Output format (default: nt for an --out path ending in .nt, else turtle)")
    parser.add_argument("--manifest", type=Path,
                        help="After a successful run, write a JSON completion manifest here. Its \"complete\" "
                             "is true only for a full --source web crawl that reached the last archive page "
                             "(no --limit/--slug) and found at least one event")
    args = parser.parse_args(argv)

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if args.delay < 0:
        parser.error("--delay must not be negative")
    fmt = args.format or ("nt" if args.out and args.out.suffix == ".nt" else "turtle")

    if args.manifest and args.manifest.exists():
        args.manifest.unlink()  # never leave a previous run's manifest behind

    harvested_at = datetime.now(timezone.utc)
    stats: dict = {}

    if args.source == "fixtures":
        records = _iter_fixture_records(args.slug, harvested_at)
    else:
        records = _iter_web_records(args.slug, args.delay, harvested_at, stats)

    if args.limit is not None:
        records = itertools.islice(records, args.limit)

    g = build_graph(_counted(records, stats))

    data = g.serialize(format=fmt)
    if args.out:
        args.out.write_text(data, encoding="utf-8")
        print(f"Wrote {len(g)} triples to {args.out}", file=sys.stderr)
    else:
        print(data)

    if args.manifest:
        _write_manifest(args.manifest, args, stats, len(g))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
