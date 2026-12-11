"""Generate the standalone dashboard and its machine-readable synthetic results."""
import argparse
import json
from pathlib import Path

from .workforce_planning import make_case

HERE = Path(__file__).resolve().parent


def generate(output: Path) -> None:
    data = make_case()
    output.mkdir(parents=True, exist_ok=True)
    (output / "workforce_planning.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    template = (HERE / "workforce_planning_dashboard.html").read_text(encoding="utf-8")
    embedded = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", r"\u003c")
    (output / "workforce_planning.html").write_text(
        template.replace("__WORKFORCE_CASE_DATA__", embedded), encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=HERE / "reports")
    args = parser.parse_args()
    generate(args.output_dir)


if __name__ == "__main__":
    main()
