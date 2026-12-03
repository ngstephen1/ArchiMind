"""Rebuild the demo models, Cycles photographs and PDF books from canonical briefs."""

import argparse
import json
import tempfile
from pathlib import Path

from archimind.town.guest_geometry import build_design
from archimind.town.guest_outputs import build_outputs

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "src/archimind/assets/guest_showcases.json"
DESTINATION = ROOT / "frontend/realistic_viewer/town/examples"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DESTINATION)
    parser.add_argument(
        "--models-only", action="store_true", help="Skip Cycles and the PDF."
    )
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    for slug, example in catalog.items():
        home = build_design(example["spec"])
        home["prompt"] = example["prompt"]
        with tempfile.TemporaryDirectory(dir=options.output) as temp:
            stage = Path(temp)
            (stage / f"{slug}.json").write_text(
                json.dumps(home, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            if not options.models_only:
                png, pdf = build_outputs(home)
                (stage / f"{slug}.png").write_bytes(png)
                (stage / f"{slug}.pdf").write_bytes(pdf)
            for asset in stage.iterdir():
                asset.replace(options.output / asset.name)


if __name__ == "__main__":
    main()
