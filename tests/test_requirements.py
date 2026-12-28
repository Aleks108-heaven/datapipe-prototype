"""What a person installs, what CI installs and what the engine computes must not drift apart.

In November 2026 the lock files had moved to DuckDB 2 while pyproject.toml still said "<2". CI tested one version and `pip install` gave people the other,
which has no ready build for Python 3.15, so pip tried to compile it and failed. The lock files themselves had lost packages in automatic updates."""
import re
import tomllib
from importlib import metadata

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from conftest import EX, ROOT

LOCKS = ["test", "build", "runtime"]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def locked(name):
    text = (ROOT / "requirements" / f"{name}.txt").read_text(encoding="utf-8")
    return text, {canonicalize_name(m.group(1)): m.group(2) for m in re.finditer(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)", text, re.M)}


@pytest.mark.parametrize("name", LOCKS)
def test_the_locked_versions_are_ones_a_plain_install_may_choose(name):
    _, pins = locked(name)
    for line in PROJECT["dependencies"]:
        req = Requirement(line)
        assert req.name in pins, f"{req.name} is missing from requirements/{name}.txt"
        assert req.specifier.contains(pins[req.name]), f"requirements/{name}.txt has {req.name} {pins[req.name]}, pyproject.toml allows {req.specifier}"


@pytest.mark.parametrize("name", LOCKS)
def test_the_locks_are_complete_for_every_system(name):
    """Each locked package's own requirements are locked too. An update made without --universal drops the ones other systems need."""
    text, pins = locked(name)
    assert "--universal" in text and "--generate-hashes" in text
    lines = [line.split("#")[0].strip() for line in (ROOT / "requirements" / f"{name}.in").read_text(encoding="utf-8").splitlines()]
    wanted = {canonicalize_name(Requirement(line).name) for line in lines if line}
    for pkg in pins:
        try:
            if metadata.version(pkg) != pins[pkg]:
                continue                                                  # another version is installed here: its list says nothing about the locked one
            requires = metadata.requires(pkg) or []
        except metadata.PackageNotFoundError:
            continue                                                      # a package for another system
        for r in map(Requirement, requires):
            marker = str(r.marker or "")
            if "extra" in marker or "python_version" in marker or "python_full_version" in marker or "implementation" in marker:
                continue
            wanted.add(canonicalize_name(r.name))
    assert not wanted - set(pins), f"missing from requirements/{name}.txt: {sorted(wanted - set(pins))}"


def test_the_launchers_install_checked_files_and_run_nothing_from_the_folder_they_lie_in():
    """Found by a security review: a file named duckdb.py beside a downloaded launcher would have been run, and nothing checked what was installed."""
    for name in ("Start-datapipe.cmd", "start-datapipe.sh"):
        text = (ROOT / "launchers" / name).read_text(encoding="utf-8")
        assert "PYTHONSAFEPATH=1" in text and ('cd /d "%ROOT%"' in text or 'cd "$ROOT"' in text)
        assert 'name = ' in text and "datapipe" in text and "launchers" in text                      # not any pyproject.toml above it
        if name.endswith(".cmd"):                  # nothing from the launcher's own folder is run, not even before the setup starts
            assert text.index('set "NoDefaultCurrentDirectoryInExePath=1"') < text.index("findstr")
            assert "System32\\findstr.exe" in text
        assert "--require-hashes" in text and "--no-deps" in text and "requirements/runtime.txt" in text.replace("\\", "/")


def test_dependabot_uses_the_updater_that_keeps_the_locks_universal():
    text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    assert re.search(r"package-ecosystem: uv\n\s+directory: /requirements", text) and "package-ecosystem: pip" not in text


def test_the_engine_still_gives_the_recorded_numbers(run):
    """The fingerprint of a run's results, recorded with DuckDB 1.5.6 and unchanged under 2.0.1. If a DuckDB update makes this fail, the update changed
    a number: find out which before accepting it. Never just replace the value."""
    res = run(EX / "sales.csv", policy="low")
    assert res.document["results"]["metrics"]["total_amount"]["rows"] == [["560.31"]]
    assert res.document["results_sha256"] == "d283f7186b5d6925b7359e851b1c2cb11692c68fc9cb36e66195de994fb40885"
    for stream in ("never", "always"):
        assert run(EX / "sales.csv", policy="low", stream=stream).document["results_sha256"] == res.document["results_sha256"]


def test_every_engine_starts_with_the_same_limits_and_cannot_fetch_extensions(tmp_path):
    from datapipe.analyze import lock_engine, open_engine
    import duckdb
    seen = []
    for args in ((), (tmp_path / "e.duckdb", tmp_path / "tmp")):
        con = open_engine(*args)
        lock_engine(con)
        seen.append(con.execute("SELECT current_setting('memory_limit'), current_setting('autoinstall_known_extensions'), "
                                "current_setting('enable_external_access'), current_setting('lock_configuration')").fetchone())
        with pytest.raises(duckdb.Error):
            con.execute("SELECT * FROM read_csv('pyproject.toml')")
        con.close()
    assert seen[0] == seen[1] and list(map(str, seen[0][1:])) == ["False", "False", "True"]
