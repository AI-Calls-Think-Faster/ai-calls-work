from dataclasses import replace

from ivi_ml.contracts import SearchFilters, SearchQuery
from ivi_ml.enrichment import Passage, TitleFeatures
from ivi_ml.evidence import CheckCondition, parse_checks
from ivi_ml.query_parser import normalize
from ivi_ml.retrieval import Retriever
from ivi_ml.search import _catalog_evidence
from ivi_ml.vocab import load_vocab
from test_search import item


def test_season_supplies_its_own_citation_and_unknown_minutes_stay_unknown():
    words = "Сержант Доакс следит за Декстером."
    season = Passage("season", "2", words, "https://www.ivi.ru/watch/dexter/season2")
    dexter = replace(item(1, "Декстер", "Судмедэксперт"), passages=(season,))
    short = replace(item(1, "Кино", "Путешествие", table="compilation"),
                    features=TitleFeatures(duration_minutes=80, based_on_true_events=True, original_title="Voyage"))
    retriever = Retriever([short, dexter])
    query = SearchQuery(intent="identify", route="semantic", filters=SearchFilters(), required_semantic=[words])
    hit = retriever.search(query).hits[0].item
    verdicts, downgraded = parse_checks({"results": [{"key": hit.key, "checks": [
        {"condition_id": "s1", "verdict": "yes", "quote": words}]}]}, [CheckCondition("s1", "require", words)], [hit])
    assert not downgraded and verdicts[hit.key]["s1"].verdict == "yes"
    assert _catalog_evidence(hit, words).url == season.url and hit == dexter
    for filters in ({"duration_max_minutes": 90}, {"based_on_true_events": True}, {"title": "Voyage"}):
        parsed, _ = normalize({"filters": filters}, load_vocab())
        assert parsed.route == "filters"
        assert [h.item.key for h in retriever.search(parsed).hits] == [short.key]
