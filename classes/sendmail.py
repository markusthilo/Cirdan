#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from collections.abc import Mapping, Sequence
from email.header import Header
from email.mime.text import MIMEText
from smtplib import SMTP, SMTPException

def _header_value(value: str, name: str) -> str:
	"""Reject empty values and CR/LF (header injection)"""
	text = value.strip()
	if not text:
		raise ValueError(f"Mail {name} must not be empty")
	if "\r" in text or "\n" in text:
		raise ValueError(f"Mail {name} must not contain line breaks")
	return text

class SendMail:
	"""Send mail via SMTP without authentication (open relay / internal server)"""

	def __init__(self, mail_config: Mapping[str, object]) -> None:
		"""Build object from the mail section of the config file"""
		try:
			host = mail_config["smtp_host"]
			port = mail_config["smtp_port"]
			timeout = mail_config["smtp_timeout"]
			from_addr = mail_config["From"]
			reply_to = mail_config["Reply-To"]
			body = mail_config["body"]
		except KeyError as exc:
			raise ValueError(f"Missing mail config key: {exc.args[0]}") from exc
		try:
			self._port = int(port)  # type: ignore[arg-type]
			self._timeout = float(timeout)  # type: ignore[arg-type]
		except (TypeError, ValueError) as exc:
			raise ValueError(f"Invalid smtp_port or smtp_timeout: {exc}") from exc
		if self._port < 1 or self._port > 65535:
			raise ValueError(f"Invalid smtp_port: {self._port}")
		if self._timeout <= 0:
			raise ValueError(f"Invalid smtp_timeout: {self._timeout}")
		self._host = _header_value(str(host), "smtp_host")
		self._from = _header_value(str(from_addr), "From")
		self._reply_to = _header_value(str(reply_to), "Reply-To")
		self._body = str(body)

	def is_reachable(self) -> bool:
		"""Return True if the configured SMTP host accepts a connection"""
		try:
			with SMTP(self._host, self._port, timeout=self._timeout) as smtp:
				smtp.noop()
			return True
		except (OSError, SMTPException):
			return False

	def format_body(self, inserts: Sequence[object]) -> str:
		"""Replace each ``%`` in the body with the next insert; ``%%`` is a literal ``%``."""
		parts: list[str] = []
		insert_i = 0
		i = 0
		body = self._body
		while i < len(body):
			if body[i] != "%":
				parts.append(body[i])
				i += 1
				continue
			if i + 1 < len(body) and body[i + 1] == "%":
				parts.append("%")
				i += 2
				continue
			if insert_i >= len(inserts):
				raise ValueError(
					f"Mail body needs more than {insert_i} value(s), got {len(inserts)}"
				)
			parts.append(f"{inserts[insert_i]}")
			insert_i += 1
			i += 1
		return "".join(parts)

	def send(self, to_address: str, subject: str, inserts: Sequence[object]) -> None:
		"""Compose and send mail via SMTP"""
		to_address = _header_value(to_address, "To")
		subject = _header_value(subject, "Subject")
		msg = MIMEText(self.format_body(inserts), "plain", "utf-8")
		msg["From"] = self._from
		msg["Reply-To"] = self._reply_to
		msg["To"] = to_address
		msg["Subject"] = Header(subject, "utf-8")
		with SMTP(self._host, self._port, timeout=self._timeout) as smtp:
			smtp.send_message(msg)
