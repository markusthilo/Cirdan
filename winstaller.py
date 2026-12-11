#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from os.path import normcase
from sys import stderr
from argparse import ArgumentParser
from subprocess import Popen, PIPE, STARTUPINFO, STARTF_USESHOWWINDOW, run, CompletedProcess, list2cmdline
from ctypes import windll
from classes.path import Path

class Console:
	"""Interactive console prompts"""

	@staticmethod
	def ask_yes_no(prompt: str, default: bool = False) -> bool:
		"""Ask a yes/no question; empty input keeps default"""
		suffix = " [Y/n] " if default else " [y/N] "
		answer = input(prompt + suffix).strip().lower()
		if answer:
			return answer in ("y", "yes")
		return default

	@staticmethod
	def ask_path(prompt: str, default: Path | str) -> Path:
		"""Ask for a path; empty input keeps default"""
		default_path = Path(default)
		answer = input(f"{prompt} [{default_path}]: ").strip().strip('"')
		return Path(answer).resolve() if answer else default_path

	@staticmethod
	def input_timeout(prompt: str, timeout: float = 10) -> str:
		"""Read one line. Return it on Enter, or '' when timeout seconds pass."""
		from msvcrt import getwch, kbhit
		from time import monotonic, sleep
		print(prompt, end="", flush=True)
		try:
			kbhit()
		except OSError:
			sleep(timeout)
			return ""
		entered: list[str] = []
		deadline = monotonic() + timeout
		while monotonic() < deadline:
			if not kbhit():
				sleep(0.05)
				continue
			char = getwch()
			if char in ("\x00", "\xe0"):
				getwch()
				continue
			if char == "\x03":
				raise KeyboardInterrupt
			if char == "\b":
				if entered:
					entered.pop()
					print("\b \b", end="", flush=True)
				continue
			if char in ("\r", "\n"):
				print()
				return "".join(entered)
			if char.isprintable():
				entered.append(char)
				print(char, end="", flush=True)
		print()
		return ""

class Elevation:
	"""Windows UAC elevation helpers"""

	@staticmethod
	def is_admin() -> bool:
		"""True when the current process already has admin rights"""
		try:
			from ctypes import windll
			return bool(windll.shell32.IsUserAnAdmin())
		except (AttributeError, OSError):
			return False

	@staticmethod
	def can_write(directory: Path) -> bool:
		"""True when directory can be created and written without elevation"""
		directory = Path(directory)
		try:
			directory.mkdir(parents=True, exist_ok=True)
			probe = directory / ".cirdan_write_test"
			probe.write_text("ok", encoding="utf-8")
			probe.unlink(missing_ok=True)
			return True
		except OSError:
			return False

	@staticmethod
	def relaunch(destination: Path) -> None:
		"""Re-launch this installer elevated (UAC prompt) and exit the current process."""
		exe = Path.executable()
		params = [__file__] if exe.name.lower().startswith("python") else list[str]()
		params.append(str(destination))
		if int(windll.shell32.ShellExecuteW(None, "runas", str(exe), list2cmdline(params), None, 1)) <= 32:
			raise RuntimeError(f"Could not elevate (ShellExecuteW returned {rc})")
		raise SystemExit(0)

class RoboCopyMirror:
	"""Mirror a directory with robocopy.exe /mir"""

	def __init__(self, source: Path, destination: Path) -> None:
		self.source = Path(source).resolve()
		if not self.source.is_dir():
			raise NotADirectoryError(f"Source is not a directory: {self.source}")
		self.destination = Path(destination).resolve()
		self.returncode: int | None = None

	@property
	def cmd(self) -> list[str]:
		"""Robocopy command"""
		return [
			"robocopy.exe", f"{self.source}", f"{self.destination}",
			"/mir", "/np",
			"/xd", ".*", "__pycache__", "test",
			"/xf", ".*", "winstaller.exe"
		]

	def run(self) -> int:
		"""Run robocopy; stream stdout; raise RuntimeError on failure"""
		startupinfo = STARTUPINFO()
		startupinfo.dwFlags |= STARTF_USESHOWWINDOW
		print(f"Running: {list2cmdline(self.cmd)}")
		proc = Popen[str](
			self.cmd,
			stdout=PIPE,
			stderr=PIPE,
			text=True,
			encoding="utf-8",
			errors="replace",
			startupinfo=startupinfo,
		)
		assert proc.stdout is not None
		for line in proc.stdout:
			print(line, end="")
		self.returncode = proc.wait()
		if self.returncode is not None and self.returncode > 7:	# Robocopy: 0–7 = success, >= 8 = failure
			err = proc.stderr.read() if proc.stderr else ""
			if err:
				print(err, end="", file=stderr)
			raise RuntimeError(f"robocopy failed with exit code {self.returncode}")
		return self.returncode or 0

