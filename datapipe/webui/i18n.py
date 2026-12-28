"""Interface languages. English is the source language and is written in the page itself: every fixed piece of program text goes
through t('English sentence {0}', value) in page.py, and the English sentence is the key. A language here is a table from those
sentences to its own wording, keeping the {0}, {1} placeholders. A sentence that is missing from a table is shown in English, never
as a blank or an error.

Only program text is translated. Column names, file names, notes and a model's answers are data and are shown as they are.
Not translated (yet): the files a run writes (report.md, quarantine reasons, the audit log), the command line, and the reasons
the checks give for one row; they stay English so that a report reads the same wherever it is opened.
"""
import json
import re

from .i18n_uk import UK

LANGUAGES = ("system", "en", "uk")
TABLES = {"uk": UK}


def translate(message, language):
    """The page's tm(), for the one file the program writes in the reader's language (a presentation): the whole sentence, or a sentence whose
    {0}, {1} stand for the parts that differ. What has no entry stays as it is."""
    table = TABLES.get(language)
    if table is None or not isinstance(message, str):
        return message
    if message in table:
        return table[message]
    for key in sorted((k for k in table if re.search(r"\{\d+\}", k)), key=len, reverse=True):
        parts = re.split(r"\{(\d+)\}", key)                    # text, number, text, number, ..., text
        found = re.match("^" + "([\\s\\S]+?)".join(map(re.escape, parts[::2])) + "$", message)
        if found:
            said = dict(zip(parts[1::2], found.groups()))
            return re.sub(r"\{(\d+)\}", lambda m: said.get(m.group(1), m.group(0)), table[key])
    return message


def embedded(language="system"):
    """The tables as a JSON object that is safe inside an inline <script>. Choosing English needs none."""
    if language == "en":
        return "{}"
    text = json.dumps(TABLES["uk"], ensure_ascii=False, separators=(",", ":"))
    for raw, safe in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), ("/", "\\/"),
                      (chr(0x2028), "\\u2028"), (chr(0x2029), "\\u2029")):       # line separators end a line in older JavaScript
        text = text.replace(raw, safe)
    return text
