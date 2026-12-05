from collections.abc import Iterable

from ivi_ml.catalog import CatalogItem
from src.ports.catalog import CatalogImportRepository, CatalogRow
from src.web.schemas.catalog import CatalogCard


def catalog_card(row: CatalogRow) -> CatalogCard:
    return CatalogCard(
        table=row.content_type, id=row.id, title=row.title, years=row.years,
        content_type="film" if row.content_type == "movie" else "series",
        poster=row.poster, ivi_rating=row.ivi_rating, age_restriction=row.age_restriction,
        genres=row.genres, origin_country=row.origin_country, synopsis=row.synopsis or None,
        ivi_url=f"https://www.ivi.ru/watch/{row.id}" if row.content_type == "movie" else None,
    )


def search_card(item: CatalogItem) -> CatalogCard:
    return catalog_card(CatalogRow(
        content_type=item.table, id=item.id, title=item.title, synopsis=item.synopsis,
        years=list(item.years), genres=list(item.genres), categories=list(item.categories),
        age_restriction=item.age, origin_country=list(item.origin_countries),
        ivi_rating=item.rating, poster=item.poster,
    ))


def import_catalog_if_changed(catalog: CatalogImportRepository, rows: Iterable[CatalogRow], *,
                              source_name: str, source_sha256: str) -> None:
    catalog.lock_import()
    previous = catalog.latest_import()
    if previous is None or previous.source_sha256 != source_sha256:
        catalog.replace(rows, source_name=source_name, source_sha256=source_sha256)
