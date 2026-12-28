"""An analyst's tables from a finished run: frequencies, descriptive statistics, cross-tables with a chi-square test, figures by group, by month,
and correlations. DuckDB computes them from clean.csv, after its checksum has been compared with the one the run recorded, so a table always
describes exactly the rows that passed the checks. A masked (personal) column is not offered and cannot be asked for.

Numbers are computed exactly, as decimals: a floating-point number holds about 16 digits, which silently changes long codes and large sums
of money. Only spreads and correlations use floating point, on the differences from the smallest value.

With a weight column (survey weighting) counts are sums of weights and means, medians and spreads are weighted the way SPSS weights frequencies: a
row of weight 3 counts exactly like that row written three times. Rows whose weight is empty or zero are left out, and the table says how many.

A result is {"title", "columns", "rows", "notes"}; a header or cell is text from the file, or {"t": "..."} for a word of the program itself (which
the page translates, so that a column of the file called "Total" stays as it is). Where there is something to draw, "chart" holds the same figures
as numbers. An SPSS file's labels are shown in place of its codes, and the question behind a column as the table's "subtitle"."""
import csv
import decimal
import hashlib
import math
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

import duckdb

from .analyze import _run_query, _sql_literal, lock_engine, open_engine
from .errors import AnalysisError
from .pipeline import sha256_of

KINDS = ("frequencies", "describe", "crosstab", "groups", "months", "correlation")
MAX_GROUPS = 200              # rows of one table
MAX_ACROSS = 30               # columns of a cross-table
MAX_NUMERIC = 25              # columns in the descriptive and correlation tables
_EMPTY, _TOTAL, _OTHER = {"t": "(empty)"}, {"t": "Total"}, {"t": "(all other values)"}


def _words(*headers):
    return [{"t": h} for h in headers]


def column_kinds(doc):
    """{column: "number" | "date" | "text"} for the columns a table may use, from what the run recorded about them."""
    out = {}
    for name, stats in ((doc.get("results") or {}).get("profile") or {}).items():
        if "note" in stats:                                  # personal and masked: not in the file in the clear
            continue
        out[name] = "number" if "sum" in stats else "date" if "min" in stats else "text"
    return out


def num(x, places=4):
    """A figure for reading: at most `places` decimals, no trailing zeros, no exponent."""
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return ""
    if isinstance(x, int):
        return str(x)
    if isinstance(x, Decimal):
        with decimal.localcontext(prec=120):
            x = x.quantize(Decimal(1).scaleb(-places)) if -x.as_tuple().exponent > places else x
        text = format(x, "f")
    else:
        text = f"{x:.{places}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text == "-0" else text


def exact(x):
    """An exact figure as it is: every digit, no trailing zeros."""
    return "" if x is None else num(x, 40)


def pct(part, whole):
    return f"{100 * part / whole:.1f}" if whole else ""


def chi_square_p(statistic, df):
    """The probability of a chi-square at least this large by chance: the regularised upper incomplete gamma function Q(df/2, x/2)."""
    a, x = df / 2, statistic / 2
    if x <= 0:
        return 1.0
    log_front = -x + a * math.log(x) - math.lgamma(a)
    if x < a + 1:                                           # the series converges fast here
        term = total = 1 / a
        for n in range(1, 10_000):
            term *= x / (a + n)
            total += term
            if term < total * 1e-15:
                break
        return max(0.0, 1 - total * math.exp(log_front))
    b, c, d = x + 1 - a, 1e300, 1 / (x + 1 - a)             # continued fraction (Lentz)
    h = d
    for n in range(1, 10_000):
        an = -n * (n - a)
        b += 2
        d = an * d + b
        d = 1 / (d if abs(d) > 1e-300 else 1e-300)
        c = b + an / c
        c = c if abs(c) > 1e-300 else 1e-300
        h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return min(1.0, h * math.exp(log_front))


