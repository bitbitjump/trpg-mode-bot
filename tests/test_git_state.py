import subprocess

import pytest

from trpg_bot.state import GitStatePersistence, StateError


def git(path, *args):
    result = subprocess.run(
        ["git", *args], cwd=path, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def repository(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--bare", "--initial-branch=main", str(remote))
    work = tmp_path / "work"
    git(tmp_path, "clone", str(remote), str(work))
    git(work, "config", "user.name", "Test")
    git(work, "config", "user.email", "test@example.com")
    (work / "data").mkdir()
    for filename in ("history.json", "daily_state.json"):
        (work / "data" / filename).write_text("{}\n")
    persistence = GitStatePersistence(work)
    persistence.commit_and_push("initial state")
    monkeypatch.setattr("trpg_bot.state.time.sleep", lambda seconds: None)
    (work / "data" / "daily_state.json").write_text('{"pending":true}\n')
    return persistence, work, remote


def test_push_acknowledgement_lost_checks_remote_without_another_push(repository, monkeypatch):
    persistence, work, remote = repository
    original = persistence._git
    pushes = []

    def lost_ack(*args):
        result = original(*args)
        if args[0] == "push":
            pushes.append(args)
            assert result.returncode == 0  # Server accepted the commit.
            return subprocess.CompletedProcess(args, 1, "", "cannot lock ref")
        return result

    monkeypatch.setattr(persistence, "_git", lost_ack)
    persistence.commit_and_push("pending")
    assert len(pushes) == 1
    assert git(work, "rev-parse", "HEAD") == git(remote, "rev-parse", "main")


def test_transient_push_rejection_retries_state_only(repository, monkeypatch):
    persistence, work, remote = repository
    original = persistence._git
    pushes = []

    def reject_twice(*args):
        if args[0] == "push":
            pushes.append(args)
            if len(pushes) < 3:
                return subprocess.CompletedProcess(args, 1, "", "temporary rejection")
        return original(*args)

    monkeypatch.setattr(persistence, "_git", reject_twice)
    persistence.commit_and_push("pending")
    assert len(pushes) == 3
    assert git(work, "rev-parse", "HEAD") == git(remote, "rev-parse", "main")
    assert git(remote, "rev-list", "--count", "main") == "2"


def test_diverged_remote_state_is_never_overwritten(repository):
    persistence, work, remote = repository
    other = work.parent / "other"
    git(work.parent, "clone", str(remote), str(other))
    git(other, "config", "user.name", "Other")
    git(other, "config", "user.email", "other@example.com")
    (other / "data" / "daily_state.json").write_text('{"sent":true}\n')
    git(other, "commit", "-am", "concurrent delivery")
    git(other, "push")
    remote_head = git(remote, "rev-parse", "main")
    with pytest.raises(StateError, match="不自動合併或覆寫"):
        persistence.commit_and_push("pending")
    assert git(remote, "rev-parse", "main") == remote_head
    assert (work / "data" / "daily_state.json").read_text() == '{"pending":true}\n'


def test_unreachable_push_exhausts_bounded_retries(repository, monkeypatch):
    persistence, work, remote = repository
    original = persistence._git
    pushes = []

    def unavailable(*args):
        if args[0] in {"push", "fetch"}:
            if args[0] == "push":
                pushes.append(args)
            return subprocess.CompletedProcess(args, 1, "", "unavailable")
        return original(*args)

    monkeypatch.setattr(persistence, "_git", unavailable)
    remote_head = git(remote, "rev-parse", "main")
    with pytest.raises(StateError, match="推送及遠端核對失敗"):
        persistence.commit_and_push("pending")
    assert len(pushes) == 3
    assert git(remote, "rev-parse", "main") == remote_head


def test_git_timeout_is_reported_as_failure(tmp_path, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 120)

    monkeypatch.setattr("trpg_bot.state.subprocess.run", timeout)
    result = GitStatePersistence(tmp_path)._git("push")
    assert result.returncode == 124


@pytest.mark.parametrize("state_changed", [True, False])
def test_lost_ack_does_not_accept_newer_remote_delivery_state(repository, monkeypatch, state_changed):
    persistence, work, remote = repository
    original = persistence._git

    def concurrent_write(*args):
        result = original(*args)
        if args[0] == "push" and result.returncode == 0:
            other = work.parent / "newer"
            git(work.parent, "clone", str(remote), str(other))
            git(other, "config", "user.name", "Other")
            git(other, "config", "user.email", "other@example.com")
            target = other / ("data/daily_state.json" if state_changed else "README.md")
            target.write_text('{"newer":true}\n')
            git(other, "add", str(target))
            git(other, "commit", "-m", "new remote change")
            git(other, "push")
            return subprocess.CompletedProcess(args, 1, "", "acknowledgement lost")
        return result

    monkeypatch.setattr(persistence, "_git", concurrent_write)
    if state_changed:
        with pytest.raises(StateError, match="遠端去重狀態已變更"):
            persistence.commit_and_push("pending")
    else:
        persistence.commit_and_push("pending")
    assert git(remote, "rev-list", "--count", "main") == "3"

