#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Application logging for Cirdan.

Uses one process-wide ``logging.Logger`` named ``cirdan``. Static helpers
(``Logger.debug`` / ``info`` / ``warning`` / ``error`` / ``critical``) write to
that logger and are safe to call as ``Log.*`` from anywhere after construction.

An instance wires up the sinks:

- **echo** — INFO+ to a callable (``print`` or the GUI info pane); no timestamps
- **lastlog** — DEBUG+ file under ``settings.local_path`` (truncated each run)
- **remote** — DEBUG+ file under the destination log tree for one copy job
- **user** — INFO+ lines buffered in memory, flushed on ``close_user``

Call ``close_remote`` / ``close_user`` when a job ends. On fatal failure use
``crash``, which closes every sink and copies lastlog to the crashlog path.
"""

import logging
from typing import TYPE_CHECKING
from sys import exc_info
from time import strftime
from traceback import format_exc
from collections.abc import Callable
from classes.path import Path
from classes.settings import Settings
if TYPE_CHECKING:
	from classes.source import Source

class Logger:
	"""Named-logger facade with echo, lastlog, remote, and optional user sinks."""

	_NAME = "cirdan"
	_LEVELS = frozenset({"debug", "info", "warning", "error", "critical"})
	_FILE_FORMAT = logging.Formatter(
		"%(asctime)s %(levelname)s: %(message)s",
		datefmt="%Y-%m-%d %H:%M:%S",
	)

	@staticmethod
	def _get_logger() -> logging.Logger:
		"""Return the shared ``cirdan`` logger (create on first use)."""
		return logging.getLogger(Logger._NAME)

	@staticmethod
	def debug(message: str) -> None:
		"""Log a DEBUG line (lastlog / remote; not echoed to the UI by default)."""
		Logger._get_logger().debug(message)

	@staticmethod
	def info(message: str) -> None:
		"""Log an INFO line (echo, user, and file sinks)."""
		Logger._get_logger().info(message)

	@staticmethod
	def exception(level: str, message: str | None = None) -> str:
		"""Log at ``level``, appending the active traceback when inside ``except``.

		``level`` must be one of debug/info/warning/error/critical. With neither
		a message nor an active exception, logs ``Unknown error``. Returns the
		exact text that was logged (for dialogs / re-raises).
		"""
		parts: list[str] = []
		if message:
			parts.append(f"{message}")
		if exc_info()[0] is not None:
			parts.append(format_exc().strip())
		msg = "\n".join(parts) if parts else "Unknown error"
		name = level.lower()
		if name not in Logger._LEVELS:
			raise ValueError(f"Unknown log level: {level}")
		getattr(Logger._get_logger(), name)(msg)
		return msg

	@staticmethod
	def warning(message: str | None = None) -> str:
		"""Log a WARNING; see ``exception`` for message / traceback rules."""
		return Logger.exception("warning", message=message)

	@staticmethod
	def error(message: str | None = None) -> str:
		"""Log an ERROR; see ``exception`` for message / traceback rules."""
		return Logger.exception("error", message=message)

	@staticmethod
	def critical(message: str | None = None) -> str:
		"""Log a CRITICAL line; see ``exception`` for message / traceback rules."""
		return Logger.exception("critical", message=message)

	def __init__(self, settings: Settings, echo: Callable[..., None] = print) -> None:
		"""Attach echo + lastlog sinks and emit the launch banner.

		Does not open remote/user logs; call ``add_remote`` / ``add_user`` per job.
		``echo`` is any ``print``-compatible callable (GUI replaces it via ``set_echo``).
		"""
		self._settings = settings
		self._labels = self._settings.labels
		self.basic_info = (
			f"{self._labels.hostname}: {self._settings.hostname}, "
			f"{self._labels.username}: {self._settings.username}, "
			f"{self._settings.app["name"]} v{self._settings.version}"
		)
		self._logger = Logger._get_logger()
		self._logger.setLevel(logging.DEBUG)
		self._logger.propagate = False
		self._echo_handler: logging.Handler | None = None
		self._echo_handler = self.set_echo(echo=echo)
		self._settings.local_path.mkdir(parents=True, exist_ok=True)
		self._lastlog_path = self._settings.local_path.joinpath(self._settings.lastlog_name)
		self._lastlog_handler = self.add_file(self._lastlog_path)
		self._remote_path: Path | None = None
		self._remote_handler: logging.Handler | None = None
		self._user_path: Path | None = None
		self._user_handler: logging.Handler | None = None
		self._user_messages: list[str] = []
		self.debug(f"{self.basic_info} {self._labels.launched}")
		self.debug(f"App path: {self._settings.app_path}")

	def add_file(self, path: Path, level: int = logging.DEBUG) -> logging.Handler:
		"""Open ``path`` for writing (truncate) and attach it as a file sink."""
		handler = logging.FileHandler(mode="w", filename=str(path), encoding="utf-8")
		handler.setFormatter(self._FILE_FORMAT)
		handler.setLevel(level)
		self._logger.addHandler(handler)
		return handler

	def set_echo(self, echo: Callable[..., None] = print) -> logging.Handler:
		"""Replace the echo sink; keeps the previous handler level if one existed.

		Blank / whitespace-only records are dropped so progress ``\\r`` noise from
		other code paths does not spam the UI.
		"""
		level = logging.INFO

		class echo_stream:
			def write(self, msg: str) -> int:
				text = msg.strip()
				if text:
					echo(text)
				return len(msg)

			def flush(self) -> None:
				pass

		if self._echo_handler:
			level = self._echo_handler.level
			self._logger.removeHandler(self._echo_handler)
			self._echo_handler.close()
		self._echo_handler = logging.StreamHandler(stream=echo_stream())
		self._echo_handler.setLevel(level)
		self._logger.addHandler(self._echo_handler)
		return self._echo_handler

	def add_user(self, path: Path, level: int = logging.INFO) -> None:
		"""Start a user-requested log: buffer formatted lines until ``close_user``.

		Replaces any previous user sink (flushing it first). ``path`` is resolved
		now; the parent directory is created when the file is written.
		"""
		if self._user_handler:
			self.close_user()
		self.debug(f"Setting up user log, path: {path}")
		self._user_path = path.resolve()
		self._user_messages = []
		logger = self

		class store_stream:
			def write(self, msg: str) -> int:
				text = msg.strip()
				if text:
					logger._user_messages.append(text)
				return len(msg)

			def flush(self) -> None:
				pass

		self._user_handler = logging.StreamHandler(stream=store_stream())
		self._user_handler.setFormatter(self._FILE_FORMAT)
		self._user_handler.setLevel(level)
		self._logger.addHandler(self._user_handler)
		self.info(f"{self.basic_info}, {self._labels.logfile}")

	def close_user(self) -> None:
		"""Detach the user sink and write the buffered lines to ``_user_path``."""
		if not self._user_handler:
			return
		self._logger.removeHandler(self._user_handler)
		self._user_handler.close()
		self._user_handler = None
		self.debug("Closing user log")
		if self._user_path:
			self._user_path.parent.mkdir(parents=True, exist_ok=True)
			self._user_path.write_text("\n".join(self._user_messages), encoding="utf-8")
		self._user_path = None
		self._user_messages = []

	def add_remote(self, src: Source) -> str | None:
		"""Open the per-job remote log under ``log_path/destination/source``.

		Filename comes from ``settings.log_name`` (strftime). On success logs the
		session header and returns ``None``. On failure returns the logged error
		string (missing destination or OS error creating the file).
		"""
		if self._remote_handler:
			self.close_remote()
		if not self._settings.destination_path:
			return self.error(self._labels.no_accessible_destination)
		remote_log_dir_path = self._settings.log_path / self._settings.destination_path.name / src.name
		self._remote_path = remote_log_dir_path / strftime(self._settings.log_name)
		try:
			remote_log_dir_path.mkdir(parents=True, exist_ok=True)
			self._remote_handler = self.add_file(self._remote_path)
		except OSError:
			self._remote_path = None
			self._remote_handler = None
			return self.error()
		self.info(
			f"{self.basic_info}, "
			f"{self._labels.source_dir}: {src.top_dir_path}, "
			f"{self._labels.target_dir}: {self._settings.destination_path / src.name}"
		)
		return None

	def get_remote_parent(self) -> Path | None:
		"""Directory that holds the current remote log file, or ``None`` if closed."""
		if self._remote_path:
			return self._remote_path.parent
		return None

	def close_remote(self) -> None:
		"""Detach and close the remote file sink (no-op if none is open)."""
		if self._remote_handler:
			self._logger.removeHandler(self._remote_handler)
			self._remote_handler.close()
			self._remote_handler = None
		self.debug(f"Closing remote log, path: {self._remote_path}")
		self._remote_path = None

	def crash(self, message: str | None = None) -> str:
		"""Shut down every sink after a fatal error and copy lastlog to crashlog.

		Logs CRITICAL (with traceback if active), closes remote/user/echo/lastlog,
		calls ``logging.shutdown``, then best-effort copies lastlog to
		``settings.log_path`` using ``crashlog_name`` (``%u`` → username). Returns
		the critical message text for the caller to show or re-raise.
		"""
		message = self.critical(message=message)
		self.close_remote()
		self.close_user()
		if self._echo_handler:
			self._logger.removeHandler(self._echo_handler)
			self._echo_handler.close()
			self._echo_handler = None
		self._logger.removeHandler(self._lastlog_handler)
		self._lastlog_handler.close()
		logging.shutdown()
		try:
			crash_path = self._settings.log_path.joinpath(
				strftime(self._settings.crashlog_name.replace("%u", self._settings.username))
			)
			crash_path.parent.mkdir(parents=True, exist_ok=True)
			self._lastlog_path.copy(crash_path)
		except Exception:
			pass
		return message
