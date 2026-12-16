#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Build Windows one-file executables with PyInstaller (cirdan.exe, winstaller.exe)."""

from sys import exit, stderr
from time import strftime
from shutil import move, rmtree
from classes.path import Path

SPEC = "make-pyinstaller.spec"
OUTPUTS = ("cirdan.exe", "winstaller.exe")
CLEAN_DIRS = ("build", "dist", "__pycache__", "classes/__pycache__")
REQUIRED = (
	"cirdan.py",
	"winstaller.py",
	SPEC,
	"icons/cirdan.ico",
	"icons/installer.ico",
)

def _ensure_version(app_dir: Path) -> None:
	"""Create version.txt if missing (Update / Settings read this)."""
	path = app_dir / "version.txt"
	if path.is_file():
		print(f"Keeping existing {path.name}: {path.read_text(encoding='utf-8').strip()}")
		return
	version = strftime("2.0.0_%Y-%m-%d")
	path.write_text(f"{version}\n", encoding="utf-8")
	print(f"Wrote {path.name}: {version}")

if __name__ == "__main__":
	app_dir = Path(__file__).resolve().parent
	try:
		from os import chdir
		chdir(app_dir)
	except OSError as exc:
		print(f"error: cannot use app directory {app_dir}: {exc}", file=stderr)
		exit(1)

	try:
		import PyInstaller.__main__
	except ImportError:
		print("error: PyInstaller is not installed (pip install pyinstaller)", file=stderr)
		exit(1)

	missing = [name for name in REQUIRED if not Path(name).exists()]
	if missing:
		print("error: missing required files:", file=stderr)
		for name in missing:
			print(f"  {name}", file=stderr)
		exit(1)

	print("Removing existing executables")
	for name in OUTPUTS:
		path = Path(name)
		if path.is_file():
			path.unlink()

	_ensure_version(Path("."))

	print(f"Launching PyInstaller ({SPEC})")
	PyInstaller.__main__.run(["--noconfirm", SPEC])

	for name in OUTPUTS:
		built = Path("dist") / name
		if not built.is_file():
			print(f"error: PyInstaller did not produce {built}", file=stderr)
			exit(1)
		move(str(built), name)
		print(f"Moved {built} -> {name}")

	print("Cleaning up")
	for name in CLEAN_DIRS:
		path = Path(name)
		if path.is_dir():
			rmtree(path)
	print("Done!")
