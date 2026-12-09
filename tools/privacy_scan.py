#!/usr/bin/env python3
"""Privacy scan for this repository (standard library only).

Looks for personal data and secrets in files that git would publish:

* email addresses (no-reply and documentation domains are allowed)
* IPv4 addresses (loopback and documentation ranges are allowed)
* home-folder paths such as ``C:\\Users\\<name>``, ``/Users/<name>``, ``/home/<name>``
* API-key and token shapes (GitHub, OpenAI-style, AWS, Slack, private-key blocks)
* every term in a personal terms list kept OUTSIDE the repo

Modes:
  --staged          scan the staged version of staged files (pre-commit hook)
  --history         scan every blob, path and commit message in all history
  (default)         scan the files git tracks in the working tree
  --require-terms   fail if the personal terms list is missing or empty

The terms list is read from ``PRIVACY_TERMS_FILE`` or, if unset, from
``<local app data>/privacy-guard/privacy-terms.txt`` on Windows and
``~/.config/privacy-guard/privacy-terms.txt`` elsewhere. One term per line;
blank lines and ``#`` comments are ignored. Terms are never printed: a hit
is reported as ``[personal term]``. Other hits are masked.

Exact public strings listed one per line in ``.privacy-allow`` at the repo root
(for example the public release copy's address) are removed from each line before
it is checked. Keep that list short: everything in it is public by design.

Exit codes: 0 clean, 1 findings, 2 configuration error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Domains whose addresses are never personal (no-reply and documentation domains).
ALLOWED_EMAIL_DOMAINS = (
    "users.noreply.github.com",
    "example.com",
    "example.org",
    "example.net",
)
# Exact public system addresses: commit trailers and GitHub's own merge commits.
ALLOWED_EMAIL_ADDRESSES = (
    "noreply@anthropic.com",
    "noreply@github.com",
)


def email_allowed(email: str) -> bool:
    email = email.lower()
    if email in ALLOWED_EMAIL_ADDRESSES:
        return True
    domain = email.rpartition("@")[2]
    return any(domain == d or domain.endswith("." + d) for d in ALLOWED_EMAIL_DOMAINS)


ALLOWED_HOME_NAMES = {
    "<name>",
    "<user>",
    "<username>",
    "name",
    "user",
    "username",
    "you",
    "your-name",
    "public",
    "default",
    "all users",
    "runneradmin",
    "%username%",
    "$env:username",
    "$user",
    "${user}",
    "...",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IPV4_RE = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])")
HOME_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]+Users[\\/]+|/Users/|/home/)([A-Za-z0-9_.$%][^\\/\s\"'`:;,()|<>]*)",
    re.IGNORECASE,
)
SECRET_PATTERNS = {
    "github token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    "api key": re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}"),
    "aws key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}


@dataclass(frozen=True)
class Finding:
    where: str
    line: int
    kind: str
    shown: str

    def render(self) -> str:
        return f"{self.where}:{self.line}: {self.kind}: {self.shown}"


def mask(value: str) -> str:
    """Show only the shape of a value, never the value itself."""
    if len(value) <= 4:
        return "*" * len(value)
    return f"{value[0]}{'*' * (len(value) - 2)}{value[-1]}"


def default_terms_path() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "privacy-guard" / "privacy-terms.txt"
    return Path.home() / ".config" / "privacy-guard" / "privacy-terms.txt"


def load_terms(path: Path | None) -> list[str]:
    if path is None or not path.is_file():
        return []
    terms = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        term = raw.strip()
        if term and not term.startswith("#"):
            terms.append(term)
    return terms


def _term_pattern(terms: list[str]) -> re.Pattern[str] | None:
    if not terms:
        return None
    parts = []
    for term in sorted(set(terms), key=len, reverse=True):
        escaped = re.escape(term)
        # Word-ish boundaries so a short term does not match inside longer words.
        parts.append(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])")
    return re.compile("|".join(parts), re.IGNORECASE)


def _ip_allowed(octets: tuple[int, ...]) -> bool:
    if any(o > 255 for o in octets):
        return True  # not an address
    if octets in {(0, 0, 0, 0), (255, 255, 255, 255)}:
        return True
    a, b, c, _ = octets
    if a == 127:
        return True
    # RFC 5737 documentation ranges
    return (a, b, c) in {(192, 0, 2), (198, 51, 100), (203, 0, 113)}


NOREPLY_RE = re.compile(r"^(?:\d+\+)?([A-Za-z0-9-]+)@users\.noreply\.github\.com$", re.IGNORECASE)


def is_public_noreply_identity(name: str, email: str) -> bool:
    """True for a GitHub no-reply identity whose name is exactly its own login.

    ``login <id+login@users.noreply.github.com>`` is the public identity GitHub
    shows anyway, and the one these repos must commit as; it is not scanned
    against the terms list. Any other name next to a no-reply address still is.
    """
    m = NOREPLY_RE.match(email.strip())
    return bool(m) and name.strip().lower() == m.group(1).lower()


# The repo owner's GitHub account id. Owner decision 2026-12-09: an author or
# committer whose email is this account's no-reply address passes whatever the
# display name, which covers commits made with github.com's buttons (merge,
# revert). Commit messages and file contents are still fully scanned, and any
# other name or email is still checked.
OWNER_GITHUB_ID = "77688451"
OWNER_NOREPLY_RE = re.compile(
    rf"^{OWNER_GITHUB_ID}\+[A-Za-z0-9-]+@users\.noreply\.github\.com$", re.IGNORECASE
)


def is_owner_noreply(email: str) -> bool:
    """True only for the owner's own GitHub no-reply address (exact match)."""
    return bool(OWNER_NOREPLY_RE.fullmatch(email.strip()))


