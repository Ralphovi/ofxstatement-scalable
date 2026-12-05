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
"""Tests for ofxstatement-scalable plugin."""

from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from ofxstatement.exceptions import ParseError

from ofxstatement_scalable.plugin import (
    ScalableParser,
    ScalablePlugin,
    _parse_amount,
    _txn_type,
)

# ---------------------------------------------------------------------------
# Unit tests for _parse_amount (English locale: comma = thousands, dot = decimal)
# ---------------------------------------------------------------------------


class TestTxnType:
    def test_buy(self):
        assert _txn_type("Buy of a financial instrument") == "DEBIT"

    def test_sell(self):
        assert _txn_type("Sell of a financial instrument") == "CREDIT"

    def test_credit_transfer(self):
        assert _txn_type("Credit transfer") == "XFER"

    def test_direct_debit(self):
        assert _txn_type("Direct debit") == "DIRECTDEBIT"

    def test_withdrawal(self):
        assert _txn_type("Withdrawal from cash account") == "XFER"

    def test_received_interest(self):
        assert _txn_type("Received interest") == "INT"

    def test_trade_fee(self):
        assert _txn_type("Trade fee") == "SRVCHG"

    def test_vorabpauschale(self):
        assert _txn_type("Vorabpauschale") == "DEBIT"

    def test_case_insensitive(self):
        assert _txn_type("BUY OF A FINANCIAL INSTRUMENT") == "DEBIT"

    def test_unknown_returns_other(self):
        assert _txn_type("Something entirely new") == "OTHER"

    # German entries
    def test_de_buy(self):
        assert _txn_type("Kauf eines Finanzinstruments") == "DEBIT"

    def test_de_withdrawal(self):
        assert _txn_type("Abbuchung vom Cashkonto") == "XFER"

    def test_de_direct_debit(self):
        assert _txn_type("Lastschrift") == "DIRECTDEBIT"

    def test_de_interest(self):
        assert _txn_type("Zinsgutschrift") == "INT"


class TestParseAmount:
    def test_zero(self):
        assert _parse_amount("0.00") == Decimal("0.00")

    def test_simple(self):
        assert _parse_amount("12.34") == Decimal("12.34")

    def test_thousands(self):
        assert _parse_amount("1,234.56") == Decimal("1234.56")

    def test_negative(self):
        assert _parse_amount("-99.99") == Decimal("-99.99")

    def test_negative_thousands(self):
        assert _parse_amount("-13,864.86") == Decimal("-13864.86")

    def test_positive_sign(self):
        assert _parse_amount("+1,000.00") == Decimal("1000.00")


# ---------------------------------------------------------------------------
# Integration-style tests using synthetic extracted text matching the real PDF
# ---------------------------------------------------------------------------

# Single-page English statement (baseline)
SAMPLE_TEXT = """\
Scalable Capital Bank GmbH • Seitzstraße 8e • 80538 Munich • Germany
Cash Account Statement
Period 01.12.2025 - 31.12.2025
Document no. 2617395264
Clearing account DE19120700700756225027 (DEUTDEFFXXX)
Balance on 01.12.2025 14,466.34 EUR
Balance on 31.12.2025 1,204.44 EUR
Booking Value date Description Amount
01.12.2025 03.12.2025 Buy of a financial instrument -200.50 EUR
6.25 pcs. Xtrackers S&P 500 Swap II (Acc) (IE000HY30YW6)
01.12.2025 03.12.2025 Buy of a financial instrument -50.12 EUR
0.67 pcs. Xtrackers MSCI Pacific ex Japan Screened (Acc) (LU0322252338)
01.12.2025 03.12.2025 Buy of a financial instrument -50.12 EUR
0.24 pcs. Amundi JPX Nikkei 400 (Acc) (LU1681038912)
03.12.2025 03.12.2025 Withdrawal from cash account -13,864.86 EUR
29.12.2025 30.12.2025 Direct debit +602.96 EUR
Scalable Capital Bank GmbH HRB 217778 Managing Directors: ...
"""

