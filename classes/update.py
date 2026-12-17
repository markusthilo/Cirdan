#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from datetime import datetime
from shutil import which
from classes.path import Path
from platform import system
from subprocess import Popen

__windows__ = system() == "Windows"
if __windows__:
	from subprocess import CREATE_NEW_CONSOLE

class Update:
	"""Check for a newer version under ``dist_path`` and launch the installer."""

	INSTALLER_EXE = "winstaller.exe"
	INSTALLER_WIN = "winstaller.py"
	INSTALLER_LIN = "linstaller.py"

	@staticmethod
	def _int(version: str) -> int:
		"""Map ``major.minor.patch_YYYY-MM-DD`` (optional date) to a comparable int."""
		version = (version or "").strip()
		if not version:
			return 0
		date_equivalent = 0
		if "_" in version:
			version, date = version.split("_", 1)
			try:
				date_equivalent = int(datetime.fromisoformat(date).timestamp()) // 86400
			except ValueError:
				date_equivalent = 0
		equivalent = 0
		for i, digit in enumerate(version.split(".")[:3]):
			try:
				equivalent += int(digit) * 10 ** (10 - (i * 2))
			except ValueError:
				pass
		return equivalent + date_equivalent

	def __init__(self, this_version: str, dist_path: Path | str) -> None:
		"""Compare local ``this_version`` to ``dist_path/version.txt``; set ``cmd`` if newer."""
		self.new_version: str | None = None
		self.cmd: list[str] | None = None
		self._install_path = Path.app_directory()
		self._dist_path = Path(dist_path).resolve()
		self._exe = Path.executable()
		# Do not offer updates when running from a Windows UNC network share
		if __windows__ and self._install_path.as_posix().startswith("//"):
			return
		try:
			remote_version = self._dist_path.joinpath("version.txt").read_text(encoding="utf-8").strip()
		except OSError:
			return
		if not remote_version or self._int(remote_version) <= self._int(this_version):
			return
		self.new_version = remote_version
		self.cmd = self._installer_cmd()

	def _console_python(self) -> Path:
		"""Python that can show a console; pythonw.exe cannot"""
		name = self._exe.name.lower()
		if name.startswith("pythonw"):
			console = self._exe.with_name("python.exe")
			if console.is_file():
				return console
			if python3 := which("python3"):
				return Path(python3)
			if python := which("python"):
				return Path(python)
		return self._exe

	def _python_for_script(self) -> Path:
		"""Interpreter for ``*.py`` installers (not a frozen Cirdan binary)"""
		name = self._exe.name.lower()
		if name.startswith("python"):
			return self._console_python()
		for candidate in ("python3", "python"):
			if found := which(candidate):
				return Path(found)
		return self._console_python()

	def _installer_cmd(self) -> list[str]:
		"""Build the argv to run the platform installer into ``_install_path``"""
		install = str(self._install_path)
		if __windows__:
			if self._exe.name.lower().startswith("python"):
				script = self._dist_path / self.INSTALLER_WIN
				cmd = [str(self._console_python()), str(script), install]
			else:
				cmd = [str(self._dist_path / self.INSTALLER_EXE), install]
		else:
			script = self._dist_path / self.INSTALLER_LIN
			cmd = [str(self._python_for_script()), str(script), install]
		return cmd

	def install(self) -> Popen:
		"""Launch installer (new console on Windows). Raises if no update is pending."""
		if not self.cmd:
			raise RuntimeError("No update available")
		# Last argv is the install directory (may not exist yet); the rest must
		for part in self.cmd[:-1]:
			if not Path(part).is_file():
				raise FileNotFoundError(part)
		if __windows__:
			return Popen(self.cmd, creationflags=CREATE_NEW_CONSOLE)
		return Popen(self.cmd)
