"""Run the real fixture CLI inside the image and parse its N-Triples output."""
import json
import subprocess
import sys
from pathlib import Path

from rdflib import Graph

from website_etl.nde_ap import DATASET_IRI

out, manifest = Path("/work/output/data.nt"), Path("/work/output/completion.json")
subprocess.run([sys.executable, "-m", "website_etl.cli", "--source", "fixtures", "--out", str(out),
                "--manifest", str(manifest)], check=True)
g = Graph().parse(out, format="nt")
assert len(g) > 0
assert DATASET_IRI in set(g.subjects()), "dataset description missing"
assert json.loads(manifest.read_text())["complete"] is False, "fixtures must not count as complete"
print(f"Offline runtime check passed: {len(g)} RDF triples")
