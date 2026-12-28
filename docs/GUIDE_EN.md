# datapipe: the guide

[Українською](GUIDE_UK.md)

datapipe checks the tables that reach you. It finds the rows with errors, says what is wrong with them, and gives you a clean file. From that you can make tables and a presentation.

Everything runs on your computer. Your original file is never changed and never sent anywhere.

- [Part 1. For everyone](#part-1-for-everyone)
- [Part 2. For professionals](#part-2-for-professionals)

This guide describes version 0.3.0. For installing, see [INSTALL.md](INSTALL.md).

---

## Part 1. For everyone

### What you can do

| I want to | What to do |
| --- | --- |
| Check a file | Choose it and press **Check my file** |
| See which rows are bad | Download the Excel file afterwards: the reasons are in it |
| Get percentages or averages | The **Tables and calculations** section |
| Not sure what to count | The **What can be done with this file** block, then **Show** |
| Make slides | **Add this table to the presentation**, then **Download the presentation (.pptx)** |
| Collect data from people | **Empty Excel form to hand out** |

### A check in three steps

1. **Choose your file.** Excel (.xlsx, .xlsm, .xls), SPSS (.sav, .zsav), CSV, TSV, JSON and SQL dumps work. Save .xlsb files as .xlsx first.
2. **Say what is in it.** If it holds names, e-mail addresses or phone numbers, choose the second option and they are hidden in the results.
3. **Type your name.** It goes into the log.

For a kind of file the program has not seen, press **Next: look at the columns**. It suggests what each column should hold; you correct it and press **Looks right: save**. You do this once for each kind of file.

To try it without your own data, press **Create a fake sample file to try**.

### What you get

- The **good rows** in a clean file.
- The **rows set aside**, each with its reason. Correct them in your own file and check it again.
- An **Excel file** with everything together.

The program never repairs anything silently. It tells you a value is wrong, and you decide.

### An empty form to fill in

When the data still has to be collected:

1. Open **Empty Excel form to hand out**.
2. Choose the rules of the columns and download the form.
3. Send it to whoever fills it in. It has hints and lists to choose from.
4. Check the filled file like any other.

Lists in Excel can be bypassed, for example by pasting copied text. Always check a filled form.

### Chi-square in plain words

It answers one question: is the difference between groups real, or could it be chance? Below a cross-table the program says the answer in an ordinary sentence. It does not say why the groups differ.

---

## Part 2. For professionals

### The rules of the columns (schema)

A schema is a JSON file. Types: `string`, `integer`, `decimal`, `date`, `boolean`.

| Key | Meaning |
| --- | --- |
| `name`, `type` | name (ASCII letters, digits, `_`) and type |
| `source` | the column's name in the file, when it differs (Cyrillic, spaces) |
| `required`, `unique`, `pii` | must be filled in, no repeats, personal data |
| `min`, `max` | limits for numbers and dates |
| `scale` | decimal places of a `decimal` |
| `format` | date format, `%Y-%m-%d` by default |
| `pattern`, `max_length` | regular expression and text length |
| `allowed` | list of permitted values |

The app's page changes the type, `required`, `unique` and `pii`. Add the other keys in the file. See `examples/`.

### Three policy tiers

| Policy | Personal data | Bad rows |
| --- | --- | --- |
| `low` | kept | set aside |
| `business` | masked | more than 5 % stop the run |
| `regulated` | masked | any stops the run |

A row is set aside when a required value is missing, a value is of the wrong type, out of range, not in the allowed list, too long or not
matching its pattern, repeated where it must be unique, or the line itself is broken. A whole run stops when a required column or every usable
row is missing; under `business` also when more than 5 % of rows are bad or the column rules are not confirmed; under `regulated` on any bad
row, any unknown column, or no saved column rules. A finished `regulated` result has to be checked and confirmed. The person who ran the file
may confirm it; the audit log records that it was the same person, so this is not an independent check.

### Command line

```
datapipe infer data.csv > schema.json
datapipe --workdir work run data.csv --policy business --schema schema.json --actor olena
datapipe form schema.json -o form.xlsx
datapipe --workdir work deck RUN_ID --table frequencies:region --table crosstab:sex:q1
datapipe --workdir work sav RUN_ID
datapipe --workdir work signoff RUN_ID --reviewer ivan
datapipe --workdir work verify-audit
```

`--workdir` goes before the command name. All options: `datapipe run --help`.

Exit codes of `run`: `0` done or waiting for sign-off, `1` failed, `2` blocked by the rules, `3` the schema has to be confirmed first.

### How accuracy is kept

- Figures in tables are computed exactly, not as floating point. Spreads and correlations are the exception.
- The column summary is computed twice, in two ways, and the results are compared.
- The checksum of `clean.csv` is recorded. If the file is changed, no table, SPSS file or presentation is made from it.
- Every run is written to a log in which changes show.

### Big files

CSV and TSV files above 100 MB are read in chunks: memory stays flat, disk space is needed instead. Excel, SPSS and JSON are loaded whole and need about 25 times their size in memory.

### What it does not do

- Multiple-response questions, recoding and calculated columns.
- Significance tests between column percentages, regression.
- Reading PDF, Parquet or .xlsb.
- Verifying who signs a run off: the person types the name.

Nothing is code-signed, so Windows and Mac warn about an unknown publisher. See [INSTALL.md](INSTALL.md). Technical details and known limitations: [README.md](../README.md).
