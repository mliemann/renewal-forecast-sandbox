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


OWNER_ID = "77688451"
NOREPLY = "@" + "users.noreply.github.com"


def test_owner_noreply_passes_whatever_the_display_name(repo, terms):
    # e.g. a github.com merge or revert: display name on the terms list
    _commit_as(repo, TERM + " Smith", OWNER_ID + "+" + "somelogin" + NOREPLY, "Merge pull request")
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 0, out


@pytest.mark.parametrize(
    "email",
    [
        "12345678+somelogin" + NOREPLY,  # a different account id
        OWNER_ID + "+somelogin" + NOREPLY + ".evil.com",  # look-alike domain
        "x" + OWNER_ID + "+somelogin" + NOREPLY,  # id with a prefix
        "someone" + "@" + "example.com",  # not a no-reply address
    ],
)
def test_same_name_with_any_other_email_is_caught(repo, terms, email):
    _commit_as(repo, TERM + " Smith", email)
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 1
    assert "personal term" in out
    assert TERM.lower() not in out.lower()


def test_owner_noreply_commit_message_is_still_scanned(repo, terms):
    _commit_as(repo, TERM, OWNER_ID + "+somelogin" + NOREPLY, "note for " + TERM)
    code, out = scan(repo, "--history", "--require-terms", terms=terms)
    assert code == 1
    assert "personal term" in out


def test_privacy_allow_file_skips_exact_public_strings_only(repo, terms):
    public = TERM.lower() + "/some-public-repo"
    (repo / ".privacy-allow").write_text("# public by design\n" + public + "\n", encoding="utf-8")
    (repo / "README.md").write_text("see github.com/" + public + "\n", encoding="utf-8")
    git(repo, "add", ".")
    code, out = scan(repo, "--staged", "--require-terms", terms=terms)
    assert code == 0, out
    (repo / "notes.md").write_text("call " + TERM + " later\n", encoding="utf-8")
    git(repo, "add", ".")
    code, out = scan(repo, "--staged", "--require-terms", terms=terms)
    assert code == 1 and "notes.md" in out
