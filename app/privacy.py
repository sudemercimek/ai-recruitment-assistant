"""Small local helpers that remove common identifying details before AI calls."""
import re

EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
URL_PATTERN = re.compile(
    r"\b(?:https?://|www\.|(?:linkedin|github|twitter|x)\.com/)[^\s\"'<>]+",
    re.IGNORECASE,
)
PHONE_PATTERN = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")
ADDRESS_CITY_NAMES = (
    r"(?:London|Manchester|Birmingham|New[ \t]+York|Los[ \t]+Angeles|"
    r"Chicago|Toronto|Vancouver|Ankara|Istanbul|İstanbul|Izmir|İzmir|"
    r"Bursa|Antalya|Adana|Eskisehir|Eskişehir|Konya)"
)
STREET_ADDRESS_PATTERN = re.compile(
    r"\b\d{1,6}[ \t]+(?:[\w.'’-]+[ \t]+){0,5}"
    r"(?:street|st\.?|road|rd\.?|avenue|ave\.?|lane|ln\.?|boulevard|blvd\.?|"
    r"drive|dr\.?|sokak|sokağı|cadde|caddesi|bulvarı?)\b"
    r"(?:,[ \t]*" + ADDRESS_CITY_NAMES + r")?",
    re.IGNORECASE,
)
TURKISH_ADDRESS_PATTERN = re.compile(
    r"\b[\w.'’-]+(?:[ \t]+[\w.'’-]+){0,2}[ \t]+"
    r"(?:mahallesi|mah\.|sokak|sokağı|cadde|caddesi|bulvarı?)"
    r"[ \t]*,[ \t]*[\w.'’-]+(?:[ \t]+[\w.'’-]+){0,2}\b",
    re.IGNORECASE,
)
CITY_ADDRESS_PATTERN = re.compile(
    r"\b[\w.'’-]+[ \t]*,[ \t]*" + ADDRESS_CITY_NAMES + r"\b",
    re.IGNORECASE,
)
INSTITUTION_PATTERN = re.compile(
    r"\b(?:[A-Z][\w&'.-]*\s+){0,4}(?:University|College|Institute|School)"
    r"(?:\s+of\s+(?:[A-Z][\w&'.-]*\s*){1,4})?"
)
EMPLOYER_PATTERN = re.compile(
    r"\b(?:(?i:company|employer|worked at|employed at|interned at|at))\s*[:\-]?\s*"
    r"(?:[A-Z][\w&'.-]*(?:\s+(?:of|and|&|[A-Z][\w&'.-]*)){0,4})"
)
TURKISH_INSTITUTION_PATTERN = re.compile(
    r"\b(?:[A-ZÇĞİÖŞÜ][\w'’.-]*[ \t]+){1,5}(?:Üniversitesi|Lisesi|Enstitüsü)\b"
)
# "2021 - 2023" or "01.2021 - 03.2023" is a work period, not a phone number.
DATE_RANGE_PATTERN = re.compile(
    r"(?:\d{1,2}[./]){0,2}(?:19|20)\d{2}\s*-\s*(?:\d{1,2}[./]){0,2}(?:19|20)\d{2}"
)
NAME_WORDS_TO_KEEP = {
    "analyst", "architect", "consultant", "designer", "developer", "engineer",
    "manager", "scientist", "specialist", "intern", "resume", "curriculum", "vitae",
    "technical", "skills", "education", "experience", "projects", "summary",
    "profile", "contact", "certifications", "employment", "history", "objective",
    "career", "work", "data", "science", "machine", "learning", "computer",
}
CV_TITLE_WORDS = {
    "analyst", "architect", "consultant", "designer", "developer", "engineer",
    "manager", "scientist", "specialist", "intern",
}


def _replace_phone(match: re.Match[str]) -> str:
    if DATE_RANGE_PATTERN.fullmatch(match.group()):
        return match.group()
    digits = re.sub(r"\D", "", match.group())
    if 10 <= len(digits) <= 15:
        return "[REDACTED]"
    return match.group()


