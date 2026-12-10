"""Cogni AI command line: python -m app.cli <command>"""

import argparse
import json

from sqlalchemy import select

from . import config, db
from .briefing import build_briefing
from .ingest import fetch_rss, ingest_items
from .models import Tool, ToolUpdate, User


def cmd_seed() -> None:
    db.init_db(seed=True)
    print(f"Database ready at {config.database_url()} ({config.database_backend()}).")


def cmd_ingest(args) -> None:
    db.init_db(seed=True)
    if args.file:
        items = json.loads(open(args.file, encoding="utf-8").read())
    elif args.rss:
        items = fetch_rss(args.rss)
    else:
        raise SystemExit("Use --file news.json or --rss <url>")

    with db.session_scope() as session:
        reports = ingest_items(session, items)
    for report in reports:
        if report["status"] == "duplicate":
            print(f"skip  {report['url']}")
            continue
        print(
            f"{report['kind']:<9} conf {report['confidence']:<4} "
            f"[{report['category']}] {report['headline'][:60]}"
        )
        print(f"          {report['summary']}")


def cmd_brief(args) -> None:
    db.init_db(seed=True)
    with db.session_scope() as session:
        user = session.get(User, args.user_id)
        if user is None:
            raise SystemExit(f"No user with id {args.user_id}.")
        result = build_briefing(session, user)
    print(result["markdown"])


def cmd_stats() -> None:
    db.init_db(seed=True)
    with db.session_scope() as session:
        tools = len(session.scalars(select(Tool.id)).all())
        updates = len(session.scalars(select(ToolUpdate.id)).all())
    print(f"backend: {config.database_backend()}")
    print(f"llm: {config.llm_name()}")
    print(f"tools: {tools}")
    print(f"updates: {updates}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="cogni", description="Cogni AI news agent")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed", help="create tables and load starter data")

    ingest = sub.add_parser("ingest", help="classify and store news items")
    ingest.add_argument("--file")
    ingest.add_argument("--rss")

    brief = sub.add_parser("brief", help="print a briefing for one user")
    brief.add_argument("--user-id", type=int, default=1)

    sub.add_parser("stats", help="count rows in the database")

    args = parser.parse_args()
    if args.command == "seed":
        cmd_seed()
    elif args.command == "ingest":
        cmd_ingest(args)
    elif args.command == "brief":
        cmd_brief(args)
    elif args.command == "stats":
        cmd_stats()


if __name__ == "__main__":
    main()
