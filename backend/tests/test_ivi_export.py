import json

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
