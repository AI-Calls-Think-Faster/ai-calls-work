from datetime import date

from repository_fakes import MemoryDocuments, MemoryFacts, MemoryRawRecords
from src.ports.catalog import CatalogRow
from src.ports.enrichment import Document, Fact, FragmentRecord, RawRecord, TitleRecord
from src.services.enrichment import EnrichmentImporter
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.documents import PostgresDocumentRepository
from src.web.repositories.dump_features import PostgresTitleFeaturesRepository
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


def test_dump_import_accepts_new_kinds_and_preserves_title_identity(database):
    catalog = PostgresCatalogRepository(database)
    tables = ("movie", "compilation")
    catalog.replace([CatalogRow(t, 42, t, "", [], [], [], None, [], None, None) for t in tables],
                    source_name="test", source_sha256="sha")
    documents = PostgresDocumentRepository(database)
    features = PostgresTitleFeaturesRepository(database)
    for table in tables:
        fragment = FragmentRecord(table=table, id=42, kind="plot", part_key="ruwiki",
                                  body=table, source_url="https://ru.wikipedia.org/wiki/Test")
        documents.save_fragments([fragment, fragment])
        features.save_all([TitleRecord(table=table, id=42, duration_minutes=80 if table == "movie" else None)])
    assert {key: [p.body for p in parts] for key, parts in documents.passages().items()} == {
        "movie:42": ["movie"], "compilation:42": ["compilation"]}
    assert features.by_card()["movie:42"].duration_minutes == 80
    assert features.by_card()["compilation:42"].duration_minutes is None
