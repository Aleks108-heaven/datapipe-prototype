"""A small writer of SPSS files for the tests, after the PSPP "System File Format" description. The files it makes were also read back with
pyreadstat (ReadStat) when the reader was written; that library is not a requirement, a protected computer refuses to load it."""
import math
import struct
import zlib
from datetime import date, datetime

SYSMIS = -1.7976931348623157e308
EPOCH = datetime(1582, 10, 14)
NUMBER, DATE, DATETIME, TIME = 5, 20, 22, 21                    # SPSS format codes


def seconds(value):
    """A date or datetime as SPSS stores it."""
    if isinstance(value, date) and not isinstance(value, datetime):
        value = datetime(value.year, value.month, value.day)
    return (value - EPOCH).total_seconds()


class Var:
    def __init__(self, name, width=0, *, label=None, values=None, missing=(), missing_range=None, fmt=NUMBER):
        self.name, self.width, self.label, self.values = name, width, label, values or {}
        self.missing, self.missing_range, self.format = list(missing), missing_range, fmt


def sav(variables, rows, *, compression=1, weight=None, encoding="utf-8", order="<", declared=None):
    """The bytes of a .sav file (compression 0 or 1) or a .zsav file (2). rows: lists of numbers, texts, bytes (stored as they are) or None."""
    def i32(*x):
        return struct.pack(f"{order}{len(x)}i", *x)

    def f64(x):
        return struct.pack(order + "d", x)

    def raw(text):
        return text if isinstance(text, bytes) else text.encode(encoding)

    def padded(b, n=8):
        return b[:n].ljust(n, b" ")

    # a text longer than 255 bytes is stored as several "variables", each with a short name of its own: one per 252 bytes of width (rounded up),
    # all 255 wide but the last; the data is packed 255 bytes to a piece
    pieces, long_names, very_long, positions, position = [], [], [], {}, 0
    for index, v in enumerate(variables):
        short = f"V{index}"
        long_names.append(raw(short) + b"=" + raw(v.name))
        positions[v.name] = position + 1
        if v.width > 255:
            very_long.append(raw(short) + b"=" + str(v.width).encode() + b"\x00")
            count = (v.width + 251) // 252
            widths = [255] * (count - 1) + [v.width - 252 * (count - 1)]
        else:
            widths = [v.width]
        for number, width in enumerate(widths):
            pieces.append((v, short if number == 0 else f"V{index}_{number}", width, number == 0))
            position += 1 if width == 0 else (width + 7) // 8

    out = [b"$FL3" if compression == 2 else b"$FL2", padded(b"@(#) SPSS DATA FILE test writer", 60),
           i32(2, position, compression, positions[weight] if weight else 0, len(rows) if declared is None else declared), f64(100.0),
           b"28 Dec 26", b"12:00:00", padded(b"", 64), b"\x00\x00\x00"]

    for v, short, width, first in pieces:
        label = raw(v.label) if v.label and first else None
        missing = [padded(raw(m)) if width else f64(m) for m in v.missing]
        n_missing = len(missing)
        if v.missing_range:
            low, high = v.missing_range
            missing = [f64(low), f64(high)] + missing
            n_missing = -len(missing)
        if not first or v.width > 8:
            n_missing, missing = 0, []
        fmt = (1 << 16 | min(width, 255) << 8) if width else (v.format << 16 | 8 << 8 | 2)
        out += [i32(2, width, 1 if label is not None else 0, n_missing, fmt, fmt), padded(raw(short))]
        if label is not None:
            out += [i32(len(label)), label.ljust((len(label) + 3) // 4 * 4, b"\x00")]
        out += missing
        for _ in range((width + 7) // 8 - 1 if width else 0):
            out += [i32(2, -1, 0, 0, 0, 0), b" " * 8]

    for v in variables:
        if v.values and v.width <= 8:
            out.append(i32(3, len(v.values)))
            for value, label in v.values.items():
                text = raw(label)
                out += [padded(raw(value)) if v.width else f64(value), bytes([len(text)]), text.ljust((len(text) + 8) // 8 * 8 - 1, b" ")]
            out.append(i32(4, 1, positions[v.name]))

    def extension(subtype, size, data):
        out.extend([i32(7, subtype, size, len(data) // size), data])

    extension(4, 8, f64(SYSMIS) + f64(-SYSMIS) + f64(math.nextafter(SYSMIS, 0)))
    extension(13, 1, b"\t".join(long_names))
    if very_long:
        extension(14, 1, b"\t".join(very_long))
    extension(20, 1, encoding.encode("ascii"))
    long_labels = b""
    for v in variables:
        if v.values and v.width > 8:
            name = raw(v.name)
            long_labels += i32(len(name)) + name + i32(v.width, len(v.values))
            for value, label in v.values.items():
                stored = raw(value).ljust(v.width, b" ")
                long_labels += i32(len(stored)) + stored + i32(len(raw(label))) + raw(label)
    if long_labels:
        extension(21, 1, long_labels)
    out.append(i32(999, 0))

    elements = []                                                  # (bytes of 8, the number or None) for every element of every case
    for row in rows:
        at = 0
        for v, short, width, first in pieces:
            if first:
                value = row[at]
                at += 1
                stored = None if not v.width else raw(value or "")
                if v.width:
                    assert len(stored) <= v.width, f"{v.name}: {len(stored)} bytes do not fit in {v.width}"
                    stored = stored.ljust(v.width, b" ")
                offset = 0
            if width == 0:
                elements.append((f64(SYSMIS if value is None else value), SYSMIS if value is None else value, False))
            else:
                chunk = stored[offset:offset + 255].ljust((width + 7) // 8 * 8, b" ")
                offset += 255
                elements += [(chunk[i:i + 8], None, True) for i in range(0, len(chunk), 8)]

    if compression == 0:
        data = b"".join(e[0] for e in elements)
    else:
        codes, literals, chunks = [], [], []

        def flush():
            chunks.append(bytes(codes).ljust(8, b"\x00") + b"".join(literals))
            codes.clear()
            literals.clear()

        for piece, number, is_text in elements:
            if is_text:
                code = 254 if piece == b" " * 8 else 253
            elif number == SYSMIS:
                code = 255
            elif float(number).is_integer() and 1 <= number + 100 <= 251:
                code = int(number) + 100
            else:
                code = 253
            codes.append(code)
            if code == 253:
                literals.append(piece)
            if len(codes) == 8:
                flush()
        if codes:
            flush()
        data = b"".join(chunks)

    head = b"".join(out)
    if compression != 2:
        return head + data
    block_size = 0x3ff000
    blocks = [data[i:i + block_size] for i in range(0, len(data), block_size)]
    packed = [zlib.compress(b) for b in blocks]
    start = len(head) + 24
    trailer_at = start + sum(map(len, packed))
    table, plain_at, packed_at = [], len(head), start
    for b, p in zip(blocks, packed):
        table.append(struct.pack(order + "2q2i", plain_at, packed_at, len(b), len(p)))
        plain_at, packed_at = plain_at + len(b), packed_at + len(p)
    trailer = struct.pack(order + "2q2i", -100, 0, block_size, len(blocks)) + b"".join(table)
    return head + struct.pack(order + "3q", len(head), trailer_at, len(trailer)) + b"".join(packed) + trailer
