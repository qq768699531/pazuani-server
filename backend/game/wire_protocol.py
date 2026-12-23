"""原版客户端传输编解码；业务接口和密钥来源尚未全部确认。"""

import base64
import binascii
import hashlib
import hmac
import json
from urllib.parse import parse_qsl


def transform(data, key):
    if not key:
        raise ValueError("cipher key is required")
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) % 256
        state[i], state[j] = state[j], state[i]
    output = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        output.append(byte ^ state[(state[i] + state[j]) % 256])
    return bytes(output)


def sign(text, key):
    if not key:
        raise ValueError("signature key is required")
    return base64.b64encode(hmac.new(key, text.encode("utf-8"), hashlib.sha1).digest()).decode("ascii")


def decode_request(data, signature, cipher_key, signature_key):
    try:
        plaintext = transform(base64.b64decode(data, validate=True), cipher_key).decode("utf-8")
    except (binascii.Error, UnicodeError) as error:
        raise ValueError("invalid encrypted request") from error
    expected = sign(plaintext, signature_key)
    if not isinstance(signature, str) or not signature.isascii() or not hmac.compare_digest(signature, expected):
        raise ValueError("invalid request signature")
    return plaintext


def _stamina_fields(pairs):
    # NetworkManager.RequestUseStamina writes the session's string user_id
    # followed by the same user_id parsed as Int32 by GamePuzzle.Update.
    data = {}
    for key, value in pairs:
        if key == "user_id" and key in data and isinstance(data[key], str) and type(value) is int:
            key = "help_user_id"
        if key in data:
            raise ValueError("duplicate stamina field")
        data[key] = value
    return data


def decode_signed_form(body, cipher_key, signature_key, *, stamina=False):
    try:
        fields = parse_qsl(
            body.decode("utf-8"), keep_blank_values=True, strict_parsing=True,
            encoding="utf-8", errors="strict", max_num_fields=2,
        )
        if len(fields) != 2 or {name for name, _ in fields} != {"data", "signature"}:
            raise ValueError("invalid request form")
        form = dict(fields)
        plaintext = decode_request(form["data"], form["signature"], cipher_key, signature_key)
        payload = json.loads(plaintext, object_pairs_hook=_stamina_fields if stamina else None)
        if not isinstance(payload, dict):
            raise ValueError("invalid request data")
        return payload
    except (UnicodeError, RecursionError) as error:
        raise ValueError("invalid request form") from error


def encode_response(header, body, cipher_key, signature_key):
    if "\n" in header:
        raise ValueError("response header must be a single line")
    payload = header + "\n" + body
    plaintext = sign(payload, signature_key) + "\n" + payload
    return base64.b64encode(transform(plaintext.encode("utf-8"), cipher_key)).decode("ascii")
