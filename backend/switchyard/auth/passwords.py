from pwdlib import PasswordHash

_hasher = PasswordHash.recommended()  # argon2id

# Verified against when a username doesn't exist, so a failed login takes the
# same time whether or not the account exists.
_DUMMY_HASH = _hasher.hash("switchyard-timing-equaliser")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash is None:
        _hasher.verify(password, _DUMMY_HASH)
        return False
    return _hasher.verify(password, password_hash)
