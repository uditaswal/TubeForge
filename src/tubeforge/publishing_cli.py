"""Publishing commands. Runs inside the app container; scripts/publish_cli.py calls it from the host."""
from __future__ import annotations

import argparse
from datetime import datetime
import getpass
import json
from pathlib import Path
import sys

import httpx

from tubeforge.core.config import load_settings
from tubeforge.db.session import create_database
from tubeforge.pipeline.publishing_control import build_control
from tubeforge.security.auth import AuthService


def _yes_no(value: str) -> bool:
    if value not in {"yes", "no"}:
        raise argparse.ArgumentTypeError("use yes or no")
    return value == "yes"


def _actor() -> str:
    """Who ran the command; the app container has no passwd entry for its user id."""
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "container"


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="publish_cli.py", description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str, *, post: bool = True) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text)
        if post:
            sub.add_argument("video", help="publish post id (from prepare or status)")
        sub.add_argument("--dry-run", action="store_true", help="send and change nothing; print what would happen")
        return sub

    playlist = command("playlist", "put an uploaded video into the channel's playlist")
    playlist.add_argument("--name", required=True)
    playlist.add_argument("--create", action="store_true", help="create it (unlisted) when no playlist matches")
    status = command("status", "posts, destinations and accounts", post=False)
    status.add_argument("video", nargs="?")
    defaults = command("defaults", "store made-for-kids and AI-disclosure values", post=False)
    defaults.add_argument("--made-for-kids", type=_yes_no)
    defaults.add_argument("--ai-disclosure", type=_yes_no)
    prepare = command("prepare", "create a local draft for one account", post=False)
    prepare.add_argument("--account", required=True)
    source = prepare.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="finished .mp4 inside the data folder")
    source.add_argument("--job", help="generation job with a final video")
    prepare.add_argument("--title")
    prepare.add_argument("--description-file", type=Path, required=True, help="description (YouTube) or caption (Instagram)")
    prepare.add_argument("--tags", default="", help="comma separated (YouTube)")
    prepare.add_argument("--hashtags", default="", help="space separated (Instagram)")
    prepare.add_argument("--thumbnail", type=Path)
    prepare.add_argument("--srt", type=Path)
    prepare.add_argument("--language", default="en")
    prepare.add_argument("--long", action="store_true", help="a normal video, not a Short")
    prepare.add_argument("--made-for-kids", type=_yes_no)
    prepare.add_argument("--ai-disclosure", type=_yes_no)
    command("upload-unlisted", "queue the unlisted YouTube upload (standing approval)")
    schedule = command("set-schedule", "propose a release time; approval is still needed")
    schedule.add_argument("--at", help="ISO time with offset, such as 2027-01-05T18:00+05:30; omit for 'on approval'")
    approve = command("approve", "OPERATOR ONLY: release this exact video")
    approve.add_argument("platform", choices=("youtube", "instagram"))
    command("cancel", "delete a draft, withdraw or cancel a schedule")
    command("extras", "send thumbnail and captions again after a failure")
    quiz = command("quizzes-entered", "tick that the quizzes are in YouTube Studio")
    quiz.add_argument("--no", action="store_true")
    return root


def run(args: argparse.Namespace, control, auth: AuthService) -> object:
    if args.command == "status":
        return {"posts": control.status(args.video), "accounts": control.accounts(), "defaults": control.defaults()}
    if args.command == "defaults":
        if args.made_for_kids is None and args.ai_disclosure is None:
            return control.defaults()
        current = control.defaults()
        kids = current["made_for_kids"] if args.made_for_kids is None else args.made_for_kids
        ai = current["contains_synthetic_media"] if args.ai_disclosure is None else args.ai_disclosure
        if args.dry_run:
            return {"dry_run": True, "made_for_kids": kids, "contains_synthetic_media": ai}
        return control.set_defaults(made_for_kids=kids, contains_synthetic_media=ai)
    if args.command == "prepare":
        return control.prepare(account_id=args.account, video=args.file, job_id=args.job, title=args.title,
            caption=args.description_file.read_text(encoding="utf-8").strip(),
            tags=[tag.strip() for tag in args.tags.split(",") if tag.strip()], hashtags=args.hashtags.split(),
            thumbnail=args.thumbnail, captions=args.srt, language=args.language, video_format="video" if args.long else "short",
            made_for_kids=args.made_for_kids, contains_synthetic_media=args.ai_disclosure, dry_run=args.dry_run)
    if args.command == "upload-unlisted":
        return control.upload_unlisted(args.video, actor=f"cli:{_actor()}", dry_run=args.dry_run)
    if args.command == "set-schedule":
        return control.set_schedule(args.video, datetime.fromisoformat(args.at) if args.at else None, dry_run=args.dry_run)
    if args.command == "approve":
        request = control.approval_request(args.video)
        if args.dry_run:
            return control.approve(args.video, args.platform, digest=request["digest"], operator="dry-run", dry_run=True)
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ValueError("approve needs a person at a terminal; it cannot be piped or scripted")
        print(json.dumps(request, indent=2, default=str))
        username = input("Dashboard username: ")
        if not auth.check_password(username, getpass.getpass("Dashboard password: ")):
            raise ValueError("wrong username or password; nothing was approved")
        if input("Type APPROVE to release exactly this: ") != "APPROVE":
            raise ValueError("not approved")
        return control.approve(args.video, args.platform, digest=request["digest"], operator=username.strip())
    if args.command == "cancel":
        return control.cancel(args.video, actor=f"cli:{_actor()}", dry_run=args.dry_run)
    if args.command == "playlist":
        return control.add_to_playlist(args.video, args.name, create=args.create, dry_run=args.dry_run)
    if args.command == "extras":
        return control.apply_extras(args.video, retry_failed=True, dry_run=args.dry_run)
    if args.dry_run:
        return {"dry_run": True, "quizzes_entered": not args.no}
    return control.quizzes_entered(args.video, not args.no)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    settings = load_settings(validate_providers=False)
    database = create_database(settings.database)
    try:
        print(json.dumps(run(args, build_control(settings, database), AuthService(database.session_factory)), indent=2, default=str))
        return 0
    except KeyError as error:
        print(f"error: unknown id {error}", file=sys.stderr)
    except (ValueError, OSError, RuntimeError, httpx.HTTPError) as error:
        print(f"error: {error}", file=sys.stderr)
    finally:
        database.dispose()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
