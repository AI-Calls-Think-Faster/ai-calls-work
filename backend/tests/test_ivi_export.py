from http.client import IncompleteRead
import json
import sqlite3
import sys

import pytest

from scripts import export_ivi


def _payload(title="Дар (2011)", object_type="compilation", years=None):
    return {
        "checked_at": "2026-12-05",
        "response": {
            "result": {
                "id": 15414,
                "title": title,
                "object_type": object_type,
                "years": years if years is not None else [2011],
                "description": "<p>Основное описание</p>",
                "seasons_description": {"1": "<p>Описание сезона</p>", "2": " ", "extra": "Иное поле"},
                "promo_images": [{"url": "https://example.com/image.jpg", "width": 1280, "height": 720}],
            }
        },
    }


def test_title_year_suffix_requires_matching_year_and_type():
    key = ("compilation", 15414)
    original = ("Дар", "[2011]", "Синопсис")
    url = export_ivi.metadata_url(*key)
    item, _ = export_ivi.normalize(key, original, _payload(), url)
    assert item["title"] == "Дар"
    assert item["api_title"] == "Дар (2011)"

    for payload, field in (
        (_payload(title="Другой фильм (2011)"), "title"),
        (_payload(title="Дар (2013)"), "title"),
        (_payload(years=[]), "title"),
        (_payload(years=[2012]), "year"),
        (_payload(object_type="video"), "type"),
    ):
        with pytest.raises(export_ivi.CatalogMismatch) as error:
            export_ivi.normalize(key, original, payload, url)
        assert error.value.field == field


def test_resume_preserves_full_response_and_exports_seasons_separately(tmp_path, monkeypatch):
    key = ("compilation", 15414)
    catalog = {key: ("Дар", "[2011]", "Синопсис")}
    output = tmp_path / "out"
    cache = tmp_path / "cache"
    calls = []

    def fetch(url):
        calls.append(url)
        return _payload()

    monkeypatch.setattr(export_ivi, "fetch_payload", fetch)
    export_ivi.export(catalog, output, online=True, cache_dir=cache)
    report = export_ivi.export(catalog, output, online=True, cache_dir=cache)

    assert calls == [export_ivi.metadata_url(*key)]
    assert report["tables"]["compilation"]["api_attempts"] == 0
    raw = json.loads((output / "raw.jsonl").read_text(encoding="utf-8"))
    assert raw["content_type"] == "compilation"
    assert raw["payload"] == _payload()["response"]
    fragment = json.loads((output / "season_fragments.jsonl").read_text(encoding="utf-8"))
    assert (fragment["kind"], fragment["part_key"], fragment["body"]) == ("season", "1", "Описание сезона")


def test_partial_cli_run_preserves_complete_export(tmp_path, monkeypatch):
    dump = tmp_path / "catalog.db"
    with sqlite3.connect(dump) as db:
        db.execute("CREATE TABLE movie (id, title, year, synopsis)")
        db.execute("CREATE TABLE compilation (id, title, years, synopsis)")
        db.execute("INSERT INTO compilation VALUES (15414, 'Дар', '[2011]', '')")
        db.execute("INSERT INTO movie VALUES (15414, 'Фильм', 2011, '')")
    output = tmp_path / "out"
    cache = tmp_path / "cache"
    export_ivi.write_rows(cache / "compilation" / "15414.json", [_payload()])
    common = ["export_ivi", str(dump), str(output), "--cache", str(cache)]

    monkeypatch.setattr(sys, "argv", [*common, "--key", "compilation/15414"])
    with pytest.raises(SystemExit) as complete:
        export_ivi.main()
    assert complete.value.code == 0
    original = {p.name: p.read_bytes() for p in output.iterdir()}
    assert len(original) == 6 and json.loads(original["summary.json"])["complete"] is True

    monkeypatch.setattr(sys, "argv", [*common, "--all"])
    with pytest.raises(SystemExit) as incomplete:
        export_ivi.main()
    assert incomplete.value.code == 1
    assert {name: (output / name).read_bytes() for name in original} == original
    partial = output / "partial"
    assert {p.name for p in partial.iterdir()} == set(original)
    report = json.loads((partial / "summary.json").read_bytes())
    assert report["complete"] is False and report["tables"]["movie"]["pending"] == 1
    assert report["all_items"] is True
    assert len((partial / "catalog_keys.jsonl").read_text().splitlines()) == 2

    movie = _payload(title="Фильм", object_type="video")
    movie["response"]["result"]["year"] = 2011
    export_ivi.write_rows(cache / "movie" / "15414.json", [movie])
    with pytest.raises(SystemExit) as resumed:
        export_ivi.main()
    assert resumed.value.code == 0
    documents = [json.loads(line) for line in (output / "documents.jsonl").read_bytes().splitlines()]
    assert {(doc["table"], doc["id"]) for doc in documents} == {("movie", 15414), ("compilation", 15414)}
    assert json.loads((output / "summary.json").read_bytes())["complete"] is True


def test_truncated_responses_stop_network_but_preserve_cached_items(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    output = tmp_path / "out"
    catalog = {("movie", i): ("Фильм", 2011, "") for i in range(1, 5)}
    catalog["compilation", 15414] = ("Дар", "[2011]", "")
    export_ivi.write_rows(cache / "compilation" / "15414.json", [_payload()])
    calls = []

    def interrupted(url):
        calls.append(url)
        raise IncompleteRead(b"partial body")

    monkeypatch.setattr(export_ivi, "fetch_payload", interrupted)
    monkeypatch.setattr(export_ivi.time, "sleep", lambda _: None)
    report = export_ivi.export(catalog, output, online=True, cache_dir=cache)
    assert calls == [export_ivi.metadata_url("movie", i) for i in range(1, 4)]
    assert [error["id"] for error in report["errors"]] == [1, 2, 3]
    assert report["online_stop"] and report["tables"]["movie"]["pending"] == 1
    assert not (cache / "movie").exists()
    assert not (output / "documents.jsonl").exists()
    assert json.loads((output / "partial" / "documents.jsonl").read_bytes())["id"] == 15414