def safe_label(where: str, term_re: re.Pattern[str] | None) -> str:
    """A file path or label fit to print: personal terms and values in it are masked."""
    where = HOME_RE.sub(lambda m: mask(m.group(0)), where)
    where = EMAIL_RE.sub(lambda m: mask(m.group(0)), where)
    if term_re is not None:
        where = term_re.sub("[personal term]", where)
    return where


ALLOW_FILE = ".privacy-allow"
_allowed_strings: tuple[str, ...] = ()


def load_allow(repo: Path) -> tuple[str, ...]:
    """Exact public strings from ``.privacy-allow`` (comments and blanks skipped)."""
    path = repo / ALLOW_FILE
    if not path.is_file():
        return ()
    lines = path.read_text(encoding="utf-8").splitlines()
    return tuple(s.strip() for s in lines if s.strip() and not s.strip().startswith("#"))


def scan_text(text: str, where: str, term_re: re.Pattern[str] | None) -> list[Finding]:
    findings: list[Finding] = []
    where = safe_label(where, term_re)
    for lineno, line in enumerate(text.splitlines(), start=1):
        for allowed in _allowed_strings:
            line = line.replace(allowed, "")
        for m in EMAIL_RE.finditer(line):
            if not email_allowed(m.group(0)):
                findings.append(Finding(where, lineno, "email", mask(m.group(0))))
        for m in IPV4_RE.finditer(line):
            octets = tuple(int(g) for g in m.groups())
            if not _ip_allowed(octets):
                findings.append(Finding(where, lineno, "ip address", mask(m.group(0))))
        for m in HOME_RE.finditer(line):
            name = m.group(1).strip().lower()
            if name not in ALLOWED_HOME_NAMES and not name.startswith("<"):
                findings.append(Finding(where, lineno, "home path", mask(m.group(0))))
        for kind, pattern in SECRET_PATTERNS.items():
            for m in pattern.finditer(line):
                findings.append(Finding(where, lineno, kind, mask(m.group(0))))
        if term_re is not None and term_re.search(line):
            findings.append(Finding(where, lineno, "personal term", "[personal term]"))
    return findings


def _git(args: list[str], repo: Path) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True).stdout


def _decode(blob: bytes) -> str | None:
    if b"\0" in blob[:8000]:
        return None  # binary
    return blob.decode("utf-8", errors="replace")


def _scan_paths_and_blobs(
    items: list[tuple[str, bytes]], term_re: re.Pattern[str] | None
) -> list[Finding]:
    findings: list[Finding] = []
    for path, blob in items:
        findings.extend(
            Finding(f"(path) {f.where}", 0, f.kind, f.shown) for f in scan_text(path, path, term_re)
        )
        text = _decode(blob)
        if text is not None:
            findings.extend(scan_text(text, path, term_re))
    return findings


