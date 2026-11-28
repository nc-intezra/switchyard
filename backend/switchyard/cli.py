"""Admin commands: python -m switchyard.cli <command>"""

import argparse
import sys

from sqlalchemy import select

from switchyard.core.config import get_settings
from switchyard.core.db import Database
from switchyard.core.secrets import SecretBox, SecretsUnavailable, generate_key
from switchyard.models import Credential


def rotate_credentials() -> int:
    """Re-encrypt every stored credential with the first key in SWITCHYARD_CREDENTIAL_KEY."""
    settings = get_settings()
    key = settings.credential_key.get_secret_value() if settings.credential_key else None
    box = SecretBox(key)
    db = Database(settings.database_url)
    with db.sessionmaker() as session:
        creds = session.scalars(select(Credential)).all()
        try:
            for cred in creds:
                cred.password_encrypted = box.rotate(cred.password_encrypted)
                if cred.enable_secret_encrypted is not None:
                    cred.enable_secret_encrypted = box.rotate(cred.enable_secret_encrypted)
        except SecretsUnavailable as exc:
            session.rollback()
            print(f"error: {exc} (credential {cred.name!r}); nothing was changed", file=sys.stderr)
            return 1
        session.commit()
    print(f"Re-encrypted {len(creds)} credential(s) with the newest key.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m switchyard.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate-key", help="print a new credential encryption key")
    sub.add_parser("rotate-credentials", help="re-encrypt credentials with the newest key")
    args = parser.parse_args(argv)
    if args.command == "generate-key":
        print(generate_key())
        return 0
    return rotate_credentials()


if __name__ == "__main__":
    sys.exit(main())
