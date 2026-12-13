#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from shutil import which
from argparse import ArgumentParser
from subprocess import run
from getpass import getpass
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
	"""Copy a source tree into an install directory with cp, using sudo when needed"""

	@staticmethod
	def is_present() -> bool:
		"""Return True if rsync is present"""
		return which("rsync") is not None

	def __init__(self, source: Path, destination: Path) -> None:
		self._source = Path(source).resolve()
		self._destination = Path(destination).resolve()

	@property
	def cmd(self) -> list[str]:
		"""Rsync command"""
		return [
			"rsync", "-a", "-v",
			"--exclude", ".*",
			"--exclude", "__pycache__",
			"--exclude", "test",
			f"{self._source}/",
			f"{self._destination}/",
		]

	def run(self) -> None:
		"""Run rsync command"""
		if not self.is_present():
			raise FileNotFoundError("rsync")
		return Sudo.run(self.cmd)

class DesktopEntry:
	"""Freedesktop application launcher (.desktop)"""

	APPLICATIONS_DIR = Path("/usr/share/applications")
	USER_APPLICATIONS_DIR = Path.home() / ".local" / "share" / "applications"
	PIXMAPS_DIR = Path("/usr/share/pixmaps")
	ENTRY_SUFFIX = ".desktop"

	def __init__(self,
		name: str,
		comment: str,
		command: str,
		path: str,
		icon: str
	) -> None:
		self._name = name
		self._id = name.lower()
		self._comment = comment
		self._command = command
		self._path = path
		self._icon = Path(icon)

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
		return (
			"[Desktop Entry]\n"
			"Version=1.5\n"
			"Type=Application\n"
			f"Name={self._name}\n"
			f"Comment={self._comment}\n"
			f"Exec={self._command}\n"
			f"Path={self._path}\n"
			f"Icon={self._id}\n"
			"Terminal=false\n"
			"Categories=Utility;\n"
			"StartupNotify=true\n"
		)

	def _write(self, dest: Path, privileged: bool) -> None:
		"""Write dest with fwrite, using sudo when dest is a system path"""
		fwrite = Path.app_directory().joinpath("fwrite")
		if not fwrite.is_file():
			raise FileNotFoundError(fwrite)
		cmd = [str(fwrite), self.content, str(dest)]
		if privileged:
			Sudo.run(cmd)
			Sudo.run(["chmod", "644", str(dest)])
		else:
			dest.parent.mkdir(parents=True, exist_ok=True)
			run(cmd, check=True)

	def _install_icon(self) -> None:
		"""Install the png as a named pixmap so KDE can resolve Icon="""
		if not self._icon.is_file():
			return
		pixmap = self.PIXMAPS_DIR / f"{self._id}.png"
		Sudo.run(["cp", "-f", str(self._icon), str(pixmap)])
		Sudo.run(["chmod", "644", str(pixmap)])

	def _refresh(self) -> None:
		"""Rebuild application menus so KDE shows the new entry"""
		if which("update-desktop-database"):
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

	def create(self) -> Path:
		"""Write the .desktop file for this user and system-wide"""
		self._install_icon()
		self._write(self.path, privileged=True)
		self._write(self.user_path, privileged=False)
		self._refresh()
		return self.path

class LinInstaller:
	"""Install by mirroring with rsync, optionally create a desktop entry"""

	PYTHON_CMD = "python3"

	def __init__(self, destination: Path | str, settings: Settings | None = None) -> None:
		self._destination = Path(destination).resolve()
		self._settings = settings or Settings()

	def run(self) -> None:
		"""Full install flow"""
		if self._destination.is_file():
			raise FileExistsError(self._settings.labels.dst_is_file.replace("#", str(self._destination)))
		if self._destination.name != self._settings.app["dir"]:
			self._destination /= self._settings.app["dir"]
		if not self._destination.is_dir():
			Sudo.run(["mkdir", "-p", str(self._destination)])
		Rsync(self._settings.app_path, self._destination).run()
		if Ask.yesno(
			prompt = self._settings.labels.ask_create_desktop_entry,
			default = True,
			yes = self._settings.labels.yes,
			no = self._settings.labels.no
		):
			python = which(self.PYTHON_CMD) or self.PYTHON_CMD
			script = self._destination / self._settings.app["script"]
			DesktopEntry(
				self._settings.app["name"],
				self._settings.app["description"],
				f"{python} {script}",
				f"{self._destination}",
				f"{self._destination / self._settings.app['pixmap']}"
			).create()

if __name__ == "__main__":
	settings = Settings()
	parser = ArgumentParser(description=settings.labels.install_by_mirroring.replace("#", str(settings.app_path)))
	parser.add_argument("destination", nargs="?", type=str, metavar="DIRECTORY", help=settings.labels.install_dir_prompt)
	parsed = parser.parse_args()
	if parsed.destination:
		try:
			destination = Path(parsed.destination.strip('"')).resolve()
		except AttributeError:
			destination = None
	else:
		destination = None
	if not destination:
		try:
			destination = Ask.path(
				prompt = settings.labels.prompt_install_dir.replace("#", str(settings.default_install_path)),
				default = settings.default_install_path
			)
		except KeyboardInterrupt:
			raise SystemExit(0)
	LinInstaller(destination, settings).run()
	raise SystemExit(0)
