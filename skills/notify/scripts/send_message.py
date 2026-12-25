#!/usr/bin/env python3
"""Send Kenji a message: replyable Telegram through the local Farplane gateway, or WhatsApp through the
home-box relay (skills/notify/scripts/whatsapp-relay), which only ever messages Kenji's main account."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_FARPLANE_UI_ROOT = Path("/Users/kenjipcx/Zanarkand Technologies/projects/Farplane-UI-v2")


def read_message(args: argparse.Namespace) -> str:
    if args.text and args.file:
        raise SystemExit("Use only one of --text or --file")
    if args.text:
        return args.text
    if args.file:
        return Path(args.file).read_text(encoding="utf-8")
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise SystemExit("Provide --text, --file, or stdin")


def send(token: str, chat_id: str, text: str, parse_mode: str, disable_preview: bool) -> int | None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true" if disable_preview else "false",
    }
    if parse_mode != "none":
        payload["parse_mode"] = parse_mode
    data = urllib.parse.urlencode(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    with urllib.request.urlopen(request, timeout=20) as response:
        body = response.read().decode("utf-8", errors="replace")
        if response.status >= 300:
            raise RuntimeError(f"Telegram HTTP {response.status}: {body}")
    try:
        return json.loads(body)["result"]["message_id"]
    except (ValueError, KeyError, TypeError):
        return None


def keychain_token() -> str | None:
    try:
        result = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-a",
                os.environ.get("USER", ""),
                "-s",
                "codex-telegram-bot-token",
                "-w",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    token = result.stdout.strip()
    return token or None


def gateway_send(args: argparse.Namespace, message: str) -> int:
    thread_id = (args.thread_id or args.session_id or os.environ.get("CODEX_THREAD_ID") or "").strip()
    if not thread_id:
        print(
            "Telegram route target missing: provide --thread-id/--session-id or set CODEX_THREAD_ID.",
            file=sys.stderr,
        )
        return 2

    ui_root = Path(args.farplane_ui_root).expanduser()
    command = [
        "npm",
        "run",
        "shell",
        "--",
        "gateway",
        "telegram",
        "send",
        "--thread-id",
        thread_id,
        "--parse-mode",
        args.parse_mode,
    ]
    if args.photo:
        command.extend(["--photo", str(Path(args.photo).expanduser().resolve()), "--text", message])
    else:
        command.extend(["--text", message])
    if args.session_id:
        command.extend(["--session-id", args.session_id])
    if args.title:
        command.extend(["--title", args.title])
    result = subprocess.run(command, cwd=ui_root, check=False)
    return result.returncode


def whatsapp_send(args: argparse.Namespace, message: str) -> int:
    """Hand the message to the relay on the home box over ssh; text goes on stdin, never into a command line."""
    host = args.whatsapp_host
    relay = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, "~/.local/bin/wa-relay", "send"]
    if args.photo:
        photo = Path(args.photo).expanduser().resolve()
        remote = f"/tmp/wa-relay-{os.getpid()}{photo.suffix.lower()}"
        copied = subprocess.run(["scp", "-q", "-o", "BatchMode=yes", str(photo), f"{host}:{remote}"], check=False)
        if copied.returncode != 0:
            print(f"WhatsApp not sent: could not copy the photo to {host}", file=sys.stderr)
            return copied.returncode
        relay += ["--image", remote]
    result = subprocess.run(relay, input=message, text=True, capture_output=True, check=False)
    if args.photo:
        subprocess.run(["ssh", "-o", "BatchMode=yes", host, "rm", "-f", remote], check=False)
    if result.returncode != 0:
        print(f"WhatsApp not sent: {result.stderr.strip() or result.stdout.strip()}", file=sys.stderr)
        return result.returncode or 1
    print(f"WhatsApp message sent via {host}: {result.stdout.strip()}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", default="telegram", choices=["telegram", "whatsapp"])
    parser.add_argument(
        "--whatsapp-host",
        default=os.environ.get("FARPLANE_WHATSAPP_HOST", "kenji-jetson"),
        help="ssh host running the WhatsApp relay",
    )
    parser.add_argument("--text")
    parser.add_argument("--file")
    parser.add_argument("--photo", help="PNG or JPEG to send through Telegram sendPhoto")
    parser.add_argument("--parse-mode", default="none", choices=["none", "Markdown", "MarkdownV2", "HTML"])
    parser.add_argument("--disable-preview", action="store_true", default=True)
    parser.add_argument("--thread-id", help="Codex thread id to route Telegram replies to")
    parser.add_argument("--session-id", help="Codex session/thread id to route Telegram replies to")
    parser.add_argument("--title", help="Short title for the gateway route row")
    parser.add_argument("--farplane-ui-root", default=str(DEFAULT_FARPLANE_UI_ROOT))
    parser.add_argument(
        "--raw-telegram",
        action="store_true",
        help="Bypass reply routing and send directly through Telegram. Use only for non-replyable notifications.",
    )
    args = parser.parse_args()

    if args.raw_telegram and args.photo:
        parser.error("--photo requires the reply-routed gateway; remove --raw-telegram")

    message = read_message(args)
    if not message.strip():
        print("Refusing to send an empty message.", file=sys.stderr)
        return 2

    if args.channel == "whatsapp":
        return whatsapp_send(args, message.strip())

    if not args.raw_telegram:
        return gateway_send(args, message.strip())

    token = os.environ.get("TELEGRAM_BOT_TOKEN") or keychain_token()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print(
            "Telegram not configured: TELEGRAM_CHAT_ID is required and TELEGRAM_BOT_TOKEN must be in env or macOS Keychain item codex-telegram-bot-token.",
            file=sys.stderr,
        )
        return 2

    message_id = send(token, chat_id, message, args.parse_mode, args.disable_preview)
    print(f"Telegram message sent without reply routing (message_id={message_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
