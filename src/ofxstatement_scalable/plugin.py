# ofxstatement-scalable - Scalable Capital statement plugin for ofxstatement
# Copyright (C) 2026  Eduard Ralph
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""
Scalable Capital Cash Account Statement parser for ofxstatement.

Supports PDF statements issued in English and German.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal

import pdfplumber
from ofxstatement.exceptions import ParseError
from ofxstatement.parser import StatementParser
from ofxstatement.plugin import Plugin
from ofxstatement.statement import Statement, StatementLine

from ofxstatement_scalable import MEMO_FORMAT_VERSION, plugin_version

logger = logging.getLogger(__name__)

DATE_FMT = "%d.%m.%Y"

# --- document type detection ------------------------------------------------
_DOCTYPE_CASH_RE = re.compile(r"^(?:Cash Account Statement|Kontoauszug)$", re.MULTILINE)
_DOCTYPE_SECURITIES_RE = re.compile(
    r"^(?:Securities Account Statement|Depotauszug)$", re.MULTILINE
)

# --- transaction row --------------------------------------------------------
# DD.MM.YYYY  DD.MM.YYYY  <description>  [+-]N,NNN.NN EUR   (English locale)
# DD.MM.YYYY  DD.MM.YYYY  <description>  [+-]N.NNN,NN EUR   (German locale)
# English "1,234.56" / German "1.234,56"; thousands separators are optional
# ("1234.56", "1234,56") but must differ from the decimal separator.
_AMOUNT = (
    r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}" r"|(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2})"
)
_TX_RE = re.compile(
    r"^(\d{2}\.\d{2}\.\d{4})\s+(\d{2}\.\d{2}\.\d{4})\s+(.+?)\s+("
    + _AMOUNT
    + r")\s+EUR\s*$"
)

# Inside the transaction table every line that starts with a date must be a
# complete row (_TX_RE).  Anything else -- drifted amount format, a row whose
# amount was split onto the next line -- makes the statement incomplete, and
# the parser rejects it rather than guess.
_CANDIDATE_TX_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4}\b")
# Booking date + value date: the start of every transaction row, wherever it
# appears in the document.
_ROW_SHAPED_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4}\s+\d{2}\.\d{2}\.\d{4}\b")

# --- table header (EN / DE) -------------------------------------------------
# When seen, we enter (or re-enter) the transaction table.
_TABLE_HEADER_RE = re.compile(
    r"^(?:Booking Value date Description Amount"
    r"|Buchung Wertstellung Beschreibung Betrag)$"
)

# --- true end of transaction table ------------------------------------------
# "Distribution of your deposits" page (EN/DE) and empty-statement notice.
_TABLE_END_RE = re.compile(
    r"^(?:Distribution of your deposits"
    r"|Verteilung Ihrer Einlagen"
    r"|No account movements"
    r"|Keine Kontobewegungen"
    r"|If you use Credit"
    r"|Wenn Sie Kredit nutzen)"  # DE equivalent
)

# --- structural lines to skip inside the table area -------------------------
# Page headers/footers that repeat on every page but carry no transaction data.
_STRUCTURAL_RE = re.compile(
    r"^(?:"
    r"Scalable Capital Bank GmbH"
    r"|Seitzstraße 8e"
    r"|80538 M"
    r"|HRB \d"
    r"|Registry Court"
    r"|Sales tax"
    r"|Managing Directors"
    r"|Geschäftsführer"  # DE: managing directors footer
    r"|Aufsichtsrat"  # DE: supervisory board footer
    r"|Supervisory Board"
    r"|Florian Prucker"
    r"|Dirk Franzmeyer"
    r"|Patrick Olson"
    r"|Cash Account Statement"
    r"|Kontoauszug"  # DE: page title
    r"|Period \d{2}\.\d{2}"
    r"|Zeitraum \d{2}\.\d{2}"  # DE: period header
    r"|Document no\."
    r"|Dokument-?Nr\.?"  # DE: document number
    r"|Clearing account"
    r"|Verrechnungskonto"  # DE: clearing account label
    r"|Balance on \d{2}\.\d{2}"
    r"|Kontostand am \d{2}\.\d{2}"  # DE: balance label
    r"|Saldo am \d{2}\.\d{2}"  # DE: balance label (alt)
    r"|\d+ / \d+$"  # page number
    r")"
)


