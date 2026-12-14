"""Загрузка личной конфигурации. Для основного кода секреты остаются данными."""

import base64
import hashlib
import hmac
import json
import re
from pathlib import Path

import pyaes


def digits(phone):
    value = re.sub(r"[\s()+-]", "", phone)
    if not re.fullmatch("[1-9][0-9]{7,14}", value):
        raise ValueError("Проверь номер в международном формате.")
    return value


def keys(phone, salt):
    raw = hashlib.scrypt(
        digits(phone).encode("ascii"),
        salt=salt,
        n=2**17,
        r=8,
        p=1,
        dklen=64,
        maxmem=256 * 1024 * 1024,
    )
    return raw[:32], raw[32:]


def crypt(buf, key, iv):
    cipher = pyaes.AESModeOfOperationCTR(
        key, counter=pyaes.Counter(initial_value=int.from_bytes(iv, "big"))
    )
    return cipher.encrypt(buf)


def unlock(phone, envelope, owner):
    raw = base64.b64decode(envelope.strip(), validate=True)
    if len(raw) < 70 or raw[:4] != b"DMG3":
        raise ValueError("Ошибка персонального пакета.")
    key, auth = keys(phone, raw[4:20])
    if not hmac.compare_digest(hmac.digest(auth, raw[:-32], "sha256"), raw[-32:]):
        raise ValueError("Не подошёл номер телефона или повреждён установщик.")
    data = json.loads(crypt(raw[36:-32], key, raw[20:36]))
    if data.pop("owner") != owner:
        raise ValueError("Неверная конфигурация владельца.")
    return data


def personal():
    return Path(__file__).with_name("personal.bin")