def sanitize_text(text: str, known_identifiers: tuple[str, ...] = ()) -> str:
    """Redact common direct identifiers and obvious school/company names."""
    if not isinstance(text, str):
        raise ValueError("Text could not be safely prepared for AI processing.")

    safe_text = text
    for identifier in known_identifiers:
        identifier = identifier.strip()
        if identifier:
            pattern = re.compile(
                rf"(?<!\w){re.escape(identifier)}(?!\w)", re.IGNORECASE
            )
            safe_text = pattern.sub("[REDACTED]", safe_text)

    safe_text = EMAIL_PATTERN.sub("[REDACTED]", safe_text)
    safe_text = URL_PATTERN.sub("[REDACTED]", safe_text)
    safe_text = PHONE_PATTERN.sub(_replace_phone, safe_text)
    safe_text = re.sub(
        r"(?i)\b(?:born|date of birth|dob)\s*(?:on|:)?\s*"
        r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
        "[REDACTED]",
        safe_text,
    )
    safe_text = STREET_ADDRESS_PATTERN.sub("[REDACTED ADDRESS]", safe_text)
    safe_text = TURKISH_ADDRESS_PATTERN.sub("[REDACTED ADDRESS]", safe_text)
    safe_text = CITY_ADDRESS_PATTERN.sub("[REDACTED ADDRESS]", safe_text)
    safe_text = re.sub(
        r"(?im)^\s*(?:national id|identity number|passport|tax id|ssn|(?:t\.?c\.?\s*)?kimlik(?:\s*(?:no|numarası))?)"
        r"\s*[:#-]\s*\S.*$",
        "[REDACTED PERSONAL INFORMATION]",
        safe_text,
    )
    safe_text = re.sub(
        r"(?im)^\s*(?:full\s+name|name|date of birth|birth date|dob|age|gender|sex|"
        r"address|home address|street address|location|social media|linkedin|github|"
        r"twitter|instagram|facebook|portfolio|ad[ıi]?\s*soyad[ıi]?|doğum\s*(?:tarihi|yeri)|"
        r"adres|telefon|cinsiyet|yaş|medeni\s*(?:durum|hal))\s*[:#=-].*$",
        "[REDACTED PERSONAL INFORMATION]",
        safe_text,
    )
    safe_text = INSTITUTION_PATTERN.sub("[REDACTED INSTITUTION]", safe_text)
    safe_text = TURKISH_INSTITUTION_PATTERN.sub("[REDACTED INSTITUTION]", safe_text)
    safe_text = EMPLOYER_PATTERN.sub("[REDACTED ORGANIZATION]", safe_text)
    return safe_text


def sanitize_data(value, known_identifiers: tuple[str, ...] = ()):
    """Sanitize every string inside a dict or list, keeping its structure."""
    if isinstance(value, str):
        return sanitize_text(value, known_identifiers)
    if isinstance(value, list):
        return [sanitize_data(item, known_identifiers) for item in value]
    if isinstance(value, dict):
        return {key: sanitize_data(item, known_identifiers) for key, item in value.items()}
    return value


def find_contact(cv_text: str) -> tuple[str, str]:
    """Guess (name, email) locally to pre-fill the review form. Never sent to AI."""
    email = EMAIL_PATTERN.search(cv_text)
    first_line = next((line.strip() for line in cv_text.splitlines() if line.strip()), "")
    name = first_line if _looks_like_name(first_line) else ""
    return name, email.group() if email else ""


def _looks_like_name(line: str) -> bool:
    words = line.split()
    if not 2 <= len(words) <= 4 or len(line) > 60:
        return False
    for word in words:
        word = word.strip(".,;:()[]{}<>")
        if not word or not any(character.isalpha() for character in word):
            return False
        if word.casefold() in NAME_WORDS_TO_KEEP or not word[0].isupper():
            return False
    return True


def _sanitize_cv_header(line: str) -> str:
    separators = re.finditer(r"\s*(?:\||•|—|–|-|,|:)\s*", line)
    for separator in separators:
        possible_name = line[:separator.start()].strip()
        if _looks_like_name(possible_name):
            remainder = line[separator.end():].strip()
            return f"[REDACTED PERSONAL INFORMATION] {remainder}".strip()

    has_header_separator = re.search(r"[|•—–,:]", line) or re.search(r"\s+-\s+", line)
    words = line.split()
    if (
        not has_header_separator
        and len(words) > 2
        and _looks_like_name(" ".join(words[:2]))
        and any(word.strip(".,;:()[]{}<>").casefold() in CV_TITLE_WORDS for word in words[2:])
    ):
        return f"[REDACTED PERSONAL INFORMATION] {' '.join(words[2:])}"
    if not has_header_separator and _looks_like_name(line.strip()):
        return "[REDACTED PERSONAL INFORMATION]"

    if "[REDACTED]" in line and re.search(r"[|•—–,:-]", line):
        return "[REDACTED PERSONAL HEADER]"
    return line


def sanitize_cv_text(
    text: str, known_identifiers: tuple[str, ...] = ()
) -> str:
    """Sanitize CV text, including a likely name heading, without changing its source."""
    safe_text = sanitize_text(text, known_identifiers)
    lines = safe_text.splitlines()
    checked_headers = 0
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        lines[index] = _sanitize_cv_header(line)
        checked_headers += 1
        if checked_headers == 3:
            break
    return "\n".join(lines)
