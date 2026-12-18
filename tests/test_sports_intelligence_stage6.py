from actions.sports_intelligence import (
    build_sports_queries,
    classify_sports_query,
    extract_structured_sports_data,
    _parse_cricbuzz_score,
    _parse_indian_express_score,
    _parse_ffws_overall,
    _parse_ffws_sportsdunia,
    _parse_tsg_talkesport,
    _parse_tsg_sportskeeda,
    rank_evidence,
)
from core.intent_router import classify_intent


def test_classifies_cricket_current_query():
    result = classify_sports_query("latest cricket score batao")
    assert result["is_sports"] is True
    assert result["domain"] == "cricket"
    assert result["intent"] == "current_lookup"


def test_classifies_ffws_query():
    result = classify_sports_query("FFWS standings and TSG ranking")
    assert result["domain"] == "esports"
    assert "ffws" in result["matched_terms"]


def test_builds_official_evidence_queries():
    queries = build_sports_queries("India cricket match result")
    assert len(queries) >= 2
    assert any("official" in query.casefold() or "icc" in query.casefold() for query in queries)


def test_ranks_official_sources_above_general_sources():
    ranked = rank_evidence([
        {"title": "General", "source": "news", "url": "https://example.com"},
        {"title": "Official", "source": "ICC", "url": "https://icc.org/match"},
    ])
    assert ranked[0]["title"] == "Official"
    assert ranked[0]["source_kind"] == "official_or_event_source"


def test_sports_command_uses_existing_web_search_tool():
    result = classify_intent("latest FFWS standings batao")
    assert result["intent"] == "WEB_SEARCH"
    assert result["tool"] == "web_search"
    assert result["action"] == "sports_intelligence"


def _page(url, rows, *, updated_at=""):
    return {
        "success": True,
        "url": url,
        "domain": url.split("/")[2],
        "title": "FFWS standings",
        "content": "Overall standings " + " ".join(" ".join(row) for row in rows),
        "tables": [{
            "kind": "standings",
            "headers": rows[0],
            "rows": rows,
            "entity_column": 1,
            "rank_column": 0,
            "points_column": 2,
        }],
        "retrieved_at": "2026-11-16T00:00:00+00:00",
        "published_at": "",
        "updated_at": updated_at,
    }


def test_extracts_readable_standings_and_preserves_source_metadata():
    results = [{
        "title": "Official FFWS standings",
        "source": "Free Fire Esports",
        "url": "https://esports.example/standings",
        "source_kind": "official_or_event_source",
    }]
    data = extract_structured_sports_data(
        results, "FFWS overall standings", fetcher=lambda url, max_chars: _page(
            url, [["Rank", "Team", "Points"], ["1", "TSG", "42"]]
        )
    )
    assert data["records"][0]["team"] == "TSG"
    assert data["records"][0]["rank"] == "1"
    assert data["records"][0]["points"] == "42"
    assert data["records"][0]["source_url"] == "https://esports.example/standings"
    assert data["records"][0]["verification_status"] == "OFFICIALLY VERIFIED"


def test_detects_conflicting_values_for_same_team_and_scope():
    results = [
        {"title": "Official", "source": "FFWS", "url": "https://official.example/a",
         "source_kind": "official_or_event_source"},
        {"title": "Specialist", "source": "Liquipedia", "url": "https://liquipedia.net/b",
         "source_kind": "specialist_source"},
    ]
    pages = {
        "https://official.example/a": _page(
            "https://official.example/a", [["Rank", "Team", "Points"], ["1", "TSG", "42"]]
        ),
        "https://liquipedia.net/b": _page(
            "https://liquipedia.net/b", [["Rank", "Team", "Points"], ["1", "TSG", "40"]]
        ),
    }
    data = extract_structured_sports_data(
        results, "FFWS overall standings", fetcher=lambda url, max_chars: pages[url]
    )
    assert data["conflicts"]
    assert all(record["verification_status"] == "CONFLICTING DATA" for record in data["records"])


def test_query_facets_keep_daily_and_overall_scopes_separate():
    daily = classify_sports_query("FFWS Day 2 standings")
    overall = classify_sports_query("FFWS overall standings")
    assert daily["scope"] == "daily"
    assert daily["match_day"] == 2
    assert overall["scope"] == "overall"


def test_cricbuzz_connector_extracts_match_specific_score():
    page = {
        "url": "https://www.cricbuzz.com/live-cricket-scores/147953/rsa-vs-ban-1st-test",
        "title": "Cricket commentary | RSA vs BAN, 1st Test, Bangladesh tour",
        "content": "South Africa vs Bangladesh, 1st Test. At stumps Over 84 327-6",
        "retrieved_at": "2026-11-16T06:00:00+00:00",
    }
    records = _parse_cricbuzz_score(
        {"url": page["url"], "source": "Cricbuzz"}, page, {"sport": "cricket", "game": "cricket"}
    )
    assert records[0]["score"] == "327-6"
    assert records[0]["overs"] == "84"
    assert records[0]["match_identity"] == "RSA vs BAN"


