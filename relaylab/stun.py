"""Small IPv4 STUN/TURN UDP subset: RFC 8489 and RFC 8656."""
import hashlib
import hmac
import secrets
import socket
import struct
import zlib

COOKIE = 0x2112A442
BINDING, ALLOCATE, REFRESH, SEND, DATA, PERMISSION = 1, 3, 4, 6, 7, 8
REQUEST, INDICATION, SUCCESS, ERROR = 0, 1, 2, 3
USERNAME, INTEGRITY, ERROR_CODE = 0x6, 0x8, 0x9
LIFETIME, PEER, DATA_ATTR, REALM, NONCE = 0xD, 0x12, 0x13, 0x14, 0x15
RELAY, TRANSPORT, MAPPED, FINGERPRINT = 0x16, 0x19, 0x20, 0x8028
KNOWN = {1, USERNAME, INTEGRITY, ERROR_CODE, 0xA, LIFETIME, PEER,
         DATA_ATTR, REALM, NONCE, RELAY, TRANSPORT, MAPPED}


def message_type(method, cls):
    return ((method & 15) | ((method & 0x70) << 1) |
            ((method & 0xF80) << 2) | ((cls & 1) << 4) | ((cls & 2) << 7))


def header(method, cls, size, tid):
    return struct.pack('!HHI12s', message_type(method, cls), size, COOKIE, tid)


def encode(method, cls=REQUEST, attrs=(), key=None, tid=None):
    tid = tid or secrets.token_bytes(12)
    body = b''
    for kind, value in attrs:
        body += struct.pack('!HH', kind, len(value)) + value + b'\0' * (-len(value) % 4)
    if key is not None:
        signed = header(method, cls, len(body) + 24, tid) + body
        body += struct.pack('!HH', INTEGRITY, 20) + hmac.digest(key, signed, 'sha1')
    return header(method, cls, len(body), tid) + body


def parse(raw, key=None, require_integrity=False):
    if len(raw) < 20:
        raise ValueError('short STUN header')
    kind, length, cookie, tid = struct.unpack('!HHI12s', raw[:20])
    if kind & 0xC000 or cookie != COOKIE or length % 4 or len(raw) != 20 + length:
        raise ValueError('invalid STUN header/length')
    method = (kind & 15) | ((kind >> 1) & 0x70) | ((kind >> 2) & 0xF80)
    cls = ((kind >> 4) & 1) | ((kind >> 7) & 2)
    attrs, pos, integrity_seen = {}, 20, False
    while pos < len(raw):
        if pos + 4 > len(raw):
            raise ValueError('short TLV')
        attr, size = struct.unpack('!HH', raw[pos:pos + 4])
        end = pos + 4 + size
        padded = end + (-size % 4)
        if padded > len(raw) or attr in attrs:
            raise ValueError('truncated/duplicate attribute')
        if integrity_seen and attr != FINGERPRINT:
            raise ValueError('attribute after integrity')
        value = raw[pos + 4:end]
        if attr == INTEGRITY:
            if size != 20:
                raise ValueError('invalid integrity length')
            if key is not None:
                signed = raw[:2] + struct.pack('!H', end - 20) + raw[4:pos]
                if not hmac.compare_digest(value, hmac.digest(key, signed, 'sha1')):
                    raise ValueError('bad integrity')
            integrity_seen = True
        elif attr == FINGERPRINT:
            if size != 4 or padded != len(raw):
                raise ValueError('invalid fingerprint')
            if struct.unpack('!I', value)[0] != (zlib.crc32(raw[:pos]) ^ 0x5354554E):
                raise ValueError('bad fingerprint')
        elif attr < 0x8000 and attr not in KNOWN:
            raise ValueError('unknown required attribute')
        attrs[attr] = value
        pos = padded
    if require_integrity and not integrity_seen:
        raise ValueError('missing integrity')
    return method, cls, tid, attrs


def xor_address(address):
    ip, port = address
    number = int.from_bytes(socket.inet_aton(ip), 'big') ^ COOKIE
    return struct.pack('!BBHI', 0, 1, port ^ (COOKIE >> 16), number)


def read_address(value):
    if len(value) != 8 or value[:2] != b'\0\1':
        raise ValueError('only XOR IPv4 is supported')
    _, _, port, number = struct.unpack('!BBHI', value)
    return socket.inet_ntoa(struct.pack('!I', number ^ COOKIE)), port ^ (COOKIE >> 16)


def number(value):
    if len(value) != 4:
        raise ValueError('invalid uint32')
    return struct.unpack('!I', value)[0]


def uint(value):
    return struct.pack('!I', value)


def error_code(attrs):
    value = attrs.get(ERROR_CODE, b'')
    if len(value) < 4 or value[2] not in range(3, 7) or value[3] > 99:
        raise ValueError('invalid ERROR-CODE')
    return value[2] * 100 + value[3]


def credential_key(username, realm, password):
    # Local ASCII long-term HMAC-SHA1 profile. No password is written to reports.
    return hashlib.md5(username.encode() + b':' + realm + b':' + password.encode()).digest()