class _Data:
    """clean.csv loaded as text into a locked DuckDB; q(name) is the column as its kind (empty = NULL)."""

    def __init__(self, run, doc, tmp):
        path = run / "clean.csv"
        recorded = ((doc.get("outputs") or {}).get("clean_csv") or {}).get("sha256")
        if path.is_symlink() or not path.is_file() or not recorded:
            raise AnalysisError("this run has no cleaned data")
        # what is checked must be what is loaded: take a private copy while hashing, and read only the copy (its folder has a random name,
        # so no other file can match it if the path holds characters that DuckDB reads as a pattern)
        copy = Path(tmp) / "clean.csv"
        digest = hashlib.sha256()
        with open(path, "rb") as fh, open(copy, "wb") as out:
            while block := fh.read(1 << 20):
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != recorded:
            raise AnalysisError("clean.csv was changed after the run, so no table is made from it; run the file again")
        self.kinds = column_kinds(doc)
        results = doc.get("results") or {}
        if sha256_of(results) != doc.get("results_sha256"):
            raise AnalysisError("the results of this run were changed after it, so no table is made from them; run the file again")
        self.labels = (results.get("survey") or {}).get("labels") or {}
        self._scales, self.w = {}, None
        with open(copy, encoding="utf-8", newline="") as fh:
            self.header = next(csv.reader(fh), [])
        self.con = open_engine(temp_dir=tmp)
        try:
            columns = ", ".join(f"c{i} VARCHAR" for i in range(len(self.header)))
            self.con.execute(f"CREATE TABLE t ({columns})")
            self.con.execute(f"COPY t FROM {_sql_literal(copy.as_posix())} (FORMAT csv, AUTO_DETECT false, HEADER true, DELIMITER ',', "
                             "QUOTE '\"', ESCAPE '\"', NEW_LINE '\\r\\n', NULLSTR '', MAX_LINE_SIZE 33554432)")
            lock_engine(self.con)
        except duckdb.Error as exc:
            self.con.close()
            raise AnalysisError(f"the cleaned data could not be loaded ({type(exc).__name__})")

    def weigh(self, name):
        """Use a column of numbers as weights from now on. self.w is the weight of a row; rows without a positive one do not count."""
        self.pick(name, "number")
        text = f"NULLIF(c{self.header.index(name)}, '')"
        decimals = self.sql(f"SELECT coalesce(max(length(split_part({text}, '.', 2))), 0) FROM t")[0][0]
        scale = min(12, decimals)                           # leaves room to add up millions of weights exactly
        self.w = f"TRY_CAST({text} AS DECIMAL(19, {scale}))"
        filled, readable, negative = self.sql(f"SELECT count({text}), count({self.w}), count(*) FILTER (WHERE {self.w} < 0) FROM t")[0]
        if filled != readable:
            raise AnalysisError("the weight column holds numbers too large to weight with")
        if negative:
            raise AnalysisError("the weight column has negative values; a weight must be zero or more")
        self.weight = name
        self.rounded = decimals > scale

    def weight_notes(self):
        rows, used = self.sql(f"SELECT count(*), count(*) FILTER (WHERE {self.w} > 0) FROM t")[0]
        notes = [f"weighted by the column {self.weight}: a count is a sum of weights, not a number of answers"]
        if rows - used:
            notes.append(f"{rows - used} row(s) with an empty or zero weight are left out")
        if self.rounded:
            notes.append("the weights are used to 12 decimal places")
        return notes

    def show(self, name, value):
        """A value as the table shows it: the words an SPSS file gives for a code, else the value itself."""
        if value is None:
            return _EMPTY
        words = (self.labels.get(name) or {}).get("values") or {}
        if words:
            if isinstance(value, Decimal):
                for code, label in words.items():
                    try:
                        if Decimal(code) == value:
                            return label
                    except decimal.InvalidOperation:
                        pass
            elif str(value) in words:
                return words[str(value)]
        return _show(value)

    def question(self, name):
        return (self.labels.get(name) or {}).get("label") or ""

    def q(self, name):
        text = f"NULLIF(c{self.header.index(name)}, '')"
        if self.kinds[name] == "number":
            return f"TRY_CAST({text} AS DECIMAL(38, {self._scale(name, text)}))"
        return f"TRY_CAST({text} AS DATE)" if self.kinds[name] == "date" else text

    def _scale(self, name, text):
        """The decimals the column really uses, so that its values are held exactly."""
        if name not in self._scales:
            scale = min(38, self.sql(f"SELECT coalesce(max(length(split_part({text}, '.', 2))), 0) FROM t")[0][0])
            if self.sql(f"SELECT count({text}) - count(TRY_CAST({text} AS DECIMAL(38, {scale}))) FROM t")[0][0]:
                raise AnalysisError("a column holds numbers too long to compute exactly")
            self._scales[name] = scale
        return self._scales[name]

    def centred(self, name):
        """The column as floating point after taking away its smallest value: what spreads and correlations are computed from."""
        q = self.q(name)
        low = self.sql(f"SELECT min({q}) FROM t")[0][0]
        if low is None:
            return "CAST(NULL AS DOUBLE)", Decimal(0)
        return f"CAST({q} - CAST('{format(low, 'f')}' AS DECIMAL(38, {self._scales[name]})) AS DOUBLE)", low

    def sql(self, sql):
        return _run_query(self.con, sql)[1]

    def pick(self, name, *kinds):
        if not isinstance(name, str) or name not in self.kinds or name not in self.header:
            raise AnalysisError("choose a column from the list")
        if kinds and self.kinds[name] not in kinds:
            raise AnalysisError("this table needs a column of numbers" if kinds == ("number",) else "this table needs a column of dates")
        return name


