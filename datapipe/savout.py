"""The cleaned data of a run as an SPSS data file (.sav), written with the standard library only.

Made from clean.csv, whose checksum is checked first, so a masked column is masked here too. SPSS holds a number as a binary float: a column with a
number that such a float cannot hold exactly is written as text instead, never rounded. The labels and the weight variable of an SPSS source are put
back. The layout follows the PSPP description, "System File Format" (bytecode compression)."""
import csv
import hashlib
import io
import json
import re
import struct
import tempfile
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .errors import DataPipeError
from .pipeline import sha256_of

MAX_SOURCE_BYTES = 200 * 1024 ** 2
MAX_TEXT = 32_767                      # the longest text SPSS holds, in bytes
MAX_OUTPUT_BYTES = 300 * 1024 ** 2     # one long value widens its column in every row, so a small table can ask for a huge file
_TOO_LARGE = "the SPSS file would be too large (more than 300 MB); use the CSV file"
_SYSMIS = -1.7976931348623157e308
_HIGHEST = 1.7976931348623157e308
_LOWEST = struct.unpack("<d", struct.pack("<Q", 0xFFEFFFFFFFFFFFFE))[0]
_EPOCH = date(1582, 10, 14)
_RESERVED = {"ALL", "AND", "BY", "EQ", "GE", "GT", "LE", "LT", "NE", "NOT", "OR", "TO", "WITH"}


def possible(run):
    try:
        return (run / "clean.csv").is_file() and (run / "clean.csv").stat().st_size <= MAX_SOURCE_BYTES
    except OSError:
        return False


def _cut(text, limit):
    """At most `limit` bytes of UTF-8, never half a letter."""
    return text.encode("utf-8", "replace")[:limit].decode("utf-8", "ignore").encode("utf-8")


def _names(header):
    """A valid, unique SPSS variable name for every column."""
    taken, out = set(), []
    for number, name in enumerate(header, start=1):
        base = "".join(c if c.isalnum() or c in "._$#@" else "_" for c in name)
        if not base or not (base[0].isalpha() or base[0] == "@"):
            base = "v_" + base
        base = _cut(base, 60).decode("utf-8").rstrip("._") or f"v{number}"
        if base.upper() in _RESERVED:
            base += "_"
        found, extra = base, 1
        while found.upper() in taken:
            extra += 1
            found = f"{base}_{extra}"
        taken.add(found.upper())
        out.append(found)
    return out


def _exact(text):
    """The float that reads back as exactly this number, or None when there is none."""
    try:
        number = Decimal(text)
        stored = float(number)
        return stored if number.is_finite() and Decimal(repr(stored)) == number and abs(stored) < 1e300 else None
    except (ValueError, InvalidOperation, OverflowError):
        return None


def _days(text):
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return None
    return float((day - _EPOCH).days * 86400) if len(text) == 10 and day > _EPOCH else None


class _Capped(io.BytesIO):
    """The limit on what is really written; the estimate in build() only refuses sooner."""

    def write(self, data):
        if self.tell() + len(data) > MAX_OUTPUT_BYTES:
            raise DataPipeError(_TOO_LARGE)
        return super().write(data)


class _Column:
    def __init__(self, kind):
        self.kind, self.width, self.decimals = kind, 1, 0       # kind: "number", "date" or "text"

    def see(self, text):
        self.width = max(self.width, len(text.encode("utf-8")))
        if not text or self.kind == "text":
            return
        if (_exact(text) if self.kind == "number" else _days(text)) is None:
            self.kind = "text"
        elif "." in text:
            self.decimals = max(self.decimals, min(16, len(text) - text.index(".") - 1))


