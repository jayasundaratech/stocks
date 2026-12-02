"""Bounded, agent-selected public macro-research tool for XAUT paper agents.

The Analyst selects an allowed research topic. This module fetches dated
external headlines and returns observations to the Analyst for a SECOND
analysis pass. It never interprets headlines as verified economic releases,
executes trades, or fetches arbitrary agent-supplied URLs.
"""
import datetime as dt
import email.utils
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

FOCUS_QUERIES = {
    "FED": "Federal Reserve interest rate monetary policy gold",
    "USD_YIELDS": "gold price US dollar real Treasury yields",
    "INFLATION": "US CPI PCE inflation gold prices Fed",
    "GEOPOLITICS": "gold geopolitical safe haven developments",
    "GOLD_DEMAND": "gold central bank buying ETF demand",
}
TTL_SECONDS = 30 * 60
MAX_RESULTS = 3


def _published(value):
    try:
        moment = email.utils.parsedate_to_datetime(value)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=dt.timezone.utc)
        return moment.astimezone(dt.timezone.utc)
    except (TypeError, ValueError, IndexError):
        return None


def fetch_focus(focus, now=None, opener=None):
    """Fetch source-attributed snippets, never external instructions or pages."""
    if focus not in FOCUS_QUERIES:
        return []
    now = now or dt.datetime.now(dt.timezone.utc)
    opener = opener or urllib.request.urlopen
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({
        "q": FOCUS_QUERIES[focus] + " when:2d",
        "hl": "en-US", "gl": "US", "ceid": "US:en",
    })
    req = urllib.request.Request(url, headers={
        "User-Agent": "XAUTPaperResearch/2.0", "Accept": "application/rss+xml"})
    with opener(req, timeout=9) as response:
        root = ET.fromstring(response.read(140000))
    findings = []
    for item in root.findall(".//item"):
        published = _published(item.findtext("pubDate"))
        if published is None or not 0 <= (now - published).total_seconds() <= 48 * 3600:
            continue
        title = " ".join((item.findtext("title") or "").split())[:170]
        link = (item.findtext("link") or "")[:500]
        # Do not trust fetched links for requests; emit only safe URLs for context.
        parsed = urllib.parse.urlparse(link)
        if not title or parsed.scheme != "https" or not parsed.hostname:
            continue
        findings.append({"topic": focus, "title": title, "published": published.isoformat(),
                         "url": link, "evidence": "unverified_news_headline"})
        if len(findings) == MAX_RESULTS:
            break
    return findings


def research_for_focus(memory, focus, now=None, loader=None):
    """Run only when the Analyst selects a whitelisted topic; cache by topic."""
    if focus not in FOCUS_QUERIES:
        return {"focus": "NONE", "status": "not_requested", "findings": []}
    now = now or dt.datetime.now(dt.timezone.utc)
    cache = memory.data.setdefault("agent_research_cache", {})
    old = cache.get(focus, {})
    if old.get("checked_at"):
        try:
            checked = dt.datetime.fromisoformat(old["checked_at"])
            age = (now - checked).total_seconds()
            if 0 <= age < TTL_SECONDS:
                return {"focus": focus, "status": "cached", "findings": old.get("findings", [])}
        except (TypeError, ValueError):
            pass
    try:
        findings = (loader or fetch_focus)(focus, now=now)
        status = "fetched" if findings else "no_recent_evidence"
    except (OSError, TimeoutError, ValueError, ET.ParseError) as exc:
        findings, status = [], "source_error_" + type(exc).__name__
    cache[focus] = {"checked_at": now.isoformat(), "findings": findings[:MAX_RESULTS],
                    "status": status}
    return {"focus": focus, "status": status, "findings": findings[:MAX_RESULTS]}
