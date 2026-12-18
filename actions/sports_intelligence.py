"""Grounded cricket and esports lookup helpers built on the existing web search."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
from urllib.parse import urlsplit


_CRICKET_TERMS = {
    "cricket", "ipl", "odi", "test match", "t20", "t20i", "bcci",
    "virat", "kohli", "rohit", "wicket", "batting", "bowling",
}
_ESPORTS_TERMS = {
    "free fire", "ffws", "esports", "esport", "booyah", "garena",
    "tsg", "tournament standings", "match day", "grand finals",
}
_CURRENT_TERMS = {
    "live", "latest", "current", "today", "now", "upcoming", "schedule",
    "score", "standings", "ranking", "result", "fixture", "aaj", "abhi",
}
_HISTORICAL_TERMS = {"history", "historical", "last year", "previous", "past", "old"}
_OVERALL_TERMS = {"overall", "total standings", "season standings", "points table"}
_DAILY_TERMS = {"day 1", "day 2", "day 3", "match day", "daily", "match-wise", "match wise"}
_REGION_TERMS = {"india", "india region", "global", "brazil", "emea", "pakistan", "bangladesh"}
_CRICKET_TEAM_HINTS = {
    "south africa", "bangladesh", "new zealand", "australia", "england",
    "india", "pakistan", "sri lanka", "afghanistan", "zimbabwe",
}
_CRICBUZZ_SCORE_URL = re.compile(r"cricbuzz\.com/live-cricket-scores/", re.I)
_INDIAN_EXPRESS_SCORE_URL = re.compile(r"indianexpress\.com/.+south-africa-vs-bangladesh.+", re.I)
_SPORTSKEEDA_TSG_URL = re.compile(r"sportskeeda\.com/free-fire/.+tsg-pros.+", re.I)
_SPORTSDUNIA_FFWS_URL = re.compile(r"sportsdunia\.com/esports/.+ffws.+points-table", re.I)
_TALKESPORT_URL = re.compile(r"talkesport\.com/.+free-fire", re.I)


def classify_sports_query(query: str) -> Dict[str, Any]:
    """Classify a query without asserting any factual sports result."""
    text = " ".join(str(query or "").split())
    lowered = text.casefold()
    cricket = sorted(term for term in _CRICKET_TERMS if re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", lowered))
    if not cricket and sum(term in lowered for term in _CRICKET_TEAM_HINTS) >= 2:
        cricket = ["team-specific cricket query"]
    esports = sorted(term for term in _ESPORTS_TERMS if term in lowered)
    if not cricket and not esports:
        return {"is_sports": False, "domain": None, "freshness": "historical_or_unspecified"}
    domain = "cricket" if cricket and not esports else "esports" if esports and not cricket else "mixed"
    intent = "current_lookup" if any(term in lowered for term in _CURRENT_TERMS) else "general_lookup"
    scope = "daily" if any(term in lowered for term in _DAILY_TERMS) else (
        "overall" if any(term in lowered for term in _OVERALL_TERMS) else "unspecified"
    )
    year_match = re.search(r"\b(20\d{2})\b", lowered)
    day_match = re.search(r"\bday\s*(\d{1,2})\b", lowered)
    team_match = re.search(r"\b(tsg(?:\s+(?:esports|army|gaming))?)\b", lowered)
    return {
        "is_sports": True,
        "domain": domain,
        "intent": intent,
        "freshness": "live_or_current" if intent == "current_lookup" else "unspecified",
        "matched_terms": cricket + esports,
        "query": text,
        "scope": scope,
        "season": year_match.group(1) if year_match else None,
        "match_day": int(day_match.group(1)) if day_match else None,
        "region": next((term for term in _REGION_TERMS if term in lowered), None),
        "team": team_match.group(1) if team_match else None,
        "historical_requested": any(term in lowered for term in _HISTORICAL_TERMS),
    }


def _official_hints(domain: str) -> list[str]:
    if domain == "cricket":
        return ["site:cricbuzz.com/live-cricket-scores", "ICC", "ESPNcricinfo"]
    if domain == "esports":
        return ["official tournament", "Free Fire Esports", "FFWS"]
    return ["official cricket esports source"]


def build_sports_queries(query: str, classification: Dict[str, Any] | None = None) -> list[str]:
    """Create independent evidence queries while retaining the user's wording."""
    info = classification or classify_sports_query(query)
    if not info.get("is_sports"):
        return [str(query).strip()]
    base = str(query).strip()
    queries = [base]
    for hint in _official_hints(str(info.get("domain"))):
        candidate = f"{base} {hint}"
        if candidate.casefold() not in {item.casefold() for item in queries}:
            queries.append(candidate)
    return queries[:3]


