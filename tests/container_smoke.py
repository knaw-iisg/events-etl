"""Run the real fixture CLI inside the image and parse its N-Triples output."""
import subprocess
import sys
from pathlib import Path

from rdflib import Graph

from events_etl.nde_ap import DATASET_IRI

out = Path("/work/output/data.nt")
subprocess.run([sys.executable, "-m", "events_etl.cli", "--source", "fixtures", "--out", str(out)], check=True)
g = Graph().parse(out, format="nt")
assert len(g) > 0
assert DATASET_IRI in set(g.subjects()), "dataset description missing"
print(f"Offline runtime check passed: {len(g)} RDF triples")
