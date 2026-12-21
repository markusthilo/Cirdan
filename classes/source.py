#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from collections.abc import Generator
from threading import Event
from classes.path import Path
from classes.regex import RegEx
from classes.size import Size
from classes.settings import Settings

class Source:
	"""Source tree for a copy job: optional top dir, subdirs, and loose files."""

	def __init__(self, settings: Settings) -> None:
		self._labels = settings.labels
		if settings.no_source_check:
			self.top_dir_whitelist = None
			self.sub_dir_whitelist = None
			self.blacklist = None
			self.countlist = None
			self.max_path_length = None
		else:
			self.top_dir_whitelist = RegEx(settings.source_top_dir_whitelist) if settings.source_top_dir_whitelist else None
			self.sub_dir_whitelist = RegEx(settings.source_sub_dir_whitelist) if settings.source_sub_dir_whitelist else None
			self.blacklist = RegEx(settings.source_blacklist) if settings.source_blacklist else None
			self.countlist = RegEx(settings.count_paths) if settings.count_paths else None
			self.max_path_length = settings.max_path_length
		self.sub_wishlist = RegEx(settings.source_sub_wishlist) if settings.source_sub_wishlist else None
		self.sub_suffixes = tuple(settings.source_sub_filetypes.keys())
		self.name: str | None = settings.source_name
		self.top_dir_path: Path | None = None
		self.sub_dirs = dict[str, dict[str, Path | Size | int]]()
		self.sub_files = dict[str, dict[str, Path | Size]]()
		self.file_cnt = 0
		self.size = Size(0)

	def __repr__(self) -> str:
		"""Printable summary of name, size, and members"""
		string = self.name if self.name else "Name not set"
		string += f" ({self.size}, {self.file_cnt} file(s))\n"
		if self.top_dir_path:
			string += f" -> {self.top_dir_path}\n"
		string += "sub_dirs\n"
		for key, value in self.sub_dirs.items():
			string += f"    {key}: {value}\n"
		string += "sub_files\n"
		for key, value in self.sub_files.items():
			string += f"    {key}: {value}\n"
		return string

	def is_empty(self) -> bool:
		"""True when no name and no subdirs/files have been added"""
		return not (self.name or self.sub_dirs or self.sub_files)

	def sub_dir_already_set(self, path: Path) -> str | None:
		"""Return the subdir name if it is already in the source, else None"""
		return path.name if path.name in self.sub_dirs else None

	def top_name(self, name: str | None) -> str | None:
		"""Return name if it passes the top-dir whitelist (or checks are off)"""
		if not name:
			return None
		if not self.top_dir_whitelist:
			return name
		if self.top_dir_whitelist.search(name):
			return name
		return None

	def top_dir(self, arg: Path | str) -> Path | None:
		"""Return path if it is an allowed top-level directory"""
		path = Path(arg).resolve()
		if not path.is_dir():
			raise NotADirectoryError(self._labels.not_a_directory.replace("#", str(path)))
		if not self.top_dir_whitelist:
			return path
		if self.top_dir_whitelist.search(path.name):
			return path
		return None

	def sub_dir(self, arg: Path | str) -> Path | None:
		"""Return path if it is an allowed subdirectory"""
		path = Path(arg).resolve()
		if not path.is_dir():
			raise NotADirectoryError(self._labels.not_a_directory.replace("#", str(path)))
		if not self.sub_dir_whitelist:
			return path
		if self.sub_dir_whitelist.search(path.name):
			return path
		return None

	def sub_file(self, arg: Path | str) -> Path | None:
		"""Return path if it is an allowed loose file (suffix whitelist)"""
		path = Path(arg).resolve()
		if not path.is_file():
			raise FileNotFoundError(self._labels.file_not_found.replace("#", str(path)))
		if not self.sub_suffixes:
			return path
		if path.suffix in self.sub_suffixes:
			return path
		return None

	def add_sub_dir(
		self, arg: Path | str, kill: Event | None = None
	) -> Generator[tuple[Path | None, int | str | None], None, None]:
		"""Scan a subdirectory; yield progress and policy hits; commit if finished.

		Yields ``(path, None)`` per file, ``(path, pattern)`` on blacklist hits,
		``(path, length)`` when over ``max_path_length``. Does not update
		``self.size`` / ``sub_dirs`` if ``kill`` is set mid-scan.
		"""
		path = self.sub_dir(arg)	
		if not path:
			yield arg, ValueError(self._labels.not_a_valid_directory.replace("#", str(arg)))
			return
		if path.name in self.sub_dirs:
			self.rm_sub_dir(path.name)
		size = Size(0)
		file_cnt = 0
		counted_paths = {pattern: 0 for pattern in self.countlist.get_patterns()} if self.countlist else None
		for abs_path, rel_path in path.rrglob("*"):
			if kill and kill.is_set():
				return
			if self.blacklist:
				if pattern := self.blacklist.search(rel_path):
					yield abs_path, pattern
			if self.max_path_length:
				path_length = len(rel_path)
				if path_length > self.max_path_length:
					yield abs_path, path_length
			if self.countlist and counted_paths is not None:
				if pattern := self.countlist.search(rel_path):
					counted_paths[pattern] += 1
			if abs_path.is_file():
				file_size = abs_path.get_filesize()
				size += file_size
				file_cnt += 1
				yield abs_path, None
		if kill and kill.is_set():
			return
		self.size += size
		self.file_cnt += file_cnt
		self.sub_dirs[path.name] = {"path": path, "size": size, "files": file_cnt}
		if counted_paths is not None:
			self.sub_dirs[path.name]["paths_count"] = counted_paths

	def rm_sub_dir(self, name: str) -> None:
		"""Remove a subdirectory and subtract its size/file count"""
		sub_dir = self.sub_dirs.pop(name)
		self.size -= sub_dir["size"]
		self.file_cnt -= sub_dir["files"]

	def add_sub_file(self, arg: Path | str, force: bool = False) -> str:
		"""Add a loose file; replace an existing entry with the same name.

		With ``force=True``, skip the suffix whitelist (user confirmed in the GUI).
		"""
		if force:
			path = Path(arg).resolve()
			if not path.is_file():
				raise FileNotFoundError(self._labels.file_not_found.replace("#", str(path)))
		else:
			path = self.sub_file(arg)
			if not path:
				raise ValueError(self._labels.not_a_valid_file.replace("#", str(arg)))
		if path.name in self.sub_files:
			self.rm_sub_file(path.name)
		size = path.get_filesize()
		self.file_cnt += 1
		self.size += size
		self.sub_files[path.name] = {"path": path, "size": size}
		return path.name

	def rm_sub_file(self, name: str) -> None:
		"""Remove a loose file and subtract its size/file count"""
		sub_file = self.sub_files.pop(name)
		self.size -= sub_file["size"]
		self.file_cnt -= 1

	def set_name(self, name: str) -> str:
		"""Set the top-level source name"""
		self.name = name
		return name

	def insert_top_dir(
		self, arg: Path | str, kill: Event | None = None
	) -> Generator[tuple[Path | None, int | str | None], None, None]:
		"""Treat arg as the top directory: set name and add each child"""
		self.top_dir_path = self.top_dir(arg)
		if not self.top_dir_path:
			raise ValueError(self._labels.not_a_valid_directory.replace("#", str(arg)))
		self.name = self.top_dir_path.name
		for path in self.top_dir_path.iterdir():
			if kill and kill.is_set():
				return
			if path.is_dir():
				yield from self.add_sub_dir(path, kill)
			elif path.is_file():
				try:
					if self.add_sub_file(path):
						yield path.relative_to(self.top_dir_path), None
				except Exception as ex:
					yield path.relative_to(self.top_dir_path), ex

	def get_sub_dir_list(self) -> list[str]:
		"""Sorted subdirectory names"""
		return sorted(self.sub_dirs.keys())

	def get_sub_file_list(self) -> list[str]:
		"""Sorted loose-file names"""
		return sorted(self.sub_files.keys())

	def get_wishes(self) -> tuple[list[str], list[str]] | tuple[None, None]:
		"""Return (matched wishlist files, missing patterns), or (None, None) if no wishlist"""
		if not self.sub_wishlist:
			return None, None
		matches = list[str]()
		remaining = set(self.sub_wishlist.get_patterns())
		for filename in self.sub_files.keys():
			if pattern := self.sub_wishlist.search(filename):
				matches.append(filename)
				remaining.discard(pattern)
		return matches, sorted(remaining)