def test_ffws_connector_keeps_overall_rankings_structured():
    page = {
        "url": "https://www.talkesport.com/mobile-gaming/garena-free-fire/live-ffws-2026-global-finals-day-1-points-table-check-ffws-overall-standings/",
        "content": "FFWS 2026 Global Finals Overall Standings After Match 12/12 1st Place: LOUD – 124 Points 20th Place: TSG Pros – 34 Points",
        "retrieved_at": "2026-11-16T06:00:00+00:00",
    }
    records = _parse_ffws_overall(
        {"url": page["url"], "source": "TalkEsport"}, page, {"sport": "esports"}
    )
    assert records[0]["team"] == "LOUD"
    assert records[0]["rank"] == 1
    assert records[0]["points"] == 124
    assert records[0]["stage"] == "global_finals_overall"


def test_ffws_independent_connector_preserves_day_snapshot():
    page = {
        "url": "https://www.sportsdunia.com/esports/free-fire-ffws-global-final-2026-day-1-points-table",
        "content": "Team Loud leads the overall FFWS Global Final 2026 points table Day 1 with 124 points after six games across all groups.",
        "retrieved_at": "2026-11-16T06:00:00+00:00",
    }
    records = _parse_ffws_sportsdunia(
        {"url": page["url"], "source": "SportsDunia"}, page,
        {"sport": "esports", "game": "Free Fire"},
    )
    assert (records[0]["team"], records[0]["rank"], records[0]["points"]) == (
        "LOUD", 1, 124
    )
    assert records[0]["stage"] == "global_finals_day_1_overall"
    assert records[0]["snapshot"] == "after six games"


def test_tsg_connector_extracts_identity_and_knockout_status():
    page = {
        "url": "https://www.talkesport.com/mobile-gaming/garena-free-fire/tsg-pros-eliminated-ffws-2026-global-finals/",
        "content": "TSG Pros finished 21st with 315 points in Knockout Phase 1 of the FFWS 2026 Global Finals.",
        "retrieved_at": "2026-11-16T06:00:00+00:00",
        "tables": [],
    }
    records = _parse_tsg_talkesport(
        {"url": page["url"], "source": "TalkEsport"}, page, {"sport": "esports"}
    )
    assert records[0]["team"] == "TSG Pros"
    assert records[0]["rank"] == 21
    assert records[0]["points"] == 315
    assert records[0]["event_status"] == "ELIMINATED"


def test_independent_cricket_connector_preserves_same_innings_identity():
    page = {
        "url": "https://indianexpress.com/section/sports/cricket/live-score/south-africa-vs-bangladesh-1st-test-2026/",
        "content": "South Africa vs Bangladesh Bangladesh: 327/6 (84.0)",
        "retrieved_at": "2026-11-16T06:00:00+00:00",
    }
    records = _parse_indian_express_score(
        {"url": page["url"], "source": "Indian Express"}, page,
        {"sport": "cricket", "game": "cricket"},
    )
    assert records[0]["score"] == "327-6"
    assert records[0]["overs"] == "84.0"
    assert records[0]["match_identity"] == "RSA vs BAN"


def test_independent_tsg_connector_preserves_knockout_scope():
    page = {
        "url": "https://www.sportskeeda.com/free-fire/news-indian-team-tsg-pros-eliminated-ffws-2026-global-finals",
        "content": "TSG Pros finished 21st with 315 points in Knockout Phase 1.",
        "retrieved_at": "2026-11-16T06:00:00+00:00",
    }
    records = _parse_tsg_sportskeeda(
        {"url": page["url"], "source": "Sportskeeda"}, page,
        {"sport": "esports", "game": "Free Fire"},
    )
    assert (records[0]["team"], records[0]["rank"], records[0]["points"]) == (
        "TSG Pros", 21, 315
    )
    assert records[0]["stage"] == "knockout_phase_1"


def test_tsg_independent_connector_accepts_standings_table_wording():
    page = {
        "url": "https://www.sportskeeda.com/free-fire/news-indian-team-tsg-pros-eliminated-ffws-2026-global-finals",
        "content": "Knockout Stage overall standings: Stellar Esports - 317 points TSG Pros - 315 points",
        "retrieved_at": "2026-11-16T06:00:00+00:00",
    }
    records = _parse_tsg_sportskeeda(
        {"url": page["url"], "source": "Sportskeeda"}, page,
        {"sport": "esports", "game": "Free Fire"},
    )
    assert (records[0]["rank"], records[0]["points"]) == (21, 315)
