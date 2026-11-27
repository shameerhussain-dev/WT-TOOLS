"""
Financial Sanitizer & Accounting Integrity Engine for EPR Recovery Automation.
Prevents floating point errors, inverted credits, and unhandled currency markers.
Quantizes all amounts to Decimal with 2 decimal places.
Zero external dependencies.
"""

import re
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import Tuple, Optional, Any


class FinancialSanitizer:
    _CURRENCY_PREFIX_RE = re.compile(r"(?i)^\s*(?:rs\.?|pkr|rupees?)\s*")
    _CURRENCY_SUFFIX_RE = re.compile(r"(?i)\s*(?:rs\.?|pkr|rupees?|/[-=]|\.-)\s*$")
    _ACCOUNTING_NEG_RE = re.compile(r"^\s*\((.*)\)\s*$")
    _EASTERN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

    @classmethod
    def parse_amount(cls, val: Any) -> Tuple[Optional[Decimal], str]:
        """
        Parse raw numeric or string input into quantized Decimal PKR.
        Returns: (DecimalAmount, StatusMessage)
        """
        if val is None:
            return None, "EMPTY_INPUT"

        # Reject datetime objects mistakenly read from date-formatted cells
        type_name = type(val).__name__
        if "date" in type_name.lower():
            return None, f"INVALID_DATE_CELL_TYPE ({val})"

        if isinstance(val, (int, float)):
            try:
                dec = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if dec == 0:
                    return Decimal("0.00"), "ZERO_PAYMENT"
                elif dec < 0:
                    return dec, "REFUND_OR_CREDIT"
                return dec, "VALID"
            except (InvalidOperation, ValueError):
                return None, "NUMERIC_CONVERSION_ERROR"

        val_str = str(val).strip()
        if not val_str or val_str.lower() in ["nil", "nill", "none", "-", "na", "n/a", "zero"]:
            return None, "NIL_OR_EXPLICIT_ZERO"

        # Translate Eastern Arabic and Urdu digits
        val_str = val_str.translate(cls._EASTERN_DIGITS)

        # Check and extract accounting parentheses: (15,000)
        is_negative = False
        paren_match = cls._ACCOUNTING_NEG_RE.match(val_str)
        if paren_match:
            is_negative = True
            val_str = paren_match.group(1).strip()
        elif val_str.startswith("-"):
            is_negative = True
            val_str = val_str.lstrip("-").strip()

        # Strip trailing currency indicators like "/-" or "/="
        val_str = re.sub(r"[/][=-]", "", val_str)

        # Strip currency prefixes and suffixes
        val_str = cls._CURRENCY_PREFIX_RE.sub("", val_str)
        val_str = cls._CURRENCY_SUFFIX_RE.sub("", val_str)

        # Support multipliers like '15k' or '1.5 lakh'
        multiplier = Decimal("1")
        k_match = re.search(r"^([\d.]+)\s*(?:k|thousand)\b", val_str, re.IGNORECASE)
        lakh_match = re.search(r"^([\d.]+)\s*(?:lakh|lac|lacs)\b", val_str, re.IGNORECASE)

        if k_match:
            val_str = k_match.group(1)
            multiplier = Decimal("1000")
        elif lakh_match:
            val_str = lakh_match.group(1)
            multiplier = Decimal("100000")
        else:
            # Strip commas, spaces, and stray currency symbols
            val_str = re.sub(r"[^\d.]", "", val_str)

        if not val_str:
            return None, "NO_NUMERIC_DIGITS_FOUND"

        try:
            dec = (Decimal(val_str) * multiplier).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if is_negative:
                dec = -dec
                return dec, "REFUND_OR_CREDIT"
            if dec == Decimal("0.00"):
                return dec, "ZERO_PAYMENT"
            return dec, "VALID"
        except (InvalidOperation, ValueError) as e:
            return None, f"DECIMAL_PARSE_FAILURE: {e}"

    @classmethod
    def format_for_input(cls, dec_amount: Decimal) -> str:
        """Format decimal amount cleanly without commas for HTML5 input number fields."""
        if dec_amount is None:
            return "0"
        # If integer, output as whole number; else 2 decimal places
        if dec_amount == dec_amount.to_integral():
            return str(int(dec_amount))
        return f"{dec_amount:.2f}"

    @classmethod
    def validate_payment_against_balance(
        cls,
        payment: Decimal,
        balance: Decimal,
        allow_advance: bool = True
    ) -> Tuple[bool, str, Optional[str]]:
        """
        Verify payment amount against shop balance before submission.
        Returns: (IsApproved, StatusMessage, SuggestedNotes)
        """
        if payment <= Decimal("0.00"):
            return False, "PAYMENT_MUST_BE_POSITIVE", None

        if balance <= Decimal("0.00"):
            if allow_advance:
                return True, "ADVANCE_ON_ZERO_BALANCE", f"Advance payment: customer had zero balance"
            return False, f"CUSTOMER_BALANCE_ZERO_OR_NEGATIVE (Balance: {balance})", None

        if payment > balance:
            overage = payment - balance
            if allow_advance:
                return True, "EXCEEDS_BALANCE_ADVANCE", f"Advance payment: Rs. {overage:,.0f} over recorded balance Rs. {balance:,.0f}"
            return False, f"EXCEEDS_BALANCE_WARNING (Payment: {payment} > Balance: {balance})", None

        return True, "PASSED", None
