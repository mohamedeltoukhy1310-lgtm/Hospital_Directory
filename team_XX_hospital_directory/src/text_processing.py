from .wrangling_utils import normalize_arabic  # noqa: F401  (single shared implementation)

def normalize_specialty(value, vocabulary):
    """Return canonical specialty when an exact normalized alias is present."""
    key = normalize_arabic(value).casefold()
    for _, row in vocabulary.iterrows():
        canonical = str(row["canonical_specialty"])
        candidates = [canonical] + str(row.get("known_variants", "")).split(";")
        if any(normalize_arabic(c).casefold() == key for c in candidates if c.strip()):
            return canonical
    return str(value).strip() if value is not None else ""
