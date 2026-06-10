"""``synapse-resume`` command line interface.

A single-command CLI over :mod:`synapse_resume.resume`: list recent agent
sessions, or resume one by id. With no args on a TTY it opens the interactive
picker; otherwise it prints the candidate list (or JSON with ``--json``).
"""

from __future__ import annotations

import argparse
import json
import sys

from .resume import (
    RESUME_AGENT_CHOICES,
    discover_resume_candidates,
    execute_resume_candidate,
    format_resume_candidates,
    pick_resume_candidate_interactive,
    resolve_resume_candidate,
)


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _print_json(payload: object) -> None:
    json.dump(payload, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="synapse-resume",
        description="Discover and resume recent agent sessions (Codex / Claude / Gemini / Devin).",
    )
    parser.add_argument("session_id", nargs="?", help="Resume the session matching this id/prefix.")
    parser.add_argument("--agent", choices=RESUME_AGENT_CHOICES, default="all")
    parser.add_argument("--limit", type=_positive_int, default=10)
    parser.add_argument("--cwd", default="", help="Filter to sessions started in this directory.")
    parser.add_argument(
        "--all", action="store_true", help="Do not filter candidates to the current cwd."
    )
    parser.add_argument("--json", action="store_true", help="Emit the discovery report as JSON.")
    return parser


def run(args: argparse.Namespace) -> int:
    interactive = (
        not args.session_id and not args.json and sys.stdin.isatty() and sys.stdout.isatty()
    )
    if interactive:
        discovery_limit = max(args.limit, 100000)
        discovery_include_all = True
    else:
        discovery_limit = max(args.limit, 50) if args.session_id else args.limit
        discovery_include_all = bool(args.all)

    report = discover_resume_candidates(
        agent=args.agent,
        cwd=args.cwd or None,
        include_all_cwd=discovery_include_all,
        limit=discovery_limit,
    )

    if args.json:
        _print_json(report.to_dict())
        return 0

    if args.session_id:
        candidate = resolve_resume_candidate(report.candidates, args.session_id)
        if candidate is None:
            print(f"resume candidate not found: {args.session_id}", file=sys.stderr)
            return 1
        return execute_resume_candidate(candidate)

    if not report.candidates or not interactive:
        print(format_resume_candidates(report))
        return 0

    candidate = pick_resume_candidate_interactive(
        report.candidates,
        current_cwd=args.cwd or None,
        start_filter="all" if args.all else "cwd",
    )
    if candidate is None:
        return 0
    return execute_resume_candidate(candidate)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
