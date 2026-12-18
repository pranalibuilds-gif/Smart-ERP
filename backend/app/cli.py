import argparse
import json

from app.core.database import SessionLocal
from app.services.outbox_service import process_pending_emails


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    send_emails = commands.add_parser("send-emails")
    send_emails.add_argument("--limit", type=int, default=20)
    arguments = parser.parse_args()

    if arguments.command == "send-emails":
        if arguments.limit < 1:
            parser.error("--limit must be at least 1")
        with SessionLocal() as db:
            result = process_pending_emails(db, limit=arguments.limit)
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
