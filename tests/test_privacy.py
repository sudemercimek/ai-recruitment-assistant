import pytest

from app import extractor, gemini
from app.models import ExtractedProfile
from app.privacy import sanitize_cv_text, sanitize_text


def test_sanitizer_removes_common_identifiers_and_keeps_professional_content():
    cv_text = """John Doe
Email: john.doe@example.com
Phone: +1 (415) 555-0198
Address: 10 Main Street, Springfield
Date of birth: 01/02/1990
LinkedIn: https://linkedin.com/in/john-doe
National ID: 123-45-6789
Education: University of Example, BSc Computer Science
Worked at Acme Inc as a Python developer.
Built a REST API for a forecasting project.
"""

    cleaned = sanitize_cv_text(cv_text)

    assert "John Doe" not in cleaned
    assert "john.doe@example.com" not in cleaned
    assert "415" not in cleaned
    assert "10 Main Street" not in cleaned
    assert "01/02/1990" not in cleaned
    assert "linkedin.com" not in cleaned
    assert "123-45-6789" not in cleaned
    assert "University of Example" not in cleaned
    assert "Acme Inc" not in cleaned
    assert "Python developer" in cleaned
    assert "REST API" in cleaned
    assert "forecasting project" in cleaned


@pytest.mark.parametrize(
    "heading",
    [
        "Jordan Lee Senior Data Engineer",
        "Jordan Lee — Senior Data Engineer",
        "Jordan Lee - Senior Data Engineer",
        "Jordan Lee | Data Scientist",
        "Jordan Lee, Senior Data Engineer",
        "Jordan Lee, kıdemli Veri Mühendisi",
        "Lee, Jordan — Senior Data Engineer",
    ],
)
def test_sanitizer_removes_names_before_english_and_turkish_titles(heading):
    cleaned = sanitize_cv_text(heading)
    assert "Jordan Lee" not in cleaned
    assert "Lee, Jordan" not in cleaned


@pytest.mark.parametrize(
    "address",
    [
        "123 Main Street, London",
        "Kadıköy, İstanbul",
        "Kadıköy, Ankara",
        "Atatürk Mahallesi, İstanbul",
    ],
)
def test_sanitizer_removes_unlabelled_addresses(address):
    cleaned = sanitize_text(address)
    assert address not in cleaned
    assert "[REDACTED ADDRESS]" in cleaned


def test_sanitizer_keeps_professional_text_after_address_on_same_line():
    cleaned = sanitize_text(
        "123 Main Street, London Worked at Acme Inc as a Data Engineer"
    )

    assert "[REDACTED ADDRESS]" in cleaned
    assert "[REDACTED ORGANIZATION] as a Data Engineer" in cleaned


def test_sanitizer_does_not_match_an_address_across_lines():
    cleaned = sanitize_text("123 Main Street\nWorked as a Data Engineer")

    assert "[REDACTED ADDRESS]\nWorked as a Data Engineer" in cleaned


def test_sanitizer_redacts_unicode_name_heading():
    cleaned = sanitize_cv_text("Şeyda Yılmaz\nPython developer")
    assert "Şeyda Yılmaz" not in cleaned
    assert "Python developer" in cleaned


def test_sanitizer_keeps_title_after_name_in_header():
    cleaned = sanitize_cv_text("Jordan Lee Senior Data Engineer")

    assert "Jordan Lee" not in cleaned
    assert "Senior Data Engineer" in cleaned


def test_sanitizer_checks_name_after_resume_heading_without_removing_skills_heading():
    cleaned = sanitize_cv_text(
        "Curriculum Vitae\nJordan Lee — Senior Data Engineer\nTechnical Skills\nPython"
    )
    assert "Jordan Lee" not in cleaned
    assert "Technical Skills" in cleaned
    assert "Python" in cleaned


def test_sanitizer_keeps_a_comma_separated_skill_heading():
    cleaned = sanitize_cv_text("Python, Django\nBackend development")
    assert "Python, Django" in cleaned


def test_extractor_sends_only_sanitized_cv_and_returns_generic_identity(monkeypatch):
    prompts = []

    def fake_generate_json(prompt, schema):
        prompts.append(prompt)
        return ExtractedProfile(
            full_name="John Doe",
            email="john.doe@example.com",
            skills=["Python"],
            education="University of Example, Computer Science",
            projects=["Built a REST API"],
        )

    monkeypatch.setattr(gemini, "generate_json", fake_generate_json)
    profile = extractor.extract_profile(
        "John Doe — Senior Data Engineer | john.doe@example.com | +44 20 7946 0958\n"
        "123 Main Street, London\nKadıköy, İstanbul\n"
        "Atatürk Mahallesi, İstanbul\n"
        "Education: University of Example, BSc Computer Science\n"
        "Worked at Acme Inc as a Python developer."
    )

    assert "John Doe" not in prompts[0]
    assert "john.doe@example.com" not in prompts[0]
    assert "44 20 7946 0958" not in prompts[0]
    assert "123 Main Street" not in prompts[0]
    assert "Kadıköy, İstanbul" not in prompts[0]
    assert "Atatürk Mahallesi" not in prompts[0]
    assert "University of Example" not in prompts[0]
    assert "Acme Inc" not in prompts[0]
    assert profile.full_name == "Candidate"
    assert profile.email is None
    assert "University of Example" not in (profile.education or "")


def test_sanitizer_rejects_non_text_input():
    with pytest.raises(ValueError, match="safely prepared"):
        sanitize_text(None)


def test_extractor_does_not_send_cv_when_sanitization_fails(monkeypatch):
    monkeypatch.setattr(
        extractor,
        "sanitize_cv_text",
        lambda text: (_ for _ in ()).throw(
            ValueError("Could not safely prepare the CV for AI processing.")
        ),
    )
    monkeypatch.setattr(
        gemini,
        "generate_json",
        lambda *args: (_ for _ in ()).throw(
            AssertionError("Gemini must not receive the unsanitized CV.")
        ),
    )

    with pytest.raises(ValueError, match="safely prepare"):
        extractor.extract_profile("private candidate text")
