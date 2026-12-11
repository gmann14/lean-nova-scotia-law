# Reproduce

Everything in `NsLaw/Index.lean`, `Gen/` and `results/` is generated.
To rebuild it from the official source:

## 1. Fetch the statutes

```
./tools/fetch-all.sh
```

This reads the Legislature's list of consolidated public statutes,
writes `src-data/catalogue.json`, and downloads each statute that is
published as HTML into `src-data/cache/`. It makes one request at a
time and waits 10 seconds between requests, which is the crawl delay
the site's `robots.txt` asks for. About 630 pages, so about 105
minutes. A run that is interrupted resumes where it stopped. A page
that fails is retried on later passes, up to three times.

The script loops over `python3 tools/fetch.py --limit 1` and keeps the
delay in the shell. A single long-running `python3 tools/fetch.py` does
the same job, but on macOS a background Python can have its timers
stretched by App Nap, which turned a 105 minute run into many hours.

`src-data/` is never committed. See `LICENSE` for why.

## 2. Generate

```
python3 tools/generate.py
```

Parses every cached page, extracts references, and writes the index,
the Lean shards and the result files. It prints the totals that are
also saved in `results/counts.json`.

## 3. Test

```
python3 -m pytest -q tests
```

The tests use invented text in the shape of the Legislature's pages.

## 4. Check in Lean

```
lake build NsLaw
for f in Gen/*.lean; do lake env lean "$f"; done
```

Each shard passes when `lake env lean` exits 0: every `by decide`
theorem in it has been checked by the Lean kernel. The toolchain is
pinned in `lean-toolchain` (Lean 4.23.0, core only). The same steps
run in CI (`.github/workflows/lean.yml`).

## 5. Measure extraction precision

```
python3 tools/precision.py draw     # writes src-data/precision-worksheet.csv
python3 tools/precision.py record   # after judging, writes results/precision*.{csv,json}
```

`draw` takes a seeded random sample of extracted references and
writes each with the paragraph it came from, for a reader to judge.
That worksheet holds statute text, so it stays in `src-data/`.
`record` publishes only the verdicts.

## 6. Count missed references

```bash
python3 tools/recall.py
```

This counts numbered citations in the cached pages that the extractor
left out, sorted by the likeliest reason, and writes
`results/recall.json`. Add `--show 30` to read some of the unexplained
ones. Their text stays in the log and out of the repository.