def scan_staged(repo: Path, term_re: re.Pattern[str] | None) -> list[Finding]:
    out = _git(["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"], repo)
    paths = sorted(p for p in out.decode("utf-8").split("\0") if p)
    items = [(p, _git(["show", f":{p}"], repo)) for p in paths]
    return _scan_paths_and_blobs(items, term_re)


def scan_tracked(repo: Path, term_re: re.Pattern[str] | None) -> list[Finding]:
    out = _git(["ls-files", "-z"], repo)
    paths = sorted(p for p in out.decode("utf-8").split("\0") if p)
    items = []
    for p in paths:
        f = repo / p
        if f.is_file():
            items.append((p, f.read_bytes()))
    return _scan_paths_and_blobs(items, term_re)


def scan_history(repo: Path, term_re: re.Pattern[str] | None) -> list[Finding]:
    findings: list[Finding] = []
    try:
        revs = _git(["rev-list", "--all"], repo).decode().split()
    except subprocess.CalledProcessError:
        revs = []
    if not revs:
        return findings
    # Commit metadata: author, committer and message.
    for rev in sorted(revs):
        meta = _git(["show", "-s", "--format=%an%n%ae%n%cn%n%ce%n%B", rev], repo)
        lines = meta.decode("utf-8", "replace").split("\n")
        identities, message = lines[:4], "\n".join(lines[4:])
        where = f"commit {rev[:10]}"
        for i in (0, 2):  # (author name, email), (committer name, email)
            name, email = identities[i], identities[i + 1]
            if is_public_noreply_identity(name, email) or is_owner_noreply(email):
                continue
            findings.extend(
                Finding(where, i + 1 + j, f.kind, f.shown)
                for j, value in enumerate((name, email))
                for f in scan_text(value, where, term_re)
            )
        findings.extend(
            Finding(where, f.line + 4, f.kind, f.shown) for f in scan_text(message, where, term_re)
        )
    # Every blob reachable from any commit, with every path it had.
    objects = _git(["rev-list", "--all", "--objects"], repo).decode("utf-8", "replace")
    seen: dict[str, str] = {}
    for line in objects.splitlines():
        sha, _, path = line.partition(" ")
        if path and sha not in seen:
            seen[sha] = path
    for sha, path in sorted(seen.items(), key=lambda kv: kv[1]):
        kind = _git(["cat-file", "-t", sha], repo).decode().strip()
        findings.extend(
            Finding(f"(path) {f.where}", 0, f.kind, f.shown) for f in scan_text(path, path, term_re)
        )
        if kind == "blob":
            text = _decode(_git(["cat-file", "blob", sha], repo))
            if text is not None:
                findings.extend(scan_text(text, f"{path} @{sha[:8]}", term_re))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--staged", action="store_true", help="scan staged files")
    group.add_argument("--history", action="store_true", help="scan all git history")
    parser.add_argument(
        "--require-terms",
        action="store_true",
        help="fail if the personal terms list is missing or empty",
    )
    parser.add_argument("--repo", default=".", help="repository root (default: .)")
    args = parser.parse_args(argv)

    env_path = os.environ.get("PRIVACY_TERMS_FILE")
    terms_path = Path(env_path) if env_path else default_terms_path()
    terms = load_terms(terms_path)
    if args.require_terms and not terms:
        print(
            "privacy scan: personal terms list missing or empty (set PRIVACY_TERMS_FILE)",
            file=sys.stderr,
        )
        return 2
    term_re = _term_pattern(terms)

    repo = Path(args.repo).resolve()
    global _allowed_strings
    _allowed_strings = load_allow(repo)
    try:
        if args.staged:
            findings, mode = scan_staged(repo, term_re), "staged"
        elif args.history:
            findings, mode = scan_history(repo, term_re), "history"
        else:
            findings, mode = scan_tracked(repo, term_re), "tracked"
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"privacy scan: git failed: {exc}", file=sys.stderr)
        return 2

    if findings:
        for f in findings:
            print(f.render())
        print(f"privacy scan ({mode}): {len(findings)} finding(s). Blocked.", file=sys.stderr)
        return 1
    print(f"privacy scan ({mode}): clean ({len(terms)} personal terms checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
