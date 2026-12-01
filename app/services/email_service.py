import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from urllib.parse import urlsplit


@dataclass(frozen=True)
class SMTPSettings:
    host: str
    port: int
    sender: str
    username: str | None
    password: str | None
    use_ssl: bool
    use_starttls: bool


def smtp_settings_from_env() -> tuple[SMTPSettings | None, list[str]]:
    missing = [
        name
        for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_FROM")
        if not os.getenv(name, "").strip()
    ]
    username = os.getenv("SMTP_USERNAME", "").strip() or None
    raw_password = os.getenv("SMTP_PASSWORD")
    password = (
        raw_password
        if raw_password and raw_password.strip()
        else None
    )
    if bool(username) != bool(password):
        missing.append("SMTP_USERNAME and SMTP_PASSWORD (both or neither)")

    try:
        port = int(os.getenv("SMTP_PORT", ""))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        port = 0
        if "SMTP_PORT" not in missing:
            missing.append("SMTP_PORT (valid port required)")

    app_base_url = os.getenv("APP_BASE_URL", "").strip()
    parsed_base_url = urlsplit(app_base_url)
    if not parsed_base_url.scheme or not parsed_base_url.netloc:
        missing.append("APP_BASE_URL (public application URL)")

    if missing:
        return None, missing

    use_ssl = os.getenv("SMTP_USE_SSL", "").strip().casefold() in {
        "1", "true", "yes", "on"
    }
    configured_starttls = os.getenv("SMTP_USE_STARTTLS")
    use_starttls = (
        configured_starttls.strip().casefold() in {"1", "true", "yes", "on"}
        if configured_starttls is not None
        else not use_ssl
    )
    if use_ssl and use_starttls:
        return None, ["Use either SMTP_USE_SSL or SMTP_USE_STARTTLS, not both"]

    missing = list(dict.fromkeys(missing))
    if missing:
        return None, missing

    return SMTPSettings(
        host=os.environ["SMTP_HOST"].strip(),
        port=port,
        sender=os.environ["SMTP_FROM"].strip(),
        username=username,
        password=password,
        use_ssl=use_ssl,
        use_starttls=use_starttls and not use_ssl,
    ), []


def send_interview_invitation(
    recipient: str,
    candidate_name: str,
    job_title: str,
    invite_url: str,
    deadline: str,
) -> None:
    settings, missing = smtp_settings_from_env()
    if settings is None:
        raise ValueError(
            "Email delivery is not configured. Missing or invalid settings: "
            + ", ".join(missing)
        )

    message = EmailMessage()
    message["Subject"] = f"Technical interview invitation: {job_title}"
    message["From"] = settings.sender
    message["To"] = recipient
    message.set_content(
        f"""Hello {candidate_name},

You are invited to complete the technical interview for {job_title}.

Open your personal interview form:
{invite_url}

Please submit your answers by {deadline}.

This link is personal. Do not share it with others.
"""
    )

    context = ssl.create_default_context()
    smtp_class = smtplib.SMTP_SSL if settings.use_ssl else smtplib.SMTP
    with smtp_class(
        settings.host,
        settings.port,
        timeout=20,
        **({"context": context} if settings.use_ssl else {}),
    ) as server:
        if settings.use_starttls:
            server.starttls(context=context)
        if settings.username and settings.password:
            server.login(settings.username, settings.password)
        server.send_message(message)
