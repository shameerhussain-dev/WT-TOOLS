"""
Robust Urdu Unicode Normalizer for EPR Recovery Automation.
Standardizes Arabic/Persian OCR variants into canonical Pakistani Urdu Unicode.
Zero external dependencies.
"""

import re
import unicodedata


class UrduNormalizer:
    # Diacritics (Tashkeel / Harakat)
    _TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")

    # Zero-width entities, directional markers, and Tatweel (Kashida)
    _INVISIBLE_RE = re.compile(r"[\u200B-\u200F\u202A-\u202E\uFEFF\u0640]")

    # Eastern Arabic-Indic and Persian/Urdu digits to ASCII
    _DIGIT_TRANS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

    @classmethod
    def normalize_unicode(cls, text: str) -> str:
        """Standardize Unicode representation and strip invisible marks and diacritics."""
        if not text:
            return ""

        # 1. Unicode NFC canonical decomposition followed by composition
        text = unicodedata.normalize("NFC", str(text))

        # 2. Strip diacritics
        text = cls._TASHKEEL_RE.sub("", text)

        # 3. Strip zero-width joiners, non-joiners, Tatweel
        text = cls._INVISIBLE_RE.sub("", text)

        # 4. Canonicalize Yeh Family
        # Arabic Yeh (U+064A) and Alef Maksura (U+0649) -> Urdu Choti Yeh (U+06CC)
        text = text.replace("\u064A", "\u06CC").replace("\u0649", "\u06CC")
        # Urdu Yeh with Hamza (U+06D3) -> Arabic Yeh with Hamza (U+0626)
        text = text.replace("\u06D3", "\u0626")

        # 5. Canonicalize Kaf Family
        # Arabic Kaf (U+0643) and Swash Kaf (U+06AA) -> Urdu Kaf (U+06A9)
        text = text.replace("\u0643", "\u06A9").replace("\u06AA", "\u06A9")

        # 6. Canonicalize Heh Family
        # Arabic Ha (U+0647), Teh Marbuta (U+0629), Urdu Teh Marbuta (U+06C3) -> Urdu Heh Goal (U+06C1)
        text = text.replace("\u0647", "\u06C1").replace("\u0629", "\u06C1").replace("\u06C3", "\u06C1")

        # 7. Canonicalize Alif Family
        # Alif with Hamza Above (U+0623), Below (U+0625), Wasla (U+0671) -> Bare Alif (U+0627)
        text = text.replace("\u0623", "\u0627").replace("\u0625", "\u0627").replace("\u0671", "\u0627")

        # 8. Canonicalize Waw
        text = text.replace("\u0624", "\u0648")

        # 9. Translate digits
        text = text.translate(cls._DIGIT_TRANS)

        # 10. Collapse whitespace
        text = re.sub(r"\s+", " ", text).strip()
        return text

    @classmethod
    def phonetic_fold(cls, text: str) -> str:
        """
        Deep phonetic fold for fuzzy matching. Maps phonetically indistinguishable
        Urdu consonants to single canonical representatives.
        """
        text = cls.normalize_unicode(text)

        # Sibilants: [ث, ص] -> س
        text = re.sub(r"[\u062B\u0635]", "\u0633", text)

        # Z-sounds: [ذ, ض, ظ] -> ز
        text = re.sub(r"[\u0630\u0636\u0638]", "\u0632", text)

        # T-sounds: [ط] -> ت
        text = text.replace("\u0637", "\u062A")

        # H-sounds: [ح, ھ] -> ہ
        text = re.sub(r"[\u062D\u06BE]", "\u06C1", text)

        # Ain and Alif Madda -> Bare Alif
        text = re.sub(r"[\u0639\u0622]", "\u0627", text)

        # Qaf and Kaf -> Kaf
        text = text.replace("\u0642", "\u06A9")

        # Bari Yeh (U+06D2) to Choti Yeh (U+06CC) for phonetic invariance
        text = text.replace("\u06D2", "\u06CC")

        # Retroflex to dental folding for OCR typos
        text = text.replace("\u0679", "\u062A")
        text = text.replace("\u0688", "\u062F")
        text = text.replace("\u0698", "\u0632")

        # Terminal Alif vs Heh variance
        if text.endswith("\u06C1"):
            text = text[:-1] + "\u0627"

        return text
