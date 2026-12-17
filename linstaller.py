#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from shlex import quote
from shutil import which, rmtree
from argparse import ArgumentParser
from subprocess import run
from getpass import getpass
from tempfile import NamedTemporaryFile
from traceback import format_exc
from sys import stderr
from classes.path import Path
from classes.settings import Settings
from classes.console import Ask

class Sudo:
	"""Run commands with sudo"""

	@staticmethod
	def run(cmd: list[str], prompt: str = "Password for sudo: ") -> str:
		"""Execute cmd under sudo if necessary"""
		kwargs = dict(text=True, encoding="utf-8", errors="replace", check=False, capture_output=True)
		res = run(cmd, **kwargs)
		if res.returncode == 0:
			return res.stdout.strip()
		res = run(["sudo", "-n", *cmd], **kwargs)
		if res.returncode == 0:
			return res.stdout.strip()
		res = run(["sudo", "-S", *cmd], input=f"{getpass(prompt, echo_char='*')}\n", **kwargs)
		if res.returncode == 0:
			return res.stdout.strip()
		raise RuntimeError(f"Returncode: {res.returncode}\n{res.stderr}") from None

class Rsync:
	"""Mirror a source tree into an install directory with rsync"""

	@staticmethod
	def is_present() -> bool:
		"""Return True if rsync is present"""
		return which("rsync") is not None

	def __init__(self, source: Path, destination: Path) -> None:
		self._source = Path(source).resolve()
		self._destination = Path(destination).resolve()

	# Final-component __pycache__ covers classes/__pycache__; keep path explicit too
	EXCLUDES = (
		".*",
		"*.sh",
		"*.spec",
		"*.exe",
		"Thumbs.db*",
		"make-*.py",
		"__pycache__",
		"classes/__pycache__",
		"c",
		"linstaller.py",
		"winstaller.py",
		"linstaller",
		"fwrite"
	)

	@property
	def cmd(self) -> list[str]:
		"""Rsync command"""
		cmd = ["rsync", "-a", "-v"]
		for pattern in self.EXCLUDES:
			cmd.extend(["--exclude", pattern])
		cmd.extend([f"{self._source}/", f"{self._destination}/"])
		return cmd

	@staticmethod
	def purge_pycache(root: Path, privileged: bool = False) -> None:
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
			if privileged:
				Sudo.run(["rm", "-rf", str(path)])
			else:
				rmtree(path, ignore_errors=True)

	def run(self, privileged: bool = False) -> None:
		"""Run rsync; use sudo when the destination is not writable"""
		if not self.is_present():
			raise FileNotFoundError("rsync")
		if privileged:
			out = Sudo.run(self.cmd)
			if out:
				print(out)
		else:
			res = run(
				self.cmd,
				text=True,
				encoding="utf-8",
				errors="replace",
				check=False,
				capture_output=True,
			)
			if res.stdout:
				print(res.stdout, end="")
			if res.returncode != 0:
				raise RuntimeError(f"Returncode: {res.returncode}\n{res.stderr}")
		self.purge_pycache(self._destination, privileged=privileged)

