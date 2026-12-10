#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from datetime import datetime
from sys import executable as executable
from shutil import which
from classes.path import Path
from platform import system
from subprocess import Popen

__executable__ = Path(executable)
__system__ = system()
if __system__ == "Windows":
	from subprocess import CREATE_NEW_CONSOLE

class Update:
	"""Check for new version and start download if available"""

	INSTALLER_EXE = "installer-win.exe"
	INSTALLER_WIN = "installer-win.py"
	INSTALLER_LIN = "installer-lin.py"

	@staticmethod
	def _int(version: str) -> int:
		"""Convert version string into an integer"""
		try:
			version, date = version.split("_", 1)
			date_equivalent = int(datetime.fromisoformat(date).timestamp()) // 86400
		except ValueError:
			date_equivalent = 0
		equivalent = 0
		for i, digit in enumerate[tuple[int, str]](version.split(".")[:3]):
			try:
				equivalent += int(digit) * 10**(10-(i*2))
			except ValueError:
				pass
		equivalent += date_equivalent
		return equivalent

	def __init__(self, this_version: str, dist_path: Path | str, install_path: Path | str) -> None:
		"""Check for newer version"""
		self.new_version: str | None = None
		self._dist_path = Path(dist_path).resolve()
		self._install_path = Path(install_path).resolve()
		self._installer_cmd: list[str] | None = None
		if self._install_path.as_posix().startswith("//"):
			return
		try:
			remote_version = self._dist_path.joinpath("version.txt").read_text(encoding="utf-8").strip()
		except OSError:
			return
		self.new_version = remote_version if self._int(remote_version) > self._int(this_version) else None
		if self.new_version is None:
			return
		self._installer_cmd = self._build_installer_cmd()

	def _console_python(self) -> Path:
		"""Python that can show a console; pythonw.exe cannot"""
		if __executable__.name.lower().startswith("pythonw"):
			console = __executable__.with_name("python.exe")
			if console.is_file():
				return console
			found = which("python")
			if found:
				return Path(found)
		return __executable__

	def _build_installer_cmd(self) -> list[str] | None:
		"""Command that runs the installer and targets this installation"""
		if __system__ == "Windows":
			exe = self._dist_path / Update.INSTALLER_EXE
			script = self._dist_path / Update.INSTALLER_WIN
			running_python = __executable__.name.lower().startswith("python")
			if not running_python and exe.is_file():
				cmd = [f"{exe}"]
			elif running_python and script.is_file():
				cmd = [f"{self._console_python()}", f"{script}"]
			else:
				return None
		else:
			script = self._dist_path / Update.INSTALLER_LIN
			if not script.is_file():
				return None
			cmd = [f"{__executable__}", f"{script}"]
		cmd.append(f"{self._install_path}")
		return cmd

	@property
	def installer_cmd(self) -> list[str] | None:
		"""Installer command, or None when no installer is available"""
		return self._installer_cmd

	def install(self) -> Popen[bytes]:
		"""Launch installer in its own console on Windows"""
		if not self._installer_cmd:
			raise RuntimeError("Installer command is not available")
		if __system__ == "Windows":
			return Popen(self._installer_cmd, creationflags=CREATE_NEW_CONSOLE)
		return Popen(self._installer_cmd)
