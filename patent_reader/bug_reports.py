"""Explicit reader reports only. The browser cannot choose mail headers or recipients."""
from email.message import EmailMessage
import os
from pathlib import Path
import smtplib
import ssl
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Report(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, strict=True)
    category: Literal['Citation or highlighting', 'Text or formatting', 'PDF or drawings',
                      'Opening a document', 'Other']
    description: str = Field(min_length=1, max_length=1500, pattern=r'^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+$')
    edition: str | None = Field(default=None, pattern=r'^US[0-9]{1,12}(?:A[19]?|B[12])$')


class Mailbox(BaseModel):
    model_config = ConfigDict(extra='forbid')
    host: str = Field(pattern=r'^[a-zA-Z0-9.-]+$')
    username: str = Field(min_length=1)
    password: SecretStr = Field(min_length=1)
    sender: str = Field(pattern=r'^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$')
    recipient: str = Field(pattern=r'^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$')

    @classmethod
    def configured(cls) -> 'Mailbox | None':
        directory = os.environ.get('CREDENTIALS_DIRECTORY')
        if not directory:
            return None
        try:
            return cls.model_validate_json((Path(directory) / 'report-mail').read_bytes())
        except (OSError, ValueError):
            # Never surface validation details containing credentials.
            return None

    def send(self, report: Report) -> None:
        message = EmailMessage()
        message['Subject'] = 'Cited References bug report — ' + report.category
        message['From'] = self.sender
        message['To'] = self.recipient
        edition = f'Edition: {report.edition}\n' if report.edition else ''
        message.set_content(f'Cited References bug report\nCategory: {report.category}\n'
                            f'{edition}\nReader description:\n{report.description}')
        with smtplib.SMTP_SSL(self.host, 465, timeout=8, context=ssl.create_default_context()) as smtp:
            smtp.login(self.username, self.password.get_secret_value())
            smtp.send_message(message)
