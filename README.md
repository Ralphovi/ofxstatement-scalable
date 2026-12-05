# Scalable Capital plugin for ofxstatement

Converts **Scalable Capital Bank** cash account statements (PDF) to OFX format
for import into GnuCash, HomeBank, or other personal finance software.

[ofxstatement](https://github.com/kedder/ofxstatement) is a tool to convert
proprietary bank statements to OFX format.

Both **English** and **German** statement PDFs are supported.


## Supported account types

- **Cash Account** (clearing / settlement account, `account_type=CHECKING`)

The PDF must have a text layer (i.e. not a scanned image); all PDFs downloaded
directly from the Scalable Capital client area qualify.


## Input format

Scalable Capital exports a PDF titled *Cash Account Statement*
(or *Kontoauszug* in German) from the client area under
**Documents > Account statements**.

The parser reads the following fields from the PDF:

| Field | Source in PDF |
|-------|---------------|
| Account IBAN | `Clearing account DE… (BIC)` / `Verrechnungskonto DE… (BIC)` |
| Bank BIC | `Clearing account DE… (BIC)` / `Verrechnungskonto DE… (BIC)` |
| Statement period | `Period DD.MM.YYYY – DD.MM.YYYY` / `Zeitraum …` |
| Start balance | `Balance on <start date>` / `Kontostand am …` / `Saldo am …` |
| End balance | `Balance on <end date>` / `Kontostand am …` / `Saldo am …` |
| Booking date | First date column in each transaction row |
| Value date | Second date column in each transaction row |
| Description | Free-text description column |
| Amount | English-locale decimal (`1,234.56` / `-1,234.56`) |


## Transaction types

Transactions are classified by matching the description text against a
built-in type map.  Entries are either **tested** (confirmed against real
Scalable Capital statements, marked ★ in source) or **best-effort** (added
for completeness but not yet verified, marked ○ in source).

### Tested (confirmed against real statements)

| Description prefix | OFX type | Category |
|--------------------|----------|----------|
| Buy of a financial instrument | `DEBIT` | ETF / fund purchase |
| Credit transfer | `XFER` | Incoming bank transfer |
| Direct debit | `DIRECTDEBIT` | Savings-plan SEPA pull |
| Withdrawal from cash account | `XFER` | Cash-out to linked bank |
| Received interest | `INT` | PRIME+ / money-market interest |
| Trade fee | `SRVCHG` | Per-trade brokerage fee |
| Vorabpauschale | `DEBIT` | Advance lump-sum fund tax (DE) |

### Best-effort (not yet verified — help wanted)

| Description prefix | OFX type | Category |
|--------------------|----------|----------|
| Sell of a financial instrument | `CREDIT` | ETF / fund sale |
| Savings plan execution | `DEBIT` | Savings plan buy |
| Deposit to cash account | `XFER` | Cash-in from linked bank |
| Dividend | `DIV` | Dividend payment |
| Advance lump-sum tax | `DEBIT` | Vorabpauschale (EN) |
| Account fee | `SRVCHG` | Account maintenance fee |
| Withholding tax | `DEBIT` | Capital gains tax |
| Tax refund | `CREDIT` | Tax correction / refund |
| Tax correction | `CREDIT` | Tax adjustment |
| Tax optimisation | `CREDIT` | Tax loss harvesting refund |
| Kapitalertragsteuer | `DEBIT` | Capital gains tax (DE) |
| Solidaritätszuschlag | `DEBIT` | Solidarity surcharge (DE) |
| Kirchensteuer | `DEBIT` | Church tax (DE) |
| Bonus | `CREDIT` | Sign-up / referral bonus |

German equivalents are also recognised (Kauf, Verkauf, Lastschrift,
Abbuchung, Zinsen, Sparplanausführung, Steuererstattung, Prämie, etc.).
See `TXN_TYPE_MAP` in `plugin.py` for the full list.

Unrecognised descriptions are logged as a `WARNING` with the prefix
`"Unknown transaction type"` and mapped to `OTHER`.

**If you use Scalable Capital** and encounter a transaction that is
misclassified or falls back to `OTHER`, please
[open an issue](https://github.com/eduralph/ofxstatement-scalable/issues)
and include the description text from your statement (amounts and dates
can be redacted).  This helps promote best-effort entries to tested and
improve the type map for everyone.


## Payee, memo and transaction IDs (memo format 1)

The payee and memo are part of this plugin's output contract: the synthesised
transaction ID is derived from the memo, and a consumer that recognises a
re-converted line by its date, amount and memo relies on both staying the
same. The format is versioned as `MEMO_FORMAT_VERSION` (currently **1**,
logged with the plugin version on every conversion); any change to it bumps
the version and is noted in the CHANGELOG.

A transaction is its row (`booking date  value date  description  amount EUR`)
plus the lines below it up to the next row or the end of the transaction
table (a line beginning `Distribution of your deposits`, `Verteilung Ihrer
Einlagen`, `No account movements`, `Keine Kontobewegungen`, `If you use Credit` or
`Wenn Sie Kredit nutzen`); page headers and footers are skipped, every other line
is stripped and empty ones dropped, in PDF order:

- `NAME` (payee): the row's description, stripped.
- `MEMO`: the description, followed by ` | ` and the continuation lines
  joined with ` | ` when there are any.
- `FITID`: the first 16 hex digits of the SHA-256 of the UTF-8 string
  `<booking date>|<amount>|<n>|<memo>`, where the booking date is the midnight
  datetime in ISO form (`2026-01-02T00:00:00`), the amount the parsed
  decimal with a decimal point, two fractional digits, no grouping and no
  leading `+` (`-150.00`, `2000.00`) and `n` the row's position among the statement's transaction
  rows, counting from 1.

## Installation

### Dependencies

- [ofxstatement](https://github.com/kedder/ofxstatement) — the conversion
  framework this plugin hooks into
- [pdfplumber](https://github.com/jsvine/pdfplumber) — PDF text extraction

Both are declared as package dependencies and installed automatically.

```
pip install ofxstatement-scalable
```

Or from source:

```
git clone https://github.com/eduralph/ofxstatement-scalable
cd ofxstatement-scalable
python -m venv .venv
.venv/bin/pip install -e .
```


## Usage

```
ofxstatement convert -t scalable statement.pdf statement.ofx
```

Multiple files:

```bash
for f in *.pdf; do
    ofxstatement convert -t scalable "$f" "${f%.*}.ofx"
done
```

### Opening balance

Scalable prints a balance "on" the first day of the period in one of two
meanings:

- **before** that day's bookings: it equals the previous statement's closing
  balance (current statements);
- **after** that day's bookings (older statements): the bookings of the
  first day are already in it.

The plugin accepts either: if the listed bookings reconcile only when the
first day's bookings are left out, the opening balance is the printed one
minus those bookings, and a warning is logged. Either way it equals the
previous statement's closing balance. Under the second reading the
statement's own balances cannot check the first day's bookings: a booking of
that day lost in extraction would go unnoticed in this file and shows only as
an opening balance that differs from the previous statement's closing
balance, so compare the two (Beancount `balance` assertions, GnuCash
reconciliation). A statement that reconciles under neither
reading is rejected, because a single file cannot tell that apart from a
transaction the parser missed.

If your books check every closing balance (GnuCash reconciliation, Beancount
`balance` assertions), let the plugin derive the opening balance from the
closing balance instead:

```ini
# ofxstatement edit-config
[scalable]
plugin = scalable
opening_balance = derive
```

```
ofxstatement convert -t scalable statement.pdf statement.ofx
```

Only the closing balance is written to the OFX file (`LEDGERBAL`). In both
modes a statement is rejected when a line in the transaction table starts
with a date but is not a complete row (format drift, or an amount split onto
the next line); with `derive` it is also rejected when the balance moved but
no row parsed. A statement without its period, or without balance lines on
the first and last day of the period, is rejected, as is one with
booking-date/value-date lines outside a recognised transaction table.

To see detailed parsing output (useful for diagnosing issues):

```
ofxstatement -d convert -t scalable statement.pdf statement.ofx
```

The output file uses the account IBAN as the account ID, so GnuCash will
automatically associate it with the correct account on re-import.
GnuCash deduplicates on the transaction ID, so re-importing a file you have
already imported is safe.


## Development setup

```
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest tests/
```


## Contributing

Contributions are welcome.  If you have a Scalable Capital account, you can
help by running your statements through the plugin and reporting any issues:

1. Export your Cash Account Statement PDFs from the Scalable Capital client area
2. Convert them: `ofxstatement -d convert -t scalable statement.pdf statement.ofx`
3. Check the output for `WARNING` lines about unknown transaction types
4. [Open an issue](https://github.com/eduralph/ofxstatement-scalable/issues)
   with the description text (redact amounts and dates if you prefer)

Pull requests that add confirmed (★) entries to `TXN_TYPE_MAP` are especially
appreciated.


## License

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.

Copyright (C) 2026  Eduard Ralph
