#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from sys import argv, exit
from os import R_OK, W_OK, X_OK, access
from argparse import ArgumentParser
from subprocess import run, CompletedProcess, list2cmdline, DEVNULL
from getpass import getpass
from classes.path import Path
from classes.settings import Settings
from classes.console import Ask

class Console:
	"""Interactive console prompts"""

	@staticmethod
	def ask_yes_no(prompt: str, default: bool = False) -> bool:
		"""Ask a yes/no question; empty input keeps default"""
		suffix = " [Y/n] " if default else " [y/N] "
		answer = input(prompt + suffix).strip().lower()
		if not answer:
			return default
		return answer in ("y", "yes")

	@staticmethod
	def ask_path(prompt: str, default: Path | str) -> Path:
		"""Ask for a path; empty input keeps default"""
		default_path = Path(default)
		answer = input(f"{prompt} [{default_path}]: ").strip().strip('"')
		return Path(answer) if answer else default_path

class Sudo:
	"""Run commands with sudo"""

	@staticmethod
	def run(cmd: list[str], silent: bool = False) -> CompletedProcess[str]:
		"""Execute cmd under sudo if necessary"""
		stdout = DEVNULL if silent else None
		res = run(cmd, text=True, encoding="utf-8", errors="replace", check=False, capture_output=True)
		if res.returncode == 0:
			return res.stdout.strip()
		sudo_cmd = ["sudo", "-n"] + cmd
		res = run(sudo_cmd, text=True, encoding="utf-8", errors="replace", check=False, stdout=stdout)
		if res.returncode == 0:
			return res.stdout.strip()
		sudo_cmd = ["sudo", "-S", "-n"] + cmd
		res = run(sudo_cmd,
			input = getpass("Password for sudo: "),
			text = True,
			encoding = "utf-8",
			errors = "replace",
			check = False,
			stdout = stdout
		)
		if res.returncode == 0:
			return res.stdout.strip()
		raise RuntimeError(f"The following command returned {res.returncode}: sudo {list2cmdline(cmd)}")

	@staticmethod
	def write_ok(path: Path) -> bool:
		"""True when the userhas write access to path"""
		current = Path(path)
		if not current.exists():
			while not current.exists():
				parent = current.parent
				if parent == current:
					return False
				current = parent
			return current.is_dir() and access(current, R_OK | W_OK | X_OK)
		if not current.is_dir() or not access(current, R_OK | W_OK | X_OK):
			return False
		try:
			for child in current.rglob("*"):
				if child.is_dir() and not child.is_symlink() and not access(child, W_OK | X_OK):
					return False
		except OSError:
			return False
		return True

	@staticmethod
	def write_text(path: Path, text: str) -> None:
		"""Write text to path using sudo tee (stdout discarded so contents are not echoed)"""
		res = run(["tee", path],
			input = text,
			text = True,
			encoding = "utf-8",
			errors = "replace",
			check = False,
			capture_output=True
		)
		if res.returncode == 0:
			return res.stdout.strip()
		res = run(["sudo", "-n", "whoami"],
			input = text,
			text = True,
			encoding = "utf-8",
			errors = "replace",
			check = False,
			capture_output=True
		)
		if res.returncode == 0 and res.stdout.strip() == "root":
			res = run(["sudo", "-n", "tee", path],
				input = text,
				text = True,
				encoding = "utf-8",
				errors = "replace",
				check = False,
				capture_output=True
			)
			if res.returncode == 0:
				return res.stdout.strip()
		password = getpass("Password for sudo: ")
		res = run(["sudo", "-S", "-n", "whoami"],
			input = f"{password}\n{text}",
			text = True,
			encoding = "utf-8",
			errors = "replace",
			check = False,
			capture_output=True
		)
		if res.returncode == 0:
			return res.stdout.strip() ==
		raise OSError(f"Failed to write {path}")

class Rsync:
	"""Copy a source tree into an install directory with cp, using sudo when needed"""

	@staticmethod
	def user_can_rw(path: Path) -> bool:
		"""True when the user can replace path, including read-only files in a writable directory"""
		current = Path(path)
		if not current.exists():
			while not current.exists():
				parent = current.parent
				if parent == current:
					return False
				current = parent
			return current.is_dir() and access(current, R_OK | W_OK | X_OK)
		if not current.is_dir() or not access(current, R_OK | W_OK | X_OK):
			return False
		try:
			for child in current.rglob("*"):
				if child.is_dir() and not child.is_symlink() and not access(child, W_OK | X_OK):
					return False
		except OSError:
			return False
		return True

	def __init__(self, source: Path, destination: Path) -> None:
		self._source = Path(source).resolve()
		if not self.source.is_dir():
			raise NotADirectoryError(f"Source is not a directory: {self.source}")
		self._destination = Path(destination)
		self._cmd = ["rsync", "-a", "-v", "--exclude", ".*", "--exclude", "__pycache__", f"{self._source}/", f"{self._destination}/"]

	@property
	def cmd(self) -> list[str]:
		"""Rsync command"""
		return [
			"rsync", "-a", "-v",
			"--exclude", ".*"
			"--exclude", "__pycache__",
			f"{self.source}/",
			f"{self.destination}/",
		]