# Two-page English statement: table header + footer repeat between pages
MULTIPAGE_TEXT = """\
Scalable Capital Bank GmbH • Seitzstraße 8e • 80538 Munich • Germany
Cash Account Statement
Period 01.11.2025 - 30.11.2025
Clearing account DE19120700700756225027 (DEUTDEFFXXX)
Balance on 01.11.2025 2,616.34 EUR
Balance on 30.11.2025 15,067.82 EUR
Booking Value date Description Amount
01.11.2025 01.11.2025 Credit transfer +2,000.00 EUR
03.11.2025 05.11.2025 Buy of a financial instrument -200.00 EUR
6.13 pcs. Xtrackers S&P 500 Swap II (Acc) (IE000HY30YW6)
Scalable Capital Bank GmbH HRB 217778 Managing Directors: Supervisory Board: Page
Seitzstraße 8e Registry Court: Munich Local Court Florian Prucker, Martin Krebs, Patrick Olson (Chairman)
80538 München Sales tax ID: DE300434774 Dirk Franzmeyer 1 / 2
Cash Account Statement
Period 01.11.2025 - 30.11.2025
Booking Value date Description Amount
03.11.2025 05.11.2025 Buy of a financial instrument -75.00 EUR
1.14 pcs. Xtrackers MSCI Emerging Markets (Acc) (IE00BTJRMP35)
26.11.2025 27.11.2025 Direct debit +601.48 EUR
Scalable Capital Bank GmbH HRB 217778 Managing Directors: Supervisory Board: Page
Seitzstraße 8e Registry Court: Munich Local Court Florian Prucker, Martin Krebs, Patrick Olson (Chairman)
80538 München Sales tax ID: DE300434774 Dirk Franzmeyer 2 / 2
Cash Account Statement
Period 01.11.2025 - 30.11.2025
Distribution of your deposits
on the value date 30.11.2025
"""

# German-language statement
GERMAN_TEXT = """\
Scalable Capital Bank GmbH • Seitzstraße 8e • 80538 München • Deutschland
Kontoauszug
Zeitraum 01.12.2025 - 31.12.2025
Verrechnungskonto DE19120700700756225027 (DEUTDEFFXXX)
Kontostand am 01.12.2025 14,466.34 EUR
Kontostand am 31.12.2025 1,204.44 EUR
Buchung Wertstellung Beschreibung Betrag
01.12.2025 03.12.2025 Kauf eines Finanzinstruments -200.50 EUR
6.25 Stk. Xtrackers S&P 500 Swap II (Acc) (IE000HY30YW6)
03.12.2025 03.12.2025 Abbuchung vom Cashkonto -13,864.86 EUR
29.12.2025 30.12.2025 Lastschrift +602.96 EUR
Scalable Capital Bank GmbH HRB 217778 ...
"""


def _make_parser(text: str, opening_balance: str = "derive") -> ScalableParser:
    """Return a ScalableParser whose PDF extraction is mocked to return *text*.

    Defaults to "derive": several fixtures are excerpts of real statements
    whose balances don't reconcile.
    """
    parser = ScalableParser("dummy.pdf", opening_balance=opening_balance)

    mock_page = MagicMock()
    mock_page.extract_text.return_value = text

    mock_pdf = MagicMock()
    mock_pdf.__enter__ = MagicMock(return_value=mock_pdf)
    mock_pdf.__exit__ = MagicMock(return_value=False)
    mock_pdf.pages = [mock_page]

    with patch("ofxstatement_scalable.plugin.pdfplumber.open", return_value=mock_pdf):
        parser.parse()

    return parser


class TestHeaderParsing:
    def setup_method(self):
        self.parser = _make_parser(SAMPLE_TEXT)
        self.stmt = self.parser.statement

    def test_account_id(self):
        assert self.stmt.account_id == "DE19120700700756225027"

    def test_bank_id(self):
        assert self.stmt.bank_id == "DEUTDEFFXXX"

    def test_currency(self):
        assert self.stmt.currency == "EUR"

    def test_start_date(self):
        assert self.stmt.start_date == datetime(2025, 12, 1)

    def test_end_date(self):
        assert self.stmt.end_date == datetime(2025, 12, 31)

    def test_start_balance(self):
        assert self.parser.printed_start_balance == Decimal("14466.34")

    def test_end_balance(self):
        assert self.stmt.end_balance == Decimal("1204.44")


