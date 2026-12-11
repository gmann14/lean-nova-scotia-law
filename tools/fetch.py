"""Fetch the consolidated public statutes of Nova Scotia, politely.

Reads the Legislature's statute list, builds a catalogue of every
statute published as HTML, and downloads each page once into
`src-data/cache/`. One request at a time, with the crawl delay the
site's robots.txt asks for. Pages already in the cache are skipped, so
an interrupted run resumes where it stopped.

Nothing fetched here is committed to the repository.

    python3 tools/fetch.py            # catalogue + every statute
    python3 tools/fetch.py --limit 5  # first five only
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

import config

log = logging.getLogger("nslaw.fetch")

_LI = re.compile(r"<li\b[^>]*>(.*?)</li>", re.I | re.S)
_HREF = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_NOTE = re.compile(r"\(([^()]*)\)\s*$")


@dataclass(frozen=True)
class Entry:
    """One statute in the Legislature's list."""

    key: str  # stable id: the page's file name without extension
    title: str
    path: str  # site path of the HTML page, unquoted
    note: str  # the list's own remark, such as "not proclaimed in force"


def _clean(fragment: str) -> str:
    text = html.unescape(_TAG.sub(" ", fragment))
    return re.sub(r"\s+", " ", text).strip()


def _is_statute_page(path: str) -> bool:
    lowered = path.lower()
    if not lowered.endswith((".htm", ".html")):
        return False
    return any(path.startswith(prefix) for prefix in config.STATUTE_HTML_PREFIXES)


def parse_index(page: str) -> list[Entry]:
    """Every list item on the statute list that links an HTML statute."""
    entries: dict[str, Entry] = {}
    for item in _LI.findall(page or ""):
        for href, label in _HREF.findall(item):
            path = urllib.parse.unquote(html.unescape(href)).strip()
            if not _is_statute_page(path):
                continue
            key = Path(path).stem.strip().lower()
            if not key or set(key) == {"x"}:  # the site's blank template row
                continue
            text = _clean(item)
            label_text = _clean(label)
            if label_text.upper() in {"HTML", "PDF", ""}:
                # "Title   HTML   PDF": the title is the text before the links.
                title = re.split(r"\s+HTML\b", text)[0].strip()
                note = ""
            else:
                title = label_text
                found = _NOTE.search(text)
                note = found.group(1).strip() if found else ""
            title = title.rstrip("* ").strip()
            if title and key not in entries:
                entries[key] = Entry(key=key, title=title, path=path, note=note)
    return sorted(entries.values(), key=lambda e: e.key)


def parse_pdf_only(page: str) -> list[str]:
    """Titles on the statute list that are published as PDF only.

    These are real statutes with no HTML page to parse. They go in the
    index so that a citation to one of them is not reported as a fault.
    A row with a French and an English title gives both.
    """
    titles: set[str] = set()
    for item in _LI.findall(page or ""):
        links = [(urllib.parse.unquote(html.unescape(h)).strip(), _clean(label)) for h, label in _HREF.findall(item)]
        if not links or any(_is_statute_page(path) for path, _ in links):
            continue
        path, label = links[0]
        if ".pdf" not in path.lower() or "/legc/" not in path:
            continue
        if label.upper() in {"HTML", "PDF", ""} or label[:4].isdigit():
            # "Appropriations Act 1998 ... 1999 ...": the title precedes the links.
            label = _clean(re.split(r"<a\b", item, maxsplit=1, flags=re.I)[0])
        for part in re.split(r"\s*\u2022{2,}\s*", label):
            title = _NOTE.sub("", part).rstrip("* ").strip()
            if title:
                titles.add(title)
    return sorted(titles)


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    with urllib.request.urlopen(request, timeout=config.REQUEST_TIMEOUT_SECONDS) as reply:
        return reply.read()


def _url(path: str) -> str:
    return config.SITE + urllib.parse.quote(path, safe="/")


def cache_path(entry: Entry) -> Path:
    return config.CACHE_DIR / f"{entry.key}.htm"


def fetch_index(refresh: bool = False) -> str:
    if config.INDEX_FILE.exists() and not refresh:
        return config.INDEX_FILE.read_text(encoding="utf-8", errors="replace")
    config.SRC_DATA.mkdir(parents=True, exist_ok=True)
    data = _get(config.SITE + config.INDEX_PATH)
    config.INDEX_FILE.write_bytes(data)
    time.sleep(config.CRAWL_DELAY_SECONDS)
    return data.decode("utf-8", errors="replace")


MAX_ATTEMPTS = 3
NOTHING_LEFT = 3  # exit status when every statute is cached or has failed MAX_ATTEMPTS times


def _load_attempts() -> dict[str, int]:
    try:
        return json.loads(config.FAILURES_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def pending(entries: list[Entry], attempts: dict[str, int]) -> list[Entry]:
    """Entries still to fetch: not cached, and not given up on."""
    return [
        e for e in entries
        if not cache_path(e).exists() and attempts.get(e.key, 0) < MAX_ATTEMPTS
    ]


def fetch_all(entries: list[Entry], limit: int | None = None) -> int:
    """Download entries not yet cached. Returns how many were attempted.

    A page that fails is counted in `src-data/failures.json` and retried
    on later runs, up to MAX_ATTEMPTS, so one bad page cannot hold up
    the rest.
    """
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    attempts = _load_attempts()
    todo = pending(entries, attempts)
    if limit is not None:
        todo = todo[:limit]
    log.info("%d statutes in the catalogue, %d to fetch now", len(entries), len(todo))
    for number, entry in enumerate(todo, start=1):
        try:
            data = _get(_url(entry.path))
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            attempts[entry.key] = attempts.get(entry.key, 0) + 1
            log.warning("failed %s (attempt %d): %s", entry.key, attempts[entry.key], error)
            config.FAILURES_FILE.write_text(json.dumps(attempts, indent=1) + "\n", encoding="utf-8")
        else:
            cache_path(entry).write_bytes(data)
            log.info("%d/%d %s (%d bytes)", number, len(todo), entry.key, len(data))
        time.sleep(config.CRAWL_DELAY_SECONDS)
    return len(todo)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch Nova Scotia statutes, politely.")
    parser.add_argument("--limit", type=int, default=None, help="fetch at most this many")
    parser.add_argument("--refresh-index", action="store_true", help="re-download the list")
    parser.add_argument("--catalogue-only", action="store_true", help="do not fetch statutes")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    try:
        page = fetch_index(refresh=args.refresh_index)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        log.error("could not read the statute list: %s", error)
        return 1
    entries = parse_index(page)
    if not entries:
        log.error("the statute list held no HTML statutes; has the page changed?")
        return 1
    config.CATALOGUE_FILE.write_text(
        json.dumps([asdict(e) for e in entries], indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    pdf_only = parse_pdf_only(page)
    config.PDF_ONLY_FILE.write_text(
        json.dumps(pdf_only, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    log.info("catalogue: %d statutes with an HTML page, %d PDF only", len(entries), len(pdf_only))
    if args.catalogue_only:
        return 0
    attempted = fetch_all(entries, limit=args.limit)
    left = pending(entries, _load_attempts())
    given_up = [e.key for e in entries if not cache_path(e).exists() and e not in left]
    if given_up:
        log.warning("%d gave up after %d attempts: %s", len(given_up), MAX_ATTEMPTS, given_up)
    if attempted == 0 or not left:
        return NOTHING_LEFT
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
