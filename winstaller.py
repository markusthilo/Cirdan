#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from sys import stderr
from argparse import ArgumentParser
from shutil import rmtree
from subprocess import Popen, PIPE, DEVNULL, STARTUPINFO, STARTF_USESHOWWINDOW, run, CompletedProcess, list2cmdline
from ctypes import byref, c_int, c_void_p, c_wchar_p, create_unicode_buffer, windll, wintypes
from msvcrt import getwch, kbhit
from time import monotonic, sleep
from traceback import format_exc
from classes.console import Ask
from classes.path import Path
from classes.settings import Settings

class Elevation:
	"""Windows UAC elevation helpers"""

	@staticmethod
	def is_admin() -> bool:
		"""True when the current process already has admin rights"""
		try:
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
	def _for_runas(path: Path | str) -> str:
		"""Absolute path ShellExecute ``runas`` can open.

		``str(Path)`` is forward-slash, and ``runas`` returns 2 for that.
		A mapped drive is rewritten to UNC: the elevation service has no
		user drive letters, so ``P:\\...`` is also error 2.
		"""
		native = Path(path).resolve().win32()
		if native.startswith("\\\\?\\UNC\\"):
			native = "\\\\" + native[8:]
		elif native.startswith("\\\\?\\"):
			native = native[4:]
		if len(native) < 3 or native[1] != ":":
			return native
		remote = create_unicode_buffer(32767)
		size = wintypes.DWORD(32767)
		if windll.mpr.WNetGetConnectionW(native[:2], remote, byref(size)) != 0 or not remote.value:
			return native
		return remote.value.rstrip("\\") + native[2:]

	@staticmethod
	def relaunch(destination: Path) -> None:
		"""Re-launch this installer elevated (UAC prompt) and exit the current process."""
		running_python = Path.executable().name.lower().startswith("python")
		exe = Elevation._for_runas(Path.executable())
		params: list[str] = []
		if running_python:
			params.append(Elevation._for_runas(Path(__file__).resolve()))
		params.append(Elevation._for_runas(destination))
		# Absolute paths: elevated child often starts with cwd System32
		work = Elevation._for_runas(Path.app_directory())
		shell = windll.shell32.ShellExecuteW
		shell.argtypes = [c_void_p, c_wchar_p, c_wchar_p, c_wchar_p, c_wchar_p, c_int]
		shell.restype = c_void_p
		rc = int(shell(None, "runas", exe, list2cmdline(params), work, 1) or 0)
		if rc <= 32:
			raise RuntimeError(f"Could not elevate (ShellExecuteW returned {rc}): {exe}")
		raise SystemExit(0)

