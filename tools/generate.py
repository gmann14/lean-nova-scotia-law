"""Generate the Nova Scotia statute data, fault lists and Lean shards.

Reads the catalogue and the cached pages in `src-data/` (see
tools/fetch.py), parses each statute, extracts references, and writes:

    NsLaw/Index.lean            the instrument index
    Gen/acts-NN.lean            one `Instr` value and three theorems each
    results/generated.json      the same data as JSON
    results/*-faults.csv        the fault lists the theorems state
    results/duplicates.csv      section labels that repeat in one context
    results/counts.json         totals

Everything written is structure: titles, citations, section labels,
defined-term names and reference pairs. No statute wording is written.

The fault lists are computed here by the same rules `NsLaw.Basic`
defines; the Lean kernel then checks each one with `by decide`.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import config
import nsparse
import nsrefs

log = logging.getLogger("nslaw.generate")

Ref = tuple[str, str, int]


@dataclass
class Instr:
    key: str
    chapter: str
    title: str
    sections: list[nsparse.Section]
    defs: list[str]
    internal_refs: list[Ref]
    external_refs: list[Ref]
    def_refs: list[Ref]
    federal: int
    schedules: int
    duplicate_labels: list[str]
    repealed: list[str] = field(default_factory=list)
    repealed_spans: list[tuple[str, str, str]] = field(default_factory=list)
    # For the result files only: how each fault is cited. Not in the Lean data.
    internal_notes: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    external_notes: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)


def site_ctx(site: str) -> str:
    return "body" if site == "frontmatter" else site.split(":", 1)[0]


def target_pair(site: str, target: str) -> tuple[str, str]:
    if ":" in target:
        ctx, label = target.split(":", 1)
        return ctx, label
    return site_ctx(site), target


def _at(items: list, position: int):
    return items[position] if 0 <= position < len(items) else None


def internal_faults(instr: Instr) -> list[tuple[str, str]]:
    ids = [(s.ctx, s.label) for s in instr.sections]
    return [
        (site, target)
        for site, target, position in instr.internal_refs
        if _at(ids, position) != target_pair(site, target)
    ]


def fault_status(instr: Instr, site: str, target: str) -> str:
    """Why an internal target is missing: "repealed" if the page marks that
    Section repealed, else "absent"."""
    ctx, label = target_pair(site, target)
    if f"{ctx}:{label}" in instr.repealed:
        return "repealed"
    in_run = any(ctx == span_ctx and nsparse.in_span(label, first, last) for span_ctx, first, last in instr.repealed_spans)
    return "repealed" if in_run else "absent"


def external_faults(index: list[str], instr: Instr) -> list[tuple[str, str]]:
    return [
        (site, target)
        for site, target, position in instr.external_refs
        if _at(index, position) != target
    ]


def def_ref_faults(instr: Instr) -> list[tuple[str, str]]:
    return [
        (site, target)
        for site, target, position in instr.def_refs
        if _at(instr.defs, position) != target
    ]


def _position(items: list, wanted) -> int:
    try:
        return items.index(wanted)
    except ValueError:
        return len(items)


def list_titles(row_title: str) -> list[str]:
    """The titles in one row of the statute list.

    A row for a two-language Act reads "English Act ... Loi ... >> English
    version"; each language's title is returned without the remark.
    """
    cleaned = re.split(r"\s*\u00bb", row_title or "")[0]
    return [part.strip() for part in re.split(r"\s*\u2022{2,}\s*", cleaned) if part.strip()]


def numbering_gaps(instr: Instr) -> list[int]:
    """Whole Section numbers the body skips without a repeal note.

    A check on the parser: a gap is a Section it missed, or one the page
    itself leaves out.
    """
    def whole(label: str) -> int | None:
        key = nsparse.label_key(label)
        return key[0] if key else None

    present = {whole(s.label) for s in instr.sections if s.ctx == "body"} - {None}
    if not present:
        return []
    gone = {whole(r.split(":", 1)[1]) for r in instr.repealed if r.startswith("body:")}
    runs = [(first, last) for ctx, first, last in instr.repealed_spans if ctx == "body"]
    return [
        n for n in range(1, max(present) + 1)
        if n not in present and n not in gone and not any(nsparse.in_span(str(n), a, b) for a, b in runs)
    ]


_FEDERAL_NAME = re.compile(
    r"\bCanad(?:a|ian)\b|\bFederal\b|^Constitution Act\b|^British North America Act\b|^Criminal Code$"
)


def external_kind(name: str, texts: list[str], titles: list[str]) -> tuple[str, str]:
    """A mechanical first sort of an Act name that matched no title.

    Returns (kind, near). kind is "repeal-provision" (named only where it
    is repealed), "amending-act", "federal-name", "near-title" (close to a
    listed title, which `near` gives: a likely misspelling or variant) or
    "other".
    """
    if nsrefs.names_in_repeal_provision(texts, name):
        return "repeal-provision", ""
    if name.startswith("An Act to "):
        return "amending-act", ""
    if _FEDERAL_NAME.search(name):
        return "federal-name", ""
    close = difflib.get_close_matches(nsrefs.normalise_title(name), titles, n=1, cutoff=0.9)
    return ("near-title", close[0]) if close else ("other", "")


def own_titles(entry: dict, statute: nsparse.Statute) -> set[str]:
    """Normalised names an Act goes by, for spotting it naming itself."""
    return {nsrefs.normalise_title(name) for name in (statute.title, *list_titles(entry.get("title", "")))}


def names_itself(name: str, own: set[str]) -> bool:
    return any(nsrefs.normalise_title(reading) in own for reading in nsrefs.readings(name))


def load_statutes(catalogue: list[dict], cache_dir: Path) -> tuple[list[tuple[dict, nsparse.Statute]], list[str]]:
    parsed: list[tuple[dict, nsparse.Statute]] = []
    missing: list[str] = []
    for entry in catalogue:
        key = entry.get("key", "")
        if key.endswith(config.ALTERNATE_LANGUAGE_SUFFIXES):
            continue
        page = cache_dir / f"{key}.htm"
        if not key or not page.exists():
            missing.append(key)
            continue
        try:
            text = page.read_bytes().decode("utf-8", errors="replace")
        except OSError as error:
            log.warning("could not read %s: %s", page, error)
            missing.append(key)
            continue
        parsed.append((entry, nsparse.parse_statute(text)))
    return parsed, missing


LISTED_ONLY = "list:"  # index entries for statutes published as PDF only


def build(
    catalogue: list[dict], cache_dir: Path, pdf_only: list[str] | None = None
) -> tuple[list[Instr], list[str], list[str]]:
    """Returns (instruments, index, keys not in the cache).

    The index is every parsed statute, then one `list:<title>` entry for
    each statute the Legislature lists as PDF only. Those have no
    instrument, but a citation to one resolves.
    """
    parsed, missing = load_statutes(catalogue, cache_dir)

    # A statute's chapter id is its citation when that is unique in the
    # corpus, else its page key.
    citations = Counter(s.citation for _, s in parsed if s.citation)
    chapters: list[str] = []
    for entry, statute in parsed:
        unique = statute.citation and citations[statute.citation] == 1
        chapters.append(statute.citation if unique else f"key:{entry['key']}")

    # Title -> chapter, for resolving cited Act names. Where two entries
    # share a title (an Act and its unproclaimed replacement), the one the
    # list carries without a remark wins.
    by_title: dict[str, str] = {}
    for (entry, statute), chapter in sorted(
        zip(parsed, chapters), key=lambda pair: bool(pair[0][0].get("note"))
    ):
        for name in (statute.title, *list_titles(entry.get("title", ""))):
            by_title.setdefault(nsrefs.normalise_title(name), chapter)
    # Listed statutes with no parsed page still count as existing: the
    # PDF-only ones, and any whose page could not be fetched.
    unfetched = [list_titles(e.get("title", ""))[0] for e in catalogue if e.get("key") in missing and e.get("title")]
    listed = [f"{LISTED_ONLY}{title}" for title in dict.fromkeys([*(pdf_only or []), *unfetched]) if title]
    for entry in listed:
        by_title.setdefault(nsrefs.normalise_title(entry[len(LISTED_ONLY):]), entry)
    by_title.pop("", None)
    index = chapters + listed
    titles = sorted(by_title)

    instruments: list[Instr] = []
    for (entry, statute), chapter in zip(parsed, chapters):
        refs = nsrefs.extract(statute)
        ids = [(s.ctx, s.label) for s in statute.sections]
        internal = [
            (site, target, _position(ids, target_pair(site, target)))
            for site, target in refs.internal
        ]
        external: list[Ref] = []
        own = own_titles(entry, statute)
        for site, name in refs.external:
            if names_itself(name, own):
                continue  # "may be cited as ..."
            names = [nsrefs.normalise_title(reading) for reading in nsrefs.readings(name)]
            resolved = next((by_title[reading] for reading in names if reading in by_title), None)
            target = resolved if resolved is not None else nsrefs.readings(name)[0]
            external.append((site, target, _position(index, target)))
        def_refs = [(site, term, _position(statute.defs, term)) for site, term in refs.def_refs]
        texts: dict[str, list[str]] = {}
        for paragraph in statute.paragraphs:
            texts.setdefault(paragraph.site, []).append(paragraph.text)
        internal_notes = {
            (site, target): nsrefs.describe_internal(texts.get(site, []), target)
            for site, target, position in internal if position >= len(ids)
        }
        external_notes = {
            (site, target): external_kind(target, texts.get(site, []), titles)
            for site, target, position in external if position >= len(index)
        }
        instruments.append(
            Instr(
                key=entry["key"],
                chapter=chapter,
                title=statute.title or entry.get("title", ""),
                sections=statute.sections,
                defs=statute.defs,
                internal_refs=internal,
                external_refs=external,
                def_refs=def_refs,
                federal=refs.federal,
                schedules=statute.schedules,
                duplicate_labels=statute.duplicate_labels,
                repealed=statute.repealed,
                repealed_spans=statute.repealed_spans,
                internal_notes=internal_notes,
                external_notes=external_notes,
            )
        )
    return instruments, index, missing


# ---- Lean rendering -------------------------------------------------------


def lean_str(value: str) -> str:
    escaped = (value or "").replace("\\", "\\\\").replace('"', '\\"')
    escaped = escaped.replace("\n", " ").replace("\r", " ").replace("\t", " ")
    return f'"{escaped}"'


def _lean_list(items: list[str]) -> str:
    return "[" + ", ".join(items) + "]"


def _lean_refs(refs: list[Ref]) -> str:
    return _lean_list([f"({lean_str(s)}, {lean_str(t)}, {p})" for s, t, p in refs])


def _lean_pairs(pairs: list[tuple[str, str]]) -> str:
    return _lean_list([f"({lean_str(s)}, {lean_str(t)})" for s, t in pairs])


def render_instr(number: int, instr: Instr, index: list[str]) -> str:
    sections = _lean_list(
        [
            "{ ctx := %s, label := %s, subs := %s }"
            % (lean_str(s.ctx), lean_str(s.label), _lean_list([lean_str(x) for x in s.subs]))
            for s in instr.sections
        ]
    )
    name = f"instr_{number}"
    return "\n".join(
        [
            f"def {name} : Instr where",
            f"  chapter := {lean_str(instr.chapter)}",
            f"  title := {lean_str(instr.title)}",
            f"  sections := {sections}",
            f"  defs := {_lean_list([lean_str(d) for d in instr.defs])}",
            f"  internalRefs := {_lean_refs(instr.internal_refs)}",
            f"  externalRefs := {_lean_refs(instr.external_refs)}",
            f"  defRefs := {_lean_refs(instr.def_refs)}",
            "",
            f"theorem {name}_internalFaults :",
            f"    internalFaults {name} = {_lean_pairs(internal_faults(instr))} := by decide",
            f"theorem {name}_externalFaults :",
            f"    externalFaults index {name} = {_lean_pairs(external_faults(index, instr))} := by decide",
            f"theorem {name}_defRefFaults :",
            f"    defRefFaults {name} = {_lean_pairs(def_ref_faults(instr))} := by decide",
            "",
        ]
    )


def render_shard(start: int, instruments: list[Instr], index: list[str]) -> str:
    # Imports come first: Lean reads a doc comment as a command, and no
    # command may come before `import`.
    head = [
        "import NsLaw.Basic",
        "import NsLaw.Index",
        "",
        "/-! Generated by tools/generate.py from the Nova Scotia Legislature's",
        "    consolidated public statutes. Structure only. Do not edit by hand. -/",
        "",
        "set_option maxRecDepth 8192",
        "set_option maxHeartbeats 0",
        "",
        "namespace NsLaw",
        "",
    ]
    body = [render_instr(start + offset, instr, index) for offset, instr in enumerate(instruments)]
    return "\n".join(head + body + ["end NsLaw", ""])


def render_index(index: list[str], chunk: int = 40) -> str:
    lines = [
        "import NsLaw.Basic",
        "",
        "/-! Generated by tools/generate.py from the Nova Scotia Legislature's",
        "    statute list. Do not edit by hand. -/",
        "",
        "namespace NsLaw",
        "",
    ]
    parts: list[str] = []
    for number, start in enumerate(range(0, len(index), chunk)):
        name = f"index_{number}"
        parts.append(name)
        lines.append(f"def {name} : List String :=")
        lines.append("  " + _lean_list([lean_str(c) for c in index[start:start + chunk]]))
    lines.append("def index : List String :=")
    lines.append("  " + (" ++ ".join(parts) if parts else "[]"))
    lines += ["", "end NsLaw", ""]
    return "\n".join(lines)


# ---- Output ----------------------------------------------------------------


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def as_json(instr: Instr) -> dict:
    return {
        "chapter": instr.chapter,
        "key": instr.key,
        "title": instr.title,
        "sections": [{"ctx": s.ctx, "label": s.label, "subs": s.subs} for s in instr.sections],
        "defs": instr.defs,
        "internalRefs": [list(r) for r in instr.internal_refs],
        "externalRefs": [list(r) for r in instr.external_refs],
        "defRefs": [list(r) for r in instr.def_refs],
        "notes": {
            "schedules": instr.schedules,
            "duplicateLabels": instr.duplicate_labels,
            "repealedSections": instr.repealed,
            "repealedRuns": [list(span) for span in instr.repealed_spans],
            "federalActsNamed": instr.federal,
        },
    }


def write_outputs(instruments: list[Instr], index: list[str], missing: list[str]) -> dict:
    config.LIB_DIR.mkdir(parents=True, exist_ok=True)
    config.GEN_DIR.mkdir(parents=True, exist_ok=True)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    (config.LIB_DIR / "Index.lean").write_text(render_index(index), encoding="utf-8")
    for old in config.GEN_DIR.glob("acts-*.lean"):
        old.unlink()
    shards = 0
    for start in range(0, len(instruments), config.SHARD_SIZE):
        shards += 1
        text = render_shard(start, instruments[start:start + config.SHARD_SIZE], index)
        (config.GEN_DIR / f"acts-{shards:02d}.lean").write_text(text, encoding="utf-8")

    internal = [
        [i.chapter, s, t, fault_status(i, s, t), *i.internal_notes.get((s, t), ("", ""))]
        for i in instruments for s, t in internal_faults(i)
    ]
    external = [
        [i.chapter, s, t, *i.external_notes.get((s, t), ("", ""))]
        for i in instruments for s, t in external_faults(index, i)
    ]
    def_refs = [[i.chapter, s, t] for i in instruments for s, t in def_ref_faults(i)]
    duplicates = [[i.chapter, d] for i in instruments for d in i.duplicate_labels]
    header = ["instrument", "site", "target"]
    _write_csv(config.RESULTS_DIR / "internal-faults.csv", [*header, "status", "form", "provision"], internal)
    _write_csv(config.RESULTS_DIR / "external-faults.csv", [*header, "kind", "near"], external)
    _write_csv(config.RESULTS_DIR / "defref-faults.csv", header, def_refs)
    _write_csv(config.RESULTS_DIR / "duplicates.csv", ["instrument", "section"], duplicates)
    (config.RESULTS_DIR / "generated.json").write_text(
        json.dumps([as_json(i) for i in instruments], ensure_ascii=False) + "\n", encoding="utf-8"
    )

    counts = {
        "instruments": len(instruments),
        "indexEntries": len(index),
        "listedNotParsed": sum(1 for entry in index if entry.startswith(LISTED_ONLY)),
        "notInCache": sorted(missing),
        "alternateLanguagePagesSkipped": list(config.ALTERNATE_LANGUAGE_SUFFIXES),
        "sections": sum(len(i.sections) for i in instruments),
        "subdivisions": sum(len(s.subs) for i in instruments for s in i.sections),
        "definedTerms": sum(len(i.defs) for i in instruments),
        "internalRefs": sum(len(i.internal_refs) for i in instruments),
        "externalRefs": sum(len(i.external_refs) for i in instruments),
        "defRefs": sum(len(i.def_refs) for i in instruments),
        "federalActsNamedNotChecked": sum(i.federal for i in instruments),
        "internalFaults": len(internal),
        "internalFaultsTargetRepealed": sum(1 for row in internal if row[3] == "repealed"),
        "internalFaultsTargetAbsent": sum(1 for row in internal if row[3] == "absent"),
        "statutesWithInternalFaults": len({row[0] for row in internal}),
        "internalFaultsByForm": dict(sorted(Counter(f"{row[3]}/{row[4]}/{row[5]}" for row in internal).items())),
        "externalFaults": len(external),
        "externalFaultsDistinctNames": len({row[2] for row in external}),
        "externalFaultsByKind": dict(sorted(Counter(row[3] for row in external).items())),
        "defRefFaults": len(def_refs),
        "duplicateSectionLabels": len(duplicates),
        "sectionNumbersSkippedWithoutANote": {
            instr.key: gaps for instr in instruments if (gaps := numbering_gaps(instr))
        },
        "instrumentsWithNoSections": sorted(i.chapter for i in instruments if not i.sections),
        "shards": shards,
        "theorems": 3 * len(instruments),
    }
    (config.RESULTS_DIR / "counts.json").write_text(json.dumps(counts, indent=1) + "\n", encoding="utf-8")
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Nova Scotia statute data and Lean shards.")
    parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        catalogue = json.loads(config.CATALOGUE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        log.error("no usable catalogue at %s (%s); run tools/fetch.py first", config.CATALOGUE_FILE, error)
        return 1
    try:
        pdf_only = json.loads(config.PDF_ONLY_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        log.warning("no list of PDF-only statutes (%s); citations to them will show as faults", error)
        pdf_only = []
    instruments, index, missing = build(catalogue, config.CACHE_DIR, pdf_only)
    if not instruments:
        log.error("no statutes in the cache; run tools/fetch.py first")
        return 1
    counts = write_outputs(instruments, index, missing)
    for name, value in counts.items():
        shown = len(value) if isinstance(value, list) else value
        log.info("%-28s %s", name, shown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
