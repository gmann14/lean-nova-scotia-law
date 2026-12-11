"""Shared settings for the Nova Scotia statutes pilot.

Every value that names the source lives here, so the tools hold no
URLs of their own. Each can be overridden by an environment variable
for testing against a local mirror.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Source: Nova Scotia Legislature, Office of the Legislative Counsel.
SITE = os.environ.get("NSLAW_SITE", "https://nslegislature.ca")
INDEX_PATH = os.environ.get(
    "NSLAW_INDEX_PATH",
    "/legislative-business/bills-statutes/consolidated-public-statutes",
)
# Folders on the site that hold consolidated statutes as HTML.
STATUTE_HTML_PREFIXES = (
    "/sites/default/files/legc/statutes HTML/",
    "/sites/default/files/legc/statutes/",
)

# robots.txt on the site asks every crawler for a 10 second delay.
CRAWL_DELAY_SECONDS = float(os.environ.get("NSLAW_CRAWL_DELAY", "10"))
REQUEST_TIMEOUT_SECONDS = 60
USER_AGENT = os.environ.get(
    "NSLAW_USER_AGENT",
    "lean-nova-scotia-law/0.1 (non-commercial research; structure only)",
)

# The fetched pages are never committed (see .gitignore and LICENSE).
SRC_DATA = Path(os.environ.get("NSLAW_SRC_DATA", ROOT / "src-data"))
CACHE_DIR = SRC_DATA / "cache"
INDEX_FILE = SRC_DATA / "index.html"
CATALOGUE_FILE = SRC_DATA / "catalogue.json"
FAILURES_FILE = SRC_DATA / "failures.json"
PDF_ONLY_FILE = SRC_DATA / "pdf-only.json"

GEN_DIR = ROOT / "Gen"
LIB_DIR = ROOT / "NsLaw"
RESULTS_DIR = ROOT / "results"

# Page keys ending in one of these are French or two-language renderings
# of an Act whose English page is also on the list. They are skipped so
# that no Act is counted twice.
ALTERNATE_LANGUAGE_SUFFIXES = (" fr", " bilingual", " en-fr")

# Instruments per generated Lean shard.
SHARD_SIZE = 40