def _show(value):
    if value is None:
        return _EMPTY
    return exact(value) if isinstance(value, Decimal) else str(value)


def _mean(total, n):
    if not n:
        return None
    with decimal.localcontext(prec=80):
        return Decimal(total) / n


def _medians(data, value, group=None):
    """{group: {quarter: exact value}} for the lower quarter, median and upper quarter, interpolated between the two neighbouring values."""
    g = data.q(group) if group else "1"
    v = data.q(value)
    wanted = " OR ".join(f"rn IN (((n - 1) * {k}) // 4, ((n - 1) * {k}) // 4 + 1)" for k in (1, 2, 3))
    found = data.sql(f"SELECT g, v, rn, n FROM (SELECT {g} AS g, {v} AS v, row_number() OVER (PARTITION BY {g} ORDER BY {v}) - 1 AS rn, "
                     f"count(*) OVER (PARTITION BY {g}) AS n FROM t WHERE {v} IS NOT NULL) WHERE {wanted}")
    at, sizes = {}, {}
    for key, x, position, n in found:
        at[key, position], sizes[key] = x, n
    out = {}
    with decimal.localcontext(prec=80):
        for key, n in sizes.items():
            out[key] = {}
            for quarter in (1, 2, 3):
                low, part = divmod((n - 1) * quarter, 4)
                x = at[key, low]
                out[key][quarter] = x + (at[key, low + 1] - x) * part / 4 if part else x
    return out


def _frequencies(data, column, **_):
    column = data.pick(column)
    order = "v" if data.kinds[column] != "text" else "n DESC, v"
    q = data.q(column)
    total, filled, different = data.sql(f"SELECT count(*), count({q}), count(DISTINCT {q}) FROM t")[0]
    rows, running = [], 0
    for value, n in data.sql(f"SELECT {q} AS v, count(*) AS n FROM t WHERE {q} IS NOT NULL GROUP BY 1 ORDER BY {order} NULLS LAST LIMIT {MAX_GROUPS}"):
        running += n
        rows.append([data.show(column, value), str(n), pct(n, total), pct(n, filled), pct(running, filled)])
    chart = {"categories": [r[0] for r in rows], "series": [{"name": {"t": "Percent of filled"}, "values": [float(r[3]) for r in rows]}]}
    if different > MAX_GROUPS:
        rows.append([_OTHER, str(filled - running), pct(filled - running, total), pct(filled - running, filled), "100.0"])
    if total - filled:
        rows.append([_EMPTY, str(total - filled), pct(total - filled, total), "", ""])
    rows.append([_TOTAL, str(total), "100.0" if total else "", "100.0" if filled else "", ""])
    notes = [f"only the {MAX_GROUPS} most frequent or first values are listed; the column has {different}"] if different > MAX_GROUPS else []
    return {"title": column, "subtitle": data.question(column), "columns": _words("Value", "Count", "Percent", "Percent of filled", "Running percent"),
            "rows": rows, "notes": notes, "chart": chart}


def _numeric(data, notes):
    columns = [c for c in data.header if data.kinds.get(c) == "number"]
    if not columns:
        raise AnalysisError("the cleaned data has no column of numbers")
    if len(columns) > MAX_NUMERIC:
        notes.append(f"only the first {MAX_NUMERIC} columns of numbers are shown")
    return columns[:MAX_NUMERIC]


