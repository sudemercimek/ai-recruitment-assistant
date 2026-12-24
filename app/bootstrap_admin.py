"""Create the first Admin interactively without placing a password in shell history."""
import getpass
import os
import sys

from app.auth import bootstrap_admin
from app.database import DatabaseUnavailableError


def from_environment() -> int:
    """Used at container start, for hosts without an interactive shell."""
    username = os.getenv("ADMIN_USERNAME", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not username or not password:
        return 0
    try:
        bootstrap_admin(username, password)
    except ValueError as error:
        print(f"Admin was not created: {error}", file=sys.stderr)
        # An existing Admin is normal on restart; bad input is not fatal either.
        return 0
    print("The initial Admin account was created.")
    return 0


def main() -> int:
    if "--from-env" in sys.argv:
        return from_environment()
    username = input("Admin username: ")
    password = getpass.getpass("Admin password: ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    try:
        bootstrap_admin(username, password)
    except (ValueError, RuntimeError, DatabaseUnavailableError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print("The initial Admin account was created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
