import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from anyio import to_thread

from src.core.config import SMTPSettings


class ResetMailer(Protocol):
    @property
    def configured(self) -> bool: ...

    async def send_code(self, recipient: str, code: str, ttl_s: int) -> None: ...


class SMTPDeliveryError(Exception):
    """The SMTP server could not accept a reset email."""


class SMTPClient:
    def __init__(self, settings: SMTPSettings) -> None:
        self.settings = settings

    @property
    def configured(self) -> bool:
        has_password = bool(self.settings.password.get_secret_value())
        return bool(
            self.settings.host and self.settings.from_email
            and bool(self.settings.username) == has_password
        )

    async def send_code(self, recipient: str, code: str, ttl_s: int) -> None:
        try:
            await to_thread.run_sync(self._send_code, recipient, code, ttl_s)
        except (OSError, smtplib.SMTPException) as error:
            raise SMTPDeliveryError from error

    def _send_code(self, recipient: str, code: str, ttl_s: int) -> None:
        settings = self.settings
        message = EmailMessage()
        message["From"] = str(settings.from_email)
        message["To"] = recipient
        message["Subject"] = "Код восстановления пароля Иви"
        message.set_content(
            f"Ваш код восстановления пароля Иви — {code}.\n"
            f"Код действует {ttl_s} сек. Если вы не запрашивали восстановление, "
            "проигнорируйте это письмо."
        )
        context = ssl.create_default_context()
        options = {"host": settings.host, "port": settings.port, "timeout": settings.timeout}
        client = (
            smtplib.SMTP_SSL(**options, context=context)
            if settings.security == "tls"
            else smtplib.SMTP(**options)
        )
        with client:
            if settings.security == "starttls":
                client.starttls(context=context)
            if settings.username:
                client.login(settings.username, settings.password.get_secret_value())
            client.send_message(message)