class TestTransactionParsing:
    def setup_method(self):
        self.lines = _make_parser(SAMPLE_TEXT).statement.lines

    def test_transaction_count(self):
        assert len(self.lines) == 5

    def test_simple_debit_date(self):
        assert self.lines[3].date == datetime(2025, 12, 3)

    def test_simple_debit_value_date(self):
        assert self.lines[3].date_user == datetime(2025, 12, 3)

    def test_simple_debit_memo(self):
        assert self.lines[3].memo == "Withdrawal from cash account"

    def test_simple_debit_amount(self):
        assert self.lines[3].amount == Decimal("-13864.86")

    def test_simple_debit_type(self):
        assert self.lines[3].trntype == "XFER"

    def test_credit_amount(self):
        assert self.lines[4].amount == Decimal("602.96")

    def test_credit_type(self):
        assert self.lines[4].trntype == "DIRECTDEBIT"

    def test_multiline_memo_includes_continuation(self):
        # First "Buy" entry: memo should include the instrument detail line
        assert "IE000HY30YW6" in self.lines[0].memo

    def test_multiline_memo_format(self):
        assert self.lines[0].memo == (
            "Buy of a financial instrument | "
            "6.25 pcs. Xtrackers S&P 500 Swap II (Acc) (IE000HY30YW6)"
        )

    def test_duplicate_description_amount_different_ids(self):
        # Two entries share date, description, and amount (-50.12) but differ by ISIN
        assert self.lines[1].id != self.lines[2].id

    def test_duplicate_entry_memos_differ(self):
        assert "LU0322252338" in self.lines[1].memo
        assert "LU1681038912" in self.lines[2].memo


class TestVersionLogging:
    def test_parse_logs_plugin_version_first(self, caplog):
        """First INFO line records the plugin version, for install diagnostics."""
        with caplog.at_level("INFO", logger="ofxstatement_scalable.plugin"):
            _make_parser(SAMPLE_TEXT)
        assert caplog.records, "no log records captured"
        first = caplog.records[0]
        assert "ofxstatement-scalable version" in first.getMessage()


class TestEmptyStatement:
    def test_no_transactions(self):
        text = SAMPLE_TEXT.replace(
            "Booking Value date Description Amount\n",
            "Booking Value date Description Amount\nNo account movements during this period\n",
        )
        # Remove the transaction lines
        lines = text.split("\n")
        cleaned = [
            line
            for line in lines
            if not (
                _is_tx_line(line) or line.strip().startswith(("6.25", "0.67", "0.24"))
            )
        ]
        # Real empty statements print the same opening and closing balance.
        empty = "\n".join(cleaned).replace(
            "Balance on 31.12.2025 1,204.44 EUR", "Balance on 31.12.2025 14,466.34 EUR"
        )
        parser = _make_parser(empty, opening_balance="printed")
        assert parser.statement.lines == []
        # A moved balance without any parsed row is never reconciled.
        with pytest.raises(ParseError, match="not recognised"):
            _make_parser("\n".join(cleaned))


def _is_tx_line(line: str) -> bool:
    import re

    return bool(re.match(r"^\d{2}\.\d{2}\.\d{4}\s+\d{2}\.\d{2}\.\d{4}", line))


class TestMultiPage:
    def setup_method(self):
        self.lines = _make_parser(MULTIPAGE_TEXT).statement.lines

    def test_transaction_count(self):
        # 4 transactions spread across two table sections
        assert len(self.lines) == 4

    def test_first_page_last_tx(self):
        # Last tx on page 1 must not lose its continuation
        assert "IE000HY30YW6" in self.lines[1].memo

    def test_second_page_first_tx(self):
        # First tx on page 2 is picked up correctly
        assert "IE00BTJRMP35" in self.lines[2].memo

    def test_second_page_last_tx(self):
        assert self.lines[3].amount == Decimal("601.48")


class TestGermanStatement:
    def setup_method(self):
        self.parser = _make_parser(GERMAN_TEXT)
        self.stmt = self.parser.statement
        self.lines = self.stmt.lines

    def test_account_id(self):
        assert self.stmt.account_id == "DE19120700700756225027"

    def test_start_balance(self):
        assert self.parser.printed_start_balance == Decimal("14466.34")

    def test_period(self):
        assert self.stmt.start_date == datetime(2025, 12, 1)
        assert self.stmt.end_date == datetime(2025, 12, 31)

    def test_transaction_count(self):
        assert len(self.lines) == 3

    def test_multiline_memo(self):
        assert "IE000HY30YW6" in self.lines[0].memo

    def test_debit_type(self):
        assert self.lines[1].trntype == "XFER"  # Abbuchung vom Cashkonto

    def test_credit_type(self):
        assert self.lines[2].trntype == "DIRECTDEBIT"  # Lastschrift


