"""PLAYER.DAT cipher used by Ultima Underworld II.

File layout:
    0x000        seed byte ("magic seed", always 0xAA ^ first letter of the name)
    0x001-0x37D  character data, encrypted in 80-byte blocks (last block is short)
    0x37E-EOF    inventory data, plaintext

Each block is processed with an 80-byte key table derived from the seed:

    P[0] = C[0] ^ MA[0]
    P[i] = C[i] ^ (P[i-1] + C[i-1] + MA[i])        (mod 256)

The chain restarts at every block. The formula is symmetric, so the same
routine encrypts and decrypts. Verified against the disassembly of Robin
Woehler's UW2EDIT 1.1 (1993) and against real save games.
"""

ENC_START = 0x001
ENC_END = 0x37E          # first plaintext byte
ENC_LEN = ENC_END - ENC_START
BLOCK = 0x50


def magic_array(seed: int) -> list[int]:
    ms = (seed + 7) & 0xFF
    ma = [0] * BLOCK
    for i in range(BLOCK):
        ms = (ms + 6) & 0xFF
        ma[i] = ms
    for i in range(16):
        ms = (ms + 7) & 0xFF
        ma[i * 5] = ms
    for i in range(4):
        ms = (ms + 0x29) & 0xFF
        ma[i * 12] = ms
    for i in range(11):
        ms = (ms + 0x49) & 0xFF
        ma[i * 7] = ms
    return ma


def _crypt(src: bytes, seed: int, decrypting: bool) -> bytes:
    ma = magic_array(seed)
    out = bytearray(len(src))
    for start in range(0, len(src), BLOCK):
        end = min(start + BLOCK, len(src))
        out[start] = src[start] ^ ma[0]
        for i in range(start + 1, end):
            if decrypting:
                cipher_prev, plain_prev = src[i - 1], out[i - 1]
            else:
                plain_prev, cipher_prev = src[i - 1], out[i - 1]
            out[i] = src[i] ^ ((plain_prev + cipher_prev + ma[i - start]) & 0xFF)
    return bytes(out)


def decrypt(cipher: bytes, seed: int) -> bytes:
    return _crypt(cipher, seed, True)


def encrypt(plain: bytes, seed: int) -> bytes:
    return _crypt(plain, seed, False)


def seed_for_name(name_first_byte: int) -> int:
    return 0xAA ^ (name_first_byte & 0xFF)
