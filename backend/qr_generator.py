"""
Self-contained pure-Python ISO/IEC 18004 QR Code (Model 2, Byte mode, ECC Level M)
generator producing SVG data URIs locally so TOTP secrets never leave the server.
"""

import base64
from typing import List, Tuple


# GF(256) with primitive polynomial 0x11D (x^8 + x^4 + x^3 + x^2 + 1)
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator_poly(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        root = _EXP[i]
        for j, coeff in enumerate(poly):
            next_poly[j] ^= coeff
            next_poly[j + 1] ^= _gf_mul(coeff, root)
        poly = next_poly
    return poly


def _rs_encode(data: List[int], ec_count: int) -> List[int]:
    gen = _rs_generator_poly(ec_count)
    res = list(data) + [0] * ec_count
    for i in range(len(data)):
        factor = res[i]
        if factor != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], factor)
    return res[len(data):]


# Error Correction Level M parameters for Versions 1..16:
# (total_data_cw, ec_cw_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw, alignment_centers)
_VERSION_TABLE = {
    1:  (16,  10, 1, 16, 0,  0, []),
    2:  (28,  16, 1, 28, 0,  0, [6, 18]),
    3:  (44,  26, 1, 44, 0,  0, [6, 22]),
    4:  (64,  18, 2, 32, 0,  0, [6, 26]),
    5:  (86,  24, 2, 43, 0,  0, [6, 30]),
    6:  (108, 16, 4, 27, 0,  0, [6, 34]),
    7:  (124, 18, 4, 31, 0,  0, [6, 22, 38]),
    8:  (154, 22, 2, 38, 2, 39, [6, 24, 42]),
    9:  (182, 22, 3, 36, 2, 37, [6, 26, 46]),
    10: (216, 26, 4, 43, 1, 44, [6, 28, 50]),
    11: (254, 30, 1, 50, 4, 51, [6, 30, 54]),
    12: (290, 22, 6, 36, 2, 37, [6, 32, 58]),
    13: (334, 22, 8, 37, 1, 38, [6, 34, 62]),
    14: (365, 24, 4, 40, 5, 41, [6, 26, 46, 66]),
    15: (415, 24, 5, 41, 5, 42, [6, 26, 48, 70]),
    16: (453, 28, 7, 45, 3, 46, [6, 26, 50, 74]),
}


def _select_version(payload_len: int) -> int:
    for version in range(1, 17):
        total_data_cw = _VERSION_TABLE[version][0]
        count_bits = 8 if version < 10 else 16
        # 4 bits mode indicator + count_bits + payload_len * 8 <= total_data_cw * 8
        if 4 + count_bits + payload_len * 8 <= total_data_cw * 8:
            return version
    raise ValueError("Payload too long for QR code generation.")


def _encode_data_codewords(payload: bytes, version: int) -> List[int]:
    total_data_cw = _VERSION_TABLE[version][0]
    count_bits = 8 if version < 10 else 16

    bits: List[int] = []

    def append_bits(val: int, length: int):
        for i in range(length - 1, -1, -1):
            bits.append((val >> i) & 1)

    # Mode indicator: Byte mode = 0100
    append_bits(0b0100, 4)
    append_bits(len(payload), count_bits)
    for b in payload:
        append_bits(b, 8)

    capacity_bits = total_data_cw * 8
    terminator_len = min(4, capacity_bits - len(bits))
    append_bits(0, terminator_len)

    while len(bits) % 8 != 0:
        bits.append(0)

    codewords: List[int] = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for b in bits[i:i + 8]:
            byte_val = (byte_val << 1) | b
        codewords.append(byte_val)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(codewords) < total_data_cw:
        codewords.append(pad_bytes[pad_idx % 2])
        pad_idx += 1

    return codewords


def _interleave_blocks(data_cw: List[int], version: int) -> List[int]:
    _, ec_cw, g1_blocks, g1_len, g2_blocks, g2_len, _ = _VERSION_TABLE[version]
    data_blocks: List[List[int]] = []
    ec_blocks: List[List[int]] = []
    offset = 0

    for _ in range(g1_blocks):
        block = data_cw[offset:offset + g1_len]
        offset += g1_len
        data_blocks.append(block)
        ec_blocks.append(_rs_encode(block, ec_cw))

    for _ in range(g2_blocks):
        block = data_cw[offset:offset + g2_len]
        offset += g2_len
        data_blocks.append(block)
        ec_blocks.append(_rs_encode(block, ec_cw))

    result: List[int] = []
    max_data_len = max(g1_len, g2_len)
    for col in range(max_data_len):
        for block in data_blocks:
            if col < len(block):
                result.append(block[col])

    for col in range(ec_cw):
        for block in ec_blocks:
            result.append(block[col])

    return result


def _bch_format_bits(mask_pattern: int) -> int:
    # EC Level M = 00
    data = (0b00 << 3) | mask_pattern
    rem = data << 10
    poly = 0b10100110111
    for i in range(4, -1, -1):
        if rem & (1 << (i + 10)):
            rem ^= poly << i
    raw = ((data << 10) | rem) ^ 0b101010000010010
    return raw


def _bch_version_bits(version: int) -> int:
    rem = version << 12
    poly = 0b1111100100101
    for i in range(5, -1, -1):
        if rem & (1 << (i + 12)):
            rem ^= poly << i
    return (version << 12) | rem