def _describe(data, **_):
    notes, rows = [], []
    for column in _numeric(data, notes):
        q = data.q(column)
        spread, low = data.centred(column)
        n, empty, total, sd, high = data.sql(f"SELECT count({q}), count(*) - count({q}), sum({q}), stddev_samp({spread}), max({q}) FROM t")[0]
        outliers, quarters = "", {}
        if n:
            quarters = next(iter(_medians(data, column).values()))
            with decimal.localcontext(prec=80):
                step = Decimal("1.5") * (quarters[3] - quarters[1])
                under, over = float(quarters[1] - step - low), float(quarters[3] + step - low)
            outliers = str(data.sql(f"SELECT count(*) FROM t WHERE {spread} < {under!r} OR {spread} > {over!r}")[0][0])
        rows.append([column, str(n), str(empty), num(_mean(total, n)), num(sd), exact(low if n else None), num(quarters.get(1)),
                     num(quarters.get(2)), num(quarters.get(3)), exact(high), outliers])
    notes.append("an unusual value lies more than 1.5 times the middle half's width below or above that half; it is not an error by itself")
    return {"title": "", "columns": _words("Column", "Filled in", "Empty", "Mean", "Standard deviation", "Smallest", "Lower quarter", "Median",
                                           "Upper quarter", "Largest", "Unusual values"), "rows": rows, "notes": notes}


def _categories(data, column, limit):
    q = data.q(column)
    different = data.sql(f"SELECT count(DISTINCT {q}) FROM t")[0][0]
    if different > limit:
        raise AnalysisError(f"the column {column} has {different} different values; a table like this can show at most {limit}")
    return [r[0] for r in data.sql(f"SELECT DISTINCT {q} AS v FROM t WHERE {q} IS NOT NULL ORDER BY 1")]


def _crosstab(data, column, by, **_):
    column, by = data.pick(column), data.pick(by)
    if column == by:
        raise AnalysisError("choose two different columns")
    down, across = _categories(data, column, MAX_GROUPS), _categories(data, by, MAX_ACROSS)
    a, b = data.q(column), data.q(by)
    counts = {(x, y): n for x, y, n in data.sql(f"SELECT {a}, {b}, count(*) FROM t WHERE {a} IS NOT NULL AND {b} IS NOT NULL GROUP BY 1, 2")}
    row_sum = [sum(counts.get((x, y), 0) for y in across) for x in down]
    col_sum = [sum(counts.get((x, y), 0) for x in down) for y in across]
    total = sum(row_sum)
    rows = [[data.show(column, x)] + [f"{counts.get((x, y), 0)} ({pct(counts.get((x, y), 0), row_sum[i])}%)" for y in across] + [str(row_sum[i])]
            for i, x in enumerate(down)]
    chart = _cross_chart(data, column, by, down, across, counts, row_sum)
    rows.append([_TOTAL] + [f"{c} ({pct(c, total)}%)" for c in col_sum] + [str(total)])
    notes = ["each percent is of its row"]
    left_out = data.sql("SELECT count(*) FROM t")[0][0] - total
    if left_out:
        notes.append(f"{left_out} row(s) with an empty value in one of the two columns are left out")
    used_rows, used_cols = sum(1 for s in row_sum if s), sum(1 for s in col_sum if s)
    if used_rows > 1 and used_cols > 1:
        statistic, small, cells = 0.0, 0, 0
        for i, x in enumerate(down):
            for j, y in enumerate(across):
                expected = row_sum[i] * col_sum[j] / total
                if expected:
                    cells += 1
                    small += expected < 5
                    statistic += (counts.get((x, y), 0) - expected) ** 2 / expected
        df = (used_rows - 1) * (used_cols - 1)
        p = chi_square_p(statistic, df)
        strength = math.sqrt(statistic / (total * (min(used_rows, used_cols) - 1)))
        notes.append(f"chi-square {num(statistic, 3)}, degrees of freedom {df}, p {'< 0.001' if p < 0.001 else '= ' + num(p, 3)}, "
                     f"Cramér's V {num(strength, 3)}")
        if small > 0.2 * cells:
            notes.append("many cells expect fewer than 5 cases, so do not rely on this chi-square test")
        elif p < 0.05:
            notes.append("in plain words: a difference this large would rarely happen by chance, so the two columns are probably linked")
        else:
            notes.append("in plain words: a difference like this often happens by chance, so these rows do not show that the two columns are linked")
    return {"title": f"{column} × {by}", "subtitle": " / ".join(filter(None, (data.question(column), data.question(by)))),
            "columns": [column] + [data.show(by, y) for y in across] + [_TOTAL], "rows": rows, "notes": notes, "chart": chart}


