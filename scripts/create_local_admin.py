"""Provision a local LokSetu administrator from a trusted operator shell."""

import argparse
import sys
from getpass import getpass
from pathlib import Path

from dotenv import load_dotenv
from fastapi import HTTPException
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.accounts import Accounts, Credentials
from app.db.sqlite import LokSetuStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Use an interactive console to enter the password without echo.")
    load_dotenv(ROOT / ".env", override=False)
    password = getpass("New administrator password: ")
    if password != getpass("Confirm the password: "):
        parser.error("Passwords did not match.")
    try:
        account = Accounts(LokSetuStore()).register(Credentials(username=args.username, password=password), role="admin")
    except (ValidationError, HTTPException):
        parser.error("Use an available username and a password of 12 to 128 characters.")
    print(f"Created local administrator {account.username}.")


if __name__ == "__main__":
    main()