class RoboCopyMirror:
	"""Mirror a directory with robocopy.exe /mir"""

	def __init__(self, source: Path, destination: Path) -> None:
		self.source = Path(source).resolve()
		if not self.source.is_dir():
			raise NotADirectoryError(f"Source is not a directory: {self.source}")
		self.destination = Path(destination).resolve()
		self.returncode: int | None = None

	# /xd = directories only; /xf = files. Bare __pycache__ matches any depth.
	# /xd also skips /mir purge of those names, so run() deletes leftover __pycache__.
	EXCLUDE_DIRS = (
		".*",
		"__pycache__",
		r"classes\__pycache__",
		"c",
		"test",
	)
	EXCLUDE_FILES = (
		".*",
		"*.sh",
		"*.spec",
		"Thumbs.db*",
		"make-*.py",
		"linstaller.py",
		"winstaller.py",
		"winstaller.exe",
		"cirdan",
		"linstaller",
		"copymd5",
		"moveto",
		"fwrite"
	)

	@property
	def cmd(self) -> list[str]:
		"""Robocopy command"""
		return [
			"robocopy.exe", f"{self.source}", f"{self.destination}",
			"/mir", "/np",
			"/xd", *self.EXCLUDE_DIRS,
			"/xf", *self.EXCLUDE_FILES,
		]

	def _robocopy_skips(self, rel: Path) -> bool:
		"""True when /xd or /xf will not copy this path"""
		from fnmatch import fnmatch
		for part in rel.parts:
			for pat in self.EXCLUDE_DIRS:
				if "\\" not in pat and fnmatch(part, pat):
					return True
		rel_s = rel.as_posix()
		for pat in self.EXCLUDE_DIRS:
			norm = pat.replace("\\", "/")
			if "/" in norm and (rel_s == norm or rel_s.startswith(norm + "/")):
				return True
		return any(fnmatch(rel.name, pat) for pat in self.EXCLUDE_FILES)

	def _unusable_on_windows(self) -> list[Path]:
		"""Source names Windows cannot create, ignoring paths robocopy will skip"""
		invalid = '<>:"/\\|?*'
		found: list[Path] = []
		for path in self.source.rglob("*"):
			rel = path.relative_to(self.source)
			if self._robocopy_skips(rel):
				continue
			if any(ord(ch) < 32 or ch in invalid for ch in path.name):
				found.append(rel)
		return found

	@staticmethod
	def purge_pycache(root: Path) -> None:
		"""Remove any ``__pycache__`` dirs under root (including leftovers from prior installs)"""
		root = Path(root)
		if not root.is_dir():
			return
		dirs = sorted(
			(path for path in root.rglob("__pycache__") if path.is_dir()),
			key=lambda path: len(path.parts),
			reverse=True,
		)
		for path in dirs:
			rmtree(path, ignore_errors=True)

	def run(self) -> int:
		"""Run robocopy; stream stdout; raise RuntimeError on failure"""
		if unusable := self._unusable_on_windows():
			names = "\n".join(str(path) for path in unusable)
			raise RuntimeError(f"Source names Windows cannot copy:\n{names}")
		startupinfo = STARTUPINFO()
		startupinfo.dwFlags |= STARTF_USESHOWWINDOW
		print(f"Running: {list2cmdline(self.cmd)}")
		proc = Popen[str](
			self.cmd,
			stdout=PIPE,
			stderr=DEVNULL,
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
			raise RuntimeError(f"robocopy failed with exit code {self.returncode}")
		self.purge_pycache(self.destination)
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
			raise FileNotFoundError(f"Shortcut target not found: {self._target}")
		self._name = name
		self._description = description
		self._icon = icon
		if not self._icon.is_file():
			raise FileNotFoundError(f"Shortcut icon not found: {self._icon}")

	@property
	def script(self) -> str:
		return f"""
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

	def __init__(self, destination: Path | str, settings: Settings | None = None) -> None:
		self._destination = Path(destination).resolve()
		self._settings = settings or Settings(require_destinations=False)

	def run(self) -> None:
		"""Full install flow"""
		if self._destination.is_file():
			raise FileExistsError(self._settings.labels.dst_is_file.replace("#", str(self._destination)))
		if self._destination.name != self._settings.app["dir"]:
			self._destination /= self._settings.app["dir"]
		if Elevation.is_admin():
			print(self._settings.labels.running_as_admin)
		elif not Elevation.can_write(self._destination):
			msg = self._settings.labels.install_dir_needs_admin.replace("#", str(self._destination))
			print(msg)
			if Ask.yesno(
				prompt=self._settings.labels.ask_restart_as_admin,
				default=True,
				yes=self._settings.labels.yes,
				no=self._settings.labels.no
			):
				Elevation.relaunch(self._destination)
			raise PermissionError(self._settings.labels.aborting)
		if not self._destination.is_dir():
			self._destination.mkdir(parents=True, exist_ok=True)
		RoboCopyMirror(self._settings.app_path, self._destination).run()
		cirdan_exe = self._destination / self._settings.app["exe"]
		if not cirdan_exe.is_file():
			raise FileNotFoundError(self._settings.labels.file_not_found.replace("#", str(cirdan_exe)))
		current_lnk = DesktopShortcut.lnk_path(self._settings.app["name"])
		if current_lnk.is_file():
			if current_target := DesktopShortcut.read_target(current_lnk):
				if current_target.resolve() == cirdan_exe:
					print(self._settings.labels.shortcut_already_points.replace("#", str(cirdan_exe)))
					return
		if Ask.yesno(
			prompt=self._settings.labels.ask_create_shortcut,
			default=True,
			yes=self._settings.labels.yes,
			no=self._settings.labels.no
		):
			try:
				DesktopShortcut(
					cirdan_exe,
					self._settings.app["name"],
					self._settings.app["description"],
					self._destination / self._settings.app["icon"]
				).create()
			except Exception as err:
				raise RuntimeError(f"{err}\n{self._settings.labels.error_creating_shortcut}") from err

if __name__ == "__main__":
	settings = Settings(require_destinations=False)
	parser = ArgumentParser(description=settings.labels.install_by_mirroring.replace("#", str(settings.app_path)))
	parser.add_argument("destination", nargs="?", type=str, metavar="DIRECTORY", help=settings.labels.install_dir_prompt)
	parsed = parser.parse_args()
	destination: Path | None
	if parsed.destination:
		destination = Path(parsed.destination.strip('"')).resolve()
	else:
		destination = None
	if not destination:
		try:
			destination = Ask.path(
				prompt=settings.labels.prompt_install_dir.replace("#", str(settings.default_install_path)),
				default=settings.default_install_path
			)
		except KeyboardInterrupt:
			raise SystemExit(0)
	exit_code = 0
	try:
		WinInstaller(destination, settings).run()
	except PermissionError:
		exit_code = 1
	except Exception:
		print(format_exc(), file=stderr)
		exit_code = 1
	print(settings.labels.press_enter_to_close)
	deadline = monotonic() + 10
	try:
		while monotonic() < deadline:
			if kbhit() and getwch() in "\r\n":
				break
			sleep(0.1)
	except KeyboardInterrupt:
		pass
	raise SystemExit(exit_code)