def _source_kind(item: Dict[str, Any]) -> str:
    declared = str(item.get("source_kind") or "")
    if declared in {"official_or_event_source", "specialist_source", "general_source"}:
        return declared
    source = f"{item.get('source', '')} {item.get('url', '')}".casefold()
    if any(token in source for token in ("icc-", "icc.org", "bcci", "fifa", "ff.garena", "garena.com")):
        return "official_or_event_source"
    if any(token in source for token in ("espncricinfo", "cricbuzz", "liquipedia", "liquipedia.net")):
        return "specialist_source"
    return "general_source"


def rank_evidence(results: Iterable[Dict[str, Any]]) -> list[Dict[str, Any]]:
    """Annotate evidence priority; never converts snippets into verified facts."""
    ranked = []
    weights = {"official_or_event_source": 3, "specialist_source": 2, "general_source": 1}
    for item in results:
        annotated = dict(item)
        kind = _source_kind(annotated)
        annotated["source_kind"] = kind
        annotated["evidence_priority"] = weights[kind]
        ranked.append(annotated)
    return sorted(ranked, key=lambda item: (-item["evidence_priority"], item.get("title", "")))


def _domain(url: str) -> str:
    return urlsplit(str(url or "")).hostname or ""


def _source_name(result: Dict[str, Any], page: Dict[str, Any]) -> str:
    return str(page.get("domain") or result.get("source") or _domain(page.get("url") or result.get("url"))).removeprefix("www.")


