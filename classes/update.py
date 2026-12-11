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
	"""Check for new version and start download if available"""

	INSTALLER_EXE = "winstaller.exe"
	INSTALLER_WIN = "winstaller.py"
	INSTALLER_LIN = "linstaller.py"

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

	def __init__(self, this_version: str, dist_path: Path | str) -> None:
		"""Check for newer version"""
		self.new_version: str | None = None
		self._install_path = Path.app_directory()
		if __windows__ and self._install_path.as_posix().startswith("//"):	# do not update if running from network share
			return
		self._dist_path = Path(dist_path).resolve()
		self._exe = Path.executable()
		try:
			remote_version = self._dist_path.joinpath("version.txt").read_text(encoding="utf-8").strip()
		except OSError:
			return
		self.new_version = remote_version if self._int(remote_version) > self._int(this_version) else None
		if self.new_version:
			if __windows__:
				if self._exe.name.lower().startswith("python"):
					self.cmd = [self._exe, self._dist_path / self.INSTALLER_WIN]
				else:
					self.cmd = [self._dist_path / self.INSTALLER_EXE]
			else:
				self.cmd = [self._exe, self._dist_path / self.INSTALLER_LIN]
			self.cmd.append(self._install_path)
		else:
			self.cmd = None

	def _console_python(self) -> Path:
		"""Python that can show a console; pythonw.exe cannot"""
		if self._exe.name.lower().startswith("pythonw"):
			console = self._exe.with_name("python.exe")
			if console.is_file():
				return console
			if python3 := which("python3"):
				return Path(python3)
		return self._exe

	def install(self) -> Popen[bytes]: 
		"""Launch installer in its own console on Windows"""
		if __windows__:
			if self._exe.name.lower().startswith("python"):
				cmd = [self._exe, self._dist_path / self.INSTALLER_WIN]
			else:
				cmd = [self._dist_path / self.INSTALLER_EXE]
			cmd.append(self._install_path)
			return Popen[bytes](cmd, creationflags=CREATE_NEW_CONSOLE)
		return Popen[bytes]([self._exe, self._dist_path / self.INSTALLER_LIN, str(self._install_path)])
