"""Measure how often an extracted reference is a real one.

The theorems are exact for the extracted data, so the open question is
the extraction itself. This tool draws a seeded random sample of
extracted references for a reader to judge against the source text.

    python3 tools/precision.py draw     # src-data/precision-worksheet.csv
    python3 tools/precision.py record   # results/precision-sample.csv, precision.json

The worksheet carries the paragraph each reference came from, which is
statute text, so it is written under `src-data/` and never committed.
`record` publishes the verdicts only.

A verdict is `right` when the text at the site does cite what the
extraction says it cites (that section of this statute, that Act, that
defined term), else `wrong`. This measures precision only: it says
nothing about references the patterns missed.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
import re
from collections import Counter

import config
import generate
import nsparse
import nsrefs

log = logging.getLogger("nslaw.precision")

SEED = 20261211
PER_CLASS = 40
WORKSHEET = config.SRC_DATA / "precision-worksheet.csv"
FIELDS = ["class", "instrument", "key", "site", "target", "context", "verdict"]


_CITE = r"(?:Sections?|[Ss]ubsections?|[Cc]lauses?|[Ss]ubclauses?|[Pp]aragraphs?)"


def _context(statute: nsparse.Statute, site: str, kind: str, needle: str) -> str:
    """The stretch of text at `site` that the reference was read from."""
    if kind == "internalRefs":
        pattern = re.compile(rf"{_CITE}[^.;]{{0,160}}?(?<![\w.]){re.escape(needle)}(?!\w)")
    elif kind == "defRefs":
        pattern = re.compile(rf"definition\s+of\s+.{{0,3}}{re.escape(needle)}")
    else:
        pattern = re.compile(re.escape(needle))
    texts = [p.text for p in statute.paragraphs if p.site == site and not p.heading]
    for text in texts:
        match = pattern.search(text)
        if match:
            return text[max(0, match.start() - 220):match.end() + 160]
    return " | ".join(texts)[:500]


def draw() -> int:
    try:
        catalogue = json.loads(config.CATALOGUE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        log.error("no usable catalogue (%s); run tools/fetch.py first", error)
        return 1
    rows: dict[str, list[dict]] = {"internalRefs": [], "externalRefs": [], "defRefs": []}
    for entry in catalogue:
        page = config.CACHE_DIR / f"{entry.get('key', '')}.htm"
        if not page.exists() or entry.get("key", "").endswith(config.ALTERNATE_LANGUAGE_SUFFIXES):
            continue
        statute = nsparse.parse_statute(page.read_bytes().decode("utf-8", errors="replace"))
        refs = nsrefs.extract(statute)
        own = generate.own_titles(entry, statute)  # the published data leaves out an Act naming itself
        refs.external = [(site, name) for site, name in refs.external if not generate.names_itself(name, own)]
        for name, found in (("internalRefs", refs.internal), ("externalRefs", refs.external), ("defRefs", refs.def_refs)):
            for site, target in found:
                rows[name].append(
                    {
                        "class": name,
                        "instrument": statute.citation or statute.title,
                        "key": entry["key"],
                        "site": site,
                        "target": target,
                        "context": _context(statute, site, name, target),
                        "verdict": "",
                    }
                )
    rng = random.Random(SEED)
    sample: list[dict] = []
    for name, found in rows.items():
        sample.extend(rng.sample(found, min(PER_CLASS, len(found))))
    config.SRC_DATA.mkdir(parents=True, exist_ok=True)
    with WORKSHEET.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(sample)
    log.info("wrote %d rows to %s (seed %d)", len(sample), WORKSHEET, SEED)
    return 0


def record() -> int:
    try:
        with WORKSHEET.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except OSError as error:
        log.error("no worksheet (%s); run `draw` first", error)
        return 1
    unjudged = [r for r in rows if (r.get("verdict") or "").strip() not in {"right", "wrong"}]
    if unjudged or not rows:
        log.error("%d of %d rows have no right/wrong verdict yet", len(unjudged), len(rows))
        return 1
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with (config.RESULTS_DIR / "precision-sample.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["class", "instrument", "site", "target", "verdict"])
        for r in rows:
            writer.writerow([r["class"], r["instrument"], r["site"], r["target"], r["verdict"].strip()])
    total = Counter(r["class"] for r in rows)
    right = Counter(r["class"] for r in rows if r["verdict"].strip() == "right")
    summary = {
        "seed": SEED,
        "judgedBy": "an AI agent reading each sampled paragraph in the cached source; not a lawyer",
        "classes": {
            name: {"sampled": total[name], "right": right[name], "precision": round(right[name] / total[name], 3)}
            for name in sorted(total)
        },
        "overall": {"sampled": len(rows), "right": sum(right.values()), "precision": round(sum(right.values()) / len(rows), 3)},
    }
    (config.RESULTS_DIR / "precision.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    log.info("%s", json.dumps(summary["overall"]))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Sample extracted references for judging.")
    parser.add_argument("action", choices=["draw", "record"])
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return draw() if args.action == "draw" else record()


if __name__ == "__main__":
    raise SystemExit(main())