class TestDocumentTypeDetection:
    def test_securities_statement_raises(self):
        text = "Securities Account Statement\nas of 31.03.2026 • Securities account 5176510410\n"
        with pytest.raises(ParseError, match="Securities Account Statement"):
            _make_parser(text)

    def test_unknown_document_raises(self):
        with pytest.raises(ParseError, match="Unrecognised"):
            _make_parser("This is not a Scalable Capital statement.\n")

    def test_cash_statement_accepted(self):
        # Should not raise — the baseline SAMPLE_TEXT contains "Cash Account Statement"
        _make_parser(SAMPLE_TEXT)


class TestAccountType:
    def test_account_type_is_checking(self):
        stmt = _make_parser(SAMPLE_TEXT).statement
        assert stmt.account_type == "CHECKING"


class TestPayeeField:
    def setup_method(self):
        self.lines = _make_parser(SAMPLE_TEXT).statement.lines

    def test_payee_set_on_simple_transaction(self):
        assert self.lines[3].payee == "Withdrawal from cash account"

    def test_payee_set_on_buy(self):
        assert self.lines[0].payee == "Buy of a financial instrument"

    def test_payee_does_not_include_continuation(self):
        # Payee is just the description; continuation goes in memo
        assert "IE000HY30YW6" not in self.lines[0].payee


class TestPdfOpenError:
    def test_non_pdf_raises_parse_error(self, tmp_path):
        f = tmp_path / "statement.pdf"
        f.write_text("This is not a PDF file\n", encoding="utf-8")
        with pytest.raises(ParseError, match="could not be opened as a PDF"):
            ScalableParser(str(f)).parse()


class TestPlugin:
    def test_get_parser(self):
        plugin = ScalablePlugin(None, {})
        parser = plugin.get_parser("some.pdf")
        assert isinstance(parser, ScalableParser)
        assert parser.filename == "some.pdf"


# ---------------------------------------------------------------------------
# Extended German-language coverage
# ---------------------------------------------------------------------------

# Two-page German statement with page headers/footers between pages and the
# alternate "Saldo am" balance label.
GERMAN_MULTIPAGE_TEXT = """\
Scalable Capital Bank GmbH • Seitzstraße 8e • 80538 München • Deutschland
Kontoauszug
Zeitraum 01.11.2025 - 30.11.2025
Verrechnungskonto DE19120700700756225027 (DEUTDEFFXXX)
Saldo am 01.11.2025 2,616.34 EUR
Saldo am 30.11.2025 15,067.82 EUR
Buchung Wertstellung Beschreibung Betrag
01.11.2025 01.11.2025 Gutschrift +2,000.00 EUR
03.11.2025 05.11.2025 Kauf eines Finanzinstruments -200.00 EUR
6.13 Stk. Xtrackers S&P 500 Swap II (Acc) (IE000HY30YW6)
Scalable Capital Bank GmbH HRB 217778 Managing Directors: Supervisory Board: Page
Seitzstraße 8e Registry Court: Munich Local Court Florian Prucker, Martin Krebs, Patrick Olson (Chairman)
80538 München Sales tax ID: DE300434774 Dirk Franzmeyer 1 / 2
Kontoauszug
Zeitraum 01.11.2025 - 30.11.2025
Buchung Wertstellung Beschreibung Betrag
03.11.2025 05.11.2025 Sparplanausführung -75.00 EUR
1.14 Stk. Xtrackers MSCI Emerging Markets (Acc) (IE00BTJRMP35)
26.11.2025 27.11.2025 Lastschrift +601.48 EUR
Scalable Capital Bank GmbH HRB 217778 Managing Directors: Supervisory Board: Page
Seitzstraße 8e Registry Court: Munich Local Court Florian Prucker, Martin Krebs, Patrick Olson (Chairman)
80538 München Sales tax ID: DE300434774 Dirk Franzmeyer 2 / 2
Kontoauszug
Zeitraum 01.11.2025 - 30.11.2025
Verteilung Ihrer Einlagen
zum Wertstellungsdatum 30.11.2025
"""

# Empty German statement (no account movements during period)
GERMAN_EMPTY_TEXT = """\
Scalable Capital Bank GmbH • Seitzstraße 8e • 80538 München • Deutschland
Kontoauszug
Zeitraum 01.10.2025 - 31.10.2025
Verrechnungskonto DE19120700700756225027 (DEUTDEFFXXX)
Kontostand am 01.10.2025 1,000.00 EUR
Kontostand am 31.10.2025 1,000.00 EUR
Buchung Wertstellung Beschreibung Betrag
Keine Kontobewegungen in diesem Zeitraum
"""


