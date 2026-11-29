"""Export JSON Schemas for the Lane B contracts: python -m contracts.export_schemas"""

import json
from pathlib import Path

from contracts.lane_b import BoardSource, CatalogueChapter, Turn, Verdict, VivaPack

OUT = Path(__file__).parent / "schemas"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, model in {
        "viva_pack": VivaPack,
        "catalogue_chapter": CatalogueChapter,
        "board_source": BoardSource,
        "verdict": Verdict,
        "turn": Turn,
    }.items():
        (OUT / f"{name}.schema.json").write_text(
            json.dumps(model.model_json_schema(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print("wrote", OUT / f"{name}.schema.json")


if __name__ == "__main__":
    main()
