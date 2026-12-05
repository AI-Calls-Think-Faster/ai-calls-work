from collections.abc import Iterable
from operator import itemgetter

from ivi_ml.enrichment import TitleFeatures
from psycopg import Connection
from psycopg.rows import dict_row

from src.ports.enrichment import TitleRecord


class PostgresTitleFeaturesRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save_all(self, rows: Iterable[TitleRecord]) -> None:
        fields = tuple(TitleFeatures.model_fields)
        field_values = itemgetter(*fields)
        columns = ", ".join(("catalog_table", "catalog_id", *fields))
        values = ", ".join(["%s"] * (len(fields) + 2))
        updates = ", ".join(f"{key} = excluded.{key}" for key in fields)
        with self.connection.cursor() as cursor:
            cursor.executemany(
                f"INSERT INTO title_features ({columns}) VALUES ({values}) "
                f"ON CONFLICT (catalog_table, catalog_id) DO UPDATE SET {updates}",
                ((row.table, row.id, *field_values(row.model_dump(mode="json"))) for row in rows),
            )

    def by_card(self) -> dict[str, TitleFeatures]:
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SELECT * FROM title_features")
            return {f"{row['catalog_table']}:{row['catalog_id']}": TitleFeatures.model_validate(row)
                    for row in cursor}
