#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from collections.abc import Generator, Callable
from io import TextIOWrapper
from pathlib import Path as PathlibPath
from time import strftime
from sys import executable
from classes.size import Size

class Path(PathlibPath):
	"""Methods to check and create paths"""

	def __str__(self) -> str:
		"""Readable path with forward slashes (avoid as_posix: it calls str())"""
		return PathlibPath.__str__(self).replace("\\", "/")

	def __repr__(self) -> str:
		"""Same as str for consistent logging / debug output"""
		return self.__str__()

	def win32(self) -> str:
		"""Native separators for Win32 APIs. ``str(Path)`` uses forward slashes."""
		return PathlibPath.__str__(self)

	@staticmethod
	def app_directory() -> Path:
		"""Get the application path"""
		this_executable = Path(executable)
		return Path(__file__).parent.parent if this_executable.name.startswith("python") else this_executable.parent

	@staticmethod
	def bundle_directory() -> Path:
		"""Data files packed into a frozen executable, otherwise the app directory.

		PyInstaller extracts those files to ``sys._MEIPASS`` (a local temp
		folder). That copy stays readable when the folder next to the exe
		is a mapped drive the elevated process cannot see.
		"""
		import sys
		meipass = getattr(sys, "_MEIPASS", None)
		return Path(meipass) if isinstance(meipass, str) and meipass else Path.app_directory()

	@staticmethod
	def executable() -> Path:
		"""Get the executable path"""
		return Path(executable).resolve()

	def append_name(self, name: str, use_strftime: bool = False) -> Path:
		"""Append name to path; optionally expand strftime codes in name"""
		return self.joinpath(strftime(name) if use_strftime else name)

	def get_filesize(self) -> Size:
		"""Return size of file"""
		return Size(self.stat().st_size)

	def is_accessible(self) -> bool:
		"""Check if path is an accessible directory (iterdir can fail in AD environments)"""
		try:
			if not self.is_dir():
				return False
			next(iter(self.iterdir()), None)
			return True
		except OSError:
			return False

	def rrglob(
		self,
		pattern: str,
		case_sensitive: bool | None = None,
		recurse_symlinks: bool = False,
	) -> Generator[tuple[Path, str], None, None]:
		"""Recursive glob yielding (path, relative posix path including parent name)"""
		resolved = self.resolve()
		for path in resolved.rglob(
			pattern,
			case_sensitive=case_sensitive,
			recurse_symlinks=recurse_symlinks,
		):
			yield path, path.relative_to(resolved.parent).as_posix()

	def open_w(self) -> TextIOWrapper:
		"""Open file to write utf-8 text"""
		return self.open(mode="w", encoding="utf-8")

	def mk(self) -> bool:
		"""Create directory if it does not already exist as an accessible dir.

		Returns True when mkdir ran. Raises FileExistsError if a non-directory
		already occupies this path.
		"""
		if self.is_accessible():
			return False
		if (self.exists() or self.is_symlink()) and not self.is_dir():
			raise FileExistsError(str(self))
		self.mkdir(parents=True, exist_ok=True)
		return True

	def write_text_file(self, filename: str, text: str, use_strftime: bool = False) -> int:
		"""Write text to a file under this directory"""
		return self.append_name(filename, use_strftime=use_strftime).write_text(text, encoding="utf-8")

	def remove_tree(self) -> None:
		"""Remove a file or directory tree (does not follow directory symlinks)"""
		if not self.exists() and not self.is_symlink():
			return
		if self.is_dir() and not self.is_symlink():
			try:
				children = list(self.iterdir())
			except OSError:
				children = []
			for child in children:
				child.remove_tree()
			try:
				self.rmdir()
			except OSError:
				pass
		else:
			self.unlink(missing_ok=True)

	def mirror_dir_into(self, dst: Path, echo: Callable[[str], None] | None = None) -> None:
		"""Mirror this directory into dst (copy/update all entries, then delete extras in dst)"""
		src = self.resolve()
		dst = Path(dst).resolve()
		if not src.is_dir():
			raise NotADirectoryError(f"Source is not a directory: {src}")
		if src == dst:
			raise ValueError(f"Source and destination are the same: {src}")
		try:
			dst.relative_to(src)
		except ValueError:
			pass
		else:
			raise ValueError(f"Destination is inside source: {dst}")
		try:
			src.relative_to(dst)
		except ValueError:
			pass
		else:
			raise ValueError(f"Source is inside destination: {src}")
		dst.mkdir(parents=True, exist_ok=True)
		for path in src.rglob("*"):
			relative = path.relative_to(src)
			target = dst / relative
			if path.is_dir() and not path.is_symlink():
				if echo:
					echo(f"Creating {target}")
				target.mkdir(parents=True, exist_ok=True)
			elif path.is_file():
				target.parent.mkdir(parents=True, exist_ok=True)
				if echo:
					echo(f"Copying {path} to {target}")
				path.copy(target)
		for path in sorted(dst.rglob("*"), key=lambda p: len(p.parts), reverse=True):
			relative = path.relative_to(dst)
			if not (src / relative).exists():
				if echo:
					echo(f"Deleting {path}")
				path.remove_tree()