def _private_copy(run, doc, tmp):
    """What is checked is what is written: a copy taken while its checksum is counted."""
    path = run / "clean.csv"
    recorded = ((doc.get("outputs") or {}).get("clean_csv") or {}).get("sha256")
    if path.is_symlink() or not path.is_file() or not recorded:
        raise DataPipeError("this run has no cleaned data")
    if sha256_of(doc.get("results")) != doc.get("results_sha256"):
        raise DataPipeError("the results of this run were changed after it, so no SPSS file is made from them; run the file again")
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise DataPipeError("the cleaned data is too large to make an SPSS file from; use the CSV file")
    copy, digest = Path(tmp) / "clean.csv", hashlib.sha256()
    with open(path, "rb") as fh, open(copy, "wb") as out:
        while block := fh.read(1 << 20):
            digest.update(block)
            out.write(block)
    if digest.hexdigest() != recorded:
        raise DataPipeError("clean.csv was changed after the run, so no SPSS file is made from it; run the file again")
    return copy


def _rows(path):
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader, None)
        yield from reader


def build(run):
    """The bytes of the .sav file for a run folder."""
    run = Path(run)
    doc = json.loads((run / "result.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="datapipe-sav-") as tmp:
        copy = _private_copy(run, doc, tmp)
        with open(copy, encoding="utf-8", newline="") as fh:
            header = next(csv.reader(fh), [])
        profile = (doc.get("results") or {}).get("profile") or {}
        columns = []
        for name in header:
            stats = profile.get(name) or {"note": ""}
            columns.append(_Column("text" if "note" in stats else "number" if "sum" in stats else "date" if "min" in stats else "text"))
        cases, held = 0, 0
        for row in _rows(copy):
            cases += 1
            for column, text in zip(columns, row):
                column.see(text)
                held += len(text.encode("utf-8")) + 16                # what this value itself can take in the file, at most
        survey = (doc.get("results") or {}).get("survey") or {}
        # before a byte is written: the values, the blanks that pad every row to its column's width, and the labels stored at that width
        padding = sum((c.width + 7) // 8 + c.width // 252 + 1 for c in columns if c.kind == "text")
        labelled = sum(len((entry.get("values") or {})) * (columns[header.index(name)].width + 300)
                       for name, entry in (survey.get("labels") or {}).items() if name in header)
        if held + cases * padding + labelled > MAX_OUTPUT_BYTES:
            raise DataPipeError(_TOO_LARGE)
        out = _Capped()
        _write(out, header, columns, _rows(copy), cases, survey.get("labels") or {}, survey.get("weight_column"))
        return out.getvalue()


def _write(out, header, columns, rows, cases, labels, weight):
    def i32(*values):
        out.write(struct.pack(f"<{len(values)}i", *values))

    def f64(value):
        return struct.pack("<d", value)

    names = _names(header)
    for name, column in zip(header, columns):
        if column.kind == "text" and column.width > MAX_TEXT:
            raise DataPipeError("a value is longer than an SPSS file can hold; use the CSV file")

    # a text longer than 255 bytes is stored as several "variables": one per 252 bytes of width (rounded up), all 255 wide but the last
    pieces, shorts, position, positions = [], [], 0, []
    for column in columns:
        if column.kind != "text":
            widths = [0]
        elif column.width <= 255:
            widths = [column.width]
        else:
            count = (column.width + 251) // 252
            widths = [255] * (count - 1) + [column.width - 252 * (count - 1)]
        positions.append(position + 1)
        group = []
        for width in widths:
            group.append((f"V{len(pieces) + len(group):07d}".encode("ascii"), width))
            position += 1 if width == 0 else (width + 7) // 8
        pieces.extend(group)
        shorts.append(group)

    weight_at = next((positions[i] for i, name in enumerate(header) if name == weight and columns[i].kind == "number"), 0)
    out.write(b"$FL2" + b"@(#) SPSS DATA FILE datapipe".ljust(60))
    i32(2, position, 1, weight_at, cases)
    out.write(f64(100.0) + b"01 Jan 00" + b"12:00:00" + b" " * 64 + b"\x00" * 3)     # no date of writing: the same run gives the same file

    for name, spss_name, column, group in zip(header, names, columns, shorts):
        entry = labels.get(name) or {}
        question = entry.get("label") or ("" if spss_name == name else name)
        label = _cut(question, 255)
        for number, (short, width) in enumerate(group):
            if column.kind == "date":
                fmt = 20 << 16 | 11 << 8
            elif column.kind == "number":
                fmt = 5 << 16 | min(40, max(8, column.width + 1)) << 8 | column.decimals
            else:
                fmt = 1 << 16 | width << 8
            shown = label if number == 0 else b""
            i32(2, width, 1 if shown else 0, 0, fmt, fmt)
            out.write(short)
            if shown:
                i32(len(shown))
                out.write(shown.ljust((len(shown) + 3) // 4 * 4, b"\x00"))
            for _ in range((width + 7) // 8 - 1 if width else 0):
                i32(2, -1, 0, 0, 0, 0)
                out.write(b" " * 8)

    long_labels = _Capped()
    for name, spss_name, column, at in zip(header, names, columns, positions):
        found = []
        for code, words in ((labels.get(name) or {}).get("values") or {}).items():
            words = _cut(words, 120)
            if not words:
                continue
            if column.kind == "number":
                stored = _exact(code)
                if stored is not None:
                    found.append((f64(stored), words))
            elif column.kind == "text" and len(code.encode("utf-8")) <= column.width:
                found.append((code.encode("utf-8"), words))
        if not found:
            continue
        if column.kind == "text" and column.width > 8:
            encoded = spss_name.encode("utf-8")
            long_labels.write(struct.pack("<i", len(encoded)) + encoded + struct.pack("<2i", column.width, len(found)))
            for value, words in found:
                stored = value.ljust(column.width, b" ")
                long_labels.write(struct.pack("<i", len(stored)) + stored + struct.pack("<i", len(words)) + words)
        else:
            i32(3, len(found))
            for value, words in found:
                out.write(value.ljust(8, b" ") + bytes([len(words)]) + words.ljust((len(words) + 8) // 8 * 8 - 1, b" "))
            i32(4, 1, at)

    def extension(subtype, size, data):
        i32(7, subtype, size, len(data) // size)
        out.write(data)

    extension(3, 4, struct.pack("<8i", 1, 0, 0, -1, 1, 1, 2, 65001))
    extension(4, 8, f64(_SYSMIS) + f64(_HIGHEST) + f64(_LOWEST))
    extension(13, 1, b"\t".join(group[0][0] + b"=" + name.encode("utf-8") for name, group in zip(names, shorts)))
    very_long = [group[0][0] + b"=" + str(column.width).encode() + b"\x00" for column, group in zip(columns, shorts) if len(group) > 1]
    if very_long:
        extension(14, 1, b"\t".join(very_long))
    extension(20, 1, b"UTF-8")
    if long_labels.tell():
        extension(21, 1, long_labels.getvalue())
    i32(999, 0)

    codes, literals = bytearray(), []

    def put(code, literal=None):
        codes.append(code)
        if literal is not None:
            literals.append(literal)
        if len(codes) == 8:
            flush()

    def flush():
        out.write(bytes(codes).ljust(8, b"\x00") + b"".join(literals))
        codes.clear()
        literals.clear()

    for row in rows:
        for column, group, text in zip(columns, shorts, row):
            if column.kind != "text":
                if not text:
                    put(255)
                    continue
                value = _exact(text) if column.kind == "number" else _days(text)
                if value.is_integer() and 1 <= value + 100 <= 251:
                    put(int(value) + 100)
                else:
                    put(253, f64(value))
                continue
            stored, offset = text.encode("utf-8").ljust(column.width, b" "), 0
            for _, width in group:
                chunk = stored[offset:offset + 255].ljust((width + 7) // 8 * 8, b" ")
                offset += 255
                for start in range(0, len(chunk), 8):
                    element = chunk[start:start + 8]
                    put(254) if element == b" " * 8 else put(253, element)
    if codes:
        flush()