class TestGermanMultiPage:
    def setup_method(self):
        self.parser = _make_parser(GERMAN_MULTIPAGE_TEXT)
        self.stmt = self.parser.statement
        self.lines = self.stmt.lines

    def test_saldo_am_balance_label(self):
        # Verifies the alternate DE balance label "Saldo am" is recognised
        assert self.parser.printed_start_balance == Decimal("2616.34")
        assert self.stmt.end_balance == Decimal("15067.82")

    def test_transaction_count(self):
        assert len(self.lines) == 4

    def test_first_page_last_tx_has_continuation(self):
        # Multi-line German memo survives the page break
        assert "IE000HY30YW6" in self.lines[1].memo

    def test_second_page_first_tx(self):
        # Picked up after re-entering the table on page 2
        assert "IE00BTJRMP35" in self.lines[2].memo

    def test_second_page_last_tx(self):
        assert self.lines[3].amount == Decimal("601.48")
        assert self.lines[3].trntype == "DIRECTDEBIT"

    def test_sparplan_type(self):
        assert self.lines[2].trntype == "DEBIT"


class TestGermanEmptyStatement:
    def test_no_transactions(self):
        stmt = _make_parser(GERMAN_EMPTY_TEXT).statement
        assert stmt.lines == []
        assert stmt.start_balance == Decimal("1000.00")
        assert stmt.end_balance == Decimal("1000.00")


# ---------------------------------------------------------------------------
# Sanity-check warnings: regex drift and balance mismatch
# ---------------------------------------------------------------------------


BALANCED_TEXT = """\
Scalable Capital Bank GmbH
Cash Account Statement
Period 01.12.2025 - 31.12.2025
Clearing account DE19120700700756225027 (DEUTDEFFXXX)
Balance on 01.12.2025 1,000.00 EUR
Balance on 31.12.2025 950.00 EUR
Booking Value date Description Amount
05.12.2025 05.12.2025 Trade fee -50.00 EUR
"""


class TestSanityCheck:
    def test_balance_ok_no_warning(self, caplog):
        with caplog.at_level("WARNING", logger="ofxstatement_scalable.plugin"):
            _make_parser(BALANCED_TEXT)
        assert not any("Balance check failed" in r.message for r in caplog.records)

    def test_balance_mismatch_rejected_by_default(self):
        text = BALANCED_TEXT.replace(
            "Balance on 31.12.2025 950.00 EUR",
            "Balance on 31.12.2025 999.99 EUR",
        )
        with pytest.raises(ParseError, match="opening_balance = derive"):
            _make_parser(text, opening_balance="printed")

    def test_balance_mismatch_warns_in_derive_mode(self, caplog):
        text = BALANCED_TEXT.replace(
            "Balance on 31.12.2025 950.00 EUR",
            "Balance on 31.12.2025 999.99 EUR",
        )
        with caplog.at_level("WARNING", logger="ofxstatement_scalable.plugin"):
            stmt = _make_parser(text, opening_balance="derive").statement
        assert any("Balance check failed" in r.message for r in caplog.records)
        assert stmt.start_balance == Decimal("1049.99")

    def test_regex_drift_is_rejected(self):
        # Amount format drifted ("EUR -50,00"): rows no longer match _TX_RE.
        # Balances still reconcile, but the statement would be incomplete.
        drifted = """\
Scalable Capital Bank GmbH
Cash Account Statement
Period 01.12.2025 - 31.12.2025
Clearing account DE19120700700756225027 (DEUTDEFFXXX)
Balance on 01.12.2025 100.00 EUR
Balance on 31.12.2025 100.00 EUR
Booking Value date Description Amount
01.12.2025 03.12.2025 Trade fee EUR -50,00
02.12.2025 04.12.2025 Trade fee EUR -50,00
"""
        for mode in ("printed", "derive"):
            with pytest.raises(ParseError, match="unparsed transaction row"):
                _make_parser(drifted, opening_balance=mode)


# ---------------------------------------------------------------------------
# German-locale amounts, footer lines and Scalable's value-dated opening
# balance (observed on real statements from April 2026 onward)
# ---------------------------------------------------------------------------

