"""Audit Ivi metadata coverage and catalog matches from the local cache."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from export_ivi import (
    CatalogMismatch,
    clean_description,
    length_stats,
    metadata_url,
    normalize,
    season_descriptions,
    select_catalog,
    write_rows,
)


def is_wide_image(image):
    if not isinstance(image, dict):
        return False
    width, height = image.get("width"), image.get("height")
    url = image.get("url")
    if (type(width) is not int or type(height) is not int or height <= 0
            or width * 9 != height * 16 or not isinstance(url, str)):
        return False
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and bool(parsed.hostname)
    except ValueError:
        return False


def banner_kind(image):
    label = image.get("content_format")
    if image["width"] < 1280 or not isinstance(label, str):
        return None
    if label.startswith("BackgroundImage-"):
        return "clean_background"
    if label.startswith("Poster-") and label.endswith("-clean"):
        return "clean_poster"
    if label.startswith("Poster-") and label.endswith("-title"):
        return "titled_poster"
    return None


def audit(catalog_path, cache):
    catalog = select_catalog(catalog_path, set(), 0, all_items=True)
    counts = {table: Counter({
        field: 0 for field in (
            "catalog_total", "not_cached", "invalid_cached", "matched", "title_with_year_suffix",
            "mismatch_id", "mismatch_type", "mismatch_title", "mismatch_year",
            "with_description", "with_actors", "with_kp_id", "with_season_descriptions",
            "described_seasons", "with_16_9_promo_image", "with_16_9_banner",
        )
    }) for table in sorted({table for table, _ in catalog})}
    artist_lengths = {table: Counter() for table in counts}
    lengths = {table: {"dump_synopsis": [], "description": [], "season_description": []} for table in counts}
    title_variants, rejected = [], []
    for (table, identifier), original in catalog.items():
        stats = counts[table]
        stats["catalog_total"] += 1
        synopsis = clean_description(original[2])
        if synopsis:
            lengths[table]["dump_synopsis"].append(len(synopsis))
        path = cache / table / f"{identifier}.json"
        if not path.is_file():
            stats["not_cached"] += 1
            continue
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            doc, facts = normalize((table, identifier), original, cached, metadata_url(table, identifier))
        except CatalogMismatch as error:
            stats["invalid_cached"] += 1
            stats[f"mismatch_{error.field}"] += 1
            rejected.append({"table": table, "id": identifier, "field": error.field, "error": str(error)})
            continue
        except (OSError, KeyError, TypeError, ValueError) as error:
            stats["invalid_cached"] += 1
            rejected.append({"table": table, "id": identifier, "field": "cache", "error": str(error)})
            continue

        stats["matched"] += 1
        if "api_title" in doc:
            stats["title_with_year_suffix"] += 1
            title_variants.append({key: doc[key] for key in ("table", "id", "title", "api_title", "years")})
        if doc["description"]:
            stats["with_description"] += 1
            lengths[table]["description"].append(len(doc["description"]))
        raw = cached["response"]["result"]
        actor_count = sum(row["feature"] == "actor" for row in facts)
        stats["with_actors"] += actor_count > 0
        artist_lengths[table][actor_count] += 1
        stats["with_kp_id"] += "kp_id" in doc
        stats["with_background_field"] += bool(raw.get("background"))
        images = raw.get("promo_images")
        wide_images = [image for image in images if is_wide_image(image)] if isinstance(images, list) else []
        stats["with_16_9_promo_image"] += bool(wide_images)
        kinds = {banner_kind(image) for image in wide_images} - {None}
        stats["with_16_9_banner"] += bool(kinds)
        for kind in ("clean_background", "clean_poster", "titled_poster"):
            stats[f"with_{kind}"] += kind in kinds
        if table == "compilation":
            seasons = season_descriptions(raw)
            stats["with_season_descriptions"] += bool(seasons)
            stats["described_seasons"] += len(seasons)
            lengths[table]["season_description"].extend(len(text) for _, text in seasons)

    with catalog_path.open("rb") as file:
        catalog_hash = hashlib.file_digest(file, "sha256").hexdigest()
    return {
        "catalog_sha256": catalog_hash,
        "tables": {table: dict(stats) for table, stats in counts.items()},
        "lengths": {table: {field: length_stats(data) for field, data in values.items()}
                    for table, values in lengths.items()},
        "artist_name_count_distribution": {table: dict(sorted(values.items())) for table, values in artist_lengths.items()},
        "title_variants": title_variants,
        "rejected": rejected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_rows(args.output, [audit(args.catalog, args.cache)])
    print(args.output)


if __name__ == "__main__":
    main()
