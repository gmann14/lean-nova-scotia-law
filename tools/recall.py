"""Count numbered citations the extractor leaves out, by reason.

A rough check on missed internal references. A loose pattern finds every
"Section 12", "subsection 4(2)" or "clause 21(1)(a)" in the cached
pages. Each one the extractor did not take is sorted by the likeliest
reason:

- another enactment: its name, or a phrase such as "of that Act",
  follows within 260 characters (a loose test, so some own-Act
  citations may hide here);
- editorial note: a repeal note or a NOTE paragraph;
- amending section: the Section amends another enactment;
- unexplained: none of the above.

Totals go to results/recall.json. With --show N it also logs N
unexplained citations with their text, which stays out of the
repository.

Usage:
    python3 tools/recall.py [--show N]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from collections import Counter

import config
import nsparse
import nsrefs

log = logging.getLogger("recall")

_NUMBERED = re.compile(r"\b(?:Sections?|[Ss]ubsections?|[Cc]lauses?)\s+(\d+[A-Z]{0,2})(?!\w|\.\d)")
_OTHER_ENACTMENT = re.compile(
    rf"{re.escape(nsparse.EM_OPEN)}|Federal Act|federal Act|former Act|that Act|said Act|Chapter \d|"
    r"Revised Statutes|Acts of|Code|Charter|Rules|Schedule|Constitution|Agreement|Accord|Convention|"
    r"[Rr]egulations"
)
_WINDOW = 260


def tally(statute: nsparse.Statute) -> tuple[Counter, list[tuple[str, str, str]]]:
    """(counts by outcome, unexplained citations as (site, label, text))."""
    taken: dict[str, set[str]] = {}
    for site, label in nsrefs.extract(statute).internal:
        taken.setdefault(site, set()).add(label)
    amending = {p.site for p in statute.paragraphs if nsrefs._AMENDING.search(p.text)}
    counts: Counter = Counter()
    unexplained: list[tuple[str, str, str]] = []
    for paragraph in statute.paragraphs:
        if paragraph.heading:
            continue
        for match in _NUMBERED.finditer(paragraph.text):
            label = match.group(1)
            if label in taken.get(paragraph.site, set()):
                counts["extracted"] += 1
            elif nsrefs._REPEAL_NOTE.search(paragraph.text) or paragraph.text.startswith("NOTE"):
                counts["editorial note"] += 1
            elif paragraph.site in amending:
                counts["amending section"] += 1
            elif _OTHER_ENACTMENT.search(paragraph.text[match.end():match.end() + _WINDOW]):
                counts["another enactment"] += 1
            else:
                counts["unexplained"] += 1
                unexplained.append((paragraph.site, label, paragraph.text[max(0, match.start() - 70):match.end() + 130]))
    return counts, unexplained


def main() -> int:
    parser = argparse.ArgumentParser(description="Count numbered citations the extractor leaves out, by reason.")
    parser.add_argument("--show", type=int, default=0, help="log this many unexplained citations")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    try:
        catalogue = json.loads(config.CATALOGUE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        log.error("no catalogue at %s (%s); run tools/fetch.py first", config.CATALOGUE_FILE, error)
        return 1

    totals: Counter = Counter()
    left: list[tuple[str, str, str, str]] = []
    for entry in catalogue:
        key = entry.get("key", "")
        if not key or key.endswith(config.ALTERNATE_LANGUAGE_SUFFIXES):
            continue
        try:
            page = (config.CACHE_DIR / f"{key}.htm").read_bytes().decode("utf-8", errors="replace")
        except OSError:
            continue  # not in the cache; generate.py reports these
        counts, unexplained = tally(nsparse.parse_statute(page))
        totals.update(counts)
        left.extend((key, *row) for row in unexplained)

    found = sum(totals.values())
    summary = {"numberedCitationsFound": found, **{name: totals[name] for name in sorted(totals)}}
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "recall.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    for name, value in summary.items():
        log.info("%-24s %s", name, value)
    for key, site, label, text in left[: max(args.show, 0)]:
        log.info("[%s %s] %s | %s", key, site, label, text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