GERMAN_LOCALE_TEXT = """\
Scalable Capital Bank GmbH • Seitzstraße 8e • 80538 München • Deutschland
Kontoauszug
Zeitraum 01.04.2026 - 30.04.2026
Verrechnungskonto DE00120700700000000000 (DEUTDEFFXXX)
Kontostand am 01.04.2026 0,00 EUR
Kontostand am 30.04.2026 1.608,88 EUR
Buchung Wertstellung Beschreibung Betrag
01.04.2026 31.03.2026 Erhaltene Zinsen +1,22 EUR
01.04.2026 07.04.2026 Kauf eines Finanzinstruments -1.202,50 EUR
6,51 Stk. Xtrackers S&P 500 Swap II (Acc) (IE000HY30YW6)
Geschäftsführer: Florian Prucker, Martin Krebs, Dirk Franzmeyer, Dr. Andreas Schranzhofer 1 / 2
Aufsichtsrat: Patrick Olson (Vorsitzender)
05.04.2026 06.04.2026 Abhebung vom Geldkonto -200,00 EUR
29.04.2026 30.04.2026 Lastschrift +3.010,16 EUR
Verteilung Ihrer Einlagen
"""


class TestGermanLocale:
    def setup_method(self):
        self.parser = _make_parser(GERMAN_LOCALE_TEXT)
        self.stmt = self.parser.statement

    def test_parse_amount_german(self):
        assert _parse_amount("-245,36") == Decimal("-245.36")
        assert _parse_amount("+1.234,56") == Decimal("1234.56")
        assert _parse_amount("13.756,76") == Decimal("13756.76")

    def test_all_rows_parsed(self):
        assert [line.amount for line in self.stmt.lines] == [
            Decimal("1.22"),
            Decimal("-1202.50"),
            Decimal("-200.00"),
            Decimal("3010.16"),
        ]

    def test_types(self):
        assert [line.trntype for line in self.stmt.lines] == [
            "INT",
            "DEBIT",
            "XFER",
            "DIRECTDEBIT",
        ]

    def test_footer_not_in_memo(self):
        buy = self.stmt.lines[1]
        assert "IE000HY30YW6" in buy.memo
        assert "Geschäftsführer" not in buy.memo
        assert "Aufsichtsrat" not in buy.memo

    def test_end_balance(self):
        assert self.stmt.end_balance == Decimal("1608.88")


def test_inconsistent_opening_balance_is_derived_from_end_balance():
    # Scalable prints the opening balance as of the first value date; here the
    # printed 190,00 disagrees with the bookings, the closing balance is right.
    text = GERMAN_LOCALE_TEXT.replace(
        "Kontostand am 01.04.2026 0,00 EUR", "Kontostand am 01.04.2026 190,00 EUR"
    )
    stmt = _make_parser(text, opening_balance="derive").statement
    assert stmt.end_balance == Decimal("1608.88")
    assert stmt.start_balance == Decimal("0.00")
    with pytest.raises(ParseError):
        _make_parser(text, opening_balance="printed")


def test_amounts_without_thousands_separator():
    text = BALANCED_TEXT.replace(
        "Balance on 01.12.2025 1,000.00 EUR", "Balance on 01.12.2025 1000.00 EUR"
    ).replace(
        "05.12.2025 05.12.2025 Trade fee -50.00 EUR",
        "04.12.2025 04.12.2025 Credit transfer +1000.00 EUR\n"
        "05.12.2025 05.12.2025 Trade fee -1050.00 EUR",
    )
    stmt = _make_parser(text).statement
    assert [line.amount for line in stmt.lines] == [
        Decimal("1000.00"),
        Decimal("-1050.00"),
    ]
    assert stmt.start_balance == Decimal("1000.00")
    assert stmt.end_balance == Decimal("950.00")


def test_german_amounts_without_thousands_separator():
    text = GERMAN_LOCALE_TEXT.replace("-1.202,50 EUR", "-1202,50 EUR")
    stmt = _make_parser(text).statement
    assert stmt.lines[1].amount == Decimal("-1202.50")
    assert stmt.end_balance == Decimal("1608.88")


def test_unparsed_rows_block_opening_balance_derivation():
    # The only row drifts out of _TX_RE: the printed balances no longer
    # reconcile, and deriving the opening balance would hide the lost row.
    text = BALANCED_TEXT.replace("Trade fee -50.00 EUR", "Trade fee EUR -50.00")
    with pytest.raises(ParseError, match="unparsed transaction row"):
        _make_parser(text, opening_balance="derive")


