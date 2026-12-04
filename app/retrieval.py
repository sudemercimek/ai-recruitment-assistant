"""Simple retrieval: find the CV lines that best match a skill.

It uses TF-IDF + cosine similarity from scikit-learn (keyword based).
There are no embeddings and no vector database in this MVP."""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

MIN_SIMILARITY = 0.05


def split_into_chunks(text: str, max_chars: int = 400) -> list[str]:
    """Group CV lines into chunks of about `max_chars` characters."""
    chunks, current = [], ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if current and len(current) + len(line) > max_chars:
            chunks.append(current)
            current = ""
        current = f"{current} {line}".strip()
    if current:
        chunks.append(current)
    return chunks


def find_evidence(cv_text: str, skills: list[str]) -> dict[str, str]:
    """Return {skill: best matching CV chunk}. Skills without a match are left out."""
    chunks = split_into_chunks(cv_text)
    if not chunks or not skills:
        return {}
    try:
        vectorizer = TfidfVectorizer(ngram_range=(1, 2)).fit(chunks + skills)
    except ValueError:  # the text only contains stop words
        return {}

    chunk_vectors = vectorizer.transform(chunks)
    evidence = {}
    for skill in skills:
        similarity = cosine_similarity(vectorizer.transform([skill]), chunk_vectors)[0]
        best = int(similarity.argmax())
        if similarity[best] >= MIN_SIMILARITY:
            evidence[skill] = chunks[best]
    return evidence
