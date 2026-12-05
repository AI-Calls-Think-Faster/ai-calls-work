"""Export Ivi metadata for catalog keys and resume from a local response cache."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
from html.parser import HTMLParser
from http.client import IncompleteRead
import json
from pathlib import Path
import random
import re
import sqlite3
from statistics import mean, median, quantiles
import tempfile
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


ENDPOINTS = {"movie": "videoinfo/v6", "compilation": "compilationinfo/v5"}
OBJECT_TYPES = {"movie": "video", "compilation": "compilation"}
CATALOG_SQL = {
    "movie": "SELECT id, title, year, synopsis FROM movie ORDER BY id",
    "compilation": "SELECT id, title, years, synopsis FROM compilation ORDER BY id",
}
FORMAT_VERSION = 2
TRANSPORT_ERRORS = (URLError, TimeoutError, ConnectionError, IncompleteRead)
TITLE_YEAR_SUFFIX = re.compile(r"(.+) \(([0-9]{4})\)")
PROMO_TAIL = re.compile(
    r"(?:^|(?<=[.!?])\s)(?:Чтобы узнать[^.!?]{0,180}[,–—]\s*"
    r"(?:смотри(?:те)?|посмотри(?:те)?)\s+онлайн\s+(?:на\s+Иви)(?:\s+«[^»]+»)?"
    r"|Приглашаем посмотреть\s+(?:«[^»]+»|[^.!?«»]){1,250}\bонлайн\b[^.!?]*"
    r"|Смотреть\s+[^.!?]{1,160}\s+можно онлайн)[.!?]?\s*$",
    re.IGNORECASE,
)


class DescriptionText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "br", "div", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"p", "div", "li"}:
            self.parts.append(" ")


class CatalogMismatch(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def clean_description(value):
    parser = DescriptionText()
    parser.feed(value if isinstance(value, str) else "")
    parser.close()
    text = " ".join("".join(parser.parts).split())
    while match := PROMO_TAIL.search(text):
        text = text[:match.start()].rstrip()
    return text


def normalized_title(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().replace("ё", "е").split())


def years_from(value):
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, str) and value.startswith("["):
        value = json.loads(value)
    items = value if isinstance(value, list) else [value]
    return sorted({int(item) for item in items if re.fullmatch(r"[0-9]{4}", str(item))})


def select_catalog(path, requested, sample_per_table, all_items=False):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        catalog = {(table, row[0]): row[1:] for table, sql in CATALOG_SQL.items() for row in db.execute(sql)}
    missing = requested - catalog.keys()
    if missing:
        raise ValueError(f"Unknown catalog keys: {sorted(missing)}")
    if all_items:
        return dict(sorted(catalog.items()))
    rng = random.Random(0)
    keys = set(requested)
    for table in CATALOG_SQL:
        available = [key for key in catalog if key[0] == table and key not in requested]
        keys.update(rng.sample(available, min(sample_per_table, len(available))))
    return {key: catalog[key] for key in sorted(keys)}


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            for value in rows:
                file.write(json.dumps(value, ensure_ascii=False) + "\n")
            file.close()
            temporary.replace(path)
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


def moscow_date():
    try:
        local_zone = ZoneInfo("Europe/Moscow")
    except ZoneInfoNotFoundError:
        local_zone = timezone(timedelta(hours=3))
    return datetime.now(local_zone).date().isoformat()


def metadata_url(table, catalog_id):
    query = urlencode({"id": catalog_id, "app_version": 870})
    return f"https://api.ivi.ru/mobileapi/{ENDPOINTS[table]}/?{query}"


def fetch_payload(url):
    req = Request(url, headers={"Accept": "application/json", "User-Agent": "Ivi-Hackathon catalog-metadata pilot/1.0"})
    with urlopen(req, timeout=15) as response:
        raw = json.load(response)
    return {"checked_at": moscow_date(), "response": raw}


def normalize(key, original, payload, url):
    table, catalog_id = key
    title, local_years, _ = original
    response = payload["response"]
    raw = response.get("result") if isinstance(response, dict) else None
    if not isinstance(raw, dict):
        raise ValueError("API response has no result object")
    if type(raw.get("id")) is not int or raw["id"] != catalog_id:
        raise CatalogMismatch("id", f"ID differs: {catalog_id!r} / {raw.get('id')!r}")
    if raw.get("object_type") != OBJECT_TYPES[table]:
        raise CatalogMismatch("type", f"Type differs: {OBJECT_TYPES[table]!r} / {raw.get('object_type')!r}")
    catalog_years = years_from(local_years)
    api_years = years_from(raw.get("year" if table == "movie" else "years"))
    if catalog_years and api_years and set(catalog_years).isdisjoint(api_years):
        raise CatalogMismatch("year", f"Years differ: {catalog_years} / {api_years}")

    api_title = raw.get("title")
    if not isinstance(api_title, str):
        raise CatalogMismatch("title", f"API title is missing: {title!r} / {api_title!r}")
    api_name = normalized_title(api_title)
    catalog_name = normalized_title(title)
    title_with_year = api_name != catalog_name
    if title_with_year:
        suffix = TITLE_YEAR_SUFFIX.fullmatch(api_name)
        if not suffix or suffix[1] != catalog_name or int(suffix[2]) not in set(catalog_years) & set(api_years):
            raise CatalogMismatch("title", f"Title differs: {title!r} / {api_title!r}")

    share_link = raw.get("share_link")
    share = urlsplit(share_link if isinstance(share_link, str) else "")
    source_url = share_link if share.scheme == "https" and share.hostname in {"www.ivi.ru", "www.ivi.tv", "ivi.ru", "ivi.tv"} else url
    identity = {"table": table, "id": catalog_id}
    provenance = {"source_url": source_url, "checked_at": payload["checked_at"]}
    description = clean_description(raw.get("description"))
    item = {**identity, "title": title, "years": catalog_years, "description": description, **provenance}
    if title_with_year:
        item["api_title"] = api_title
    if isinstance(raw.get("orig_title"), str) and raw["orig_title"].strip():
        item["original_title"] = raw["orig_title"].strip()
    if type(raw.get("kp_id")) is int and raw["kp_id"] > 0:
        item["kp_id"] = raw["kp_id"]

    facts = []
    artists = raw.get("artists")
    if isinstance(artists, list):
        names = {name.strip(): name for name in artists if isinstance(name, str) and name.strip()}
        for value, evidence in names.items():
            facts.append({**identity, "feature": "actor", "value": value, **provenance,
                          "evidence": evidence, "extracted_by": "ivi_api:artists"})
    minutes = raw.get("duration_minutes")
    if table == "movie" and type(minutes) is int and minutes > 0:
        facts.append({**identity, "feature": "duration_minutes", "value": minutes, **provenance,
                      "evidence": str(minutes), "extracted_by": "ivi_api:duration_minutes"})
    return item, facts


def season_descriptions(raw):
    descriptions = raw.get("seasons_description")
    if not isinstance(descriptions, dict):
        return []
    return [
        (int(season), description)
        for season, value in descriptions.items()
        if re.fullmatch(r"0|[1-9][0-9]*", season) and (description := clean_description(value))
    ]


def raw_records(documents, cache_dir):
    for doc in documents:
        cache_path = cache_dir / doc["table"] / f"{doc['id']}.json"
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        yield {
            "content_type": doc["table"],
            "id": doc["id"],
            "payload": cached["response"],
            "url": doc["source_url"],
            "checked_at": cached["checked_at"],
        }


def length_stats(lengths):
    if not lengths:
        return dict(n=0, mean=None, median=None, p10=None, p90=None)
    deciles = quantiles(lengths, n=10, method="inclusive") if len(lengths) > 1 else lengths * 9
    return dict(n=len(lengths), mean=round(mean(lengths), 2), median=median(lengths),
                p10=round(deciles[0], 2), p90=round(deciles[-1], 2))


def result_directory(output, complete):
    return output if complete else output / "partial"


def write_export(directory, files):
    directory.mkdir(parents=True, exist_ok=True)
    # Serialize every file first: a broken cache entry must not replace a good export.
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        for name, rows in files.items():
            write_rows(Path(staging) / name, rows)
        for name in files:
            (Path(staging) / name).replace(directory / name)


def export(catalog, output, online, cache_dir, *, metadata=None):
    documents, facts, fragments, errors = [], [], [], []
    counts = {table: dict(selected=0, matched=0, with_description=0, longer_description=0, with_actors=0,
                          with_duration=0, cache_hits=0, api_attempts=0, pending=0, failed=0,
                          with_extended_description=0, with_kp_id=0, artists_shapes={}) for table in CATALOG_SQL}
    lengths = {table: {"api_nonempty": [], "dump_selected": [], "dump_with_api_description": []} for table in CATALOG_SQL}
    online_stop = None
    consecutive_network_errors = 0
    for key, original in catalog.items():
        table, catalog_id = key
        stats = counts[table]
        stats["selected"] += 1
        synopsis_length = len(clean_description(original[2]))
        table_lengths = lengths[table]
        table_lengths["dump_selected"].append(synopsis_length)
        cache_path = cache_dir / table / f"{catalog_id}.json"
        url = metadata_url(table, catalog_id)
        try:
            if cache_path.is_file():
                payload = json.loads(cache_path.read_text(encoding="utf-8"))
                stats["cache_hits"] += 1
            elif online:
                if sum(t["api_attempts"] for t in counts.values()):
                    time.sleep(1)
                stats["api_attempts"] += 1
                payload = fetch_payload(url)
                consecutive_network_errors = 0
                response = payload["response"]
                if isinstance(response, dict) and isinstance(response.get("result"), dict):
                    write_rows(cache_path, [payload])
            else:
                stats["pending"] += 1
                continue
            item, extracted = normalize(key, original, payload, url)
        except (OSError, IncompleteRead, TypeError, ValueError, KeyError) as error:
            stats["failed"] += 1
            errors.append({"table": table, "id": catalog_id, "error": str(error)})
            if isinstance(error, HTTPError) and error.code in {401, 403, 429}:
                online = False
                online_stop = f"HTTP {error.code}"
            elif isinstance(error, TRANSPORT_ERRORS) and not isinstance(error, HTTPError):
                consecutive_network_errors += 1
                if consecutive_network_errors >= 3:
                    online = False
                    online_stop = "Three consecutive network failures"
            continue

        raw = payload["response"]["result"]
        documents.append(item)
        facts.extend(extracted)
        if table == "compilation":
            fragments.extend({
                "table": table,
                "id": catalog_id,
                "kind": "season",
                "part_key": str(season),
                "body": description,
                "source_url": item["source_url"],
            } for season, description in season_descriptions(raw))
        stats["matched"] += 1
        stats["with_description"] += bool(item["description"])
        stats["with_actors"] += any(fact["feature"] == "actor" for fact in extracted)
        stats["with_duration"] += any(fact["feature"] == "duration_minutes" for fact in extracted)
        stats["with_kp_id"] += "kp_id" in item
        api_length = len(item["description"])
        stats["longer_description"] += api_length > synopsis_length
        stats["with_extended_description"] += api_length >= 201 and api_length - synopsis_length >= 40
        if api_length:
            table_lengths["api_nonempty"].append(api_length)
            table_lengths["dump_with_api_description"].append(synopsis_length)
        artists = raw.get("artists")
        shape = type(artists).__name__
        if isinstance(artists, list):
            shape = "list[" + ("|".join(sorted({type(value).__name__ for value in artists})) or "empty") + "]"
        stats["artists_shapes"][shape] = stats["artists_shapes"].get(shape, 0) + 1

    for table, stats in counts.items():
        stats["description_lengths"] = {key: length_stats(data) for key, data in lengths[table].items()}
    total_lengths = {key: length_stats([n for table in lengths.values() for n in table[key]]) for key in lengths["movie"]}
    complete = not errors and all(stats["pending"] == 0 for stats in counts.values())
    summary = {
        **(metadata or {}), "complete": complete, "tables": counts, "description_lengths": total_lengths,
        "facts": len(facts), "season_fragments": len(fragments), "errors": errors, "online_stop": online_stop,
    }
    write_export(result_directory(output, complete), {
        "raw.jsonl": raw_records(documents, cache_dir),
        "documents.jsonl": documents,
        "facts.jsonl": facts,
        "season_fragments.jsonl": fragments,
        "catalog_keys.jsonl": ({"table": table, "id": catalog_id} for table, catalog_id in catalog),
        "summary.json": [summary],
    })
    return summary


def catalog_key(value):
    table, separator, identifier = value.partition("/")
    if table not in ENDPOINTS or not separator or not re.fullmatch(r"[0-9]+", identifier) or int(identifier) < 1:
        raise argparse.ArgumentTypeError("Expected movie/ID or compilation/ID")
    return table, int(identifier)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--key", action="append", type=catalog_key, default=[])
    parser.add_argument("--sample-per-table", type=int, default=0)
    parser.add_argument("--all", action="store_true", help="Select every key in the SQLite catalog")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--online", action="store_true", help="Fetch only selected keys missing from the cache")
    args = parser.parse_args()
    if args.sample_per_table < 0 or not (args.key or args.sample_per_table or args.all):
        parser.error("Select --all, keys or a positive --sample-per-table")
    if args.all and (args.key or args.sample_per_table):
        parser.error("Use --all alone or choose a sample")
    try:
        selection = select_catalog(args.catalog, set(args.key), args.sample_per_table, args.all)
        with args.catalog.open("rb") as file:
            catalog_hash = hashlib.file_digest(file, "sha256").hexdigest()
        metadata = dict(format_version=FORMAT_VERSION, catalog_sha256=catalog_hash, all_items=args.all,
                        sample_per_table=args.sample_per_table, explicit_keys=sorted(set(args.key)))
        summary = export(selection, args.output, args.online, args.cache or args.output / "cache", metadata=metadata)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    print(summary["tables"])
    directory = result_directory(args.output, summary["complete"])
    print(f"Facts: {summary['facts']}; errors: {len(summary['errors'])}; output: {directory}")
    raise SystemExit(not summary["complete"])


if __name__ == "__main__":
    main()
