"""SPSS data files (.sav, and the compressed .zsav), read with the standard library only.

A compiled reader from PyPI would be refused by Windows Smart App Control on a protected computer, so the format is read here (as described in the
PSPP documentation, "System File Format"). Numbers are kept exactly as the file stores them (a binary float, written out in its shortest form that
reads back to the same value). A date becomes ISO text (2026-01-05), with the time only when it has one; a time of day or duration HH:MM:SS.

What SPSS keeps beside the data is kept too: the question behind a column (variable label), the words behind its codes (value labels) and which
column holds the weights. Values the file declares as "missing" (say 99 = refused) are read as empty, which is what SPSS does with them, and the run
says how many there were. Text that is not valid in the file's encoding sets its row aside."""
import codecs
import math
import re
import struct
import zlib
from datetime import datetime, timedelta
from decimal import Decimal

from .errors import IngestError
from .ingest import _MEM_CHECK_EVERY, RawTable, _check_memory, check_header, trimmed_warning

MAX_UNPACKED_BYTES = 2 * 1024 ** 3
MAX_CELLS = 100_000_000
MAX_VARIABLES = 32_767                # also: no more dictionary entries than this many columns of this width could need
MAX_LABELS = 500                      # value labels kept per column
MAX_LABEL_CHARS = 255
MAX_NAMED = 10                        # columns named in a warning
MAX_LABEL_ASSIGNMENTS = 500_000       # value labels times the columns they are given to: a small file may not ask for billions
MAX_BLOCK_BYTES = 16 * 1024 ** 2      # one compressed block of a .zsav (SPSS writes about 4 MB)
MAX_PADDING = 1_000_000               # "nothing here" codes in a compressed file: real ones only pad its end

DAMAGED = "this file ends in .sav but cannot be read as an SPSS data file (it may be damaged, or another kind of file that was renamed)"
TOO_LARGE = "this SPSS file is too large to read once unpacked; save it from SPSS as CSV UTF-8 instead (a CSV file can be any size)"

_EPOCH = datetime(1582, 10, 14)                       # SPSS counts seconds from the start of the Gregorian calendar
_DATE_FORMATS = {20, 23, 24, 28, 29, 30, 38, 39}      # DATE ADATE JDATE MOYR QYR WKYR EDATE SDATE
_DATETIME_FORMATS = {22, 41}                          # DATETIME YMDHMS
_TIME_FORMATS = {21, 25, 40}                          # TIME DTIME MTIME
_CHARSETS = re.compile(r"utf-8|utf-16(?:-le|-be)?|ascii|cp[0-9]{3,5}|iso8859-[0-9]{1,2}|koi8-[rut]|big5(?:hkscs)?|gbk|gb2312|gb18030|shift_jis(?:_2004)?|"
                       r"euc_(?:jp|kr)|tis-620|mac-(?:cyrillic|roman|latin2|greek|turkish)")
_CODEPAGES = {2: "cp1252", 3: "cp1252", 65001: "utf-8", 1200: "utf-16-le", 932: "cp932", 936: "gbk", 949: "cp949", 950: "cp950", 28591: "latin-1"}


class _Cursor:
    def __init__(self, data):
        self.data, self.at, self.order = data, 0, "<"

    def take(self, n):
        if n < 0 or self.at + n > len(self.data):
            raise IngestError(DAMAGED)
        piece = self.data[self.at:self.at + n]
        self.at += n
        return piece

    def int32(self):
        return struct.unpack(self.order + "i", self.take(4))[0]

    def ints(self, n):
        return struct.unpack(f"{self.order}{n}i", self.take(4 * n))


