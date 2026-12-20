import hashlib


def hash_password(password: str, salt: str) -> str:
    return hashlib.sha256((salt + password).encode()).hexdigest()


def register(users: dict[str, tuple[str, str]], email: str, password: str, salt: str) -> None:
    users[email.lower()] = (salt, hash_password(password, salt))


def login(users: dict[str, tuple[str, str]], email: str, password: str) -> bool:
    record = users.get(email.lower())
    if record is None:
        return False
    salt, digest = record
    return hash_password(password, salt) == digest