def _groups(data, column, value, **_):
    column, value = data.pick(column), data.pick(value, "number")
    if column == value:
        raise AnalysisError("choose two different columns")
    _categories(data, column, MAX_GROUPS)
    g, v = data.q(column), data.q(value)
    spread, _ = data.centred(value)
    medians = _medians(data, value, column)
    rows = [[data.show(column, k), str(n), num(_mean(total, n)), num(medians.get(k, {}).get(2)), exact(low), exact(high), exact(total), num(sd)]
            for k, n, low, high, total, sd in data.sql(
                f"SELECT {g} AS g, count({v}), min({v}), max({v}), sum({v}), stddev_samp({spread}) FROM t GROUP BY 1 ORDER BY 1 NULLS LAST")]
    return {"title": f"{value} / {column}", "subtitle": " / ".join(filter(None, (data.question(value), data.question(column)))),
            "columns": [column] + _words("Filled in", "Mean", "Median", "Smallest", "Largest", "Sum", "Standard deviation"), "rows": rows, "notes": [],
            "chart": {"categories": [r[0] for r in rows], "series": [{"name": {"t": "Mean"}, "values": [float(r[2]) if r[2] else None for r in rows]}]}}


def _months(data, column, value=None, **_):
    column = data.pick(column, "date")
    value = data.pick(value, "number") if value else None
    d = data.q(column)
    measures = f", sum({data.q(value)}), count({data.q(value)})" if value else ""
    found = data.sql(f"SELECT strftime({d}, '%Y-%m') AS m, count(*){measures} FROM t WHERE {d} IS NOT NULL GROUP BY 1 ORDER BY 1")
    if len(found) > MAX_GROUPS:
        raise AnalysisError(f"the column {column} covers {len(found)} months; a table like this can show at most {MAX_GROUPS}")
    rows, before = [], None
    for month, n, *m in found:
        now = m[0] if value else n
        with decimal.localcontext(prec=80):
            change = "" if before in (None, 0) or now is None else f"{100 * (Decimal(now) - Decimal(before)) / abs(Decimal(before)):+.1f}"
        rows.append([month, str(n)] + ([exact(m[0]), num(_mean(m[0], m[1]) if m[1] else None)] if value else []) + [change])
        before = now
    columns = _words("Month", "Rows", *(("Sum", "Mean") if value else ()), "Change, percent")
    return {"title": f"{value} / {column}" if value else column, "columns": columns, "rows": rows,
            "notes": ["the change is from the month listed above; a month with no rows is not listed"],
            "chart": {"categories": [r[0] for r in rows],
                      "series": [{"name": {"t": "Sum" if value else "Rows"}, "values": [float(r[2 if value else 1] or 0) for r in rows]}]}}


def _correlation(data, **_):
    notes = []
    columns = _numeric(data, notes)
    if len(columns) < 2:
        raise AnalysisError("a correlation needs at least two columns of numbers")
    rows = []
    spreads = {c: data.centred(c)[0] for c in columns}
    for a in columns:
        found = data.sql("SELECT " + ", ".join(f"corr({spreads[a]}, {spreads[b]})" for b in columns) + " FROM t")[0]
        rows.append([a] + [num(x, 3) for x in found])
    notes.append("1 means the two rise together, -1 that one falls as the other rises, 0 no straight-line link; a link is not a cause")
    return {"title": "", "columns": _words("Column") + columns, "rows": rows, "notes": notes}


def _cross_chart(data, column, by, down, across, counts, row_sum):
    """Percent of each row, one series per value across the top; None when there would be too many series to tell apart."""
    if len(across) > 8 or len(down) > 30:
        return None
    return {"categories": [data.show(column, x) for x in down],
            "series": [{"name": data.show(by, y), "values": [float(100 * Decimal(counts.get((x, y), 0)) / row_sum[i]) if row_sum[i] else 0.0
                                                            for i, x in enumerate(down)]} for y in across]}