class _Variable:
    def __init__(self, short, width, label, missing, fmt):
        self.short, self.width, self.label, self.missing, self.format = short, width, label, missing, fmt
        self.name = None
        self.values = {}                  # raw stored value (bytes or float) -> label bytes
        self.segments = [(width, (max(width, 1) + 7) // 8)]        # (bytes wanted, 8-byte elements stored) for each piece in a case

    @property
    def is_text(self):
        return self.width > 0


def _dictionary(cursor):
    """(variables in file order, {dictionary position: variable}, extension records)."""
    variables, at_position, extensions, position, given = [], {}, {}, 0, 0
    while True:
        record = cursor.int32()
        if record == 2:
            width, labelled, n_missing, print_format, _ = cursor.ints(5)
            short = cursor.take(8)
            label = b""
            if labelled:
                length = cursor.int32()
                label = cursor.take((length + 3) // 4 * 4)[:length] if length >= 0 else cursor.take(-1)
            missing = []
            if n_missing:
                if abs(n_missing) > 3:
                    raise IngestError(DAMAGED)
                missing = [cursor.take(8) for _ in range(abs(n_missing))]
            position += 1
            if position > 8 * MAX_VARIABLES or width < -1 or width > 255:
                raise IngestError(DAMAGED)
            if width == -1:                                    # the continuation of a long text: already counted in its width
                continue
            variable = _Variable(short.rstrip(b" "), width, label, (n_missing, missing), (print_format >> 16) & 0xFF)
            variables.append(variable)
            at_position[position] = variable
            if len(variables) > MAX_VARIABLES:
                raise IngestError(TOO_LARGE)
        elif record == 3:
            labels = []
            for _ in range(_count(cursor, 16)):
                value = cursor.take(8)
                length = cursor.take(1)[0]
                labels.append((value, cursor.take((length + 8) // 8 * 8 - 1)[:length]))
            if cursor.int32() != 4:
                raise IngestError(DAMAGED)
            labels = labels[:MAX_LABELS]
            for index in set(cursor.ints(_count(cursor, 4))):
                variable = at_position.get(index)
                if variable is not None:
                    given += len(labels)
                    if given > MAX_LABEL_ASSIGNMENTS:
                        raise IngestError(TOO_LARGE)
                    for value, label in labels:
                        key = value[:variable.width].rstrip(b" ") if variable.is_text else struct.unpack(cursor.order + "d", value)[0]
                        variable.values[key] = label
        elif record == 6:
            cursor.take(80 * _count(cursor, 80))
        elif record == 7:
            subtype, size, count = cursor.ints(3)
            if size < 0 or count < 0:
                raise IngestError(DAMAGED)
            extensions[subtype] = (size, count, cursor.take(size * count))
        elif record == 999:
            cursor.int32()
            return variables, at_position, extensions
        else:
            raise IngestError(DAMAGED)


def _count(cursor, size):
    """A count of items of at least `size` bytes each: never more than the rest of the file could hold."""
    n = cursor.int32()
    if n < 0 or n * size > len(cursor.data) - cursor.at:
        raise IngestError(DAMAGED)
    return n


def _encoding(order, extensions):
    if 20 in extensions:
        name = extensions[20][2].decode("ascii", "replace").strip("\x00 ")
    else:
        info = extensions.get(3)
        page = struct.unpack(order + "8i", info[2][:32])[7] if info and len(info[2]) >= 32 else 3
        name = _CODEPAGES.get(page, f"cp{page}")
    # The name comes from the file, so only real character sets are taken: Python also has "codecs" such as punycode that are no such thing.
    try:
        known = codecs.lookup(name).name if name.isascii() else ""
        "a".encode(known or "?")
    except (LookupError, ValueError):
        known = ""
    if not _CHARSETS.fullmatch(known):
        raise IngestError("this SPSS file is written in an encoding this computer does not know; save it from SPSS as CSV UTF-8 instead")
    return known


def _names(variables, extensions, encoding):
    """Long names, and very long texts put back together from their 255-byte pieces."""
    long_names = {}
    for item in extensions.get(13, (0, 0, b""))[2].split(b"\t"):
        short, _, name = item.partition(b"=")
        long_names[short.upper()] = name
    widths = {}
    for item in extensions.get(14, (0, 0, b""))[2].replace(b"\x00", b"").split(b"\t"):
        short, _, width = item.partition(b"=")
        if width.strip().isdigit():
            widths[short.upper()] = int(width)
    merged, i = [], 0
    while i < len(variables):
        variable = variables[i]
        width = widths.get(variable.short.upper())
        if width and variable.is_text:
            pieces = (width + 251) // 252
            if width > 32_767 or i + pieces > len(variables):
                raise IngestError(DAMAGED)
            variable.segments = [(min(255, width), (piece.width + 7) // 8) for piece in variables[i:i + pieces]]
            variable.width = width
            i += pieces
        else:
            i += 1
        variable.name = long_names.get(variable.short.upper(), variable.short).decode(encoding, "replace")
        merged.append(variable)
    return merged


def _long_labels(variables, extensions, order, encoding):
    """Value labels and missing values of texts longer than 8 bytes, which have records of their own."""
    by_name = {v.name: v for v in variables}
    for subtype in (21, 22):
        if subtype not in extensions:
            continue
        c = _Cursor(extensions[subtype][2])
        c.order = order
        while c.at < len(c.data):
            variable = by_name.get(c.take(c.int32()).decode(encoding, "replace"))
            if subtype == 21:
                c.int32()
                for _ in range(_count(c, 8)):
                    value, label = c.take(c.int32()), c.take(c.int32())
                    if variable is not None and len(variable.values) < MAX_LABELS:
                        variable.values[value.rstrip(b" ")] = label
            else:
                n = c.take(1)[0]
                length = c.int32()
                values = [c.take(length) for _ in range(n)]
                if variable is not None:
                    variable.missing = (n, values)


class _Elements:
    """The data part as 8-byte elements: a float for a stored number, None for "system missing", bytes otherwise. Three ways of storing."""

    def __init__(self, cursor, compression, bias, unpack_limit):
        self.order, self.compression, self.bias = cursor.order, compression, bias
        if compression == 2:
            self.blocks = _zlib_blocks(cursor, unpack_limit)
        else:
            self.blocks = iter([cursor.data[cursor.at:]])
        self.buffer, self.at, self.codes, self.unpacked = b"", 0, [], 0
        self.ended, self.padding = False, 0

    def _eight(self):
        while len(self.buffer) - self.at < 8:
            block = next(self.blocks, None)
            if block is None:
                if len(self.buffer) - self.at:
                    raise IngestError(DAMAGED)
                return None
            self.buffer, self.at = self.buffer[self.at:] + block, 0
        piece = self.buffer[self.at:self.at + 8]
        self.at += 8
        return piece

    def next(self, is_text):
        """The next element, or _END."""
        if self.compression == 0:
            piece = self._eight()
            if piece is None:
                return _END
            return piece if is_text else struct.unpack(self.order + "d", piece)[0]
        while True:
            while not self.codes:
                piece = self._eight()
                if piece is None or self.ended:
                    return _END
                self.codes = list(reversed(piece))
            code = self.codes.pop()
            if code == 0:
                self.padding += 1
                if self.padding > MAX_PADDING:
                    raise IngestError(DAMAGED)
                continue
            if code == 252:
                self.ended = True
                return _END
            if code == 253:
                piece = self._eight()
                if piece is None:
                    raise IngestError(DAMAGED)
                return piece if is_text else struct.unpack(self.order + "d", piece)[0]
            if code == 254:
                if not is_text:
                    raise IngestError(DAMAGED)
                return b"        "
            if code == 255:
                return b"        " if is_text else None
            if is_text:
                raise IngestError(DAMAGED)
            return code - self.bias


_END = object()


def _zlib_blocks(cursor, limit):
    """The .zsav data: zlib blocks listed in a table at the end of the file. Each is unpacked to no more than the table says."""
    data, order = cursor.data, cursor.order
    header = struct.unpack(order + "3q", cursor.take(24))
    trailer = _Cursor(data)
    trailer.order, trailer.at = order, header[1]
    if not 0 <= header[1] <= len(data):
        raise IngestError(DAMAGED)
    trailer.take(20)
    n = trailer.int32()
    if n < 0 or n * 24 > len(data) - trailer.at:
        raise IngestError(DAMAGED)
    blocks = [struct.unpack(order + "2q2i", trailer.take(24)) for _ in range(n)]
    if any(b[2] > MAX_BLOCK_BYTES for b in blocks) or sum(max(0, b[2]) for b in blocks) > limit:
        raise IngestError(TOO_LARGE)

    def unpack():
        for _, start, size, packed in blocks:
            if start < 0 or size < 0 or packed < 0 or start + packed > len(data):
                raise IngestError(DAMAGED)
            engine = zlib.decompressobj()
            out = engine.decompress(data[start:start + packed], size or 1)
            if len(out) != size or engine.unconsumed_tail:
                raise IngestError(DAMAGED)
            yield out

    return unpack()


def _number(x):
    """A stored float as int or Decimal, every digit that tells it apart from its neighbours and no more."""
    if x.is_integer() and abs(x) < 1e15:
        return int(x)
    return Decimal(repr(x))


def _clock(seconds):
    sign, seconds = "-" if seconds < 0 else "", abs(int(round(seconds)))
    return f"{sign}{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def _value(x, fmt):
    """A number as the program expects it, or _END when it is no number or date at all."""
    if not math.isfinite(x):
        return _END
    if fmt in _DATE_FORMATS or fmt in _DATETIME_FORMATS:
        try:
            moment = _EPOCH + timedelta(seconds=round(x))
        except (OverflowError, ValueError):
            return _END
        if fmt in _DATE_FORMATS and not (moment.hour or moment.minute or moment.second):
            return moment.date().isoformat()
        return moment.isoformat(sep=" ")
    if fmt in _TIME_FORMATS:
        return _clock(x) if abs(x) < 1e12 else _END
    return _number(x)


def _missing_test(variable, order, lowest):
    """A function that says whether a stored value is one the file declares missing, or None when it declares none."""
    n, raw = variable.missing
    if not n:
        return None
    if variable.is_text:
        declared = {value[:variable.width].rstrip(b" ") for value in raw}
        return lambda value: value in declared
    numbers = [struct.unpack(order + "d", value)[0] for value in raw]
    if n > 0:
        return lambda x: x in numbers
    low, high, extra = numbers[0], numbers[1], numbers[2:]
    if low <= lowest:                                  # "LOWEST THRU x" is stored as the lowest number there is
        low = -math.inf
    return lambda x: low <= x <= high or x in extra


def read_header(path, *, max_bytes):
    """Only the column names, for the check that a schema fits the file."""
    with open(path, "rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes or data[:4] not in (b"$FL2", b"$FL3") or len(data) < 176:
        raise IngestError(DAMAGED)
    try:
        cursor = _Cursor(data)
        cursor.take(64)
        if struct.unpack("<i", cursor.take(4))[0] not in (2, 3):
            cursor.order = ">"
        cursor.take(176 - cursor.at)
        variables, _, extensions = _dictionary(cursor)
        return [v.name.strip() for v in _names(variables, extensions, _encoding(cursor.order, extensions))]
    except (struct.error, IndexError, ValueError, OverflowError, KeyError, UnicodeError):
        raise IngestError(DAMAGED)


def parse_sav(data, max_memory_bytes=None) -> RawTable:
    try:
        return _parse(data, max_memory_bytes)
    except IngestError:
        raise
    except (struct.error, IndexError, ValueError, OverflowError, KeyError, zlib.error, UnicodeError) as exc:
        raise IngestError(f"{DAMAGED} ({type(exc).__name__})")


def _parse(data, max_memory_bytes):
    if data[:4] not in (b"$FL2", b"$FL3") or len(data) < 176:
        raise IngestError(DAMAGED)
    cursor = _Cursor(data)
    cursor.take(64)
    layout = cursor.take(4)
    if struct.unpack("<i", layout)[0] not in (2, 3):
        cursor.order = ">"
        if struct.unpack(">i", layout)[0] not in (2, 3):
            raise IngestError(DAMAGED)
    _, compression, weight_position, n_cases = cursor.ints(4)
    bias = struct.unpack(cursor.order + "d", cursor.take(8))[0]
    cursor.take(176 - cursor.at)
    if compression not in (0, 1, 2) or not math.isfinite(bias):
        raise IngestError(DAMAGED)

    variables, at_position, extensions = _dictionary(cursor)
    encoding = _encoding(cursor.order, extensions)
    weight = at_position.get(weight_position) if weight_position > 0 else None
    variables = _names(variables, extensions, encoding)
    if not variables:
        raise IngestError(DAMAGED)
    _long_labels(variables, extensions, cursor.order, encoding)
    header, trimmed = check_header([v.name for v in variables])
    width = len(header)
    if 16 in extensions and len(extensions[16][2]) >= 16:
        n_cases = struct.unpack(cursor.order + "q", extensions[16][2][8:16])[0]
    machine = extensions.get(4)
    sysmis, _, lowest = struct.unpack(cursor.order + "3d", machine[2][:24]) if machine and len(machine[2]) >= 24 else (-1.7976931348623157e308,) * 3
    if lowest == sysmis:
        lowest = math.nextafter(sysmis, 0)
    missing = [_missing_test(v, cursor.order, lowest) for v in variables]

    unpack_limit = MAX_UNPACKED_BYTES if max_memory_bytes is None else min(MAX_UNPACKED_BYTES, max(256 * 1024 ** 2, max_memory_bytes))
    elements = _Elements(cursor, compression, bias, unpack_limit)
    rows, numbers, issues = [], [], []
    declared_missing = [0] * width
    text_held, unpacked, n = 0, 0, 0
    text_budget = MAX_UNPACKED_BYTES if max_memory_bytes is None else max_memory_bytes // 8
    every = max(1, min(_MEM_CHECK_EVERY, 200_000 // width))
    per_case = sum(count for v in variables for _, count in v.segments) * 8
    while n_cases < 0 or n < n_cases:
        values, problem = [], None
        for i, variable in enumerate(variables):
            if variable.is_text:
                pieces = []
                for wanted, count in variable.segments:
                    got = [elements.next(True) for _ in range(count)]
                    if _END in got:
                        got = _END
                        break
                    pieces.append(b"".join(got)[:wanted])
                if got is _END:
                    break
                raw = b"".join(pieces)[:variable.width].rstrip(b" ")
                if missing[i] is not None and missing[i](raw):
                    declared_missing[i] += 1
                    values.append(None)
                    continue
                try:
                    value = raw.decode(encoding)
                except UnicodeDecodeError:
                    value, problem = None, problem or f"the text in column {header[i][:80]!r} is not valid in the file's encoding ({encoding})"
                if value:
                    text_held += len(value)
                values.append(value or None)
            else:
                x = elements.next(False)
                if x is _END:
                    break
                if x is None or x == sysmis:
                    values.append(None)
                elif missing[i] is not None and missing[i](x):
                    declared_missing[i] += 1
                    values.append(None)
                else:
                    value = _value(x, variable.format)
                    if value is _END:
                        value, problem = None, problem or f"the value in column {header[i][:80]!r} is not a number or date that can be read"
                    values.append(value)
        if len(values) < width:
            if values:
                raise IngestError(DAMAGED)                    # the file stops in the middle of a row
            break
        n += 1
        unpacked += per_case
        if unpacked > MAX_UNPACKED_BYTES or text_held > text_budget or n * width > MAX_CELLS:
            raise IngestError(TOO_LARGE)
        if n % every == 0:
            _check_memory(n, width, max_memory_bytes, partial=True)
        if problem:
            issues.append((n, problem))
            continue
        rows.append(dict(zip(header, values)))
        numbers.append(n)
    if n_cases >= 0 and n < n_cases:
        raise IngestError(f"this SPSS file says it holds {n_cases} rows but only {n} can be read; it is cut off or damaged")

    for row in rows:                                          # the same rule as for every other format: no spaces around a value
        changed = False
        for name, value in row.items():
            if isinstance(value, str) and value != (stripped := value.strip()):
                row[name], changed = stripped or None, True
        trimmed += changed

    warnings = []
    found = [(header[i][:60], count) for i, count in enumerate(declared_missing) if count]
    if found:
        listed = ", ".join(f"{name} ({count})" for name, count in found[:MAX_NAMED]) + (", …" if len(found) > MAX_NAMED else "")
        warnings.append(f"{sum(c for _, c in found)} value(s) that the SPSS file declares as missing were read as empty: {listed}")
    if trimmed:
        warnings.append(trimmed_warning(trimmed))
    if not rows and not issues:
        warnings.append("file has a header but no data rows")
    table = RawTable("sav", header, rows, numbers, issues, warnings)
    table.labels = _labels(variables, header, encoding)
    table.weight = header[variables.index(weight)] if weight in variables and not weight.is_text else None
    return table


def _labels(variables, header, encoding):
    """{column: {"label": the question, "values": {code as text: words}}} for the columns that have either."""
    def words(raw):
        return "".join(c for c in raw.decode(encoding, "replace") if c.isprintable()).strip()[:MAX_LABEL_CHARS]

    out = {}
    for variable, name in zip(variables, header):
        entry = {}
        if variable.label and words(variable.label):
            entry["label"] = words(variable.label)
        values = {}
        for code, label in list(variable.values.items())[:MAX_LABELS]:
            if isinstance(code, bytes):
                key = code.decode(encoding, "replace").strip()
            else:
                key = _value(code, variable.format)
                key = None if key is _END else str(key)
            if key and words(label):
                values[key] = words(label)
        if values:
            entry["values"] = values
        if entry:
            out[name] = entry
    return out
