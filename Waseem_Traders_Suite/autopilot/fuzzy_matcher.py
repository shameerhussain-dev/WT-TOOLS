"""
Bilingual Fuzzy Matcher & Ambiguity Disambiguation Engine for ERP Recovery Automation.
Combines Urdu phonetic folding, normalized Jaro-Winkler, and token overlap metrics.
Zero external dependencies.
"""

import re
from typing import List, Dict, Any, Tuple, Optional
from urdu_normalizer import UrduNormalizer


def levenshtein_similarity(s1: str, s2: str) -> float:
    if not s1 and not s2:
        return 1.0
    if not s1 or not s2:
        return 0.0
    len1, len2 = len(s1), len(s2)
    dp = [[0] * (len2 + 1) for _ in range(len1 + 1)]
    for i in range(len1 + 1):
        dp[i][0] = i
    for j in range(len2 + 1):
        dp[0][j] = j
    for i in range(1, len1 + 1):
        for j in range(1, len2 + 1):
            cost = 0 if s1[i - 1] == s2[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost
            )
    max_len = max(len1, len2)
    return 1.0 - (dp[len1][len2] / max_len)


def jaro_winkler_similarity(s1: str, s2: str, prefix_weight: float = 0.1) -> float:
    if s1 == s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if len1 == 0 or len2 == 0:
        return 0.0

    match_distance = (max(len1, len2) // 2) - 1
    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0

    for i in range(len1):
        start = max(0, i - match_distance)
        end = min(i + match_distance + 1, len2)
        for j in range(start, end):
            if s2_matches[j]:
                continue
            if s1[i] == s2[j]:
                s1_matches[i] = True
                s2_matches[j] = True
                matches += 1
                break

    if matches == 0:
        return 0.0

    transpositions = 0
    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            transpositions += 1
        k += 1

    transpositions //= 2
    jaro = (matches / len1 + matches / len2 + (matches - transpositions) / matches) / 3.0

    prefix = 0
    for i in range(min(4, len1, len2)):
        if s1[i] == s2[i]:
            prefix += 1
        else:
            break

    return jaro + (prefix * prefix_weight * (1.0 - jaro))


class BilingualShopMatcher:
    FILLER_WORDS = {
        "ks", "store", "karyana", "general", "traders", "and", "&", "shop", "mart", "d-mart", "gs",
        "کریانہ", "سٹور", "جنرل", "ٹریڈرز", "مارٹ", "اینڈ"
    }

    @classmethod
    def decompose_name(cls, raw_name: str) -> Dict[str, str]:
        """Split bilingual shop name into English and Urdu components."""
        raw = raw_name.strip()
        eng_part = ""
        urdu_part = ""
        if " - " in raw:
            parts = raw.split(" - ", 1)
            eng_part = parts[0].strip()
            urdu_part = parts[1].strip()
        elif any("\u0600" <= c <= "\u06FF" for c in raw):
            urdu_part = raw
        else:
            eng_part = raw
        return {"raw": raw, "eng": eng_part, "urdu": urdu_part}

    @classmethod
    def extract_salient_tokens(cls, name: str) -> set:
        """Extract meaningful non-filler tokens with Urdu normalization."""
        norm = UrduNormalizer.normalize_unicode(name.lower())
        tokens = set(re.findall(r"[\w\u0600-\u06FF]+", norm))
        return tokens - cls.FILLER_WORDS

    @classmethod
    def compute_composite_similarity(cls, query: str, candidate: str) -> float:
        """
        Multi-tier scoring:
        Tier 1: Token Overlap (Jaccard Index)
        Tier 2: Normalized Jaro-Winkler
        Tier 3: Phonetic Jaro-Winkler
        """
        q_norm = UrduNormalizer.normalize_unicode(query.lower())
        c_norm = UrduNormalizer.normalize_unicode(candidate.lower())

        # Exact match after normalization
        if q_norm == c_norm:
            return 1.0

        # Substring containment bonus
        if q_norm and len(q_norm) >= 4 and (q_norm in c_norm or c_norm in q_norm):
            containment_bonus = 0.20
        else:
            containment_bonus = 0.0

        q_tokens = cls.extract_salient_tokens(q_norm)
        c_tokens = cls.extract_salient_tokens(c_norm)

        # Token Jaccard
        jaccard = 0.0
        if q_tokens and c_tokens:
            intersection = q_tokens.intersection(c_tokens)
            union = q_tokens.union(c_tokens)
            jaccard = len(intersection) / len(union)

        # Character-level similarity without spaces (handles compound words like سٹورکوٹلی)
        q_tight = q_norm.replace(" ", "")
        c_tight = c_norm.replace(" ", "")
        jw_tight = jaro_winkler_similarity(q_tight, c_tight)

        # Phonetic folded similarity
        q_phonetic = UrduNormalizer.phonetic_fold(q_norm).replace(" ", "")
        c_phonetic = UrduNormalizer.phonetic_fold(c_norm).replace(" ", "")
        jw_phonetic = jaro_winkler_similarity(q_phonetic, c_phonetic)

        # Weighted composite score
        score = (0.35 * jaccard) + (0.35 * jw_tight) + (0.30 * jw_phonetic) + containment_bonus
        return min(1.0, score)

    @classmethod
    def resolve_best_shop(
        cls,
        target_name: str,
        candidates: List[Dict[str, Any]],
        confidence_threshold: float = 0.60,
        margin_threshold: float = 0.10
    ) -> Tuple[Optional[Dict[str, Any]], float, str]:
        """
        Disambiguate candidate shops from table rows. Prevents collisions when multiple branches exist.
        Returns: (BestCandidate, Score, Reason)
        """
        if not candidates:
            return None, 0.0, "NO_CANDIDATES"

        scored = []
        for cand in candidates:
            cand_name = cand.get("name", "")
            score = cls.compute_composite_similarity(target_name, cand_name)
            scored.append((cand, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        top_cand, top_score = scored[0]

        if top_score < confidence_threshold:
            return None, top_score, f"BELOW_CONFIDENCE_THRESHOLD ({top_score:.2f} < {confidence_threshold})"

        # Ambiguity check if multiple candidates exist
        if len(scored) > 1:
            second_cand, second_score = scored[1]
            margin = top_score - second_score
            if margin < margin_threshold and second_score >= confidence_threshold:
                # Ambiguous collision
                return None, top_score, (
                    f"AMBIGUOUS_COLLISION: '{top_cand.get('name')}' ({top_score:.2f}) vs "
                    f"'{second_cand.get('name')}' ({second_score:.2f}) with margin {margin:.2f}"
                )

        return top_cand, top_score, "CONFIDENT_MATCH"
