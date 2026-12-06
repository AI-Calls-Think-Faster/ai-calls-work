import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from ivi_ml.contracts import SearchFilters, SearchQuery
from ivi_ml.enrichment import search_extra
from ivi_ml.llm import LLMClient, LLMResult
from ivi_ml.query_parser import ParseResult, QueryParser

from repository_fakes import CountingEncoder
from src.db.enrichment import verify_manifest
from src.ports.catalog import CatalogRow
from src.ports.enrichment import Fact, FragmentRecord
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.documents import PostgresDocumentRepository
from src.web.repositories.facts import PostgresFactRepository
from src.web.routers.health import health_router
from src.web.routers.search import search_router


@pytest.mark.parametrize("dense", [False, True])
def test_import_drives_index_and_citations(settings, database, monkeypatch, dense):
    catalog = PostgresCatalogRepository(database)
    catalog.replace([CatalogRow(t, 740042, t, "", [], [], [], None, [], None, None)
                     for t in ("movie", "compilation")], source_name="pilot", source_sha256="sha")
    quote = "Сержант Доакс устраивает слежку за криминалистом."
    url = "https://ru.wikipedia.org/wiki/Dexter"
    plot = FragmentRecord(table="compilation", id=740042, kind="plot", part_key="ruwiki", body=quote, source_url=url)
    docs = PostgresDocumentRepository(database)
    for _ in range(2):
        docs.save_fragment(plot)
    docs.save_fragment(plot.model_copy(update={"kind": "description", "part_key": "ivi", "body": "Описание Иви."}))
    facts = PostgresFactRepository(database)
    fact = Fact(table="compilation", id=740042, feature="character", value="Доакс", evidence="Исполнитель",
                source_url=url, actor="Эрик Кинг", checked_at="2026-12-05", extracted_by="pilot")
    for _ in range(2):
        facts.save(fact)
        for external_id in ("imdb:tt0773262", "tmdb_movie:123", "tmdb_tv:123", "tvmaze:456"):
            facts.save(fact.model_copy(update={"feature": "external_id", "value": external_id}))
    assert database.execute("""
        SELECT source, external_id FROM content_external_ids
        WHERE catalog_table='compilation' AND catalog_id=740042 ORDER BY source
    """).fetchall() == [("imdb", "tt0773262"), ("tmdb_movie", "123"), ("tmdb_tv", "123"), ("tvmaze", "456")]
    assert sum(row["id"] == 740042 for row in docs.fragments()) == 1
    assert [row["actor"] for row in facts.features() if row["id"] == 740042] == ["Эрик Кинг"]

    query = SearchQuery(filters=SearchFilters(content_type="compilation"), required_semantic=["сержант следит"])
    monkeypatch.setattr(QueryParser, "parse", AsyncMock(return_value=ParseResult(query, "fixture", False)))
    result = LLMResult(data={"results": [{"key": "compilation:740042", "checks": [
        {"condition_id": "s-1", "verdict": "yes", "quote": quote}]}]}, model="fixture", cached=False)
    monkeypatch.setattr(LLMClient, "complete_json", AsyncMock(return_value=result))
    monkeypatch.setattr("src.services.ml.Embedder", CountingEncoder)
    settings.search_dense = dense
    app = create_app(settings, (search_router, health_router), lifespan=lifespan_app)
    with TestClient(app) as client:
        assert client.get("/api/v1/ready").json() == {"healthy": True, "mode": "f2" if dense else "b"}
        retriever = app.state.search.service.retriever
        items = {it.key: it for it in retriever.items}
        assert (retriever.bm25_extra is None) == dense
        assert quote in search_extra(items["compilation:740042"])
        assert items["compilation:740042"].description == "Описание Иви."
        assert not search_extra(items["movie:740042"])
        response = client.post("/api/v1/search/text", json={"query": "сержант следит"})
    assert response.status_code == 200
    assert response.json()["trace"]["timings_ms"]["check_ms"] >= 0
    reasons = response.json()["items"][0]["reasons"]
    assert any(r["status"] == "confirmed" and r["evidence"] and r["evidence"][0]["source"] == "enrichment"
               and r["evidence"][0]["url"] == url and r["evidence"][0]["quote"] == quote for r in reasons)


def test_manifest_rejects_changed_input(tmp_path):
    path = tmp_path / "facts.jsonl"
    path.write_text("changed")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"jsonl_sha256": {path.name: "0" * 64}}))
    with pytest.raises(ValueError, match="facts.jsonl"):
        verify_manifest(manifest, [path])