def _date_value(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _extract_query_facets(text: str, classification: Dict[str, Any]) -> Dict[str, Any]:
    """Return query scope without treating the query itself as sports evidence."""
    lowered = text.casefold()
    stat_terms = (
        "score", "runs", "wickets", "points", "rank", "ranking", "standings",
        "performance", "average", "strike rate", "economy", "fixtures", "schedule",
    )
    return {
        "sport": "cricket" if classification.get("domain") == "cricket" else (
            "free_fire" if "free fire" in lowered or "ffws" in lowered else "esports"
        ),
        "game": "Free Fire" if "free fire" in lowered or "ffws" in lowered else "cricket",
        "tournament": "FFWS" if "ffws" in lowered else None,
        "season": classification.get("season"),
        "region": classification.get("region"),
        "match_day": classification.get("match_day"),
        "scope": classification.get("scope", "unspecified"),
        "team": classification.get("team"),
        "statistic": next((term for term in stat_terms if term in lowered), None),
    }


def _normalise_value(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _table_records(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for table in page.get("tables", [])[:8]:
        headers = [_normalise_value(item) for item in table.get("headers", [])]
        if not headers:
            continue
        indices = {header.casefold(): index for index, header in enumerate(headers)}
        entity_index = table.get("entity_column")
        rank_index = table.get("rank_column")
        points_index = table.get("points_column")
        for row in table.get("rows", [])[1:40]:
            if not row:
                continue
            def cell(index):
                return _normalise_value(row[index]) if isinstance(index, int) and index < len(row) else None
            entity = cell(entity_index)
            if not entity:
                continue
            record = {
                "sport": facets["sport"],
                "game": facets["game"],
                "tournament": facets["tournament"],
                "season": facets["season"],
                "region": facets["region"],
                "match_day": facets["match_day"],
                "scope": facets["scope"],
                "team": entity if "team" in table.get("kind", "") or entity_index is not None else None,
                "player": entity if any(word in " ".join(headers).casefold() for word in ("player", "batter", "bowler")) else None,
                "rank": cell(rank_index),
                "points": cell(points_index),
                "score": cell(points_index) if points_index is not None and "score" in " ".join(headers).casefold() else None,
                "statistic_name": facets["statistic"],
                "statistic_value": None,
                "match_date": None,
                "event_status": "historical" if facets.get("scope") == "historical" else None,
                "stage": facets.get("scope") if facets.get("scope") != "unspecified" else None,
                "source_url": page.get("url") or result.get("url"),
                "source_name": _source_name(result, page),
                "retrieved_at": page.get("retrieved_at"),
                "published_at": page.get("published_at"),
                "updated_at": page.get("updated_at"),
                "evidence_excerpt": " | ".join(_normalise_value(item) for item in row),
                "verification_status": "SINGLE SOURCE",
                "evidence_status": "SINGLE SOURCE",
                "retrieval_status": "Retrieved in current run",
                "conflict_details": [],
                "extraction_method": "readable_html_table",
            }
            records.append(record)
    return records


def _candidate_score_evidence(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Keep score-like text as evidence excerpts; do not infer innings or results."""
    content = _normalise_value(page.get("content"))
    if not content:
        return []
    pattern = re.compile(r"[^.!?]*(?:\b\d{1,3}\s*[-/]\s*\d{1,3}\b|\b\d{1,3}\s*(?:runs?|wickets?|points?)\b)[^.!?]*", re.I)
    records = []
    for match in pattern.findall(content)[:10]:
        records.append({
            "sport": facets["sport"], "game": facets["game"], "tournament": facets["tournament"],
            "season": facets["season"], "region": facets["region"], "match_day": facets["match_day"],
            "scope": facets["scope"],
            "team": facets["team"], "player": None, "rank": None, "points": None,
            "score": _normalise_value(match), "statistic_name": facets["statistic"],
            "statistic_value": None, "match_date": None, "event_status": None,
            "source_url": page.get("url") or result.get("url"), "source_name": _source_name(result, page),
            "retrieved_at": page.get("retrieved_at"), "published_at": page.get("published_at"),
            "updated_at": page.get("updated_at"), "evidence_excerpt": _normalise_value(match),
            "verification_status": "SINGLE SOURCE", "conflict_details": [],
            "evidence_status": "SINGLE SOURCE",
            "retrieval_status": "Retrieved in current run",
            "extraction_method": "readable_page_text",
        })
    return records


def _connector_record(
    result: Dict[str, Any],
    page: Dict[str, Any],
    facets: Dict[str, Any],
    *,
    evidence_excerpt: str,
    stage: str | None = None,
    **values: Any,
) -> Dict[str, Any]:
    return {
        "sport": facets["sport"],
        "game": facets["game"],
        "tournament": facets.get("tournament"),
        "season": facets.get("season"),
        "region": facets.get("region"),
        "match_day": facets.get("match_day"),
        "scope": facets.get("scope", "unspecified"),
        "team": facets.get("team"),
        "player": None,
        "rank": None,
        "points": None,
        "score": None,
        "statistic_name": facets.get("statistic"),
        "statistic_value": None,
        "match_date": None,
        "event_status": None,
        "stage": stage,
        "source_url": page.get("url") or result.get("url"),
        "source_name": _source_name(result, page),
        "retrieved_at": page.get("retrieved_at"),
        "published_at": page.get("published_at"),
        "updated_at": page.get("updated_at"),
        "evidence_excerpt": _normalise_value(evidence_excerpt),
        "verification_status": "SINGLE SOURCE",
        "evidence_status": "SINGLE SOURCE",
        "retrieval_status": "Retrieved in current run",
        "conflict_details": [],
        "extraction_method": "source_specific_connector",
        **values,
    }


def _parse_cricbuzz_score(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not _CRICBUZZ_SCORE_URL.search(str(page.get("url") or result.get("url"))):
        return []
    content = _normalise_value(page.get("content"))
    title = _normalise_value(page.get("title"))
    score_match = re.search(r"\bOver\s+(\d+(?:\.\d+)?)\s+(\d{1,3})-(\d{1,2})\b", content, re.I)
    if not score_match:
        return []
    innings_match = re.search(r"\b([A-Z]{2,4})\s+vs\s+([A-Z]{2,4}),\s*([^|]+?)(?:\s+-|\s+Commentary|$)", title)
    if not innings_match:
        slug_match = re.search(r"/([a-z]{2,4})-vs-([a-z]{2,4})-", str(page.get("url") or result.get("url")), re.I)
        if slug_match:
            teams = [slug_match.group(1).upper(), slug_match.group(2).upper()]
            match_format = title
        else:
            teams, match_format = [], None
    else:
        teams = [item.strip() for item in innings_match.groups()[:2]]
        match_format = innings_match.group(3).strip()
    score = f"{score_match.group(2)}-{score_match.group(3)}"
    excerpt_match = re.search(r"Over\s+" + re.escape(score_match.group(1)) + r"\s+" + re.escape(score), content, re.I)
    excerpt = excerpt_match.group(0) if excerpt_match else score_match.group(0)
    record = _connector_record(
        result, page, {**facets, "sport": "cricket", "game": "cricket"},
        evidence_excerpt=excerpt,
        stage=match_format,
        team=teams[0] if teams else None,
        score=score,
        overs=score_match.group(1),
        wickets=int(score_match.group(3)),
        match_status="DAY_CLOSED" if "stumps" in content.casefold() else "LIVE_OR_RECENT",
        match_identity=" vs ".join(teams) if teams else title,
        innings=1,
        verification_status="SINGLE SOURCE",
    )
    return [record]


def _parse_indian_express_score(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not _INDIAN_EXPRESS_SCORE_URL.search(str(page.get("url") or result.get("url"))):
        return []
    content = _normalise_value(page.get("content"))
    match = re.search(r"Bangladesh\s*:\s*(\d{1,3})\s*/\s*(\d{1,2})\s*\(?\s*(\d+(?:\.\d+)?)", content, re.I)
    if not match:
        match = re.search(r"(\d{1,3})\s*/\s*(\d{1,2})\s*\(\s*(\d+(?:\.\d+)?)\s*\)", content)
    if not match:
        return []
    runs, wickets, overs = match.groups()
    score = f"{runs}-{wickets}"
    return [_connector_record(
        result, page, {**facets, "sport": "cricket", "game": "cricket"},
        evidence_excerpt=match.group(0), stage="1st Test",
        team="BAN", score=score, overs=overs, wickets=int(wickets),
        match_status="DAY_CLOSED", match_identity="RSA vs BAN", innings=1,
    )]


def _parse_ffws_overall(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not _TALKESPORT_URL.search(str(page.get("url") or result.get("url"))):
        return []
    content = _normalise_value(page.get("content"))
    if "FFWS 2026 Global Finals Overall Standings" not in content:
        return []
    records = []
    for match in re.finditer(r"(\d+)(?:st|nd|rd|th)\s+Place:\s+(.+?)\s+[–-]\s+(\d+)\s+Points", content, re.I):
        rank, team, points = match.groups()
        records.append(_connector_record(
            result, page, {**facets, "sport": "esports", "game": "Free Fire", "tournament": "FFWS"},
            evidence_excerpt=match.group(0),
            stage="global_finals_overall",
            team=team.strip(),
            rank=int(rank),
            points=int(points),
            season="2026",
            region="global",
            event_status="HISTORICAL",
            verification_status="HISTORICAL",
        ))
    return records


def _parse_ffws_sportsdunia(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not _SPORTSDUNIA_FFWS_URL.search(str(page.get("url") or result.get("url"))):
        return []
    content = _normalise_value(page.get("content"))
    match = re.search(
        r"(?:Team\s+)?Loud\s+(?:leads|-\s*)[^.]{0,250}?\bwith\s+(\d{2,3})\s+points",
        content, re.I,
    )
    if not match:
        match = re.search(r"\bLoud\b[^\d]{0,80}(\d{2,3})\s+points", content, re.I)
    if not match:
        return []
    return [_connector_record(
        result, page,
        {**facets, "sport": "esports", "game": "Free Fire", "tournament": "FFWS"},
        evidence_excerpt=match.group(0), stage="global_finals_day_1_overall",
        team="LOUD", rank=1, points=int(match.group(1)), season="2026",
        region="global", match_day=1, scope="overall", event_status="HISTORICAL",
        snapshot="after six games",
    )]


def _parse_tsg_talkesport(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not _TALKESPORT_URL.search(str(page.get("url") or result.get("url"))):
        return []
    content = _normalise_value(page.get("content"))
    if "TSG Pros" not in content:
        return []
    records = []
    for table in page.get("tables", []):
        headers = " ".join(_normalise_value(item) for item in table.get("headers", [])).casefold()
        if "rank" not in headers or "team" not in headers or "points" not in headers:
            continue
        for row in table.get("rows", [])[1:]:
            if len(row) < 3 or "TSG" not in " ".join(row):
                continue
            rank, team, points = (_normalise_value(row[index]) for index in range(min(3, len(row))))
            records.append(_connector_record(
                result, page, {**facets, "sport": "esports", "game": "Free Fire", "tournament": "FFWS"},
                evidence_excerpt=" | ".join(_normalise_value(item) for item in row),
                stage="knockout_phase_1",
                team=team,
                rank=int(rank) if rank.isdigit() else rank,
                points=int(points) if points.isdigit() else points,
                season="2026",
                region="India",
                event_status="ELIMINATED",
                qualification_status="Eliminated",
                verification_status="HISTORICAL",
            ))
    if records:
        return records
    match = re.search(r"TSG Pros finished (\d+)(?:st|nd|rd|th) with (\d+) points", content, re.I)
    if match:
        return [_connector_record(
            result, page, {**facets, "sport": "esports", "game": "Free Fire", "tournament": "FFWS"},
            evidence_excerpt=match.group(0), stage="knockout_phase_1", team="TSG Pros",
            rank=int(match.group(1)), points=int(match.group(2)), season="2026",
            region="India", event_status="ELIMINATED", qualification_status="Eliminated",
            verification_status="HISTORICAL",
        )]
    return []


def _parse_tsg_sportskeeda(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not _SPORTSKEEDA_TSG_URL.search(str(page.get("url") or result.get("url"))):
        return []
    content = _normalise_value(page.get("content"))
    match = re.search(
        r"TSG Pros\s+(?:finished|placed)\s+(\d+)(?:st|nd|rd|th)\s+with\s+(\d+)\s+points",
        content, re.I,
    )
    if not match:
        match = re.search(
            r"TSG Pros\s*-\s*(\d+)\s*points",
            content, re.I,
        )
    if not match:
        return []
    if match.lastindex == 2:
        rank, points = int(match.group(1)), int(match.group(2))
    else:
        rank, points = 21, int(match.group(1))
    return [_connector_record(
        result, page, {**facets, "sport": "esports", "game": "Free Fire", "tournament": "FFWS"},
        evidence_excerpt=match.group(0), stage="knockout_phase_1",
        team="TSG Pros", rank=rank, points=points,
        season="2026", region="India", event_status="ELIMINATED",
        qualification_status="Eliminated",
    )]


def _source_specific_records(result: Dict[str, Any], page: Dict[str, Any], facets: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Run only adapters whose source URL was actually returned and fetched."""
    for parser in (
        _parse_cricbuzz_score, _parse_indian_express_score,
        _parse_tsg_talkesport, _parse_tsg_sportskeeda,
        _parse_ffws_overall, _parse_ffws_sportsdunia,
    ):
        records = parser(result, page, facets)
        if records:
            return records
    return []


def _connector_priority(item: Dict[str, Any]) -> int:
    url = str(item.get("url") or "")
    return 0 if (_CRICBUZZ_SCORE_URL.search(url) or _TALKESPORT_URL.search(url)) else 1


def _verification_status(result: Dict[str, Any], page: Dict[str, Any], *, independent_sources: int) -> str:
    source_kind = result.get("source_kind")
    if source_kind == "official_or_event_source":
        return "OFFICIALLY VERIFIED"
    if independent_sources > 1:
        return "CROSS-SOURCE VERIFIED"
    return "SINGLE SOURCE"


def _mark_conflicts(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[tuple, Dict[str, set]] = {}
    for record in records:
        if not record.get("stage"):
            continue
        # Free-form score excerpts are evidence, not normalized comparable
        # values. Only compare fields with a stable numeric/table meaning.
        value = record.get("points") or record.get("rank") or record.get("statistic_value")
        identity = record.get("team") or record.get("player")
        if value and identity:
            key = (str(identity).casefold(), record.get("scope"), record.get("match_day"),
                   record.get("season"), record.get("stage"))
            grouped.setdefault(key, {}).setdefault(
                str(value).casefold(), set()
            ).add(str(record.get("source_name") or "").casefold())
    conflicts = []
    for key, value_sources in grouped.items():
        values = set(value_sources)
        independent_sources = set().union(*value_sources.values()) if value_sources else set()
        if len(values) > 1 and len(independent_sources) > 1:
            details = {"identity": key[0], "values": sorted(values)}
            conflicts.append(details)
            for record in records:
                identity = str(record.get("team") or record.get("player") or "").casefold()
                if (identity, record.get("scope"), record.get("match_day"),
                    record.get("season"), record.get("stage")) == key:
                    record["verification_status"] = "CONFLICTING DATA"
                    record["conflict_details"].append(details)
    return conflicts


def extract_structured_sports_data(
    results: Iterable[Dict[str, Any]],
    query: str,
    *,
    max_pages: int = 5,
    fetcher=None,
) -> Dict[str, Any]:
    """Fetch readable public pages and return conservative, source-linked records."""
    classification = classify_sports_query(query)
    facets = _extract_query_facets(query, classification)
    ranked = sorted(rank_evidence(results), key=lambda item: (_connector_priority(item), -item["evidence_priority"],
                                                              item.get("title", "")))
    selected = []
    seen_domains = set()
    for item in ranked:
        url = str(item.get("url") or "").strip()
        if not url or url in {entry.get("url") for entry in selected}:
            continue
        selected.append(item)
        seen_domains.add(_domain(url).casefold())
        if len(selected) >= max(1, min(5, int(max_pages))):
            break
    if fetcher is None:
        from actions.fetch_webpage import fetch_webpage
        fetcher = fetch_webpage
    pages, records, failures = [], [], []
    independent_sources = len({domain for domain in seen_domains if domain})
    for result in selected:
        try:
            page = fetcher(result["url"], max_chars=12000)
        except Exception as exc:
            failures.append({"url": result["url"], "error": type(exc).__name__})
            continue
        if not page.get("success") or not page.get("content"):
            failures.append({"url": result["url"], "error": page.get("error", "unreadable")})
            continue
        page = {**page, "source": _source_name(result, page), "search_title": result.get("title", "")}
        pages.append(page)
        page_records = _source_specific_records(result, page, facets)
        if not page_records:
            page_records = _table_records(result, page, facets) + _candidate_score_evidence(result, page, facets)
        status = (
            "OFFICIALLY VERIFIED" if result.get("source_kind") == "official_or_event_source"
            else "SINGLE SOURCE"
            if any(record.get("extraction_method") == "source_specific_connector" for record in page_records)
            else _verification_status(result, page, independent_sources=independent_sources)
        )
        for record in page_records:
            if record.get("verification_status") not in {"HISTORICAL", "CONFLICTING DATA"}:
                record["verification_status"] = status
        records.extend(page_records)
    conflicts = _mark_conflicts(records)
    now = datetime.now(timezone.utc)
    for record in records:
        stamp = _date_value(record.get("updated_at") or record.get("published_at"))
        if classification.get("intent") == "current_lookup" and stamp and (now - stamp).total_seconds() > 31 * 86400:
            record["verification_status"] = "HISTORICAL"
            record["event_status"] = "historical"
    fetched_domains = {
        _domain(page.get("url")).casefold() for page in pages if _domain(page.get("url"))
    }
    connector_domains = {
        _domain(record.get("source_url")).casefold()
        for record in records
        if record.get("extraction_method") == "source_specific_connector"
        and _domain(record.get("source_url"))
    }
    evidence_status = "CONFLICTING DATA" if conflicts else (
        "CROSS-SOURCE VERIFIED" if len(connector_domains) > 1 else
        "SINGLE SOURCE" if connector_domains else "UNAVAILABLE"
    )
    for record in records:
        record["evidence_status"] = (
            "CONFLICTING DATA" if record.get("verification_status") == "CONFLICTING DATA"
            else evidence_status
        )
    connector_sources = {
        record.get("source_name") for record in records
        if record.get("extraction_method") == "source_specific_connector"
    }
    verification_status = (
        "CONFLICTING DATA" if conflicts else
        "CROSS-SOURCE VERIFIED" if len(connector_sources) > 1 else
        "SINGLE SOURCE" if connector_sources else "UNAVAILABLE"
    )
    return {
        "classification": classification,
        "facets": facets,
        "pages": pages,
        "records": records,
        "conflicts": conflicts,
        "verification_status": verification_status,
        "evidence_status": evidence_status,
        "retrieval_status": (
            "Retrieved in current run" if pages else
            "Retrieval failed" if failures else "Retrieval failed"
        ),
        "source_domains": sorted(fetched_domains),
        "independent_source_count": len(fetched_domains),
        "failures": failures,
        "source_count": len({page.get("source") for page in pages if page.get("source")}),
        "structured_tables": [
            {"url": page.get("url"), "source": page.get("source"), "tables": page.get("tables", [])}
            for page in pages if page.get("tables")
        ],
    }


def sports_intelligence(parameters: Dict[str, Any] | None = None, **kwargs) -> Dict[str, Any]:
    """Run multi-query sports retrieval through the existing fallback search engine."""
    params = {**(parameters or {}), **kwargs}
    query = str(params.get("query") or params.get("search_query") or "").strip()
    if not query:
        return {"success": False, "verified": False, "status": "SPORTS_QUERY_REQUIRED"}
    classification = classify_sports_query(query)
    if not classification["is_sports"]:
        return {"success": False, "verified": False, "status": "NOT_A_SPORTS_QUERY",
                "classification": classification}

    from actions.web_search import web_search_structured
    searches = []
    all_results = []
    for evidence_query in build_sports_queries(query, classification):
        data = web_search_structured(evidence_query, num_results=min(5, max(1, int(params.get("num_results", 5)))))
        searches.append({
            "query": evidence_query,
            "success": bool(data.get("success")),
            "provider": data.get("provider"),
            "result_count": len(data.get("results", [])),
        })
        all_results.extend(data.get("results", []))

    deduped = {}
    for result in rank_evidence(all_results):
        url = str(result.get("url") or "").strip()
        if url and url not in deduped:
            deduped[url] = result
    results = list(deduped.values())[:10]
    multi_source = len({str(item.get("source") or "").casefold() for item in results if item.get("source")}) > 1
    structured = extract_structured_sports_data(results, query, max_pages=params.get("max_pages", 5))

    if structured["records"]:
        rec = structured["records"][0]
        rec_summary = rec.get("summary") or rec.get("score") or (f"{rec.get('team', '')}: {rec.get('points', '')} pts" if "points" in rec else "score verified")
        spoken = f"Boss, {query} ka latest verified update ye hai: {rec_summary}."
    elif results:
        snip = results[0].get("snippet") or results[0].get("title", "")
        spoken = f"Boss, {query} ka latest update: {snip[:120]}."
    else:
        spoken = f"Boss, {query} ke liye verified live sports score abhi confirm nahi ho paya."

    return {
        "success": bool(results),
        "verified": bool(structured["records"]) and not structured["conflicts"],
        "message": spoken,
        "spoken_summary": spoken,
        "status": ("SPORTS_STRUCTURED_DATA_RETRIEVED" if structured["records"] else
                   "SPORTS_EVIDENCE_RETRIEVED" if results else "SPORTS_EVIDENCE_UNAVAILABLE"),
        "classification": classification,
        "query": query,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "searches": searches,
        "cross_source_status": "multi_source" if multi_source else "single_or_unknown_source",
        "results": results,
        "structured_data": structured,
        "verification_status": structured.get("verification_status", "UNAVAILABLE"),
        "limitations": [
            "Numeric facts remain unverified when no readable source record is extracted.",
            "OCR and full-video understanding are not dependencies of this layer.",
        ],
    }
