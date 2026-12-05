"""Каталог: чтение дампа организаторов, словарь парсера и хранение в PostgreSQL.

Тест с базой идёт во временной схеме и пропускается, если PostgreSQL из backend/.env
недоступен (`docker compose up -d db`).
"""
import json
import sqlite3
import uuid

import pytest

from src.db.ivi_dump import read_dump
from ivi_ml.catalog import load_catalog
from ivi_ml.vocab import build_vocab
from src.web.repositories.catalog import CatalogRow

DUMP_SCHEMA = """
CREATE TABLE movie (id INT4, title TEXT, synopsis TEXT, "year" INT4, genres BLOB, categories BLOB,
                    age_restriction INT4, origin_country TEXT, ivi_rating NUMERIC, poster TEXT);
CREATE TABLE compilation (id INT4, title TEXT, synopsis TEXT, years BLOB, genres BLOB, categories BLOB,
                          age_restriction INT4, origin_country TEXT, ivi_rating NUMERIC, poster TEXT);
"""


@pytest.fixture
def dump(tmp_path):
    path = tmp_path / "dump.db"
    con = sqlite3.connect(path)
    con.executescript(DUMP_SCHEMA)
    con.execute("INSERT INTO movie VALUES (19761, 'Полосатый рейс', 'Тигры на сухогрузе.', 1961, "
                "'[\"Комедия\",\"Приключения\"]', '[\"Фильмы\"]', 6, 'СССР', 8.1, 'p.jpg')")
    con.execute("INSERT INTO compilation VALUES (19761, 'Одноклассники', NULL, ?, ?, '[\"Сериалы\"]', "
                "NULL, 'Unknown', NULL, '')",
                (b"[2017, 2016]", json.dumps(["Комедии"], ensure_ascii=False).encode()))
    con.commit()
    con.close()
    return path


def test_dump_rows_are_cleaned_in_one_place(dump):
    movie, series = read_dump(dump)
    assert (movie.content_type, movie.id, movie.years, movie.genres) == ("movie", 19761, [1961], ["Комедия", "Приключения"])
    assert (series.content_type, series.id, series.years) == ("compilation", 19761, [2016, 2017])
    assert series.genres == ["Комедии"] and series.synopsis == ""
    assert series.origin_country is None and series.poster is None and series.ivi_rating is None


def row(id_, genres, country="Россия", table="movie"):
    return CatalogRow(table, id_, f"t{id_}", "", [2000 + id_], genres, ["Фильмы"], 12, country, 7.0, None)


def test_vocab_merges_synonyms_and_ignores_row_order():
    rows = [row(1, ["Комедия"], "Франция"), row(2, ["Комедии", "Драмы"], "Италия"), row(3, ["Драмы"])]
    synonyms = {"Комедии": ["Комедия"]}
    v = build_vocab(rows, synonyms, "sha")
    assert set(v["genres"]["Комедии"]) == {"Комедии", "Комедия"} and "Комедия" not in v["genres"]
    assert v == build_vocab(rows[::-1], synonyms, "sha")
    assert v["countries"] == ["Италия", "Россия", "Франция"]  # ничья по числу — по имени
    with pytest.raises(ValueError):  # канонического имени нет в каталоге — словарь синонимов устарел
        build_vocab([row(1, ["Боевик"])], {"Боевики": ["Боевик"]}, "sha")


def test_catalog_items_get_canonical_genres():
    vocab = {"genres": {"Комедии": ["Комедии", "Комедия"]}}
    (it,) = load_catalog([row(1, ["Комедия", "Комедии"])], vocab)
    assert it.genres == ("Комедии",) and it.key == "movie:1" and it.year == 2001


def test_postgres_roundtrip_keeps_composite_key(dump):
    psycopg = pytest.importorskip("psycopg")
    from src.core.config import get_settings
    from src.db import apply_schema, connect
    from src.web.repositories.catalog import fetch_catalog, latest_import, replace_catalog

    try:
        conn = connect(get_settings().postgres.model_copy(update={"connect_timeout_s": 2}), autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL из backend/.env недоступен")
    schema = f"test_{uuid.uuid4().hex[:8]}"
    try:
        conn.execute(f"CREATE SCHEMA {schema}")
        conn.execute(f"SET search_path TO {schema}")
        apply_schema(conn)
        apply_schema(conn)  # повторный запуск безопасен
        rows = list(read_dump(dump))
        imp = replace_catalog(conn, rows, source_name="dump.db", source_sha256="abc")
        assert (imp.movies, imp.compilations, imp.source_sha256) == (1, 1, "abc")
        replace_catalog(conn, rows, source_name="dump.db", source_sha256="def")  # замена, не дубли
        assert fetch_catalog(conn) == rows and latest_import(conn).source_sha256 == "def"
    finally:
        conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        conn.close()
