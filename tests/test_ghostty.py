from cc_ghostty.ghostty import linux as ghostty


def test_bootstrap_focuses_once_then_opens_siblings_and_execs_first(monkeypatch):
    monkeypatch.setenv("SHELL", "/bin/bash")

    script = ghostty.bootstrap_script(["first", "second", "third"]).splitlines()

    present = ghostty.present_surface_command()
    tab_lines = [
        i for i, line in enumerate(script) if line.startswith("ghostty +new-tab")
    ]
    assert len(tab_lines) == 2
    assert script.index(present) < tab_lines[0]
    assert not any(present == script[i + 1] for i in tab_lines), (
        "re-focusing hides new tabs"
    )
    assert script[tab_lines[0]].endswith("/bin/bash -lc second")
    assert script[-1] == "exec /bin/bash -lc first"


def test_bootstrap_signals_once_siblings_are_open(monkeypatch, tmp_path):
    monkeypatch.setenv("SHELL", "/bin/bash")
    done = tmp_path / "w.done"

    script = ghostty.bootstrap_script(["first", "second"], done).splitlines()

    assert script.index(f": > {done}") > max(
        i for i, line in enumerate(script) if line.startswith("ghostty +new-tab")
    )
    assert script[-1] == "exec /bin/bash -lc first"
