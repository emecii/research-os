"""Opt-in, bounded Crossref metadata screening. No full-text or cited-URL retrieval."""

import html
from http.client import HTTPException
import json
import re
import time
from urllib.parse import quote, urlencode
from urllib.request import ProxyHandler, Request, build_opener

from worker import NoRedirect

HOST = "https://api.crossref.org/works"
LIMIT = 3
MAX_BYTES = 2_000_000
CAVEAT = (
    "Metadata only. Title overlap does not establish quality or scientific conclusions."
)
STEPS = [
    dict(
        title="Collect a scoped bibliography",
        instruction="Search the approved Crossref query. Record up to three unique works with DOI, title, year and source. Check query terms against titles.",
    ),
    dict(
        title="Assess coverage",
        instruction="Identify title matches and screening limits. Do not infer study findings from bibliographic metadata.",
    ),
]


class Unavailable(Exception):
    pass


def _fetch(url, timeout):
    request = Request(
        url, headers={"Accept": "application/json", "User-Agent": "ResearchOS/1.0"}
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(
            request, timeout=timeout
        ) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise Unavailable()
        doc = json.loads(raw)
        if doc.get("status") != "ok" or not isinstance(doc.get("message"), dict):
            raise Unavailable()
        return doc["message"]
    except (OSError, ValueError, HTTPException, AttributeError, RecursionError):
        raise Unavailable() from None


def _clean(text, limit):
    if isinstance(text, list):
        text = next(iter(text), "")
    if not isinstance(text, str):
        return ""
    text = " ".join(html.unescape(re.sub(r"<[^>]*>", "", text)).split())
    return text if text.isprintable() and len(text) <= limit else ""


def _record(item):
    if not isinstance(item, dict):
        return None
    doi = _clean(item.get("DOI"), 220).lower()
    title = _clean(item.get("title"), 500)
    venue = _clean(item.get("container-title"), 230) or _clean(
        item.get("publisher"), 230
    )
    if (
        not re.fullmatch(r"10\.[0-9]{4,9}/[a-z0-9._;()/:+-]+", doi)
        or not title
        or not venue
    ):
        return None
    try:
        year = item["published"]["date-parts"][0][0]
        if type(year) is not int or not 1000 <= year <= 9999:
            return None
    except (KeyError, TypeError, IndexError):
        return None
    return dict(doi=doi, title=title, year=year, source=venue)


def _search(query, fetch):
    params = urlencode(
        {
            "query.bibliographic": query,
            "rows": 5,
            "select": "DOI,title,published,container-title,publisher",
        }
    )
    items = fetch(HOST + "?" + params).get("items")
    if not isinstance(items, list):
        raise Unavailable()
    unique = {}
    for item in items[:5]:
        row = _record(item)
        if row:
            unique.setdefault(row["doi"], row)
            if len(unique) == LIMIT:
                break
    return list(unique.values())


def _overlap(query, record):
    words = lambda text: {
        w for w in re.findall(r"[^\W_]+", text.casefold()) if len(w) > 2
    }
    return sorted(words(query) & words(record["title"]))


def _reports(query, rows):
    entries = []
    matched = 0
    for i, row in enumerate(rows, 1):
        matches = _overlap(query, row)
        matched += bool(matches)
        entries.append(
            f"[{i}] {row['title']} ({row['year']}). {row['source']}. "
            f"https://doi.org/{row['doi']} · Title terms: {', '.join(matches) or 'none'}."
        )
    return [
        dict(
            summary=f"Retained {len(rows)} complete, unique records from the first five Crossref results. {CAVEAT}",
            evidence="\n".join(entries) or "No eligible DOI records returned.",
        ),
        dict(
            summary=f"{matched} of {len(rows)} titles share a term with the approved query. {CAVEAT}",
            evidence="Exact case-insensitive title tokens longer than two characters. This limited search excludes incomplete entries and may miss relevant work.",
        ),
    ]


def _verdict(verdict, summary, evidence):
    return dict(verdict=verdict, summary=summary, evidence=evidence)


def review(job, query, timeout, heartbeat=None, consult=None):
    if (
        not isinstance(query, str)
        or not query.strip()
        or len(query) > 300
        or not query.isprintable()
    ):
        raise ValueError(
            "Expected an approved public search query up to 300 characters"
        )
    stage = job["stage"]
    if stage == "plan":
        steps = STEPS[: job["max_steps"]]
        if job.get("parallel"):
            return {"steps": steps, "dependencies": [[], [0]][: len(steps)]}
        return {"steps": steps}
    if not job["steps"] or job["steps"] != STEPS[: len(job["steps"])]:
        raise ValueError("Unknown bibliography plan")
    deadline = time.monotonic() + timeout

    def fetch(url):
        if heartbeat:
            heartbeat()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Unavailable()
        return _fetch(url, min(16, remaining))

    try:
        rows = _search(query, fetch)
        reports = _reports(query, rows)
        if stage == "execute" and (job["index"] == 0 or not rows or not consult):
            return reports[job["index"]]
        if stage == "verify":
            if not rows:
                return _verdict(
                    "inconclusive", "No eligible Crossref records to verify.", CAVEAT
                )
            for row in rows:
                # Only DOIs from a fresh Crossref response can enter a request.
                current = _record(fetch(HOST + "/" + quote(row["doi"], safe="")))
                if not current:
                    raise Unavailable()
                if current != row:
                    return _verdict(
                        "disputed",
                        "Crossref title, year, source or DOI differs between records.",
                        row["doi"],
                    )
            if job["results"][0] != reports[0] or (
                not consult and job["results"] != reports[: len(job["steps"])]
            ):
                return _verdict(
                    "disputed",
                    "The independent search did not reproduce the submitted bibliography or screening. Rankings may have changed.",
                    reports[0]["evidence"],
                )
            if not any(_overlap(query, row) for row in rows):
                return _verdict(
                    "inconclusive",
                    "DOI metadata matched but no title shared a search term.",
                    CAVEAT,
                )
            if not consult or len(job["steps"]) == 1:
                return _verdict(
                    "supported",
                    f"Crossref recheck matched {len(rows)} DOI records. {CAVEAT}",
                    reports[0]["evidence"],
                )
    except Unavailable:
        if stage == "verify":
            return _verdict(
                "inconclusive",
                "Crossref metadata could not be independently confirmed.",
                "A lookup failed or returned incomplete data. " + CAVEAT,
            )
        return dict(
            summary="Crossref retrieval incomplete.",
            evidence="No metadata claims can be made from this lookup.",
        )
    if heartbeat:
        heartbeat()
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("No time left to review the records")
    enriched = dict(
        job,
        public_query=query,
        untrusted_crossref_metadata=rows,
        scope="Assess bibliographic relevance only. Cite DOI records. No full-text evidence is available. Do not infer scientific findings.",
    )
    result = consult(enriched, remaining)
    if (
        stage == "verify"
        and isinstance(result, dict)
        and isinstance(result.get("summary"), str)
    ):
        result["summary"] += " " + CAVEAT
    return result
