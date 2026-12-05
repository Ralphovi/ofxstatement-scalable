# Changelog

## [Unreleased]

## [0.3.1] - 2026-12-05

### Changed
- The test fixtures use a synthetic IBAN. The code is unchanged from 0.3.0,
  whose release was withdrawn.

## [0.3.0] - 2026-12-05

### Added
- `MEMO_FORMAT_VERSION` (currently 1): the payee/memo format is documented
  in the README, logged with the plugin version, and pinned by a golden test,
  so a change to it is always a deliberate, versioned one.

### Fixed
- Statements whose printed opening balance is the balance **after** the first
  day's bookings (older Scalable statements) are no longer rejected: when the
  bookings reconcile only without the first day's, the opening balance is the
  printed one minus them, with a warning: such a statement cannot check its
  first day's bookings, only the previous statement's closing balance can.
  The balance check is unchanged otherwise.

## [0.2.0] - 2026-11-21

### Fixed
- German-locale statements (`Kontoauszug`, from April 2026 onward) parsed to
  0 transactions: amounts like `-245,36 EUR` / `+1.234,56 EUR` are now read in
  transaction rows and balance lines.
- Amounts of 1000 or more without a thousands separator (`1000.00`,
  `1000,00`) are read again; amounts whose thousands and decimal separators
  are the same (`1,234,56`) are no longer taken as transaction rows.
- German page footers (`Geschäftsführer: …`, `Aufsichtsrat: …`) no longer leak
  into transaction memos.

### Added
- Setting `opening_balance` (`printed` by default, or `derive`). Scalable
  prints the opening balance as of the first value date, so it often
  disagrees with the listed bookings and such statements are rejected. With
  `opening_balance = derive` the start balance is derived from the end
  balance and a warning is logged; the printed value stays available as
  `parser.printed_start_balance`. Derivation is refused when no transaction
  parsed although the balance moved. Use it only if your books check each
  closing balance.

### Changed
- A statement with a date-prefixed line in the transaction table that is not
  a complete row is now rejected in every mode (previously a warning), since
  the converted statement would be incomplete.
- A statement is rejected when the period or either balance line (first and
  last day of the period) is missing, or when a row-shaped line (booking
  date + value date) lies outside a recognised transaction table.
- Transaction types `Erhaltene Zinsen` (INT) and `Abhebung vom Geldkonto`
  (XFER), confirmed against real statements.

## [0.1.2] - 2026-05-08

### Developer tooling
- Added `build` and `twine` to `[project.optional-dependencies].dev` so
  contributors can `python -m build --sdist --wheel` and `twine upload`
  without an extra `pip install`.
- Refreshed `Makefile`: typo-free `.PHONY:` declarations (the previous
  file said `PHONY:` without the leading dot, so the directive did
  nothing); added a `ruff` target and a `package` target (`python3 -m
  build --sdist --wheel`); dropped stale references to `bin/pytest`
  and `setup.py` (the latter was deleted in the pyproject.toml
  migration). Mirrors the cleanup the upstream paypal-2 maintainer
  applied to that plugin.

## [0.1.1] - 2026-05-04

### Added
- `parse()` now logs the installed plugin version as its first INFO
  line. Lets a user reading the convert output confirm which install
  actually ran, without having to drop out and `pip show
  ofxstatement-scalable`. Resolved at runtime via
  `importlib.metadata.version` with a graceful `"unknown"` fallback.

## [0.1.0] - 2026-04-06

### Added
- Initial release: PDF Cash Account Statement parser for Scalable Capital Bank
- IBAN and BIC extraction from the clearing account header line
- Statement period and start/end balance parsing (German locale `1.234,56`)
- Transaction rows parsed from the table (booking date, value date, description, amount)
- Stable transaction IDs (MD5 of booking date / value date / description / amount)
- `CREDIT` / `DEBIT` transaction type assigned from the amount sign
