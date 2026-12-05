"""Преобразует сопоставленный пилот Mooduel в JSONL для импорта фактов."""
import argparse
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

from src.db.enrichment import read_records
from src.ports.enrichment import Fact, MOOD_VALENCE_FEATURE


class MooduelSample(BaseModel):
    table: Literal["movie"]
    id: int = Field(gt=0, strict=True)
    tmdb_id: int = Field(gt=0, strict=True)
    valence: float = Field(ge=-1, le=1, allow_inf_nan=False, strict=True)
    source_url: HttpUrl


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checked-at", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    if args.sample.resolve() == args.output.resolve():
        parser.error("Укажите другой путь для выходного файла")

    facts: dict[int, Fact] = {}
    for row in read_records(args.sample, MooduelSample):
        fact = Fact(
            table=row.table, id=row.id, feature=MOOD_VALENCE_FEATURE, value=row.valence,
            source_url=row.source_url, checked_at=args.checked_at, extracted_by="mooduel:v1.0",
            evidence=f"Mooduel v1.0, TMDB {row.tmdb_id}, оценка valence {row.valence:+g}",
        )
        if row.id in facts and facts[row.id] != fact:
            parser.error(f"Противоречивые оценки для movie:{row.id}")
        facts[row.id] = fact
    if not facts:
        parser.error("Во входном файле нет оценок")

    tmp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=args.output.parent,
                                delete=False) as output:
            tmp_path = Path(output.name)
            for fact in facts.values():
                output.write(fact.model_dump_json() + "\n")
        tmp_path.replace(args.output)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    print(f"{args.output}: {len(facts)} оценок")


if __name__ == "__main__":
    main()
