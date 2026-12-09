"""Tests for tools/privacy_scan.py.

Every planted value is assembled at run time from pieces, so this file itself
never contains a real-looking email, address, path, token or term.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCANNER = Path(__file__).resolve().parent.parent / "tools" / "privacy_scan.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

TERM = "Zan" + "zibarwick"  # a fictional personal term
PLANTED = {
    "email": "pat.q" + "@" + "mailhost" + ".test",
    "ip address": "10." + "20.30.40",
    "home path": "C:" + "\\" + "Users" + "\\" + "kestrel" + "\\notes.txt",
    "github token": "gh" + "p_" + "a1B2" * 9,
    "aws key": "AK" + "IA" + "QWERTYUIOPASDFGH",
    "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
}
ALLOWED = "\n".join(
    [
        "loopback " + "127.0.0" + ".1",
        "docs " + "192.0.2" + ".10",
        "mail " + "someone" + "@" + "example.com",
        "author 1234+bot" + "@" + "users.noreply.github.com",
        "path C:" + "\\" + "Users" + "\\" + "<name>" + "\\project",
        "path /" + "home/" + "<user>/project",
        "version 3.12.10",
    ]
)


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def scan(repo, *flags, terms=None):
    env = {k: v for k, v in __import__("os").environ.items() if k != "PRIVACY_TERMS_FILE"}
    if terms is not None:
        env["PRIVACY_TERMS_FILE"] = str(terms)
    proc = subprocess.run(
        [sys.executable, str(SCANNER), "--repo", str(repo), *flags],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    return proc.returncode, proc.stdout + proc.stderr


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "config", "user.name", "tester")
    git(r, "config", "user.email", "tester" + "@" + "users.noreply.github.com")
    git(r, "config", "commit.gpgsign", "false")
    return r


@pytest.fixture
def terms(tmp_path):
    f = tmp_path / "outside" / "terms.txt"
    f.parent.mkdir()
    f.write_text("# comment line\n\n" + TERM + "\n", encoding="utf-8")
    return f


def test_allowed_values_pass(repo, terms):
    (repo / "ok.txt").write_text(ALLOWED + "\n", encoding="utf-8")
    git(repo, "add", "ok.txt")
    code, out = scan(repo, "--staged", "--require-terms", terms=terms)
    assert code == 0, out
    assert "clean" in out


@pytest.mark.parametrize("kind", sorted(PLANTED))
def test_each_kind_is_caught_and_masked(repo, terms, kind):
    value = PLANTED[kind]
    (repo / "leak.txt").write_text("before\nvalue: " + value + "\n", encoding="utf-8")
    git(repo, "add", "leak.txt")
    code, out = scan(repo, "--staged", terms=terms)
    assert code == 1
    assert f"leak.txt:2: {kind}" in out
    assert value not in out


def test_personal_term_is_caught_and_never_printed(repo, terms):
    (repo / "notes.md").write_text("hello " + TERM.lower() + " again\n", encoding="utf-8")
    git(repo, "add", "notes.md")
    code, out = scan(repo, "--staged", "--require-terms", terms=terms)
    assert code == 1
    assert "personal term" in out
    assert TERM.lower() not in out.lower()


def test_term_inside_a_longer_word_is_not_a_hit(repo, terms):
    (repo / "a.txt").write_text("x" + TERM + "y\n", encoding="utf-8")
    git(repo, "add", "a.txt")
    assert scan(repo, "--staged", terms=terms)[0] == 0


def test_require_terms_fails_without_list(repo, tmp_path):
    code, out = scan(repo, "--staged", "--require-terms", terms=tmp_path / "missing.txt")
    assert code == 2
    assert "terms list" in out


def test_history_finds_removed_file_path_and_commit_message(repo, terms):
    (repo / "data.txt").write_text(PLANTED["email"] + "\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "add data")
    git(repo, "rm", "-q", "data.txt")
    git(repo, "commit", "-q", "-m", "remove data")
    (repo / (TERM + ".txt")).write_text("clean\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "note for " + TERM)

    assert scan(repo, terms=terms)[0] == 1  # tracked files: the term-named path
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 1
    assert "email" in out  # deleted from the tree, still in history
    assert "(path)" in out
    assert "commit " in out
    assert TERM.lower() not in out.lower()
    assert PLANTED["email"] not in out


def test_clean_history_passes(repo, terms):
    (repo / "ok.txt").write_text(ALLOWED + "\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "clean commit")
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 0, out


def test_hook_installer_writes_hook(repo):
    tools = repo / "tools"
    tools.mkdir()
    shutil.copy(SCANNER, tools / "privacy_scan.py")
    shutil.copy(SCANNER.parent / "install_git_hooks.py", tools / "install_git_hooks.py")
    subprocess.run(
        [sys.executable, str(tools / "install_git_hooks.py")],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    hook = repo / ".git" / "hooks" / "pre-commit"
    text = hook.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh")
    assert "privacy_scan.py --staged --require-terms" in text


def _commit_as(repo, name, email, message="change"):
    (repo / "f.txt").write_text(message + "\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "-m", message)


def test_public_noreply_identity_is_allowed_even_if_login_is_a_term(repo, terms):
    login = TERM.lower()
    _commit_as(repo, login, "123+" + login + "@" + "users.noreply.github.com")
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 0, out


def test_other_names_on_a_noreply_address_are_still_scanned(repo, terms):
    _commit_as(repo, TERM + " Smith", "123+someone" + "@" + "users.noreply.github.com")
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 1
    assert "commit " in out and "personal term" in out
    assert TERM.lower() not in out.lower()


def test_term_in_commit_message_is_caught_even_with_noreply_identity(repo, terms):
    login = "octo"
    _commit_as(repo, login, "1+" + login + "@" + "users.noreply.github.com", "fix for " + TERM)
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 1
    assert "personal term" in out


def test_github_merge_commit_identity_is_allowed(repo, terms):
    _commit_as(repo, "GitHub", "noreply" + "@" + "github.com", "Merge abc into def")
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 0, out


def test_lookalike_domains_are_not_allowed(repo, terms):
    for value in ("pat" + "@" + "evilexample.com", "x" + "@" + "notnoreply.github.com.io"):
        (repo / "f.txt").write_text(value + "\n", encoding="utf-8")
        git(repo, "add", "f.txt")
        code, out = scan(repo, "--staged", terms=terms)
        assert code == 1 and "email" in out


def _load_scanner():
    import importlib.util

    spec = importlib.util.spec_from_file_location("privacy_scan_under_test", SCANNER)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up while executing
    spec.loader.exec_module(module)
    return module


def test_accepted_commit_identity_is_sha_exact(repo):
    ps = _load_scanner()
    term_re = ps._term_pattern([TERM])
    who = (TERM + " Smith", "someone" + "@" + "users.noreply.github.com")
    _commit_as(repo, *who, "first")
    accepted_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()
    _commit_as(repo, *who, "second")  # same identity, different commit

    findings = ps.scan_history(repo, term_re, accepted={accepted_sha})
    flagged = {f.where for f in findings if f.kind == "personal term"}
    assert f"commit {accepted_sha[:10]}" not in flagged
    assert len(flagged) == 1  # the second commit is still caught


def test_accepted_commit_still_scans_its_message(repo):
    ps = _load_scanner()
    term_re = ps._term_pattern([TERM])
    _commit_as(repo, TERM, "x" + "@" + "users.noreply.github.com", "note " + TERM)
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()
    findings = ps.scan_history(repo, term_re, accepted={sha})
    assert any(f.kind == "personal term" and f.line > 4 for f in findings)


def test_only_the_reviewed_merge_commits_are_accepted():
    ps = _load_scanner()
    accepted = {
        "b181aa794df7da6fce115ba9aaf300d2196e9c36",  # github.com merge of PR #1
        "568bf6b47afbc6d1acfcb291f8ba5b32ba6d1cc2",  # github.com merge of PR #2
    }
    assert accepted == ps.ACCEPTED_COMMIT_IDENTITIES
    assert all(len(sha) == 40 for sha in ps.ACCEPTED_COMMIT_IDENTITIES)  # full SHAs only