# ---------------------------------------------------------------------------
# Transaction type map
#
# Entries marked ★ are confirmed against real statements (2025–2026).
# Entries marked ○ are best-effort additions for descriptions not yet
# observed in available statements — see README caveats.
#
# Matching is case-insensitive prefix matching on the description field.
# ---------------------------------------------------------------------------
TXN_TYPE_MAP: list[tuple[str, str]] = [
    # ── Securities ─────────────────────────────────────────────────────────
    ("Buy of a financial instrument", "DEBIT"),  # ★ ETF / fund purchase
    ("Sell of a financial instrument", "CREDIT"),  # ○ ETF / fund sale
    ("Savings plan execution", "DEBIT"),  # ○ savings plan buy
    ("Kauf eines Finanzinstruments", "DEBIT"),  # ○ DE: purchase
    ("Verkauf eines Finanzinstruments", "CREDIT"),  # ○ DE: sale
    ("Sparplanausführung", "DEBIT"),  # ○ DE: savings plan execution
    # ── Cash account movements ─────────────────────────────────────────────
    ("Credit transfer", "XFER"),  # ★ incoming bank transfer
    ("Direct debit", "DIRECTDEBIT"),  # ★ savings-plan SEPA pull
    ("Withdrawal from cash account", "XFER"),  # ★ cash-out to linked bank
    ("Deposit to cash account", "XFER"),  # ○ cash-in from linked bank
    ("Überweisung", "XFER"),  # ○ DE: bank transfer
    ("Gutschrift", "XFER"),  # ○ DE: incoming credit
    ("Lastschrift", "DIRECTDEBIT"),  # ○ DE: SEPA direct debit
    ("Abbuchung", "XFER"),  # ○ DE: debit / withdrawal
    ("Abhebung vom Geldkonto", "XFER"),  # ★ DE: cash-out to linked bank
    ("Auszahlung", "XFER"),  # ○ DE: withdrawal
    ("Einzahlung", "XFER"),  # ○ DE: deposit
    # ── Income ─────────────────────────────────────────────────────────────
    ("Received interest", "INT"),  # ★ PRIME+ / money-market interest
    ("Dividend", "DIV"),  # ○ dividend payment
    ("Erhaltene Zinsen", "INT"),  # ★ DE: PRIME+ / Tagesgeld interest
    ("Zinsgutschrift", "INT"),  # ○ DE: interest credit
    ("Zinsen", "INT"),  # ○ DE: interest
    ("Dividende", "DIV"),  # ○ DE: dividend
    # ── Fees and taxes ─────────────────────────────────────────────────────
    ("Trade fee", "SRVCHG"),  # ★ per-trade brokerage fee
    ("Vorabpauschale", "DEBIT"),  # ★ DE advance lump-sum fund tax
    ("Advance lump-sum tax", "DEBIT"),  # ○ EN: Vorabpauschale equivalent
    ("Account fee", "SRVCHG"),  # ○ account maintenance fee
    ("Handelsgebühr", "SRVCHG"),  # ○ DE: trading fee
    ("Transaktionsgebühr", "SRVCHG"),  # ○ DE: transaction fee
    ("Kontoführungsgebühr", "SRVCHG"),  # ○ DE: account fee
    # ── Tax withholding and adjustments ────────────────────────────────────
    ("Withholding tax", "DEBIT"),  # ○ capital gains tax deduction
    ("Tax refund", "CREDIT"),  # ○ tax correction / refund
    ("Tax correction", "CREDIT"),  # ○ tax adjustment
    ("Tax optimisation", "CREDIT"),  # ○ tax loss harvesting refund
    ("Kapitalertragsteuer", "DEBIT"),  # ○ DE: capital gains tax
    ("Solidaritätszuschlag", "DEBIT"),  # ○ DE: solidarity surcharge
    ("Kirchensteuer", "DEBIT"),  # ○ DE: church tax
    ("Steuererstattung", "CREDIT"),  # ○ DE: tax refund
    ("Steueroptimierung", "CREDIT"),  # ○ DE: tax optimisation
    ("Steuerkorrektor", "CREDIT"),  # ○ DE: tax correction
    # ── Bonus / promotional ───────────────────────────────────────────────
    ("Bonus", "CREDIT"),  # ○ sign-up / referral bonus
    ("Prämie", "CREDIT"),  # ○ DE: promotional credit
]


def _txn_type(description: str) -> str:
    """Map a transaction description to an OFX transaction type.

    Uses case-insensitive prefix matching against TXN_TYPE_MAP.
    Logs a warning and returns 'OTHER' for unknown descriptions.
    """
    lower = description.lower()
    for prefix, ttype in TXN_TYPE_MAP:
        if lower.startswith(prefix.lower()):
            return ttype
    logger.warning("Unknown transaction type: %r — add to TXN_TYPE_MAP?", description)
    return "OTHER"


