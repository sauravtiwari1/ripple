"""Policy watcher: notices when a cited source page changes and asks a human to look.

For each distinct source URL in the citation list it fetches the page (or PDF), extracts and
normalizes the text, fingerprints it and compares it with the last readable snapshot:

* sentences added, removed or modified (a plain sentence diff, no model involved);
* for every passage cited from that page, how much of it still appears (word 4-gram coverage, so
  excerpts joined by "…", line-wrapped PDFs and minor punctuation don't count as changes).

A drop in a cited passage's coverage creates a `cited_text_changed` review task; other substantive
text changes create a `page_changed` task. Both name the cited sources and the rules that cite them.
Pages too short to read (JavaScript-only or sign-in pages) are recorded as `unreadable`, never as
changes. The watcher writes snapshots and review tasks only: it never edits, drafts or activates a
rule, never calls an LLM, and treats page text as untrusted data. Only URLs from the citation list
are fetched; with RIPPLE_OFFLINE=1 nothing is fetched unless a local pages directory is configured.
"""

import difflib
import hashlib
import html
import json
import os
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import httpx
from sqlalchemy import select

from app.models import PolicyReviewTask, PolicyRule, PolicySourceSnapshot
from app.services import evaluation_guard
from app.services.policy import rule_store
from app.services.requirements import rule_format as rf
from app.services.requirements.engine import CITATIONS
from app.services.security.documents import redact

MAX_BYTES = 10 * 1024 * 1024
MIN_WORDS = 50  # fewer readable words than this: a JavaScript or sign-in page, not the policy
FOUND = 0.75  # a cited passage at or above this coverage is on the page
CITED_DROP = 0.15  # a fall in coverage at least this large means the cited text changed
MIN_CHANGE_WORDS = 8  # smaller sentence changes (dates in footers, counters) are noise
MAX_LISTED = 40  # changes listed per task
USER_AGENT = "RIPPLE policy watcher (student-org prototype)"


@dataclass
class Page:
    """A fetched source: raw bytes and their content type, or why it couldn't be read."""

    content: bytes = b""
    content_type: str = ""
    error: str | None = None


Fetcher = Callable[[str], Page]


# Sources


def watched_urls() -> dict[str, list[str]]:
    """{url: [source_id, ...]} for every cited source with a public link."""
    urls: dict[str, list[str]] = {}
    for source_id, (_name, _version, url, _passage) in CITATIONS.items():
        if url and url.startswith("https://"):
            urls.setdefault(url, []).append(source_id)
    return urls


# Fetching


def http_fetcher(url: str) -> Page:
    evaluation_guard.assert_outside_evaluation("A source page download")
    if url not in watched_urls():
        return Page(error="not a cited source URL")
    try:
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            r = client.get(url, headers={"User-Agent": USER_AGENT})
        if not str(r.url).startswith("https://"):
            return Page(error="redirected away from https")
        r.raise_for_status()
    except httpx.HTTPError as exc:
        return Page(error=f"{type(exc).__name__}: {exc}"[:300])
    if len(r.content) > MAX_BYTES:
        return Page(error="page larger than 10 MB")
    return Page(r.content, r.headers.get("content-type", ""))


def directory_fetcher(directory: Path) -> Fetcher:
    """Pages saved locally: `manifest.json` maps each URL to a file in the same directory.
    For offline demos and reviews of a known copy; nothing is downloaded."""
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))

    def fetch(url: str) -> Page:
        name = manifest.get(url)
        if not name:
            return Page(error="no saved copy")
        path = (directory / name).resolve()
        if directory.resolve() not in path.parents or not path.is_file():
            return Page(error="saved copy is outside the pages directory")
        kind = "application/pdf" if path.suffix.lower() == ".pdf" else "text/html"
        return Page(path.read_bytes(), kind)

    fetch.origin = "saved copy"
    return fetch


def default_fetcher() -> Fetcher | None:
    """Local pages if RIPPLE_POLICY_PAGES_DIR is set; otherwise the web, unless offline."""
    pages = os.getenv("RIPPLE_POLICY_PAGES_DIR")
    if pages:
        return directory_fetcher(Path(pages))
    if os.getenv("RIPPLE_OFFLINE", "0") == "1":
        return None
    return http_fetcher


