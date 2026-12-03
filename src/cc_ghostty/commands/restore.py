import argparse
import shlex
import sys
from pathlib import Path

from cc_ghostty import ghostty, layout, restore, runs
from cc_ghostty.commands import _selection


def _record_for(candidate: restore.Candidate) -> runs.RunRecord:
    """The tab's record: the one cc-ghostty opened it with, else a new one, so the
    restored tab is remembered and under control too."""
    record = runs.get(candidate.run_id) if candidate.run_id else None
    if record is None:
        record = runs.create(
            "claude",
            candidate.cwd,
            "",
            name=candidate.title or candidate.session_id[:8],
            session_id=candidate.session_id,
            config_dir=candidate.config_dir,
        )
    if record.kind == "claude":
        record.command = restore.resume_claude_command(candidate)
        record.save()
    return record


def _print_line(candidate: restore.Candidate) -> str:
    record = runs.get(candidate.run_id) if candidate.run_id else None
    if record is not None and record.kind == "command":
        return f"cd {shlex.quote(record.cwd)} && {record.command}"
    return restore.resume_command(candidate)


def run(args: argparse.Namespace) -> int:
    candidates = []
    for c in _selection.candidates(args):
        if Path(c.cwd).is_dir():
            candidates.append(c)
        else:
            print(f"skipped {c.session_id}: {c.cwd} no longer exists", file=sys.stderr)
    if not candidates:
        print("No interrupted session to restore.")
        return 0
    if (summaries := _selection.summaries(args, candidates)) is not None:
        for c in candidates:
            print(f"{c.title or c.session_id}  {c.cwd}", file=sys.stderr)
            for line in _selection.summary_lines(summaries[c.session_id]):
                print(f"    {line}", file=sys.stderr)

    # Their windows and tab order, as the last snapshots before the crash had them.
    windows = layout.arrange(candidates, lambda c: c.session_id)
    terminal = ghostty.backend()
    target = args.target
    if target != "print" and not terminal.available():
        print("Ghostty cannot be driven here: printing the commands.", file=sys.stderr)
        target = "print"

    if target == "print" or args.dry_run:
        print("\n".join(_print_line(c) for c in layout.flatten(windows)))
        return 0
    commands = [[runs.tab_command(_record_for(c)) for c in w] for w in windows]
    if target == "current-window":
        terminal.open_tabs(layout.flatten(commands), target)
    else:
        for window in commands:
            terminal.open_tabs(window, target)
    count = sum(len(w) for w in commands)
    print(f"Restoring {count} tab(s) in {len(commands)} Ghostty window(s).")
    return 0