def _make_id(date: datetime, amount: Decimal, memo: str, seq: int) -> str:
    """Stable 16-hex-char transaction ID derived from key fields.

    Includes a sequence number to distinguish transactions that share the
    same date, amount, and memo (e.g. multiple identical ETF purchases).
    """
    raw = f"{date.isoformat()}|{amount}|{seq}|{memo}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _parse_amount(s: str) -> Decimal:
    """Parse an English- or German-locale amount with exactly two decimals.

    The character three positions from the end is the decimal separator;
    the other one is the thousands separator.

    Examples: '+602.96', '-13,864.86', '14,466.34', '0.00' (EN);
    '-245,36', '+1.234,56', '13.756,76' (DE)
    """
    s = s.strip()
    if len(s) >= 3 and s[-3] == ",":
        return Decimal(s.replace(".", "").replace(",", "."))
    return Decimal(s.replace(",", ""))


class ScalablePlugin(Plugin):
    """Scalable Capital statement plugin"""

    def get_parser(self, filename: str) -> ScalableParser:
        mode = str(self.settings.get("opening_balance", "printed")).strip().lower()
        if mode not in OPENING_BALANCE_MODES:
            raise ValueError(
                f"opening_balance must be one of {', '.join(OPENING_BALANCE_MODES)}, "
                f"not {mode!r}"
            )
        return ScalableParser(filename, opening_balance=mode)


# "printed": a statement whose printed balances don't reconcile is rejected.
# "derive":  the opening balance is derived from the closing balance instead.
#            Only for consumers that check each closing balance against the
#            next statement or their own books: a single file cannot tell
#            a misprinted opening balance from a lost transaction.
OPENING_BALANCE_MODES = ("printed", "derive")


