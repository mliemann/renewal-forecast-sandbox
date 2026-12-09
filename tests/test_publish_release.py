"""tools/publish_release.py against throwaway local repos (no network)."""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "publish_release", ROOT / "tools" / "publish_release.py"
)
publish_release = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = publish_release
spec.loader.exec_module(publish_release)

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

# The owner's no-reply shape (account id + login), built at run time.
OK_EMAIL = "77688451" + "+" + "somelogin" + "@" + "users.noreply.github.com"
TERM = "zebra" + "quill"  # stands in for a personal term


def run(cwd, *args, email=OK_EMAIL):
    env_args = ["-c", f"user.email={email}", "-c", "user.name=tester"]
    return subprocess.run(
        ["git", *env_args, *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture()
def repos(tmp_path, monkeypatch):
    """org (bare, origin), work (clone), release (bare, empty), terms file."""
    empty = tmp_path / "gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("PRIVACY_TERMS_FILE", raising=False)
    org, release, work = tmp_path / "org.git", tmp_path / "release.git", tmp_path / "work"
    for bare in (org, release):
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    subprocess.run(["git", "clone", "-q", str(org), str(work)], check=True, capture_output=True)
    run(work, "checkout", "-q", "-b", "main")
    (work / "README.md").write_text("hello\n", encoding="utf-8")
    run(work, "add", ".")
    run(work, "commit", "-q", "-m", "first")
    run(work, "push", "-q", "origin", "main")
    terms = tmp_path / "terms.txt"
    terms.write_text(TERM + "\n", encoding="utf-8")
    return work, org, release, terms


def publish(work, release, terms, **kw):
    return publish_release.publish(
        work, str(release), "main", str(terms), (), kw.get("push", False), kw.get("tag")
    )


def remote_main(repo):
    out = subprocess.run(
        ["git", "ls-remote", str(repo), "refs/heads/main"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return out.split()[0] if out else None


def commit(work, name, text, email=OK_EMAIL, push=True):
    (work / name).write_text(text, encoding="utf-8")
    run(work, "add", ".", email=email)
    run(work, "commit", "-q", "-m", f"add {name}", email=email)
    if push:
        run(work, "push", "-q", "origin", "main", email=email)


def test_dry_run_pushes_nothing(repos):
    work, _, release, terms = repos
    assert publish(work, release, terms).startswith("dry run")
    assert remote_main(release) is None


def test_push_then_up_to_date_then_fast_forward(repos):
    work, _, release, terms = repos
    assert publish(work, release, terms, push=True).startswith("pushed")
    assert remote_main(release) == run(work, "rev-parse", "main")
    assert publish(work, release, terms).startswith("up to date")
    commit(work, "more.txt", "more\n")
    assert publish(work, release, terms, push=True).startswith("pushed")
    assert remote_main(release) == run(work, "rev-parse", "main")


def test_refuses_dirty_tree(repos):
    work, _, release, terms = repos
    (work / "README.md").write_text("changed\n", encoding="utf-8")
    with pytest.raises(publish_release.Refused, match="not clean"):
        publish(work, release, terms)


def test_refuses_local_main_not_equal_to_origin(repos):
    work, _, release, terms = repos
    commit(work, "local.txt", "local only\n", push=False)
    with pytest.raises(publish_release.Refused, match="is not origin/main"):
        publish(work, release, terms)


def test_refuses_privacy_finding_anywhere_in_history(repos):
    work, _, release, terms = repos
    commit(work, "notes.txt", f"meeting with {TERM}\n")
    (work / "notes.txt").unlink()
    run(work, "commit", "-q", "-am", "remove notes")
    run(work, "push", "-q", "origin", "main")
    with pytest.raises(publish_release.Refused, match="privacy scan failed"):
        publish(work, release, terms)
    assert remote_main(release) is None


def test_refuses_missing_terms_list(repos, tmp_path):
    work, _, release, _ = repos
    with pytest.raises(publish_release.Refused, match="privacy scan failed"):
        publish(work, release, tmp_path / "missing.txt")


def test_refuses_other_commit_identity(repos):
    work, _, release, terms = repos
    commit(work, "x.txt", "x\n", email="someone" + "@" + "example.com")
    with pytest.raises(publish_release.Refused, match="not an allowed identity"):
        publish(work, release, terms)


def test_github_web_identity_is_allowed(repos):
    work, _, release, terms = repos
    commit(work, "web.txt", "web\n", email="noreply" + "@" + "github.com")
    assert publish(work, release, terms).startswith("dry run")


def test_refuses_diverged_target(repos, tmp_path):
    work, _, release, terms = repos
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", "-b", "main", str(other)], check=True)
    (other / "else.txt").write_text("unrelated\n", encoding="utf-8")
    run(other, "add", ".")
    run(other, "commit", "-q", "-m", "unrelated")
    run(other, "push", "-q", str(release), "main")
    before = remote_main(release)
    with pytest.raises(publish_release.Refused, match="not an ancestor"):
        publish(work, release, terms, push=True)
    assert remote_main(release) == before


def test_tag_must_point_at_main(repos):
    work, _, release, terms = repos
    run(work, "tag", "v0.1.0")
    commit(work, "later.txt", "later\n")
    with pytest.raises(publish_release.Refused, match="tag v0.1.0 points at"):
        publish(work, release, terms, tag="v0.1.0")
    run(work, "tag", "-f", "v0.1.1", "main")
    assert "tag v0.1.1" in publish(work, release, terms, push=True, tag="v0.1.1")


def test_cli_dry_run_is_default(repos, capsys):
    work, _, release, terms = repos
    code = publish_release.main([str(release), "--root", str(work), "--terms", str(terms)])
    assert code == 0
    assert "dry run" in capsys.readouterr().out
    assert remote_main(release) is None
    missing = str(Path(terms).with_name("nope.txt"))
    assert publish_release.main([str(release), "--root", str(work), "--terms", missing]) == 1