# ---------------------------------------------------------------- the same tables, weighted
def _pairs(data, value, group=None):
    """{group: [(value, sum of weights, rows)] in value order}: every weighted figure is worked out exactly from these."""
    g = group or "1"
    v = data.q(value)
    out = {}
    for key, x, w, n in data.sql(f"SELECT {g} AS g, {v} AS v, sum({data.w}), count(*) FROM t WHERE {v} IS NOT NULL AND {data.w} > 0 "
                                 "GROUP BY 1, 2 ORDER BY 1 NULLS LAST, 2"):
        out.setdefault(key, []).append((x, Decimal(w), n))
    return out


def _weighted(pairs):
    """Figures of one column or group from its (value, weight, rows), sorted by value. A weight of 3 is the value three times."""
    with decimal.localcontext(prec=80):
        total = sum((w for _, w, _ in pairs), Decimal(0))
        amount = sum((x * w for x, w, _ in pairs), Decimal(0))
        mean = amount / total if total else None
        sd = None
        if total > 1:
            sd = float((sum((w * (x - mean) ** 2 for x, w, _ in pairs), Decimal(0)) / (total - 1)).sqrt())

        def at(index):                                      # the value at this position when every value is laid out as often as its weight
            running = Decimal(0)
            for x, w, _ in pairs:
                running += w
                if running > index:
                    return x
            return pairs[-1][0]

        quarters = {}
        for quarter in (1, 2, 3):
            h = max(Decimal(0), (total - 1) * quarter / 4)
            low = h.to_integral_value(rounding=decimal.ROUND_FLOOR)
            part, x = h - low, at(low)
            quarters[quarter] = x + (at(low + 1) - x) * part if part else x
    return {"n": sum(n for _, _, n in pairs), "weight": total, "sum": amount, "mean": mean, "sd": sd, "quarters": quarters,
            "low": pairs[0][0], "high": pairs[-1][0]}


def _count(x):
    return num(x, 1)


def _w_frequencies(data, column, **_):
    column = data.pick(column)
    order = "v" if data.kinds[column] != "text" else "w DESC, v"
    q = data.q(column)
    total, filled = (Decimal(x or 0) for x in data.sql(f"SELECT sum({data.w}), sum({data.w}) FILTER (WHERE {q} IS NOT NULL) FROM t")[0])
    found = data.sql(f"SELECT {q} AS v, sum({data.w}) AS w, count(*) FROM t WHERE {q} IS NOT NULL AND {data.w} > 0 GROUP BY 1 ORDER BY {order} NULLS LAST")
    rows, running, answers = [], Decimal(0), 0
    for value, w, n in found[:MAX_GROUPS]:
        running += w
        answers += n
        rows.append([data.show(column, value), _count(w), str(n), pct(w, total), pct(w, filled), pct(running, filled)])
    chart = {"categories": [r[0] for r in rows], "series": [{"name": {"t": "Percent of filled"}, "values": [float(r[4]) for r in rows]}]}
    rest = found[MAX_GROUPS:]
    if rest:
        w = filled - running
        rows.append([_OTHER, _count(w), str(sum(r[2] for r in rest)), pct(w, total), pct(w, filled), "100.0"])
    empty_rows = data.sql(f"SELECT count(*) FROM t WHERE {q} IS NULL AND {data.w} > 0")[0][0]
    if empty_rows:
        rows.append([_EMPTY, _count(total - filled), str(empty_rows), pct(total - filled, total), "", ""])
    used = data.sql(f"SELECT count(*) FROM t WHERE {data.w} > 0")[0][0]
    rows.append([_TOTAL, _count(total), str(used), "100.0" if total else "", "100.0" if filled else "", ""])
    notes = [f"only the {MAX_GROUPS} most frequent or first values are listed; the column has {len(found)}"] if rest else []
    return {"title": column, "subtitle": data.question(column),
            "columns": _words("Value", "Weighted count", "Answers", "Percent", "Percent of filled", "Running percent"), "rows": rows, "notes": notes, "chart": chart}