class DesktopShortcut:
	"""Windows .lnk shortcut on the user desktop"""

	@staticmethod
	def _psq(value: str) -> str:
		return "'" + value.replace("'", "''") + "'"

	@staticmethod
	def lnk_path(name: str) -> Path:
		"""Filesystem path of the shortcut on the user desktop"""
		desktop = Path.home() / "Desktop"
		try:
			from ctypes import create_unicode_buffer, windll
			buf = create_unicode_buffer(32767)
			if windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
				desktop = Path(buf.value)
		except (AttributeError, ImportError, OSError):
			pass
		return desktop / f"{name}.lnk"

	@staticmethod
	def read_target(lnk: Path) -> Path | None:
		"""Target path stored in an existing .lnk, if it can be read"""
		if not lnk.is_file():
			return None
		script = f"""
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut({DesktopShortcut._psq(str(lnk))})
Write-Output $shortcut.TargetPath
"""
		result = run(
			["powershell.exe", "-NoProfile", "-Command", script],
			capture_output=True,
			text=True,
			encoding="utf-8",
			errors="replace",
			check=False,
		)
		if result.returncode != 0:
			return None
		target = (result.stdout or "").strip()
		return Path(target) if target else None

	def __init__(self, target: Path, name: str, description: str, icon: Path) -> None:
		self._target = Path(target).resolve()
		if not self._target.is_file():
			raise FileNotFoundError(f"Shortcut target not found: {self.target}")
		self._name = name
		self._description = description
		self._icon = icon
		if not self._icon.is_file():
			raise FileNotFoundError(f"Shortcut icon not found: {self.icon}") 

		self.script = f"""
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell
$lnkPath = Join-Path $desktop {DesktopShortcut._psq(self._name + '.lnk')}
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath = {DesktopShortcut._psq(str(self._target))}
$shortcut.WorkingDirectory = {DesktopShortcut._psq(str(self._target.parent))}
$shortcut.IconLocation = {DesktopShortcut._psq(str(self._icon))}
$shortcut.Description = {DesktopShortcut._psq(self._description)}
$shortcut.Save()
Write-Output $lnkPath
"""

	def create(self) -> Path:
		"""Create the shortcut and return the .lnk path"""
		result: CompletedProcess[str] = run(
			["powershell.exe", "-NoProfile", "-Command", self.script],
			capture_output=True,
			text=True,
			encoding="utf-8",
			errors="replace",
			check=False,
		)
		if result.returncode != 0:
			raise RuntimeError(
				result.stderr.strip() or f"powershell failed ({result.returncode})"
			)
		lines = (result.stdout or "").strip().splitlines()
		if not lines:
			raise RuntimeError("Desktop shortcut was not created")
		return Path(lines[-1])

class WinInstaller:
	"""Install by mirroring with robocopy, optionally create a desktop shortcut"""

	CIRDAN_NAME = "Cirdan"
	CIRDAN_DESCRIPTION = "Copy to Import/Remote Directory Across Network"
	CIRDAN_DIR = "Cirdan"
	CIRDAN_EXE = "cirdan.exe"
	CIRDAN_ICON = "icons/cirdan.ico"
	DEFAULT_INSTALL_DIR = Path("C:/Program Files/Cirdan")

	def __init__(self, destination: Path | str) -> None:
		self.source = Path.app_directory()
		self.destination = Path(destination).resolve()
		self.cirdan_exe = self.destination.resolve() / self.CIRDAN_EXE

	def run(self) -> None:
		"""Full install flow"""
		if self.destination.is_file():
			raise FileExistsError(f"Destination is an existing file: {self.destination}")
		if self.destination.name != self.CIRDAN_DIR:
			self.destination /= self.CIRDAN_DIR
			self.cirdan_exe = self.destination / self.CIRDAN_EXE
		if Elevation.is_admin():
			print("Running with administrator rights")
		else:
			if not Elevation.can_write(self.destination):
				print(f"Install directory needs administrator rights: {self.destination}")
				if Console.ask_yes_no("Restart installer as administrator?", default=True):
					Elevation.relaunch(self.destination)
				else:
					raise PermissionError(f"Cannot write to {self.destination} without administrator rights")
		if not self.destination.is_dir():
			print(f"Creating {self.destination}")
			self.destination.mkdir(parents=True, exist_ok=True)
		RoboCopyMirror(self.source, self.destination).run()
		if not self.cirdan_exe.is_file():
			raise FileNotFoundError(f"{self.cirdan_exe} not found — skipping desktop shortcut")
		current_lnk = DesktopShortcut.lnk_path(self.CIRDAN_NAME)
		if current_lnk.is_file():
			if current_target := DesktopShortcut.read_target(current_lnk):
				if current_target.resolve() == self.cirdan_exe:
					print(f"Desktop shortcut already points to {self.cirdan_exe}")
					return
		if Console.ask_yes_no(f"Create a desktop shortcut to {self.CIRDAN_EXE}?", default=True):
			try:
				lnk = DesktopShortcut(
					self.cirdan_exe,
					self.CIRDAN_NAME,
					self.CIRDAN_DESCRIPTION,
					self.cirdan_exe.parent / self.CIRDAN_ICON
				).create()
			except Exception as ex:
				raise RuntimeError(f"Could not create desktop shortcut: {ex}")
			print(f"Desktop shortcut created: {lnk}")

if __name__ == "__main__":
	parser = ArgumentParser(description=f"Install Cirdan by mirroring {Path.app_directory()}")
	parser.add_argument("destination",
		nargs = "?",
		type = str,
		metavar = "DIRECTORY",
		help = f"Install directory. If omitted, you will be asked (default: {WinInstaller.DEFAULT_INSTALL_DIR})",
	)
	parsed = parser.parse_args()
	try:
		destination = Path(parsed.destination.strip('"')).resolve()
	except AttributeError:
		destination = Console.ask_path("Install directory", Path(WinInstaller.DEFAULT_INSTALL_DIR).resolve())
	try:
		WinInstaller(destination).run()
	except Exception as ex:
		print(ex, file=stderr)
	Console.input_timeout("Press enter to close installer\n")
	raise SystemExit(0)
