from datetime import date

from ivi_ml.contracts import SearchFilters, SearchQuery

from repository_fakes import MemoryDocuments, MemoryFacts, MemoryRawRecords
from src.ports.catalog import CatalogRow
from src.ports.enrichment import Document, Fact, MOOD_VALENCE_FEATURE, RawRecord
from src.services.enrichment import EnrichmentImporter
from src.services.ml import build_search_service
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.facts import PostgresFactRepository


def actor_fact() -> Fact:
    return Fact(table="movie", id=42, feature="actor", value="Актёр", evidence="Новая цитата",
                source_url="https://www.ivi.ru/watch/42", checked_at=date(2026, 12, 5), extracted_by="ivi")


def test_import_preserves_composite_keys_and_provenance_without_database():
    raw, docs, facts = MemoryRawRecords(), MemoryDocuments(), MemoryFacts()
    service = EnrichmentImporter(raw, docs, facts)
    fact = actor_fact()
    snapshot = RawRecord(content_type="movie", id=42, url=fact.source_url, payload={"result": {}})
    documents = [Document(table=table, id=42, description=table, source_url=fact.source_url)
                 for table in ("movie", "compilation")]
    for _ in range(2):
        service.execute(snapshots=[snapshot], documents=documents, facts=[fact])
    assert raw.rows["movie", 42, "ivi"] == snapshot
    for doc in documents:
        assert raw.rows[doc.table, doc.id, "elisey"].payload == doc.model_dump(mode="json")
        assert docs.rows[doc.table, doc.id] == doc
    assert list(facts.rows.values()) == [fact]


def test_mood_valence_loads_latest_valid_scale_by_catalog_key(database, settings):
    catalog = PostgresCatalogRepository(database)
    catalog.replace([CatalogRow(table, 42, table, "", [], [], [], None, [], None, None)
                     for table in ("movie", "compilation")],
                    source_name="pilot", source_sha256="sha")
    repository = PostgresFactRepository(database)
    recent = actor_fact().model_copy(update={"feature": MOOD_VALENCE_FEATURE, "value": 0.72})
    old = recent.model_copy(update={"value": -0.5, "checked_at": date(2026, 12, 4)})
    invalid = recent.model_copy(update={"table": "compilation", "value": "NaN"})
    for fact in (recent, old, invalid, actor_fact()):
        repository.save(fact)
    assert repository.mood_valence() == {"movie:42": 0.72}

    retriever = build_search_service(settings, check=False).retriever
    query = SearchQuery(route="semantic", filters=SearchFilters(), preferences=["позитивное"])
    assert [hit.item.key for hit in retriever.search(query).hits] == ["movie:42"]


def test_delayed_export_preserves_latest_evidence_in_both_adapters(database):
    catalog = PostgresCatalogRepository(database)
    catalog.replace([CatalogRow("movie", 42, "Фильм", "", [], [], [], None, [], None, None)],
                    source_name="pilot", source_sha256="sha")
    fact = actor_fact()
    old = fact.model_copy(update={"checked_at": date(2026, 12, 4), "evidence": "Старая цитата"})
    memory = MemoryFacts()
    for repository in (memory, PostgresFactRepository(database)):
        repository.save(fact)
        repository.save(old)
    assert list(memory.rows.values()) == [fact]
    assert database.execute(
        "SELECT quote, checked_at FROM content_evidence WHERE catalog_table = %s AND catalog_id = %s AND url = %s",
        (fact.table, fact.id, str(fact.source_url)),
    ).fetchall() == [(fact.evidence, fact.checked_at)]
