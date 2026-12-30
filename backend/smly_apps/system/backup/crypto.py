"""Encrypts a backup as it is written, so a plain copy never reaches the disk.

A file is a header (magic and a random salt) followed by chunks, each sealed with AES-256-GCM under
a key made for that file. The chunk number and a last-chunk mark are part of the nonce, so a file
that was changed, cut short, reordered or added to does not open.
"""
import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b"SMLYBK1\n"
SALT_BYTES = 32
CHUNK = 1024 * 1024
TAG_BYTES = 16


class BackupKeyError(Exception):
    pass


class BrokenBackup(Exception):
    pass


def read_key(text: str) -> bytes:
    try:
        key = base64.urlsafe_b64decode(text)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise BackupKeyError("BACKUP_KEY must be 32 random bytes in URL-safe base64")
    return key


def _cipher(key: bytes, salt: bytes) -> AESGCM:
    return AESGCM(HKDF(algorithm=SHA256(), length=32, salt=salt, info=b"smly-backup").derive(key))


def _nonce(number: int, last: bool) -> bytes:
    return number.to_bytes(11, "big") + bytes([last])


class EncryptingWriter:
    """Call `write` any number of times, then `finish`. A file without `finish` does not open."""

    def __init__(self, target, key: bytes) -> None:
        salt = os.urandom(SALT_BYTES)
        self._target, self._cipher = target, _cipher(key, salt)
        self._held, self._number = bytearray(), 0
        target.write(MAGIC + salt)

    def write(self, data: bytes) -> int:
        self._held += data
        while len(self._held) > CHUNK:
            self._seal(bytes(self._held[:CHUNK]), last=False)
            del self._held[:CHUNK]
        return len(data)

    def finish(self) -> None:
        self._seal(bytes(self._held), last=True)
        self._held.clear()

    def _seal(self, plain: bytes, last: bool) -> None:
        sealed = self._cipher.encrypt(_nonce(self._number, last), plain, None)
        self._target.write(len(sealed).to_bytes(4, "big") + sealed)
        self._number += 1


def decrypted(source, keys: list):
    """Yields the plain chunks. Raises `BrokenBackup` if any part is wrong or missing."""
    header = source.read(len(MAGIC) + SALT_BYTES)
    if len(header) != len(MAGIC) + SALT_BYTES or not header.startswith(MAGIC):
        raise BrokenBackup("This is not a backup file")
    ciphers = [_cipher(key, header[len(MAGIC):]) for key in keys]
    number = 0
    while True:
        length = int.from_bytes(source.read(4), "big")
        if not TAG_BYTES <= length <= CHUNK + TAG_BYTES:
            raise BrokenBackup("The file is cut short or damaged")
        sealed = source.read(length)
        cipher, plain, last = _open(ciphers, number, sealed)
        ciphers = [cipher]
        yield plain
        if last:
            if source.read(1):
                raise BrokenBackup("Something was added after the end")
            return
        number += 1


def _open(ciphers: list, number: int, sealed: bytes) -> tuple:
    for cipher in ciphers:
        for last in (False, True):
            try:
                return cipher, cipher.decrypt(_nonce(number, last), sealed, None), last
            except InvalidTag:
                continue
    raise BrokenBackup("The file is damaged, or the key is not the one it was made with")
