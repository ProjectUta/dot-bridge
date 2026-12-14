"""RFC 8032 Ed25519. Python integer arithmetic is not constant-time."""
import hashlib
import secrets


# RFC 8032 sections 5.1 and 6. Extended Edwards
# coordinates (X:Y:Z:T) with x=X/Z, y=Y/Z, xy=T/Z avoid repeated inversions.
P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, -1, P) % P
IDENTITY = (0, 1, 1, 0)


def _add(a, b):
    x, y, z, t = a
    u, v, w, s = b
    left = (y - x) * (v - u) % P
    right = (y + x) * (v + u) % P
    twist = 2 * D * t * s % P
    scale = 2 * z * w % P
    e, f, g, h = right - left, scale - twist, scale + twist, right + left
    return e*f % P, g*h % P, f*g % P, e*h % P


def _multiply(n, point):
    result = IDENTITY
    while n:
        if n & 1:
            result = _add(result, point)
        point = _add(point, point)
        n >>= 1
    return result


def _equal(a, b):
    return (a[0]*b[2] - b[0]*a[2]) % P == 0 and (a[1]*b[2] - b[1]*a[2]) % P == 0


def _decode(raw):
    sign, y = divmod(int.from_bytes(raw, "little"), 2**255)
    if y >= P:
        raise ValueError("Noncanonical y")
    square = (y*y - 1) * pow(D*y*y + 1, -1, P) % P
    x = pow(square, (P + 3) // 8, P)
    if x*x % P != square:
        x = x * pow(2, (P - 1) // 4, P) % P
    if x*x % P != square or (not x and sign):
        raise ValueError("Invalid Edwards point")
    if x & 1 != sign:
        x = P - x
    return x, y, 1, x*y % P


BASE = _decode(bytes.fromhex("58" + "66"*31))


def ed25519_verify(public_key, message, signature):
    if len(public_key) != 32 or len(signature) != 64:
        return False
    try:
        a, r = _decode(public_key), _decode(signature[:32])
    except ValueError:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= L or _equal(a, IDENTITY) or not _equal(_multiply(L, a), IDENTITY):
        return False
    k = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % L
    # Strict equation, so R must also lie in the prime-order subgroup.
    return _equal(_multiply(s, BASE), _add(r, _multiply(k, a)))


def _encode(point):
    x, y, z, _ = point
    inv = pow(z, -1, P)
    return (y * inv % P | (x * inv % P & 1) << 255).to_bytes(32, "little")


def _expand(seed):
    if not isinstance(seed, bytes) or len(seed) != 32:
        raise ValueError("Expected a 32-byte Ed25519 seed")
    h = hashlib.sha512(seed).digest()
    scalar = (int.from_bytes(h[:32], "little") & (2**254 - 8)) | 2**254
    return scalar, h[32:]


def ed25519_public(seed):
    return _encode(_multiply(_expand(seed)[0], BASE))


def ed25519_keygen():
    seed = secrets.token_bytes(32)
    return seed, ed25519_public(seed)


def ed25519_sign(seed, message):
    scalar, prefix = _expand(seed)
    public = _encode(_multiply(scalar, BASE))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % L
    nonce = _encode(_multiply(r, BASE))
    k = int.from_bytes(hashlib.sha512(nonce + public + message).digest(), "little") % L
    return nonce + ((r + k * scalar) % L).to_bytes(32, "little")
