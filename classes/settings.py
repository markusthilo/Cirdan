#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Static config and per-user settings for Cirdan.

``Config`` loads ``config.json`` (or a path given at construction). Top-level
keys become attributes. The ``paths`` object is keyed by OS name
(``Windows`` / ``Linux``); only the current platform’s map is applied, with
``$HOME`` / ``$APP`` prefixes expanded.

``Settings`` builds on that: it loads UI labels, merges the small JSON file
under ``local_path`` (last destination, mail prefs, geometry), and resolves
which destinations are reachable. CLI overrides (``-d`` / ``-p`` / ``-t`` /
``-u`` / ``-m`` / …) win over the saved file.

Destination selection fills ``destination_path``, ``destination_todos``, and
``destination_do_nothing`` (the todo whose ``check_box`` is false). ``id`` is
JSON written into trigger files so halted uploads can be matched by username.
"""

from time import strftime
from typing import Any
from platform import node, system
from json import load, dump, dumps
from getpass import getuser
from pprint import pformat
from types import SimpleNamespace
from classes.path import Path

__system__ = system()

class Config:
	"""Load static configuration from ``config.json`` into attributes."""

	def __init__(self, path: Path | str | None = None) -> None:
		"""Read config from ``path``, or ``<app>/config.json`` when omitted."""
		self.app_path = Path.app_directory()
		path = self._config_file(path)
		self._repr_name = "Config"
		with path.open(encoding="utf-8") as fp:
			for key, value in load(fp).items():
				if key == "paths":
					try:
						system_paths = value[__system__]
					except KeyError as exc:
						raise ValueError(
							f"config.json has no paths for system {__system__!r}"
						) from exc
					for path_key, path_value in system_paths.items():
						self.__dict__[path_key] = self._resolve_path(path_value) if path_value else None
				else:
					self.__dict__[key] = value

	def _resolve_path(self, path_value: str) -> Path:
		"""Expand ``$HOME`` / ``$APP`` prefixes (case-insensitive) and resolve.

		Accepts bare ``$HOME`` / ``$APP`` or a prefix plus ``/…``. Other values
		are resolved as ordinary paths (relative to the process cwd).
		"""
		normalized = path_value.replace("\\", "/")
		upper = normalized.upper()
		if upper == "$HOME" or upper.startswith("$HOME/"):
			rest = normalized[6:] if upper.startswith("$HOME/") else ""
			return Path().home().joinpath(rest).resolve() if rest else Path().home().resolve()
		if upper == "$APP" or upper.startswith("$APP/"):
			rest = normalized[5:] if upper.startswith("$APP/") else ""
			return self._app_file(rest)
		return Path(path_value).resolve()

	def _config_file(self, path: Path | str | None) -> Path:
		"""Config path: explicit, else beside the app, else packed into the exe."""
		if path:
			return Path(path).resolve()
		beside = self.app_path.joinpath("config.json")
		if beside.is_file():
			return beside
		bundled = Path.bundle_directory().joinpath("config.json")
		return bundled if bundled.is_file() else beside

	def _app_file(self, rest: str) -> Path:
		"""Resolve a ``$APP`` path, using the packed copy when the app dir has none."""
		candidate = self.app_path.joinpath(rest) if rest else self.app_path
		if self._present(candidate, rest):
			return candidate.resolve()
		bundled = Path.bundle_directory().joinpath(rest) if rest else Path.bundle_directory()
		if self._present(bundled, rest):
			return bundled.resolve()
		return candidate

	@staticmethod
	def _present(candidate: Path, rest: str) -> bool:
		"""True when a ``$APP`` file or the app directory itself is reachable."""
		return candidate.is_file() if rest else candidate.is_dir()

	def __repr__(self) -> str:
		"""Multi-line key = value dump for debugging"""
		lines = [f"{self._repr_name}:"]
		width = max((len(key) for key in self.__dict__), default=0)
		for key, value in self.__dict__.items():
			formatted = pformat(value, width=76, sort_dicts=False)
			if "\n" in formatted:
				indented = formatted.replace("\n", "\n" + " " * (width + 3))
				lines.append(f"  {key:<{width}} = {indented}")
			else:
				lines.append(f"  {key:<{width}} = {formatted}")
		return "\n".join(lines)

class Settings(Config):
	"""Runtime settings: config + labels + saved prefs + selected destination."""

	@staticmethod
	def get_version() -> str:
		"""Read ``version.txt`` next to the app; fall back to a dated alpha tag."""
		try:
			return Path.app_directory().joinpath("version.txt").read_text(encoding="utf-8").strip()
		except FileNotFoundError:
			return strftime("2_Alpha_%Y-%m-%d")

	def __init__(self,
		config: Path | None = None,
		source_name: str | None = None,
		destination_name: str | None = None,
		destination_path: Path | str | None = None,
		no_source_check: bool = False,
		todo: str | None = None,
		username: str | None = None,
		mail_to: str | None = None,
		mail_subject: str | None = None,
		user_log: Path | None = None,
		require_destinations: bool = True,
	) -> None:
		"""Load config/labels/prefs and pick an initial destination.

		Args:
			config: Alternate ``config.json`` path (CLI ``-c``).
			source_name: Forced top-level source name (CLI ``-o``).
			destination_name: Destination key from ``destinations`` (CLI ``-d``).
			destination_path: Override that destination's path (CLI ``-p``);
				requires ``destination_name``. Sets ``destination_arg_set``.
			no_source_check: Skip whitelist/blacklist/path-length checks (``-n``).
			todo: Initial further-processing option (CLI ``-t``).
			username: Value stored in trigger JSON (CLI ``-u``); else saved or OS user.
			mail_to: Local part of the notify address (CLI ``-m``); implies sendmail.
			mail_subject: Override ``mail["default-subject"]`` (CLI ``-s``).
			user_log: Optional user-requested log file path (CLI ``-l``).
			require_destinations: When False (installers), skip destination discovery
				so missing import mounts do not abort config/label loading.

		With one reachable destination it is selected automatically. With several,
		the last saved name is restored when still reachable; otherwise destination
		stays unset until the GUI/CLI chooses one.
		"""
		self.system = system()
		self._repr_name = "Settings"
		self.hostname = node()
		try:
			super().__init__(config)
		except Exception as exc:
			raise ValueError(f"Failed to load configuration: {exc}") from exc
		try:
			with self.labels_path.open(encoding="utf-8") as fp:
				self.labels = SimpleNamespace(**load(fp))
		except Exception as exc:
			raise ValueError(f"Failed to load labels from {self.labels_path}") from exc
		self._path = self.local_path / self.settings_name
		try:
			with self._path.open(encoding="utf-8") as fp:
				items: dict[str, Any] = load(fp)
		except Exception:
			items = {}
			try:
				self.local_path.mkdir(parents=True, exist_ok=True)
			except OSError:
				pass
		self.source_name = source_name
		self.destination_todos = None
		self.destination_do_nothing = None
		if not require_destinations:
			self.destination_arg_set = False
			self.accessible_destinations = dict[str, Path]()
			self.destination_name = None
			self.destination_path = None
		elif destination_path:
			if not destination_name:
				raise ValueError(self.labels.destination_name_required)
			if destination_name not in self.destinations:
				raise ValueError(self.labels.bad_destination.replace("#", destination_name))
			resolved = Path(destination_path).resolve()
			if not resolved.is_accessible():
				raise ValueError(self.labels.destination_not_accessible.replace("#", destination_name))
			self.destination_arg_set = True
			self.accessible_destinations = {destination_name: resolved}
			self.set_destination(destination_name)
		else:
			self.destination_arg_set = False
			self.accessible_destinations = dict[str, Path]()
			for dst_name, dst_values in self.destinations.items():
				path_key = dst_values.get("path")
				dst_path = self.__dict__.get(path_key) if path_key else None
				if not isinstance(dst_path, Path):
					continue
				if dst_path.is_accessible():
					self.accessible_destinations[dst_name] = dst_path
			if not self.accessible_destinations:
				raise ValueError(self.labels.no_accessible_destination)
			if len(self.accessible_destinations) == 1:
				self.set_destination(next(iter(self.accessible_destinations.keys())))
			else:
				saved = items.get("destination")
				if saved in self.accessible_destinations:
					self.set_destination(saved)
				else:
					self.destination_name = None
					self.destination_path = None
					self.destination_todos = None
					self.destination_do_nothing = None
		self.selected_todo = todo if self.destination_todos and todo in self.destination_todos else None
		self.no_source_check = no_source_check
		self.username = username or items.get("username") or getuser()
		self.sendmail = bool(mail_to) or bool(items.get("sendmail", False))
		self.mail_to = mail_to or items.get("mail_to", "")
		self.mail_subject = mail_subject or items.get("mail_subject") or self.mail["default-subject"]
		self.gui_geometry = items.get("gui_geometry", "")
		self.user_log = user_log
		self.version = self.get_version()
		self.id = dumps({"hostname": self.hostname, "username": self.username}, indent=2)

	def set_destination(self, destination_name: str | None) -> None:
		"""Select a destination by config name (or clear when ``None``).

		Updates ``destination_name``, ``destination_path`` (from
		``accessible_destinations``), ``destination_todos`` (the ``todo`` map
		named in ``destinations``), and ``destination_do_nothing`` (first entry
		with ``check_box: false``, if any).
		"""
		self.destination_name = destination_name
		self.destination_path = self.accessible_destinations.get(destination_name) if destination_name else None
		self.destination_todos = None
		self.destination_do_nothing = None
		if not destination_name:
			return
		if destination_name not in self.destinations:
			raise ValueError(self.labels.bad_destination.replace("#", destination_name))
		todo_key = self.destinations[destination_name].get("todo")
		todos = self.todo.get(todo_key) if todo_key else None
		if not isinstance(todos, dict):
			raise ValueError(self.labels.bad_destination.replace("#", destination_name))
		self.destination_todos = todos
		for todo, values in self.destination_todos.items():
			if values.get("check_box") is False:
				self.destination_do_nothing = todo
				break

	def set_todo(self, todo: str | None) -> None:
		"""Remember the chosen further-processing option name"""
		self.selected_todo = todo

	def get_todo(self) -> tuple[str | None, bool]:
		"""Return ``(selected_todo, check_box)``, or ``(None, False)`` if unset/invalid."""
		if self.destination_todos and self.selected_todo in self.destination_todos:
			return self.selected_todo, bool(self.destination_todos[self.selected_todo].get("check_box"))
		return None, False

	def save(self, gui_geometry: str | None = None) -> None:
		"""Write durable prefs to ``local_path`` / ``settings_name``.

		Persists destination, username, mail toggle/address/subject, and optional
		window geometry. Does not rewrite ``config.json``.
		"""
		self.local_path.mkdir(parents=True, exist_ok=True)
		with self._path.open("w", encoding="utf-8") as fp:
			dump(
				{
					"destination": self.destination_name,
					"username": self.username,
					"sendmail": self.sendmail,
					"mail_to": self.mail_to,
					"mail_subject": self.mail_subject,
					"gui_geometry": gui_geometry or self.gui_geometry
				}, fp, indent=2
			)