def _w_describe(data, **_):
    notes, rows = [], []
    for column in _numeric(data, notes):
        if column == data.weight:
            continue
        q = data.q(column)
        empty = data.sql(f"SELECT count(*) FROM t WHERE {q} IS NULL AND {data.w} > 0")[0][0]
        pairs = _pairs(data, column).get(1)
        if not pairs:
            rows.append([column, "0", "0", str(empty)] + [""] * 8)
            continue
        f = _weighted(pairs)
        spread, low = data.centred(column)
        with decimal.localcontext(prec=80):
            step = Decimal("1.5") * (f["quarters"][3] - f["quarters"][1])
            under, over = float(f["quarters"][1] - step - low), float(f["quarters"][3] + step - low)
        outliers = data.sql(f"SELECT count(*) FROM t WHERE ({spread} < {under!r} OR {spread} > {over!r}) AND {data.w} > 0")[0][0]
        rows.append([column, str(f["n"]), _count(f["weight"]), str(empty), num(f["mean"]), num(f["sd"]), exact(f["low"]), num(f["quarters"][1]),
                     num(f["quarters"][2]), num(f["quarters"][3]), exact(f["high"]), str(outliers)])
    notes.append("an unusual value lies more than 1.5 times the middle half's width below or above that half; it is not an error by itself")
    return {"title": "", "columns": _words("Column", "Filled in", "Weighted count", "Empty", "Mean", "Standard deviation", "Smallest", "Lower quarter",
                                           "Median", "Upper quarter", "Largest", "Unusual values"), "rows": rows, "notes": notes}


def _w_crosstab(data, column, by, **_):
    column, by = data.pick(column), data.pick(by)
    if column == by:
        raise AnalysisError("choose two different columns")
    down, across = _categories(data, column, MAX_GROUPS), _categories(data, by, MAX_ACROSS)
    a, b = data.q(column), data.q(by)
    counts = {(x, y): Decimal(w) for x, y, w in data.sql(f"SELECT {a}, {b}, sum({data.w}) FROM t WHERE {a} IS NOT NULL AND {b} IS NOT NULL "
                                                         f"AND {data.w} > 0 GROUP BY 1, 2")}
    row_sum = [sum((counts.get((x, y), Decimal(0)) for y in across), Decimal(0)) for x in down]
    col_sum = [sum((counts.get((x, y), Decimal(0)) for x in down), Decimal(0)) for y in across]
    total = sum(row_sum, Decimal(0))
    rows = [[data.show(column, x)] + [f"{_count(counts.get((x, y), 0))} ({pct(counts.get((x, y), 0), row_sum[i])}%)" for y in across] + [_count(row_sum[i])]
            for i, x in enumerate(down)]
    rows.append([_TOTAL] + [f"{_count(c)} ({pct(c, total)}%)" for c in col_sum] + [_count(total)])
    left_out = data.sql(f"SELECT count(*) FROM t WHERE ({a} IS NULL OR {b} IS NULL) AND {data.w} > 0")[0][0]
    notes = ["each percent is of its row"]
    if left_out:
        notes.append(f"{left_out} row(s) with an empty value in one of the two columns are left out")
    notes.append("no chi-square test for a weighted table: weighted counts are not numbers of answers, and the test would mislead")
    return {"title": f"{column} × {by}", "subtitle": " / ".join(filter(None, (data.question(column), data.question(by)))),
            "columns": [column] + [data.show(by, y) for y in across] + [_TOTAL], "rows": rows, "notes": notes,
            "chart": _cross_chart(data, column, by, down, across, counts, row_sum)}


def _w_groups(data, column, value, **_):
    column, value = data.pick(column), data.pick(value, "number")
    if column == value:
        raise AnalysisError("choose two different columns")
    _categories(data, column, MAX_GROUPS)
    rows = []
    for key, pairs in _pairs(data, value, data.q(column)).items():
        f = _weighted(pairs)
        rows.append([data.show(column, key), str(f["n"]), _count(f["weight"]), num(f["mean"]), num(f["quarters"][2]), exact(f["low"]), exact(f["high"]),
                     exact(f["sum"]), num(f["sd"])])
    return {"title": f"{value} / {column}", "subtitle": " / ".join(filter(None, (data.question(value), data.question(column)))),
            "columns": [column] + _words("Filled in", "Weighted count", "Mean", "Median", "Smallest", "Largest", "Sum", "Standard deviation"),
            "rows": rows, "notes": [],
            "chart": {"categories": [r[0] for r in rows], "series": [{"name": {"t": "Mean"}, "values": [float(r[3]) if r[3] else None for r in rows]}]}}


