from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query
from ivi_ml.contracts import CatalogTable
from pydantic import AwareDatetime, TypeAdapter, ValidationError

from src.core.config import get_settings
from src.services.catalog import catalog_card
from src.web.auth_http import API_PREFIX
from src.web.dependencies import CatalogStore, HistoryStore, get_current_user
from src.web.repositories.contracts import User
from src.web.schemas.catalog import CatalogKey, CatalogTitleSuggestion, Page, WatchHistoryEntry

history_router = APIRouter(prefix=API_PREFIX, tags=["Catalog and history"])
CurrentUser = Annotated[User, Depends(get_current_user)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(max_length=8192)]
title_cursor = TypeAdapter(tuple[str, CatalogTable, int])
history_cursor = TypeAdapter(tuple[AwareDatetime, CatalogTable, int])
T = TypeVar("T")


def decode_cursor(value: str | None, adapter: TypeAdapter[T]) -> T | None:
    if value is None:
        return None
    try:
        return adapter.validate_json(value)
    except ValidationError as error:
        raise HTTPException(422, "Некорректный cursor") from error


@history_router.get("/catalog/titles")
def titles(store: CatalogStore, q: Annotated[str, Query(max_length=get_settings().max_query_length)] = "",
           limit: PageSize = 12, cursor: Cursor = None) -> Page[CatalogTitleSuggestion]:
    rows = store.titles(q.strip(), limit + 1, decode_cursor(cursor, title_cursor))
    cards = [catalog_card(row) for row in rows[:limit]]
    items = [CatalogTitleSuggestion(key=CatalogKey(table=c.table, id=c.id), title=c.title,
                                    content_type=c.content_type, years=c.years, poster=c.poster,
                                    origin_country=c.origin_country, item=c)
             for c in cards]
    next_cursor = None
    if len(rows) > limit:
        last = cards[-1]
        next_cursor = title_cursor.dump_json((last.title, last.table, last.id)).decode()
    return Page(items=items, next_cursor=next_cursor)


@history_router.get("/me/watch-history")
def history(user: CurrentUser, store: HistoryStore, limit: PageSize = 50,
            cursor: Cursor = None) -> Page[WatchHistoryEntry]:
    rows = store.history(user.id, limit + 1, decode_cursor(cursor, history_cursor))
    items = [WatchHistoryEntry(**catalog_card(row).model_dump(), added_at=added_at)
             for row, added_at in rows[:limit]]
    next_cursor = None
    if len(rows) > limit:
        last = items[-1]
        next_cursor = history_cursor.dump_json((last.added_at, last.table, last.id)).decode()
    return Page(items=items, next_cursor=next_cursor)


@history_router.put("/me/watch-history/{table}/{item_id}", status_code=204)
def mark_watched(table: CatalogTable, item_id: int, user: CurrentUser, store: HistoryStore) -> None:
    if not store.mark(user.id, table, item_id):
        raise HTTPException(404, "Позиция каталога не найдена")


@history_router.delete("/me/watch-history/{table}/{item_id}", status_code=204)
def remove_watched(table: CatalogTable, item_id: int, user: CurrentUser, store: HistoryStore) -> None:
    store.remove(user.id, table, item_id)
