#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from typing import TYPE_CHECKING
from time import perf_counter, strftime
from datetime import timedelta
from shutil import rmtree
from classes.logger import Logger as Log
from classes.destination import Destination
from classes.interface import CopyMD5, Moveto
from classes.size import Size
from classes.console import Rotator
from classes.sendmail import SendMail
if TYPE_CHECKING:
	from classes.source import Source
	from classes.settings import Settings
	from classes.path import Path
	from threading import Event
	from collections.abc import Callable

class Worker:
	"""Copy source tree to the selected destination via copymd5 / moveto."""

	def __init__(
		self,
		source: Source,
		settings: Settings,
		kill: Event | None = None,
		echo: Callable[..., None] = print,
	) -> None:
		self._source = source
		self._settings = settings
		self._kill_switch = kill
		self._echo = echo
		self._destination = Destination(settings)
		todos = self._settings.destination_todos
		if not todos:
			raise ValueError(self._settings.labels.no_valid_todo)
		if not self._source.name:
			raise ValueError(self._settings.labels.missing_source)
		if len(todos) == 1:
			self._todo = next(iter(todos.values()))
		elif self._settings.selected_todo:
			self._todo = todos.get(self._settings.selected_todo)
		else:
			self._todo = None
			for values in todos.values():
				if values.get("check_box") is False:
					self._todo = values
					break
		if not self._todo:
			raise ValueError(self._settings.selected_todo or self._settings.labels.missing_todo_msg)
		if not self._destination.path:
			raise ValueError(self._settings.labels.no_accessible_destination)
		self._target_dir_path = self._destination.get_tmp_dir(self._todo, self._source.name) or self._destination.path / self._source.name
		self._tsv_path = self._settings.log_path / self._destination.path.name / self._source.name / strftime(self._settings.tsv_name)
		self._mail_address = f"{self._settings.mail_to}@{self._settings.domain}" if self._settings.mail_to else None
		self._processed_bytes = Size(0)
		self._read_errors = 0
		self._write_errors = 0
		self._mismatches = 0
		self._exceptions = 0
		self._indicator = Rotator()
		self._copy_start = 0.0
		self._progress_len = 0

	def _killed(self) -> bool:
		"""True when the kill switch has been set"""
		return bool(self._kill_switch and self._kill_switch.is_set())

	@staticmethod
	def _format_eta(seconds: float) -> str:
		"""Format remaining seconds as H:MM:SS or M:SS"""
		if seconds < 0 or seconds != seconds or seconds == float("inf"):
			return "--:--"
		total = int(seconds)
		hours, rem = divmod(total, 3600)
		minutes, secs = divmod(rem, 60)
		if hours:
			return f"{hours}:{minutes:02d}:{secs:02d}"
		return f"{minutes}:{secs:02d}"

	def _progress_echo(self, text: str) -> None:
		"""Overwrite the current progress line; pad so shorter text clears leftovers"""
		pad = max(0, self._progress_len - len(text))
		line = text + (" " * pad)
		try:
			self._echo(line, end="\r", flush=True)
		except TypeError:
			self._echo(line, end="\r")
		self._progress_len = len(text)

	def _finish_progress(self) -> None:
		"""End the \\r progress line so the next log starts cleanly"""
		if self._progress_len:
			try:
				self._echo("", end="\n", flush=True)
			except TypeError:
				self._echo("", end="\n")
			self._progress_len = 0

	def _update_progress(self, line: str, last_bytes: int) -> int:
		"""Apply absolute byte count from copymd5; show overall Size, %, ETA, rotator"""
		try:
			current = int(line.strip())
		except ValueError:
			return last_bytes
		if current >= last_bytes:
			self._processed_bytes += Size(current - last_bytes)
			last_bytes = current
		total = self._source.size
		done = self._processed_bytes
		percent = done % total
		elapsed = perf_counter() - self._copy_start
		if int(done) > 0 and elapsed > 0:
			rate = int(done) / elapsed
			remaining = max(int(total) - int(done), 0)
			eta = self._format_eta(remaining / rate if rate else 0)
		else:
			eta = "--:--"
		text = self._settings.labels.copy_progress.replace(
			"#1", f"{done}").replace(
			"#2", f"{total}").replace(
			"#3", f"{percent}").replace(
			"#4", eta
		) + f" {self._indicator.get()}"
		self._progress_echo(text)
		return last_bytes

	def _copymd5(self, src_path: Path) -> str | None:
		"""Copy one directory or file with copymd5; return 'killed' if stopped"""
		if not src_path:
			self._exceptions += 1
			Log.error(self._settings.labels.not_a_valid_file.replace("#", f"{src_path}"))
			return None
		copymd5 = CopyMD5(src_path, self._target_dir_path, self._tsv_path)
		Log.info(self._settings.labels.running.replace("#", f"{copymd5}"))
		last_bytes = 0
		rc = -1
		try:
			for line in copymd5.stdout:
				if self._killed():
					copymd5.terminate()
					copymd5.wait()
					return "killed"
				if line.strip():
					last_bytes = self._update_progress(line, last_bytes)
			rc = copymd5.wait()
		finally:
			self._finish_progress()
		if rc == 0:
			return None
		stderr = (copymd5.stderr.read() or "").strip()
		if rc == 2 and "killed" in stderr.lower():
			return "killed"
		try:
			write_errors, read_errors, mismatches = (
				int(p.split("(")[0].strip()) for p in stderr.split(":")[1].split("/")[:3]
			)
			error_msg = Log.error(message=self._settings.labels.copy_error.replace(
				"#1", f"{copymd5}").replace(
				"#2", f"{read_errors}").replace(
				"#3", f"{write_errors}").replace(
				"#4", f"{mismatches}")
			)
			self._read_errors += read_errors
			self._write_errors += write_errors
			self._mismatches += mismatches
		except (ValueError, IndexError):
			error_msg = stderr or f"{copymd5} failed with exit code {rc}"
			Log.error(error_msg)
			self._exceptions += 1
			return None
		Log.error(error_msg)
		return None

	def _cleanup(self) -> None:
		"""Remove temporary upload-prefix directory after abort"""
		if self._todo.get("upload_prefix"):
			try:
				rmtree(self._target_dir_path)
			except Exception:
				Log.error()
				self._exceptions += 1

	def _moveto(self) -> str | None:
		"""Rename/merge temp tree into final destination; return 'killed' if stopped"""
		target_dir_path = self._destination.path / self._source.name
		moveto = Moveto(self._target_dir_path, target_dir_path)
		Log.info(self._settings.labels.running.replace("#", f"{moveto}"))
		while moveto.poll() is None:
			if self._killed():
				moveto.terminate()
				moveto.wait()
				return "killed"
			try:
				moveto.wait(timeout=0.25)
			except Exception:
				pass
		if stderr := (moveto.stderr.read() or "").strip():
			self._exceptions += 1
			Log.error(stderr)
			return None
		self._target_dir_path = target_dir_path
		return None

	def run(self) -> str | int:
		"""Run the copy; return ``'killed'`` or an error count (0 = success)."""
		start_time = perf_counter()
		self._copy_start = start_time
		if (self._target_dir_path.is_dir() and self._todo.get("upload_prefix")) or self._target_dir_path.is_file():
			raise FileExistsError(Log.error(self._settings.labels.target_exists.replace("#", f"{self._target_dir_path}")))
		self._target_dir_path.mkdir(parents=True, exist_ok=True)
		self._tsv_path.parent.mkdir(parents=True, exist_ok=True)
		self._tsv_path.write_text(f"{self._settings.tsv_header}\n", encoding="utf-8")
		for values in self._source.sub_dirs.values():
			if (returncode := self._copymd5(values.get("path"))) == "killed":
				self._cleanup()
				return returncode
		for values in self._source.sub_files.values():
			if (returncode := self._copymd5(values.get("path"))) == "killed":
				self._cleanup()
				return returncode
		if self._todo.get("upload_prefix"):
			if (returncode := self._moveto()) == "killed":
				self._cleanup()
				return returncode
			if self._exceptions:
				return self._write_errors + self._read_errors + self._mismatches + self._exceptions
		try:
			self._tsv_path.copy_into(self._target_dir_path)
		except Exception:
			Log.error()
			self._exceptions += 1
		try:
			self._destination.delete_trigger(self._todo, self._source.name)
		except Exception:
			Log.warning()
			self._exceptions += 1
		try:
			self._destination.write_todo(self._todo, self._source.name)
		except Exception:
			Log.error()
			self._exceptions += 1
		try:
			self._destination.write_meta(self._todo, self._source)
		except Exception:
			Log.error()
			self._exceptions += 1
		try:
			self._destination.write_trigger(self._todo, self._source.name)
		except Exception:
			Log.error()
			self._exceptions += 1
		duration = timedelta(seconds=perf_counter() - start_time)
		if self._settings.sendmail and self._mail_address:
			try:
				SendMail(self._settings.mail).send(
					self._mail_address,
					self._settings.mail_subject,
					(
						f"{self._source.name}",
						f"{self._processed_bytes}",
						f"{self._source.file_cnt}",
						f"{self._read_errors}",
						f"{self._write_errors}",
						f"{self._mismatches}"
					),
				)
			except Exception:
				Log.error(self._settings.labels.mail_error.replace("#", f"{self._mail_address}"))
				self._exceptions += 1
		log_msg = self._settings.labels.copy_finished.replace(
			"#1", f"{self._processed_bytes}").replace(
			"#2", f"{self._source.file_cnt}").replace(
			"#3", f"{self._read_errors}").replace(
			"#4", f"{self._write_errors}").replace(
			"#5", f"{self._mismatches}").replace(
			"#6", f"{self._exceptions}").replace(
			"#7", f"{duration}"
		)
		if self._exceptions or self._read_errors or self._write_errors or self._mismatches:
			Log.error(log_msg)
		else:
			Log.info(log_msg)
		return self._write_errors + self._read_errors + self._mismatches + self._exceptions