# Text


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "head"}
    BLOCK = {
        "p", "div", "li", "ul", "ol", "br", "tr", "td", "th", "table", "section", "article",
        "header", "footer", "nav", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "dd", "dt",
    }  # fmt: skip

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def extract_text(page: Page) -> str:
    """Readable text of an HTML page or a PDF. Nothing in it is executed or followed."""
    if "pdf" in page.content_type.lower() or page.content.startswith(b"%PDF-"):
        import pymupdf

        with pymupdf.open(stream=page.content, filetype="pdf") as pdf:
            return "\n".join(p.get_text() for p in pdf)
    parser = _Text()
    parser.feed(page.content.decode("utf-8", errors="replace"))
    parser.close()
    return html.unescape("".join(parser.parts))


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[‐-―−]", "-", text)
    text = text.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'}))
    return re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # words hyphenated across PDF lines


def sentences(text: str) -> list[str]:
    """Normalized sentences, in page order (blocks first, then sentence ends)."""
    out = []
    for block in re.split(r"\n\s*\n|\n(?=\s*[•▪●*-]\s)", _clean(text)):
        flat = re.sub(r"\s+", " ", block).strip()
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"(])", flat) if s.strip()]
    return out


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9$%]+(?:[.'][a-z0-9]+)*", _clean(text).lower())


def _grams(tokens: list[str], n: int = 4) -> set[tuple[str, ...]]:
    if len(tokens) < n:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def coverage(passage: str, page_words: list[str]) -> float:
    """Share of the passage's 4-word sequences found in the page (1.0 = all of it)."""
    wanted = _grams(words(re.sub(r"…|\.\.\.", " ", passage)))
    if not wanted:
        return 0.0
    return round(len(wanted & _grams(page_words)) / len(wanted), 3)


def fingerprint(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


# Comparing


def sentence_changes(before: list[str], after: list[str]) -> dict:
    """Added, removed and modified sentences, ignoring changes under MIN_CHANGE_WORDS words."""

    def big(*texts: str) -> bool:
        return max(len(words(t)) for t in texts) >= MIN_CHANGE_WORDS

    added, removed, modified = [], [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, before, after, autojunk=False
    ).get_opcodes():
        old, new = before[i1:i2], after[j1:j2]
        if op == "delete":
            removed += [s for s in old if big(s)]
        elif op == "insert":
            added += [s for s in new if big(s)]
        elif op == "replace":
            # Pair similar sentences as modifications; the rest are plain adds and removals.
            unmatched = list(new)
            for s in old:
                best = max(
                    unmatched,
                    key=lambda t: difflib.SequenceMatcher(None, s, t).ratio(),
                    default=None,
                )
                if best is not None and difflib.SequenceMatcher(None, s, best).ratio() >= 0.6:
                    unmatched.remove(best)
                    if big(s, best):
                        modified.append({"before": s, "after": best})
                elif big(s):
                    removed.append(s)
            added += [t for t in unmatched if big(t)]
    return {"added": added, "removed": removed, "modified": modified}


def _redacted(changes: dict) -> dict:
    def r(text: str) -> str:
        return redact(text)[0]

    return {
        "added": [r(s) for s in changes["added"][:MAX_LISTED]],
        "removed": [r(s) for s in changes["removed"][:MAX_LISTED]],
        "modified": [
            {"before": r(m["before"]), "after": r(m["after"])}
            for m in changes["modified"][:MAX_LISTED]
        ],
        "truncated": any(len(changes[k]) > MAX_LISTED for k in ("added", "removed", "modified")),
    }


def citing_rules(db, source_ids: list[str]) -> list[str]:
    """Rule IDs whose active, draft or approved versions cite any of these sources."""
    wanted = set(source_ids)
    found: dict[str, None] = {}
    for row in db.scalars(
        select(PolicyRule)
        .where(PolicyRule.status.in_(("active", "draft", "approved")))
        .order_by(PolicyRule.id)
    ):
        if wanted & set(rf.cited_sources(rule_store.to_rule(row))):
            found.setdefault(row.rule_id)
    return list(found)


# Running


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _latest(
    db, url: str, *, readable: bool = False, web: bool | None = None
) -> PolicySourceSnapshot | None:
    query = select(PolicySourceSnapshot).where(PolicySourceSnapshot.url == url)
    if readable:
        query = query.where(PolicySourceSnapshot.status == "ok")
    if web is True:
        query = query.where(PolicySourceSnapshot.origin == "web")
    elif web is False:
        query = query.where(PolicySourceSnapshot.origin != "web")
    return db.scalar(query.order_by(PolicySourceSnapshot.id.desc()).limit(1))


def check_url(db, url: str, source_ids: list[str], fetch: Fetcher, origin: str = "web") -> dict:
    """Read one source page, store a snapshot if anything changed, and open review tasks.
    Readings are compared only with earlier readings of the same kind (web, or a copy)."""
    web = origin == "web"
    page = fetch(url)
    lines: list[str] = []
    status, error = "ok", page.error
    if error is None:
        try:
            lines = sentences(extract_text(page))
        except Exception as exc:  # a malformed page or PDF is a reading failure, not a crash
            status, error = "unreadable", f"couldn't read the text: {type(exc).__name__}"
        else:
            if len(words(" ".join(lines))) < MIN_WORDS:
                status, error = "unreadable", "too little text (needs JavaScript or a sign-in)"
    else:
        status = "unreachable"

    latest = _latest(db, url, web=web)
    report = {"url": url, "status": status, "error": error, "task_id": None, "change": None}
    if status != "ok":
        if latest is not None and latest.status == status:
            latest.checked_at = _now()
        else:
            db.add(PolicySourceSnapshot(url=url, status=status, error=error, origin=origin))
        return report

    page_words = words(" ".join(lines))
    digest = fingerprint(lines)
    scores = {sid: coverage(CITATIONS[sid][3], page_words) for sid in source_ids}
    previous = _latest(db, url, readable=True, web=web)
    if latest is not None and latest.status == "ok" and latest.fingerprint == digest:
        latest.checked_at = _now()
        report["change"] = "unchanged"
        return report
    snapshot = PolicySourceSnapshot(
        url=url,
        status="ok",
        fingerprint=digest,
        text="\n".join(lines),
        word_count=len(page_words),
        coverage=scores,
        origin=origin,
    )
    db.add(snapshot)
    db.flush()
    if previous is None:
        report["change"] = "baseline"
        return report
    if previous.fingerprint == digest:  # readable again after a failed read, same text
        report["change"] = "unchanged"
        return report

    changes = sentence_changes((previous.text or "").split("\n"), lines)
    dropped = {
        sid: {"before": previous.coverage.get(sid), "after": scores[sid]}
        for sid in source_ids
        if (previous.coverage.get(sid) or 0) >= 0.3
        and scores[sid] <= (previous.coverage.get(sid) or 0) - CITED_DROP
    }
    substantive = any(changes[k] for k in ("added", "removed", "modified"))
    if not dropped and not substantive:
        report["change"] = "minor"
        return report
    affected = list(dropped) if dropped else source_ids
    task = PolicyReviewTask(
        url=url,
        kind="cited_text_changed" if dropped else "page_changed",
        snapshot_id=snapshot.id,
        previous_snapshot_id=previous.id,
        source_ids=affected,
        rule_ids=citing_rules(db, affected),
        changes=_redacted(changes),
        coverage={
            sid: {"before": previous.coverage.get(sid), "after": scores[sid]} for sid in source_ids
        },
    )
    db.add(task)
    db.flush()
    report.update(change=task.kind, task_id=task.id)
    return report


def check_saved_copy(db, url: str, content: bytes, content_type: str, origin: str) -> dict:
    """Read a copy of a cited page that a person saved from their own browser (for pages that only
    show their text to a browser). Compared with earlier copies; never with web readings."""
    sources = watched_urls().get(url)
    if not sources:
        raise ValueError("not a cited source page")
    page = Page(content, content_type)
    return check_url(db, url, sources, lambda _url: page, origin)


def run(db, fetch: Fetcher | None = None) -> dict:
    """Check every watched source once. The caller commits. Never touches rule versions."""
    fetch = fetch or default_fetcher()
    if fetch is None:
        return {
            "ran": False,
            "reason": "offline: set RIPPLE_POLICY_PAGES_DIR to check saved copies",
        }
    origin = getattr(fetch, "origin", "web")
    reports = [check_url(db, url, ids, fetch, origin) for url, ids in watched_urls().items()]
    return {
        "ran": True,
        "checked": len(reports),
        "tasks": [r["task_id"] for r in reports if r["task_id"]],
        "pages": reports,
    }


if __name__ == "__main__":
    import argparse

    from app.db import SessionLocal
    from app.seed import initialize_policy

    parser = argparse.ArgumentParser(description="Check cited policy sources for changes.")
    parser.add_argument("--pages-dir", type=Path, help="read saved copies (manifest.json)")
    args = parser.parse_args()
    initialize_policy()
    with SessionLocal() as session:
        result = run(session, directory_fetcher(args.pages_dir) if args.pages_dir else None)
        session.commit()
    print(json.dumps(result, indent=2, default=str))
