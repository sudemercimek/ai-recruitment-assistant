import unicodedata


def normalize_for_matching(value: str) -> str:
    """Normalize text for case-insensitive search, including Turkish I variants."""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(
        character
        for character in normalized
        if character != "\u0307"
    ).replace("ı", "i")