def test_unrecognised_table_is_not_reconciled():
    text = BALANCED_TEXT.replace(
        "Booking Value date Description Amount", "Booking Value date Text Amount"
    )
    with pytest.raises(ParseError, match="outside a recognised transaction table"):
        _make_parser(text, opening_balance="derive")


def test_row_split_across_lines_is_not_reconciled():
    # Amount and currency on separate lines: no row, no candidate.
    text = BALANCED_TEXT.replace(
        "05.12.2025 05.12.2025 Trade fee -50.00 EUR",
        "05.12.2025 05.12.2025 Trade fee -50.00\nEUR",
    )
    with pytest.raises(ParseError):
        _make_parser(text, opening_balance="derive")


@pytest.mark.parametrize("amount", ["-1,234,56", "-1.234.56", "-1,234.567"])
def test_amount_with_ambiguous_separators_is_not_a_row(amount):
    text = BALANCED_TEXT.replace("Trade fee -50.00 EUR", f"Trade fee {amount} EUR")
    with pytest.raises(ParseError):
        _make_parser(text, opening_balance="derive")


def test_plugin_setting_selects_opening_balance_mode():
    from ofxstatement.ui import UI

    plugin = ScalablePlugin(UI(), {"opening_balance": "derive"})
    assert plugin.get_parser("x.pdf").opening_balance == "derive"
    assert ScalablePlugin(UI(), {}).get_parser("x.pdf").opening_balance == "printed"
    with pytest.raises(ValueError):
        ScalablePlugin(UI(), {"opening_balance": "yes"}).get_parser("x.pdf")


def test_balance_neutral_unparsed_rows_are_rejected():
    text = BALANCED_TEXT.replace(
        "05.12.2025 05.12.2025 Trade fee -50.00 EUR",
        "05.12.2025 05.12.2025 Trade fee -50.00 EUR\n"
        "06.12.2025 06.12.2025 Credit transfer EUR +10.00\n"
        "07.12.2025 07.12.2025 Withdrawal from cash account EUR -10.00",
    )
    for mode in ("printed", "derive"):
        with pytest.raises(ParseError, match="unparsed transaction row"):
            _make_parser(text, opening_balance=mode)


def test_split_row_after_valid_row_is_rejected():
    text = BALANCED_TEXT.replace(
        "05.12.2025 05.12.2025 Trade fee -50.00 EUR",
        "04.12.2025 04.12.2025 Credit transfer +10.00 EUR\n"
        "05.12.2025 05.12.2025 Trade fee -60.00\nEUR",
    )
    with pytest.raises(ParseError, match="unparsed transaction row"):
        _make_parser(text, opening_balance="derive")


def test_rows_under_drifted_header_are_rejected_even_if_balanced():
    text = (
        BALANCED_TEXT.replace(
            "Balance on 31.12.2025 950.00 EUR", "Balance on 31.12.2025 1,000.00 EUR"
        )
        .replace(
            "Booking Value date Description Amount", "Booking Value date Text Amount"
        )
        .replace(
            "05.12.2025 05.12.2025 Trade fee -50.00 EUR",
            "05.12.2025 05.12.2025 Credit transfer +100.00 EUR\n"
            "06.12.2025 06.12.2025 Withdrawal from cash account -100.00 EUR",
        )
    )
    for mode in ("printed", "derive"):
        with pytest.raises(ParseError, match="row-shaped"):
            _make_parser(text, opening_balance=mode)


@pytest.mark.parametrize(
    "line",
    ["Balance on 01.12.2025 1,000.00 EUR", "Balance on 31.12.2025 950.00 EUR"],
)
def test_missing_balance_is_rejected(line):
    with pytest.raises(ParseError, match="expected balances"):
        _make_parser(BALANCED_TEXT.replace(line + "\n", ""), opening_balance="printed")


def test_missing_period_is_rejected():
    text = BALANCED_TEXT.replace("Period 01.12.2025 - 31.12.2025\n", "")
    with pytest.raises(ParseError, match="period"):
        _make_parser(text)


# A synthetic statement with bookings on the first day of the period; the
# printed balance on that day is 100.00 before them, 70.00 after them.
FIRST_DAY_TEXT = """\
Scalable Capital Bank GmbH
Cash Account Statement
Period 01.03.2026 - 31.03.2026
Clearing account DE00999999999999999999 (TESTDEFFXXX)
Balance on 01.03.2026 {opening} EUR
Balance on 31.03.2026 90.00 EUR
Booking Value date Description Amount
01.03.2026 03.03.2026 Buy of a financial instrument -25.00 EUR
01.03.2026 01.03.2026 Card transaction -5.00 EUR
14.03.2026 14.03.2026 Credit transfer +20.00 EUR
"""


