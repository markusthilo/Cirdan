#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from platform import system
from subprocess import Popen, PIPE, DEVNULL
from classes.path import Path

__windows__ = system() == "Windows"
if __windows__:
	from subprocess import STARTUPINFO, STARTF_USESHOWWINDOW, CREATE_NEW_PROCESS_GROUP
	from signal import CTRL_BREAK_EVENT
else:
	from signal import SIGTERM

def _popen_kwargs(*, stdout=PIPE) -> dict[str, object]:
	"""Common Popen flags for the C helper binaries"""
	kwargs: dict[str, object] = {
		"stdout": stdout,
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
	return kwargs

def _ask_stop(proc: Popen) -> None:
	"""Signal the child to stop; ignore if it already exited"""
	if proc.poll() is not None:
		return
	try:
		if __windows__:
			proc.send_signal(CTRL_BREAK_EVENT)
		else:
			proc.send_signal(SIGTERM)
	except OSError:
		pass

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
		super().__init__(self.cmd, **_popen_kwargs())

	def terminate(self) -> None:
		"""Ask copymd5 to stop; it prints 'killed' and exits 2"""
		_ask_stop(self)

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
		self.executable = (Path.app_directory() / (self.EXE if __windows__ else self.BIN)).resolve()
		if not self.executable.is_file():
			raise FileNotFoundError(str(self.executable))
		self.cmd = [str(self.executable), str(self.source), str(self.destination)]
		# stdout unused by moveto; DEVNULL avoids a full-pipe deadlock on wait()
		super().__init__(self.cmd, **_popen_kwargs(stdout=DEVNULL))

	def terminate(self) -> None:
		"""Ask moveto to stop"""
		_ask_stop(self)

	def __repr__(self) -> str:
		"""Return command line as string"""
		return f'{self.executable.name} "{self.source}" "{self.destination}"'
