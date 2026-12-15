#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from platform import system
from subprocess import Popen, PIPE
from classes.path import Path

__windows__ = system() == "Windows"
if __windows__:
	from subprocess import STARTUPINFO, STARTF_USESHOWWINDOW, CREATE_NEW_PROCESS_GROUP
	from signal import CTRL_BREAK_EVENT
else:
	from signal import SIGTERM

class CopyMD5(Popen):
	"""Wrapper for the copymd5 binary"""

	BIN = "copymd5"
	EXE = "copymd5.exe"

	def __init__(self, source: Path, destination: Path, tsv: Path) -> None:
		self.source = source
		self.destination = destination
		self.tsv = tsv
		self.executable = (Path.app_directory() / (self.EXE if __windows__ else self.BIN)).resolve()
		if not self.executable.is_file():
			raise FileNotFoundError(str(self.executable))
		self.cmd = [str(self.executable), str(self.source), str(self.destination), str(self.tsv)]
		kwargs: dict[str, object] = {
			"stdout": PIPE,
			"stderr": PIPE,
			"text": True,
			"encoding": "utf-8",
			"errors": "replace",
			"bufsize": 1,
		}
		if __windows__:
			startupinfo = STARTUPINFO()
			startupinfo.dwFlags |= STARTF_USESHOWWINDOW
			kwargs["startupinfo"] = startupinfo
			kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP
		super().__init__(self.cmd, **kwargs)

	def terminate(self) -> None:
		"""Ask copymd5 to stop; it prints 'killed' and exits 2"""
		if self.poll() is not None:
			return
		if __windows__:
			self.send_signal(CTRL_BREAK_EVENT)
		else:
			self.send_signal(SIGTERM)

	def __repr__(self) -> str:
		"""Return command line as string"""
		return f'{self.executable.name} "{self.source}" "{self.destination}" "{self.tsv}"'

class Moveto(Popen):
	"""Wrapper for the moveto binary"""

	BIN = "moveto"
	EXE = "moveto.exe"

	def __init__(self, source: Path, destination: Path) -> None:
		self.source = source
		self.destination = destination
		self.executable = (Path.app_directory() / self.EXE if __windows__ else Path.app_directory() / self.BIN).resolve()
		if not self.executable.is_file():
			raise FileNotFoundError(str(self.executable))
		self.cmd = [str(self.executable), str(self.source), str(self.destination)]
		kwargs: dict[str, object] = {
			"stdout": PIPE,
			"stderr": PIPE,
			"text": True,
			"encoding": "utf-8",
			"errors": "replace",
			"bufsize": 1,
		}
		if __windows__:
			startupinfo = STARTUPINFO()
			startupinfo.dwFlags |= STARTF_USESHOWWINDOW
			kwargs["startupinfo"] = startupinfo
			kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP
		super().__init__(self.cmd, **kwargs)

	def __repr__(self) -> str:
		"""Return command line as string"""
		return f'{self.executable.name} "{self.source}" "{self.destination}"'
