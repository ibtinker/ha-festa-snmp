"""Minimal SNMPv2c client that reads the Wi-Fi client table of a Festa AP.

Standard library only, and independent of Home Assistant.
"""

from __future__ import annotations

import logging
import random
import re
import socket

_LOGGER = logging.getLogger(__name__)

SNMP_PORT = 161
TIMEOUT = 2.0
ATTEMPTS = 3
MAX_REPETITIONS = 20  # keeps each reply inside a single network packet
MAX_REQUESTS = 50  # safety stop, far above any real client count

# TP-Link private MIB: one row per connected Wi-Fi client, value is the MAC.
CLIENT_MAC_OID = (1, 3, 6, 1, 4, 1, 11863, 10, 1, 1, 2, 1, 2)

_MAC_RE = re.compile(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}")

# The AP may wrap the text, for example with quotes or a trailing NUL byte.
_REPLY_MAC_RE = re.compile(r"[0-9A-Fa-f]{2}(?:[-:][0-9A-Fa-f]{2}){5}")

_INTEGER = 0x02
_OCTET_STRING = 0x04
_NULL = 0x05
_OID = 0x06
_SEQUENCE = 0x30
_RESPONSE = 0xA2
_GET_BULK = 0xA5
_END_OF_MIB_VIEW = 0x82


class FestaSnmpError(Exception):
    """The AP did not answer, or answered with something unusable."""


def normalize_mac(value: str) -> str | None:
    """Return a MAC as AA:BB:CC:DD:EE:FF, or None if it is not a MAC."""
    mac = value.strip().upper().replace("-", ":")
    return mac if _MAC_RE.fullmatch(mac) else None


def _tlv(tag: int, body: bytes) -> bytes:
    size = len(body)
    if size < 0x80:
        return bytes([tag, size]) + body
    raw = size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(raw)]) + raw + body


def _encode_int(value: int) -> bytes:
    return _tlv(_INTEGER, value.to_bytes(value.bit_length() // 8 + 1, "big"))


def _encode_oid(oid: tuple[int, ...]) -> bytes:
    body = bytearray([oid[0] * 40 + oid[1]])
    for part in oid[2:]:
        chunk = [part & 0x7F]
        while part := part >> 7:
            chunk.append(0x80 | (part & 0x7F))
        body.extend(reversed(chunk))
    return _tlv(_OID, bytes(body))


def _read_tlv(data: bytes, pos: int) -> tuple[int, bytes, int]:
    """Return (tag, body, position after this element)."""
    tag, size = data[pos], data[pos + 1]
    pos += 2
    if size & 0x80:
        count = size & 0x7F
        size = int.from_bytes(data[pos : pos + count], "big")
        pos += count
    end = pos + size
    if end > len(data):
        raise ValueError("truncated SNMP reply")
    return tag, data[pos:end], end


def _decode_oid(body: bytes) -> tuple[int, ...]:
    oid = list(divmod(body[0], 40))
    value = 0
    for byte in body[1:]:
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            oid.append(value)
            value = 0
    return tuple(oid)


def _build_request(community: str, request_id: int, oid: tuple[int, ...]) -> bytes:
    varbind = _tlv(_SEQUENCE, _encode_oid(oid) + _tlv(_NULL, b""))
    pdu = _tlv(
        _GET_BULK,
        _encode_int(request_id)
        + _encode_int(0)
        + _encode_int(MAX_REPETITIONS)
        + _tlv(_SEQUENCE, varbind),
    )
    message = _encode_int(1) + _tlv(_OCTET_STRING, community.encode()) + pdu
    return _tlv(_SEQUENCE, message)


def _parse_response(
    data: bytes,
) -> tuple[int, int, list[tuple[tuple[int, ...], int, bytes]]]:
    """Return (request id, error status, [(oid, value tag, value)])."""
    _, message, _ = _read_tlv(data, 0)
    _, _, pos = _read_tlv(message, 0)  # version
    _, _, pos = _read_tlv(message, pos)  # community
    tag, pdu, _ = _read_tlv(message, pos)
    if tag != _RESPONSE:
        raise ValueError("not an SNMP response")
    _, request_id, pos = _read_tlv(pdu, 0)
    _, status, pos = _read_tlv(pdu, pos)
    _, _, pos = _read_tlv(pdu, pos)  # error index
    _, varbinds, _ = _read_tlv(pdu, pos)

    rows = []
    pos = 0
    while pos < len(varbinds):
        _, varbind, pos = _read_tlv(varbinds, pos)
        _, oid, value_pos = _read_tlv(varbind, 0)
        value_tag, value, _ = _read_tlv(varbind, value_pos)
        rows.append((_decode_oid(oid), value_tag, value))
    return int.from_bytes(request_id, "big"), int.from_bytes(status, "big"), rows


def _query(
    sock: socket.socket, community: str, oid: tuple[int, ...]
) -> list[tuple[tuple[int, ...], int, bytes]]:
    """Send one GetBulk request. UDP can drop packets, so try a few times."""
    last_error: Exception | None = None
    for _ in range(ATTEMPTS):
        request_id = random.randint(1, 0x7FFFFFFF)
        try:
            sock.send(_build_request(community, request_id, oid))
            while True:
                reply_id, status, rows = _parse_response(sock.recv(65535))
                if reply_id == request_id:
                    break  # anything else is a late reply to an earlier try
        except (OSError, ValueError, IndexError) as err:
            last_error = err
            continue
        if status:
            raise FestaSnmpError(f"AP returned SNMP error {status}")
        return rows
    raise FestaSnmpError(f"no usable SNMP reply: {last_error}") from last_error


def fetch_client_macs(host: str, community: str) -> set[str]:
    """Return the MACs of every Wi-Fi client connected to the AP (blocking)."""
    macs: set[str] = set()
    depth = len(CLIENT_MAC_OID)
    oid = CLIENT_MAC_OID
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(TIMEOUT)
            sock.connect((host, SNMP_PORT))
            for _ in range(MAX_REQUESTS):
                rows = _query(sock, community, oid)
                _LOGGER.debug("Reply from %s after %s: %s", host, oid, rows)
                if not rows:
                    return macs
                for row_oid, tag, value in rows:
                    if (
                        tag == _END_OF_MIB_VIEW
                        or row_oid[:depth] != CLIENT_MAC_OID
                        or row_oid <= oid
                    ):
                        return macs
                    oid = row_oid
                    if match := _REPLY_MAC_RE.search(value.decode("latin-1")):
                        macs.add(match[0].upper().replace("-", ":"))
                    else:
                        _LOGGER.warning("Unexpected client value from AP: %r", value)
    except OSError as err:
        raise FestaSnmpError(f"cannot reach {host}: {err}") from err
    return macs
