"""Generate deterministic synthetic sample market data CSV and JSON artifacts."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.market_data.synthetic import (
    export_snapshot_csv,
    export_snapshot_json,
    generate_synthetic_snapshot,
)


def main() -> None:
    sample_dir = ROOT / "data" / "sample"
    gen_dir = ROOT / "data" / "generated"
    sample_dir.mkdir(parents=True, exist_ok=True)
    gen_dir.mkdir(parents=True, exist_ok=True)

    snap_25 = generate_synthetic_snapshot(count=25, seed=42, snapshot_id="sample-synth-25")
    export_snapshot_csv(snap_25, sample_dir / "synthetic_bonds_25.csv")
    export_snapshot_json(snap_25, sample_dir / "synthetic_market_snapshot.json")

    snap_1000 = generate_synthetic_snapshot(count=1000, seed=42, snapshot_id="generated-synth-1000")
    export_snapshot_csv(snap_1000, gen_dir / "synthetic_bonds_1000.csv")
    print("Generated deterministic synthetic sample datasets in data/sample and data/generated.")


if __name__ == "__main__":
    main()
