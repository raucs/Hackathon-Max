"""Честная очередь: чистые правила без базы и сети.

1. При создании приёма сервер загадывает секрет и сразу показывает его отпечаток (SHA-256).
2. Студенты записываются. Время записи ни на что не влияет.
3. Запись закрывается. Только теперь кто-нибудь вслух называет любое число.
4. Место = SHA-256(секрет | число | номер записи) по возрастанию. Кого не приняли в прошлый раз, идут первыми.
5. Секрет раскрывается, и порядок пересчитывает любой: сервер не мог подогнать секрет под число,
   а назвавший число не знал секрета.
"""
import hashlib
import secrets

OVERTIME = 3600  # на столько приём может затянуться, потом закрываем его сами


def new_secret() -> tuple[str, str]:
    secret = secrets.token_hex(16)
    return secret, commitment(secret)


def commitment(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def rank(secret: str, number: str, ticket: str) -> str:
    return hashlib.sha256(f"{secret}|{number}|{ticket}".encode()).hexdigest()


def draw(entries: list[dict], secret: str, number: str) -> list[dict]:
    """entries: ticket и prio (1, если в прошлый раз не успели принять)."""
    return sorted(entries, key=lambda e: (-e["prio"], rank(secret, number, e["ticket"])))