def _w_months(data, column, value=None, **_):
    column = data.pick(column, "date")
    value = data.pick(value, "number") if value else None
    month = f"strftime({data.q(column)}, '%Y-%m')"
    found = data.sql(f"SELECT {month} AS m, sum({data.w}) FROM t WHERE {data.q(column)} IS NOT NULL AND {data.w} > 0 GROUP BY 1 ORDER BY 1")
    if len(found) > MAX_GROUPS:
        raise AnalysisError(f"the column {column} covers {len(found)} months; a table like this can show at most {MAX_GROUPS}")
    pairs = _pairs(data, value, month) if value else {}
    rows, before = [], None
    for m, w in found:
        f = _weighted(pairs[m]) if value and m in pairs else None
        now = (f["sum"] if f else None) if value else Decimal(w)
        with decimal.localcontext(prec=80):
            change = "" if before in (None, 0) or now is None else f"{100 * (now - before) / abs(before):+.1f}"
        rows.append([m, _count(Decimal(w))] + ([exact(f["sum"]) if f else "", num(f["mean"]) if f else ""] if value else []) + [change])
        before = now
    columns = _words("Month", "Weighted count", *(("Sum", "Mean") if value else ()), "Change, percent")
    return {"title": f"{value} / {column}" if value else column, "columns": columns, "rows": rows,
            "notes": ["the change is from the month listed above; a month with no rows is not listed"],
            "chart": {"categories": [r[0] for r in rows],
                      "series": [{"name": {"t": "Sum" if value else "Weighted count"}, "values": [float(r[2 if value else 1] or 0) for r in rows]}]}}


def _w_correlation(data, **_):
    notes = []
    columns = [c for c in _numeric(data, notes) if c != data.weight]
    if len(columns) < 2:
        raise AnalysisError("a correlation needs at least two columns of numbers")
    spreads = {c: data.centred(c)[0] for c in columns}
    w = f"CAST({data.w} AS DOUBLE)"
    rows = []
    for a in columns:
        line = [a]
        for b in columns:
            x, y = spreads[a], spreads[b]
            both = f"{x} IS NOT NULL AND {y} IS NOT NULL AND {w} > 0"
            means = data.sql(f"SELECT sum({w} * {x}) / sum({w}), sum({w} * {y}) / sum({w}) FROM t WHERE {both}")[0]
            r = None
            if means[0] is not None:
                dx, dy = f"({x} - ({means[0]!r}))", f"({y} - ({means[1]!r}))"
                xy, xx, yy = data.sql(f"SELECT sum({w} * {dx} * {dy}), sum({w} * {dx} * {dx}), sum({w} * {dy} * {dy}) FROM t WHERE {both}")[0]
                r = max(-1.0, min(1.0, xy / math.sqrt(xx * yy))) if xx and yy else None
            line.append(num(r, 3))
        rows.append(line)
    notes.append("1 means the two rise together, -1 that one falls as the other rises, 0 no straight-line link; a link is not a cause")
    return {"title": "", "columns": _words("Column") + columns, "rows": rows, "notes": notes}


_MAKERS = {"frequencies": _frequencies, "describe": _describe, "crosstab": _crosstab, "groups": _groups, "months": _months, "correlation": _correlation}
_WEIGHTED = {"frequencies": _w_frequencies, "describe": _w_describe, "crosstab": _w_crosstab, "groups": _w_groups, "months": _w_months,
             "correlation": _w_correlation}


def make_table(run, doc, kind, column=None, by=None, value=None, weight=None):
    """run: the run folder; doc: its result.json. Raises AnalysisError with a message for the person."""
    if not isinstance(kind, str) or kind not in _MAKERS:
        raise AnalysisError("unknown kind of table")
    tmp = tempfile.mkdtemp(prefix="tables-", dir=Path(run))
    data = None
    try:
        data = _Data(Path(run), doc, tmp)
        if not weight:
            return _MAKERS[kind](data, column=column, by=by, value=value)
        data.weigh(weight)
        if weight in (column, by, value):
            raise AnalysisError("the weight column cannot also be a column of the table")
        found = _WEIGHTED[kind](data, column=column, by=by, value=value)
        found["notes"] = data.weight_notes() + found["notes"]
        return found
    finally:
        if data is not None:
            data.con.close()
        shutil.rmtree(tmp, ignore_errors=True)
