from actions.sports_intelligence import extract_structured_sports_data


def _source_page(url, content, tables=None):
    return {
        "success": True,
        "url": url,
        "domain": url.split("/")[2],
        "title": "Source page",
        "content": content,
        "tables": tables or [],
        "retrieved_at": "2026-11-16T06:00:00+00:00",
        "published_at": "2026-11-15T00:00:00+00:00",
        "updated_at": "",
    }


def test_cricket_connector_requires_match_specific_cricbuzz_url():
    url = "https://www.cricbuzz.com/live-cricket-scores/147953/rsa-vs-ban-1st-test"
    result = extract_structured_sports_data(
        [{"url": url, "source": "Cricbuzz"}],
        "latest cricket score South Africa Bangladesh",
        fetcher=lambda value, max_chars: _source_page(
            value,
            "South Africa vs Bangladesh, 1st Test. At stumps Over 84 327-6",
        ),
    )
    record = result["records"][0]
    assert record["score"] == "327-6"
    assert record["match_identity"] == "RSA vs BAN"
    assert record["extraction_method"] == "source_specific_connector"


def test_ffws_overall_connector_preserves_stage_and_historical_status():
    url = "https://www.talkesport.com/mobile-gaming/garena-free-fire/live-ffws-2026-global-finals-day-1-points-table-check-ffws-overall-standings/"
    result = extract_structured_sports_data(
        [{"url": url, "source": "TalkEsport"}],
        "FFWS 2026 overall standings",
        fetcher=lambda value, max_chars: _source_page(
            value,
            "FFWS 2026 Global Finals Overall Standings "
            "1st Place: LOUD – 124 Points",
        ),
    )
    record = result["records"][0]
    assert (record["team"], record["rank"], record["points"]) == ("LOUD", 1, 124)
    assert record["stage"] == "global_finals_overall"
    assert record["verification_status"] == "HISTORICAL"


def test_tsg_knockout_and_ffws_overall_are_not_merged():
    overall_url = "https://www.talkesport.com/mobile-gaming/garena-free-fire/live-ffws-2026-global-finals-day-1-points-table-check-ffws-overall-standings/"
    knockout_url = "https://www.talkesport.com/mobile-gaming/garena-free-fire/tsg-pros-eliminated-ffws-2026-global-finals/"
    pages = {
        overall_url: _source_page(
            overall_url,
            "FFWS 2026 Global Finals Overall Standings "
            "20th Place: TSG Pros – 34 Points",
        ),
        knockout_url: _source_page(
            knockout_url,
            "TSG Pros finished 21st with 315 points in Knockout Phase 1 "
            "of the FFWS 2026 Global Finals.",
        ),
    }
    result = extract_structured_sports_data(
        [{"url": overall_url, "source": "TalkEsport"},
         {"url": knockout_url, "source": "TalkEsport"}],
        "TSG Pros FFWS 2026 performance",
        fetcher=lambda value, max_chars: pages[value],
    )
    stages = {(record["stage"], record["rank"], record["points"]) for record in result["records"]}
    assert ("global_finals_overall", 20, 34) in stages
    assert ("knockout_phase_1", 21, 315) in stages
    assert not result["conflicts"]


def test_same_match_cross_source_is_marked_independent_and_retrieved():
    cricbuzz = "https://www.cricbuzz.com/live-cricket-scores/147953/rsa-vs-ban-1st-test"
    indian_express = "https://indianexpress.com/section/sports/cricket/south-africa-vs-bangladesh-1st-test-2026/"
    pages = {
        cricbuzz: _source_page(
            cricbuzz,
            "South Africa vs Bangladesh, 1st Test. At stumps Over 84 327-6",
        ),
        indian_express: _source_page(
            indian_express,
            "South Africa vs Bangladesh Bangladesh: 327/6 (84.0)",
        ),
    }
    result = extract_structured_sports_data(
        [{"url": cricbuzz, "source": "Cricbuzz"},
         {"url": indian_express, "source": "Indian Express"}],
        "latest cricket score South Africa Bangladesh",
        fetcher=lambda value, max_chars: pages[value],
    )
    assert result["retrieval_status"] == "Retrieved in current run"
    assert result["independent_source_count"] == 2
    assert result["evidence_status"] == "CROSS-SOURCE VERIFIED"
    assert not result["conflicts"]


def test_duplicate_same_domain_sources_are_not_independent():
    first = "https://www.talkesport.com/mobile-gaming/garena-free-fire/a"
    second = "https://www.talkesport.com/mobile-gaming/garena-free-fire/b"
    pages = {
        first: _source_page(first, "FFWS 2026 Global Finals Overall Standings 1st Place: LOUD – 124 Points"),
        second: _source_page(second, "FFWS 2026 Global Finals Overall Standings 1st Place: LOUD – 124 Points"),
    }
    result = extract_structured_sports_data(
        [{"url": first, "source": "TalkEsport"},
         {"url": second, "source": "TalkEsport"}],
        "FFWS 2026 overall standings",
        fetcher=lambda value, max_chars: pages[value],
    )
    assert result["independent_source_count"] == 1
    assert result["evidence_status"] == "SINGLE SOURCE"
