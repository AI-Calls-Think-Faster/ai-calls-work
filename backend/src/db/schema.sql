-- Каталог Иви. Источник — дамп организаторов ivi_aviahackathon.db (SQLite),
-- загрузка: scripts/import_catalog.py. Две таблицы дампа сведены в одну:
-- числовой id повторяется между фильмами и сериалами, ключ — (content_type, id).
CREATE TABLE IF NOT EXISTS catalog_item (
    content_type    text      NOT NULL CHECK (content_type IN ('movie', 'compilation')),
    id              integer   NOT NULL,
    title           text      NOT NULL DEFAULT '',
    synopsis        text      NOT NULL DEFAULT '',
    years           integer[] NOT NULL DEFAULT '{}',  -- у фильма один год, у сериала годы сезонов
    genres          text[]    NOT NULL DEFAULT '{}',  -- как в дампе; канонические имена — в коде по vocab.json
    categories      text[]    NOT NULL DEFAULT '{}',
    age_restriction integer,
    origin_country  text,                             -- NULL вместо «Unknown» и пустой строки дампа
    ivi_rating      double precision,
    poster          text,
    PRIMARY KEY (content_type, id)
);

-- Журнал загрузок: какой дамп сейчас в каталоге.
CREATE TABLE IF NOT EXISTS catalog_import (
    id            serial      PRIMARY KEY,
    source_name   text        NOT NULL,
    source_sha256 text        NOT NULL,
    movies        integer     NOT NULL,
    compilations  integer     NOT NULL,
    imported_at   timestamptz NOT NULL DEFAULT now()
);