class DesktopEntry:
	"""Freedesktop application launcher (.desktop)"""

	APPLICATIONS_DIR = Path("/usr/share/applications")
	USER_APPLICATIONS_DIR = Path.home() / ".local" / "share" / "applications"
	ENTRY_SUFFIX = ".desktop"

	def __init__(
		self,
		name: str,
		comment: str,
		command: str,
		path: str,
		icon: str,
		categories: str = "Utility;",
	) -> None:
		self._name = name
		self._id = name.lower()
		self._comment = comment
		self._command = command
		self._path = path
		self._icon = Path(icon)
		self._categories = categories if categories.endswith(";") else f"{categories};"

	@property
	def filename(self) -> str:
		"""Desktop entry file name"""
		return f"{self._id}{self.ENTRY_SUFFIX}"

	@property
	def path(self) -> Path:
		"""System desktop entry path"""
		return self.APPLICATIONS_DIR / self.filename

	@property
	def user_path(self) -> Path:
		"""Per-user desktop entry path (KDE Kickoff watches this)"""
		return self.USER_APPLICATIONS_DIR / self.filename

	@property
	def content(self) -> str:
		"""Desktop entry content"""
		icon = str(self._icon.resolve()) if self._icon.is_file() else self._id
		return (
			"[Desktop Entry]\n"
			"Version=1.5\n"
			"Type=Application\n"
			f"Name={self._name}\n"
			f"Comment={self._comment}\n"
			f"Exec={self._command}\n"
			f"Path={self._path}\n"
			f"Icon={icon}\n"
			"Terminal=false\n"
			f"Categories={self._categories}\n"
			"StartupNotify=true\n"
		)

	def _write(self, dest: Path, privileged: bool) -> None:
		"""Write dest, using a temp file + sudo cp for system paths"""
		if privileged:
			with NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
				tf.write(self.content)
				tmp = Path(tf.name)
			try:
				Sudo.run(["cp", "-f", str(tmp), str(dest)])
				Sudo.run(["chmod", "644", str(dest)])
			finally:
				tmp.unlink(missing_ok=True)
		else:
			dest.parent.mkdir(parents=True, exist_ok=True)
			dest.write_text(self.content, encoding="utf-8")

	def _refresh(self, system_wide: bool = False) -> None:
		"""Rebuild application menus so KDE shows the new entry"""
		if which("update-desktop-database"):
			if system_wide:
				try:
					Sudo.run(["update-desktop-database", "-q", str(self.APPLICATIONS_DIR)])
				except RuntimeError:
					pass
			run(
				["update-desktop-database", "-q", str(self.USER_APPLICATIONS_DIR)],
				check=False, capture_output=True
			)
		for tool in ("kbuildsycoca6", "kbuildsycoca5"):
			if which(tool):
				run([tool], check=False, capture_output=True)
				break

	def create(self, system_wide: bool = False) -> Path:
		"""Write the .desktop file for this user; system-wide only when requested"""
		self._write(self.user_path, privileged=False)
		if system_wide:
			self._write(self.path, privileged=True)
		self._refresh(system_wide=system_wide)
		return self.path if system_wide else self.user_path

class LinInstaller:
	"""Install by mirroring with rsync, optionally create a desktop entry"""

	PYTHON_CMD = "python3"

	@staticmethod
	def can_write(directory: Path) -> bool:
		"""True when directory can be created and written without sudo"""
		directory = Path(directory)
		try:
			directory.mkdir(parents=True, exist_ok=True)
			probe = directory / ".cirdan_write_test"
			probe.write_text("ok", encoding="utf-8")
			probe.unlink(missing_ok=True)
			return True
		except OSError:
			return False

	def __init__(self, destination: Path | str, settings: Settings | None = None) -> None:
		self._destination = Path(destination).resolve()
		self._settings = settings or Settings(require_destinations=False)

	def run(self) -> None:
		"""Full install flow"""
		if self._destination.is_file():
			raise FileExistsError(self._settings.labels.dst_is_file.replace("#", str(self._destination)))
		if self._destination.name != self._settings.app["dir"]:
			self._destination /= self._settings.app["dir"]
		need_root = not self.can_write(self._destination)
		if not self._destination.is_dir():
			if need_root:
				Sudo.run(["mkdir", "-p", str(self._destination)])
			else:
				self._destination.mkdir(parents=True, exist_ok=True)
		Rsync(self._settings.app_path, self._destination).run(privileged=need_root)
		script = self._destination / self._settings.app["script"]
		if not script.is_file():
			raise FileNotFoundError(self._settings.labels.file_not_found.replace("#", str(script)))
		if Ask.yesno(
			prompt=self._settings.labels.ask_create_desktop_entry,
			default=True,
			yes=self._settings.labels.yes,
			no=self._settings.labels.no
		):
			python = which(self.PYTHON_CMD) or self.PYTHON_CMD
			DesktopEntry(
				self._settings.app["name"],
				self._settings.app["description"],
				f"{quote(python)} {quote(str(script))}",
				str(self._destination),
				str(self._destination / self._settings.app["pixmap"]),
				self._settings.app.get("categories", "Utility;"),
			).create(system_wide=need_root)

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
	try:
		LinInstaller(destination, settings).run()
	except Exception:
		print(format_exc(), file=stderr)
		raise SystemExit(1)
	raise SystemExit(0)