,
	def _run(self, cmd: list[str], use_sudo: bool) -> None:
		if use_sudo:
			self.used_sudo = True
			Sudo.run(cmd)
			return
		Console.info(" ".join(cmd))
		result = run(cmd, text=True, encoding="utf-8", errors="replace", check=False)
		if result.returncode != 0:
			raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(cmd)}")

	def run(self) -> None:
		"""Create destination and copy source contents into it"""
		# Trailing slash copies contents into destination (not a nested sourcedir/).
		# Exclude __pycache__ and any name starting with a dot (.git, .gitignore, ...).
		cmd = [
			"rsync", "-a", "-v",
			"--exclude", ".*",
			"--exclude", "__pycache__",
			f"{self.source}/",
			f"{self.destination}/",
		]
		self._run(cmd, use_sudo=not self.user_can_rw(self.destination))

class DesktopEntry:
	"""Freedesktop application launcher (.desktop)"""

	def __init__(self, install_dir: Path, desktop_path: Path) -> None:
		self.install_dir = Path(install_dir).resolve()
		self.desktop_path = Path(desktop_path).resolve()
		self.name = CIRDAN_NAME
		self.script = self.install_dir / CIRDAN_SCRIPT
		self.icon = self.install_dir / "icons" / CIRDAN_ICON

	@property
	def content(self) -> str:
		return (
			"[Desktop Entry]\n"
			"Type=Application\n"
			"Version=1.0\n"
			f"Name={self.name}\n"
			"Comment=Copy to Import/Remote Directory Across Network\n"
			f"Exec=python3 {self.script}\n"
			f"Path={self.install_dir}\n"
			f"Icon={self.icon}\n"
			"Terminal=false\n"
			"Categories=Utility;FileTools;\n"
			"StartupNotify=true\n"
		)

	def create(self) -> Path:
		"""Write the .desktop file (requires sudo for system paths)"""
		Sudo.write_text(self.desktop_path, self.content)
		Sudo.run(["chmod", "644", str(self.desktop_path)])
		return self.desktop_path

class LinInstaller:
	"""Install Cirdan with cp -a and register a .desktop launcher"""

	CIRDAN_DIR = "Cirdan"
	CIRDAN_NAME = "Cirdan"
	CIRDAN_SCRIPT = "cirdan.py"
	CIRDAN_ICON = "cirdan.png"
	DEFAULT_INSTALL_DIR = Path("/opt/Cirdan")
	DESKTOP_PATH = Path("/usr/share/applications/cirdan.desktop")

	def __init__(self, source: Path | str, destination: Path | str | None = None) -> None:
		self.source = Path(source)
		self.destination = Path(destination) if destination else self.DEFAULT_INSTALL_DIR
		self.desktop_path = self.DESKTOP_PATH
		self.used_sudo = False

	@classmethod
	def from_argv(cls, args: list[str]) -> "LinInstaller":
		"""Source comes from Config; one optional argument is the install directory"""
		parser = ArgumentParser(
			description="Install Cirdan by copying the source directory from config.json (update_path)",
		)
		parser.add_argument(
			"destination",
			nargs="?",
			type=Path,
			metavar="DIRECTORY",
			help=f"Install directory. If omitted, you will be asked (default: {cls.DEFAULT_INSTALL_DIR})",
		)
		parsed = parser.parse_args(args)
		source = Config().update_path
		Console.info(f"Source: {source}")
		destination = parsed.destination or Console.ask_path("Install directory", cls.DEFAULT_INSTALL_DIR)
		return cls(source, destination)

	def ensure_destination(self) -> None:
		"""Create the destination directory (and parents) if missing"""
		if self.destination.is_dir() and self.destination.name == CIRDAN_DIR:
			return
		if self.destination.name != CIRDAN_DIR:
			self.destination /= CIRDAN_DIR
		if self.destination.is_file():
			raise FileExistsError(f"Destination is a file: {self.destination}")
		if InstallCopy.user_can_rw(self.destination):
			Console.info(f"Creating {self.destination}")
			self.destination.mkdir(parents=True, exist_ok=True)
		else:
			self.used_sudo = True
			Sudo.run(["mkdir", "-p", str(self.destination)])

	def copy(self) -> None:
		"""Copy source tree into the install directory (creates destination if needed)"""
		install_copy = InstallCopy(self.source, self.destination)
		install_copy.run()
		self.used_sudo = install_copy.used_sudo

	def install_desktop_entry(self) -> Path:
		"""Create /usr/share/applications/cirdan.desktop"""
		path = DesktopEntry(self.destination, self.desktop_path).create()
		Console.info(f"Desktop entry created: {path}")
		return path

	def offer_desktop_entry(self) -> Path | None:
		"""Offer the applications-menu launcher when the install used sudo"""
		if not self.used_sudo:
			return None
		if not Console.ask_yes_no(
			f"Create application menu entry ({self.desktop_path})?",
			default=True,
		):
			return None
		return self.install_desktop_entry()

	def run(self) -> None:
		"""Full install flow"""
		self.ensure_destination()
		self.copy()
		script = self.destination / CIRDAN_SCRIPT
		if not script.is_file():
			Console.info(f"Note: {script} not found after copy — check the source tree")
		try:
			self.offer_desktop_entry()
		except Exception as ex:
			Console.error(f"Could not create desktop entry: {ex}")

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