def _build_base_matrix(version: int) -> Tuple[List[List[int]], List[List[bool]]]:
    size = 17 + 4 * version
    matrix = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int):
        if 0 <= r < size and 0 <= c < size:
            matrix[r][c] = val
            reserved[r][c] = True

    # Finder patterns + separators
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if dr in (-1, 7) or dc in (-1, 7):
                    set_func(r, c, 0)
                elif dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                    set_func(r, c, 1)
                else:
                    set_func(r, c, 0)

    # Alignment patterns
    centers = _VERSION_TABLE[version][6]
    for cy in centers:
        for cx in centers:
            if reserved[cy][cx]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)) else 0
                    set_func(cy + dr, cx + dc, val)

    # Timing patterns
    for i in range(8, size - 8):
        bit = 1 if i % 2 == 0 else 0
        if not reserved[6][i]:
            set_func(6, i, bit)
        if not reserved[i][6]:
            set_func(i, 6, bit)

    # Dark module
    set_func(size - 8, 8, 1)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True

    # Version info for v7+
    if version >= 7:
        vbits = _bch_version_bits(version)
        for i in range(18):
            bit = (vbits >> i) & 1
            r = i // 3
            c = size - 11 + (i % 3)
            set_func(r, c, bit)
            set_func(c, r, bit)

    return matrix, reserved


def _place_codewords(matrix: List[List[int]], reserved: List[List[bool]], all_cw: List[int]):
    size = len(matrix)
    total_bits = len(all_cw) * 8
    bit_idx = 0

    def next_bit() -> int:
        nonlocal bit_idx
        if bit_idx >= total_bits:
            return 0
        cw = all_cw[bit_idx // 8]
        val = (cw >> (7 - (bit_idx % 8))) & 1
        bit_idx += 1
        return val

    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        row_range = range(size - 1, -1, -1) if upward else range(size)
        for row in row_range:
            for dc in (0, -1):
                c = col + dc
                if not reserved[row][c]:
                    matrix[row][c] = next_bit()
        upward = not upward
        col -= 2


def _mask_condition(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _apply_format_bits(matrix: List[List[int]], mask_id: int):
    size = len(matrix)
    fmt = _bch_format_bits(mask_id)
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    for idx, (r, c) in enumerate(coords_a):
        matrix[r][c] = (fmt >> (14 - idx)) & 1

    for idx in range(7):
        matrix[size - 1 - idx][8] = (fmt >> (14 - idx)) & 1
    for idx in range(8):
        matrix[8][size - 8 + idx] = (fmt >> (7 - idx)) & 1


def _penalty_score(matrix: List[List[int]]) -> int:
    size = len(matrix)
    penalty = 0

    # Rule 1: runs of 5+ same color in rows and columns
    for r in range(size):
        run_len = 1
        for c in range(1, size):
            if matrix[r][c] == matrix[r][c - 1]:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    for c in range(size):
        run_len = 1
        for r in range(1, size):
            if matrix[r][c] == matrix[r - 1][c]:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = matrix[r][c]
            if v == matrix[r][c + 1] == matrix[r + 1][c] == matrix[r + 1][c + 1]:
                penalty += 3

    # Rule 3: finder-like 1:1:3:1:1 patterns
    p1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    p2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for r in range(size):
        row = matrix[r]
        for c in range(size - 10):
            seg = row[c:c + 11]
            if seg == p1 or seg == p2:
                penalty += 40
    for c in range(size):
        for r in range(size - 10):
            seg = [matrix[r + k][c] for k in range(11)]
            if seg == p1 or seg == p2:
                penalty += 40

    # Rule 4: dark module balance
    dark = sum(sum(row) for row in matrix)
    total = size * size
    percent = (dark * 100) // total
    prev_mult = (percent // 5) * 5
    next_mult = prev_mult + 5
    penalty += min(abs(prev_mult - 50) // 5, abs(next_mult - 50) // 5) * 10

    return penalty


def generate_qr_matrix(text: str) -> List[List[int]]:
    """Generate a QR matrix (1=dark, 0=light) for UTF-8 text at ECC Level M."""
    payload = text.encode("utf-8")
    version = _select_version(len(payload))
    data_cw = _encode_data_codewords(payload, version)
    all_cw = _interleave_blocks(data_cw, version)

    base_matrix, reserved = _build_base_matrix(version)
    _place_codewords(base_matrix, reserved, all_cw)

    size = len(base_matrix)
    best_matrix = None
    best_score = None

    for mask_id in range(8):
        candidate = [row[:] for row in base_matrix]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_condition(mask_id, r, c):
                    candidate[r][c] ^= 1
        _apply_format_bits(candidate, mask_id)
        score = _penalty_score(candidate)
        if best_score is None or score < best_score:
            best_score = score
            best_matrix = candidate

    return best_matrix


def generate_qr_svg_data_uri(text: str, box_size: int = 4, border: int = 4) -> str:
    """Render a QR code locally as an inline SVG data URI (`data:image/svg+xml;base64,...`)."""
    matrix = generate_qr_matrix(text)
    size = len(matrix)
    dim = (size + 2 * border) * box_size

    rects: List[str] = []
    for r, row in enumerate(matrix):
        y = (r + border) * box_size
        c = 0
        while c < size:
            if row[c]:
                start = c
                while c < size and row[c]:
                    c += 1
                x = (start + border) * box_size
                w = (c - start) * box_size
                rects.append(f'<rect x="{x}" y="{y}" width="{w}" height="{box_size}"/>')
            else:
                c += 1

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#000000">{"".join(rects)}</g>'
        f'</svg>'
    )
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"
