"""Ed25519 release signing. Each release maintainer keeps their own key file outside any repository.

Keys are unencrypted by default (decided: no passphrase, so releasing needs no typing); the file is the secret,
so keep it in your user profile and back it up. Pass --passphrase to encrypt it instead."""
import argparse
import base64
import getpass
import hashlib
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def public_record(key):
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return dict(key_id=hashlib.sha256(raw).hexdigest()[:16], public_key=base64.b64encode(raw).decode("ascii"))


def inside_git_checkout(path):
    return any((parent / ".git").exists() for parent in path.resolve().parents)


def generate(path, passphrase=False):
    if inside_git_checkout(path):
        raise SystemExit("Refusing to write a private key inside a Git checkout; choose a folder outside any repository")
    public = path.with_suffix(".pub")
    if public.exists() or path == public:
        raise SystemExit("Choose an unused key name and .pub path")
    encryption = serialization.NoEncryption()
    if passphrase:
        password = getpass.getpass("New signing passphrase: ")
        if not password or password != getpass.getpass("Repeat signing passphrase: "):
            raise SystemExit("A matching nonempty passphrase is required")
        encryption = serialization.BestAvailableEncryption(password.encode())
    key = Ed25519PrivateKey.generate()
    data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as output:
        output.write(data)
    record = json.dumps(public_record(key))
    with public.open("x", encoding="ascii") as output:
        print(record, file=output)
    print(record)


def sign(path, message):
    pem = path.read_bytes()
    encrypted = pem.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----")
    if not encrypted and not pem.startswith(b"-----BEGIN PRIVATE KEY-----"):
        raise SystemExit("Expected a PKCS8 PEM private key")
    try:
        password = getpass.getpass("Signing passphrase: ").encode() if encrypted else None
        key = serialization.load_pem_private_key(pem, password)
    except (TypeError, ValueError):
        raise SystemExit("Cannot unlock signing key") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("Expected an Ed25519 private key")
    return dict(key_id=public_record(key)["key_id"], signature=base64.b64encode(key.sign(message)).decode("ascii"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["generate"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--passphrase", action="store_true", help="encrypt the key file with a passphrase")
    args = parser.parse_args()
    generate(args.path, passphrase=args.passphrase)