class TestOpeningBalanceReading:
    def test_printed_before_the_first_days_bookings(self):
        stmt = _make_parser(
            FIRST_DAY_TEXT.format(opening="100.00"), opening_balance="printed"
        ).statement
        assert stmt.start_balance == Decimal("100.00")
        assert stmt.end_balance == Decimal("90.00")

    def test_printed_after_the_first_days_bookings(self, caplog):
        with caplog.at_level("WARNING", logger="ofxstatement_scalable.plugin"):
            stmt = _make_parser(
                FIRST_DAY_TEXT.format(opening="70.00"), opening_balance="printed"
            ).statement
        assert stmt.start_balance == Decimal("100.00")
        assert stmt.end_balance == Decimal("90.00")
        assert any("after that day's bookings" in r.message for r in caplog.records)
        stmt.assert_valid()

    def test_neither_reading_reconciles(self):
        with pytest.raises(ParseError, match="after the first day's bookings"):
            _make_parser(
                FIRST_DAY_TEXT.format(opening="80.00"), opening_balance="printed"
            )

    def test_a_missed_first_day_row_is_not_explained_away(self):
        # A first-day row the parser lost (here the card transaction) is not
        # covered by either reading: it is rejected, not reconciled away.
        text = FIRST_DAY_TEXT.format(opening="100.00").replace(
            "01.03.2026 01.03.2026 Card transaction -5.00 EUR\n", ""
        )
        with pytest.raises(ParseError):
            _make_parser(text, opening_balance="printed")


# ── Memo format is pinned (#17) ────────────────────────────────────────────────
#
# A change to how payee or memo are built changes what a consumer sees for an
# already-imported line (and, through the memo, every FITID). If one of these
# tests fails, the change is deliberate only with MEMO_FORMAT_VERSION bumped,
# the README section updated and the expected values below replaced.


def test_memo_format_version():
    from ofxstatement_scalable import MEMO_FORMAT_VERSION

    assert MEMO_FORMAT_VERSION == 1


def test_memo_format_is_pinned():
    lines = _make_parser(MULTIPAGE_TEXT).statement.lines
    assert [(sl.payee, sl.memo, sl.id) for sl in lines[:2]] == [
        ("Credit transfer", "Credit transfer", "8c6f3fae746c5f82"),
        (
            "Buy of a financial instrument",
            (
                "Buy of a financial instrument"
                " | 6.13 pcs. Xtrackers S&P 500 Swap II (Acc) (IE000HY30YW6)"
            ),
            "2792e41d9ba4dcb5",
        ),
    ]


def test_version_log_names_the_memo_format(caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="ofxstatement_scalable.plugin"):
        _make_parser(SAMPLE_TEXT)
    assert "(memo format 1)" in caplog.records[0].getMessage()


def test_memo_format_with_several_continuation_lines_is_pinned():
    # Continuation lines are stripped, empty ones dropped, joined in order;
    # the last row's memo ends at the page footer (a structural line).
    text = SAMPLE_TEXT.replace(
        "29.12.2025 30.12.2025 Direct debit +602.96 EUR\n",
        "29.12.2025 30.12.2025 Direct debit +602.96 EUR\n"
        "  Example Payer GmbH  \nMandate M-0001\n\nInvoice 2025-12\n",
    )
    sl = _make_parser(text).statement.lines[-1]
    assert (sl.payee, sl.memo, sl.id) == (
        "Direct debit",
        "Direct debit | Example Payer GmbH | Mandate M-0001 | Invoice 2025-12",
        "7e4502c41a75f250",
    )


def test_final_memo_ends_at_the_table_end():
    # The text after the table ("Distribution of your deposits" /
    # "Verteilung Ihrer Einlagen") is not part of the last row's memo.
    finals = [
        _make_parser(text).statement.lines[-1]
        for text in (MULTIPAGE_TEXT, GERMAN_MULTIPAGE_TEXT)
    ]
    assert [(sl.payee, sl.memo, sl.id) for sl in finals] == [
        ("Direct debit", "Direct debit", "fe828a6e13bc8f97"),
        ("Lastschrift", "Lastschrift", "40fcae28d3f39eb0"),
    ]