class ScalableParser(StatementParser[str]):
    def __init__(self, filename: str, opening_balance: str = "printed") -> None:
        super().__init__()
        if opening_balance not in OPENING_BALANCE_MODES:
            raise ValueError(f"unknown opening_balance mode {opening_balance!r}")
        self.filename = filename
        self.opening_balance = opening_balance

    def parse(self) -> Statement:
        # Version line first so the user reading the convert output can
        # confirm which install of the plugin actually ran (helps when
        # several checkouts / pip / pipx installs coexist).
        logger.info(
            "ofxstatement-scalable version %s (memo format %d)",
            plugin_version(),
            MEMO_FORMAT_VERSION,
        )
        logger.info("Parsing %s", self.filename)
        self.statement = Statement()
        self.statement.currency = "EUR"
        self.statement.account_type = "CHECKING"
        self._unmatched_candidates: list[str] = []

        try:
            pdf_cm = pdfplumber.open(self.filename)
        except Exception as exc:
            raise ParseError(
                0,
                f"{self.filename!r} could not be opened as a PDF.",
            ) from exc

        with pdf_cm as pdf:
            n_pages = len(pdf.pages)
            pages_text = []
            total_lines = 0
            for i, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                page_lines = len(text.splitlines())
                total_lines += page_lines
                logger.debug("  Page %d/%d: %d lines", i, n_pages, page_lines)
                pages_text.append(text)
        logger.info("PDF: %d page(s), %d lines total", n_pages, total_lines)

        full_text = "\n".join(pages_text)

        if _DOCTYPE_SECURITIES_RE.search(full_text):
            raise ParseError(
                0,
                "Securities Account Statements are not supported — "
                "please use a Cash Account Statement PDF.",
            )
        if not _DOCTYPE_CASH_RE.search(full_text):
            raise ParseError(
                0,
                "Unrecognised Scalable Capital document. "
                "Expected a Cash Account Statement PDF.",
            )

        self._parse_header(full_text)
        self._parse_transactions(full_text)
        self._sanity_check(full_text)

        logger.info("Done: %d transaction(s)", len(self.statement.lines))
        return self.statement

    def _parse_header(self, text: str) -> None:
        # IBAN and BIC — language-independent DE IBAN pattern
        m = re.search(r"(DE\d{20})\s+\(([\w]+)\)", text)
        if m:
            self.statement.account_id = m.group(1)
            self.statement.bank_id = m.group(2)
            masked = m.group(1)[:4] + "…" + m.group(1)[-4:]
            logger.debug("IBAN found: %s, BIC: %s", masked, m.group(2))
        else:
            logger.warning("IBAN/BIC not found — account_id will be unset")

        # Period: EN "Period" / DE "Zeitraum"
        m = re.search(
            r"(?:Period|Zeitraum)\s+(\d{2}\.\d{2}\.\d{4})\s+-\s+(\d{2}\.\d{2}\.\d{4})",
            text,
        )
        if m:
            self.statement.start_date = datetime.strptime(m.group(1), DATE_FMT)
            self.statement.end_date = datetime.strptime(m.group(2), DATE_FMT)
            logger.debug("Period: %s – %s", m.group(1), m.group(2))
        else:
            raise ParseError(0, f"{self.filename}: statement period not found")

        # Balances: EN "Balance on" / DE "Kontostand am" / "Saldo am".  Every
        # statement prints exactly two: on the first and the last day of the
        # period.  Without both the statement cannot be checked, so reject it.
        balance_re = re.compile(
            r"(?:Balance on|Kontostand am|Saldo am)"
            r"\s+(\d{2}\.\d{2}\.\d{4})\s+(" + _AMOUNT + r")\s+EUR"
        )
        balances = balance_re.findall(text)
        expected_dates = [m.group(1), m.group(2)]
        if [date for date, _ in balances] != expected_dates:
            raise ParseError(
                0,
                f"{self.filename}: expected balances on {expected_dates[0]} and "
                f"{expected_dates[1]}, found dates {[d for d, _ in balances]}",
            )
        self.statement.start_balance = _parse_amount(balances[0][1])
        # Kept separately: _sanity_check may replace start_balance with a
        # value derived from the end balance (see there).
        self.printed_start_balance: Decimal | None = self.statement.start_balance
        self.statement.end_balance = _parse_amount(balances[1][1])
        logger.debug(
            "Balances: start=%s end=%s",
            self.statement.start_balance,
            self.statement.end_balance,
        )

    def _parse_transactions(self, text: str) -> None:
        """Scan all lines, entering transaction-table mode at each table header.

        The header "Booking Value date Description Amount" (or its German
        equivalent) is repeated on every page that contains transactions.
        Structural header/footer lines within the table area are silently
        skipped.  The scan stops when a "Distribution of your deposits" section
        or an empty-statement notice is encountered.
        """
        in_table = False
        pending: dict | None = None
        txn_seq = 0

        for line in text.split("\n"):
            # Table header — enter (or re-enter) table mode
            if _TABLE_HEADER_RE.match(line):
                in_table = True
                logger.debug("Entered transaction table")
                continue

            if not in_table:
                continue

            # True end of transaction data
            if _TABLE_END_RE.match(line):
                logger.debug("End of transaction table")
                break

            m = _TX_RE.match(line)
            if m:
                if pending is not None:
                    sl = self._emit(pending, txn_seq)
                    if sl is not None:
                        self.statement.lines.append(sl)
                txn_seq += 1
                pending = {
                    "booking": m.group(1),
                    "value": m.group(2),
                    "description": m.group(3).strip(),
                    "amount_str": m.group(4),
                    "continuation": [],
                }
                logger.debug(
                    "Txn #%d: %s %s %s",
                    txn_seq,
                    m.group(1),
                    m.group(3).strip().split()[0],
                    m.group(4),
                )
            elif pending is not None:
                if _STRUCTURAL_RE.match(line):
                    logger.debug("Skipped structural line: %r", line[:60])
                    continue
                if _CANDIDATE_TX_RE.match(line):
                    self._unmatched_candidates.append(line)
                stripped = line.strip()
                if stripped:
                    pending["continuation"].append(stripped)
                    logger.debug(
                        "Continuation for txn #%d (now %d lines)",
                        txn_seq,
                        len(pending["continuation"]),
                    )
            else:
                stripped = line.strip()
                if stripped and not _STRUCTURAL_RE.match(line):
                    if _CANDIDATE_TX_RE.match(line):
                        self._unmatched_candidates.append(line)
                    logger.debug(
                        "Skipped unrecognised line in table (no pending txn): %r",
                        line[:80],
                    )

        if pending is not None:
            sl = self._emit(pending, txn_seq)
            if sl is not None:
                self.statement.lines.append(sl)

    def _emit(self, t: dict, seq: int) -> StatementLine | None:
        """Convert a parsed transaction dict to a StatementLine."""
        booking_date = datetime.strptime(t["booking"], DATE_FMT)
        value_date = datetime.strptime(t["value"], DATE_FMT)
        amount = _parse_amount(t["amount_str"])

        description = t["description"]
        ttype = _txn_type(description)

        # Payee: the description text (e.g. "Buy of a financial instrument")
        # Memo: description + continuation lines for full detail
        memo = description
        if t["continuation"]:
            memo += " | " + " | ".join(t["continuation"])

        line = StatementLine()
        line.date = booking_date
        line.date_user = value_date
        line.payee = description
        line.memo = memo
        line.amount = amount
        line.trntype = ttype
        line.id = _make_id(booking_date, amount, memo, seq)

        if booking_date != value_date:
            logger.debug(
                "  Value date differs: booked=%s valued=%s",
                booking_date.strftime(DATE_FMT),
                value_date.strftime(DATE_FMT),
            )

        logger.debug(
            "  → %s %s payee=%r amount=%s",
            ttype,
            booking_date.strftime(DATE_FMT),
            description,
            amount,
        )
        return line

    def _check_all_rows_parsed(self, text: str) -> None:
        """Every row-shaped line in the document must have become a row.

        Catches rows outside a recognised table (e.g. a drifted table
        header), which the table scan never looks at.
        """
        row_shaped = [line for line in text.split("\n") if _ROW_SHAPED_RE.match(line)]
        if len(row_shaped) != len(self.statement.lines):
            raise ParseError(
                0,
                f"{self.filename}: {len(row_shaped)} row-shaped line(s) but "
                f"{len(self.statement.lines)} parsed transaction(s) — rows "
                "outside a recognised transaction table?",
            )

    def _sanity_check(self, text: str) -> None:
        """Reject incomplete statements; reconcile the balances."""
        stmt = self.statement

        candidates = getattr(self, "_unmatched_candidates", [])
        if candidates:
            raise ParseError(
                0,
                f"{self.filename}: {len(candidates)} unparsed transaction "
                f"row(s) in the table, e.g. {candidates[0][:100]!r} — the "
                "statement would be incomplete (format drift or a row split "
                "across lines).",
            )
        self._check_all_rows_parsed(text)

        if stmt.start_balance is not None and stmt.end_balance is not None:
            total = sum(
                (line.amount for line in stmt.lines if line.amount is not None),
                Decimal(0),
            )
            expected_end = stmt.start_balance + total
            diff = stmt.end_balance - expected_end
            # Scalable has printed the balance "on" the first day of the
            # period in two meanings: before that day's bookings (it then
            # equals the previous statement's closing balance), and, on older
            # statements, after them. The second reconciles once the first
            # day's bookings are left out; the opening balance is then the
            # printed one minus those bookings.
            first_day = sum(
                (
                    line.amount
                    for line in stmt.lines
                    if line.amount is not None and line.date == stmt.start_date
                ),
                Decimal(0),
            )
            if abs(diff) > Decimal("0.005") and abs(diff + first_day) <= Decimal(
                "0.005"
            ):
                # The statement's own balances then cannot check the first
                # day's bookings: only the previous closing balance can.
                logger.warning(
                    "The balance printed for %s is after that day's bookings "
                    "(%s); opening balance %s. This statement cannot check the "
                    "first day's bookings: compare the opening balance with "
                    "the previous statement's closing balance.",
                    stmt.start_date.strftime(DATE_FMT) if stmt.start_date else "?",
                    first_day,
                    stmt.start_balance - first_day,
                )
                stmt.start_balance -= first_day
                diff = Decimal(0)
            if abs(diff) > Decimal("0.005"):
                if self.opening_balance != "derive":
                    raise ParseError(
                        0,
                        f"{self.filename}: start {stmt.start_balance} + "
                        f"{len(stmt.lines)} transaction(s) {total} = "
                        f"{expected_end}, but the end balance is "
                        f"{stmt.end_balance} (diff={diff}), also when the "
                        "printed opening balance is read as after the first "
                        "day's bookings. Set opening_balance = derive if your "
                        "books check each closing balance.",
                    )
                if not stmt.lines:
                    # Nothing parsed although the balance moved: the table was
                    # not recognised.  Never paper over that.
                    raise ParseError(
                        0,
                        f"{self.filename}: balance changed by {diff} but no "
                        "transactions were parsed — the transaction table was "
                        "not recognised.",
                    )
                # Neither reading of the printed opening balance reconciles.
                # The caller opted in to trusting the closing balance, which
                # it verifies against its own books.
                derived_start = stmt.end_balance - total
                logger.warning(
                    "Balance check failed: start=%s + sum(%d txns)=%s = %s, "
                    "but parsed end=%s (diff=%s). Using start balance %s "
                    "derived from the end balance — verify it against the "
                    "previous statement's end balance.",
                    stmt.start_balance,
                    len(stmt.lines),
                    total,
                    expected_end,
                    stmt.end_balance,
                    diff,
                    derived_start,
                )
                stmt.start_balance = derived_start

    def split_records(self) -> Iterator[str]:
        return iter([])

    def parse_record(self, line: str) -> StatementLine | None:
        return None
