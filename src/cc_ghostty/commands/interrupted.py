from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from cc_ghostty.commands import _selection


def run(args: argparse.Namespace) -> int:
    candidates = _selection.candidates(args)
    summaries = _selection.summaries(args, candidates)
    if args.json:
        payload = [
            {
                **vars(c),
                "account": c.account,
                **(
                    {"summary": asdict(summaries[c.session_id])}
                    if summaries is not None
                    else {}
                ),
            }
            for c in candidates
        ]
        print(json.dumps(payload, indent=2))
        return 0
    if not candidates:
        print("No interrupted session found.")
        return 0
    for c in candidates:
        print(
            f"{_selection.format_time(c.interrupted_at)}  {c.session_id}  "
            f"{c.account or '?'}  {c.title or '-'}  {c.cwd}"
        )
        if summaries is not None:
            for line in _selection.summary_lines(summaries[c.session_id]):
                print(f"    {line}")
    return 0
