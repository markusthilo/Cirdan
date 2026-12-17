# Cirdan
## Copy to Import/Remote Directory Across Network
<img alt="screenshot Cirdan GUI" src="screenshot.png" />

Copy source directories into a configured import directory and record an MD5 for every copied file. While a source is selected, Cirdan can check whitelists, a blacklist, and the path length. After a successful copy it can rename out of a temporary upload prefix, drop a trigger file, an optional todo file, and a metadata JSON so a later process knows the upload is ready.

The GUI stays close to a familiar copy tool. The same job can be started from the command line. Windows and Linux are supported. The copy itself is done by the bundled `copymd5` binary (`copymd5.exe` on Windows, `copymd5` on Linux). When a todo uses `upload_prefix`, contents are moved into place with `moveto` / `moveto.exe`. Both tools must sit next to the application.

## Usage
Launch the GUI. With no source this is the default:

```
python cirdan.py
```

Open the GUI with sources already selected:

```
python cirdan.py -g directory-to-upload
```

Copy from the console. `-d` names a destination from `config.json`. `-t` names a task from that destination’s todo set. `-p` replaces the configured directory for that destination and requires `-d`. Sources may be directories or loose files; a top-level name can be forced with `-o`.

```
python cirdan.py -d "Import 1" -t "Task 1" directory-to-upload
```

Send a status mail and skip the source checks:

```
python cirdan.py -d "Import 1" -t "Task 1" -m john.doe -n directory-to-upload
```

`-m` is the mailbox name without the domain (`john.doe` becomes `john.doe@example.net` when `domain` is `example.net`).

Show every option, or print the version:

```
python cirdan.py -h
python cirdan.py -v
```

| Option | Meaning |
| --- | --- |
| `-c`, `--config FILE` | Configuration file instead of `config.json` |
| `-d`, `--destination STRING` | Destination name from `config.json` |
| `-g`, `--gui` | Force the GUI |
| `-l`, `--log FILE` | Also write this log file |
| `-m`, `--mail STRING` | Mail the local part of this address when the copy finishes |
| `-n`, `--nocheck` | Skip whitelist, blacklist, and path-length checks |
| `-o`, `--top STRING` | Top-level directory / source name |
| `-p`, `--path DIRECTORY` | Destination directory, overriding the configured path (needs `-d`) |
| `-s`, `--subject STRING` | Subject of the status mail |
| `-t`, `--todo STRING` | Task to apply after the copy (needs `-d`) |
| `-u`, `--username STRING` | Username written into the trigger file |
| `-v`, `--version` | Print the version and exit |
| `-w`, `--wishlist` | Require wishlist files under the top level |
| `DIRECTORY\|FILE` | Source directories or files. Without any, the GUI opens |

In the GUI, add one or more sources. Each job is copied to `<destination>/<source name>/` (or via `upload_prefix` then `moveto`). A successful copy writes the MD5 table, removes `delete_name` when set, then writes the todo file, metadata, and trigger as configured. Read errors, write errors, and size mismatches are reported.

“Trigger further processing” does the write step for a directory that was uploaded earlier and is still held by `halted_name`.

With the Windows executables, double-click `cirdan.exe`.

## Requirements

### Runtime
| Need | Notes |
| --- | --- |
| Python 3.14+ | Standard library only (no pip packages to run Cirdan) |
| Tk | GUI (`tkinter`); install the distro `python-tk` / `tk` package if missing |
| `copymd5` / `moveto` | Built with the make scripts below; must sit next to the app |
| `rsync` | Linux installer (`linstaller.py`) |
| `robocopy` | Windows installer (`winstaller.py` / `winstaller.exe`; ships with Windows) |

### Build (optional)
| Tool | Used by | Install hint |
| --- | --- | --- |
| `gcc` with pthreads | `make-bin.sh` | distro `gcc` / `build-essential` |
| MinGW-w64 (`x86_64-w64-mingw32-gcc`) | `make-exe.sh` | distro `mingw-w64`; or set `MINGW_CC` |
| PyInstaller | `make-pyinstaller.py` | `python -m pip install pyinstaller` |

Offline PyInstaller wheels:

```
python -m pip download pyinstaller
python -m pip install --no-index --find-links .\ pyinstaller
```

## Building

Run all scripts from the repository root (`cd Cirdan` after clone).

### Linux native helpers — `make-bin.sh`
Depends on: `gcc`.

```
chmod +x make-bin.sh
./make-bin.sh
```

Writes `copymd5`, `moveto`, and `fwrite` in the repo root (from `c/copymd5_lin.c`, `c/moveto_lin.c`, `c/fwrite.c`). `fwrite <string> <file>` writes that string into the file, creating or overwriting it.

### Windows PE helpers — `make-exe.sh`
Depends on: MinGW cross-compiler (default `x86_64-w64-mingw32-gcc`). Override with `MINGW_CC` if needed. Can be run on Linux to cross-compile.

```
chmod +x make-exe.sh
./make-exe.sh
# or:
MINGW_CC=x86_64-w64-mingw32-gcc ./make-exe.sh
```

Writes `copymd5.exe` and `moveto.exe` in the repo root (from `c/copymd5_win.c`, `c/moveto_win.c`).

### Windows app + installer — `make-pyinstaller.py`
Depends on: Python 3.14+, PyInstaller, `cirdan.py`, `winstaller.py`, `make-pyinstaller.spec`, `icons/cirdan.ico`, `icons/installer.ico`.

```
python make-pyinstaller.py
```

Writes `cirdan.exe` and `winstaller.exe` in the repo root, creates `version.txt` if missing (keeps an existing one), then removes PyInstaller `build/` and `dist/`. Put the PE helpers from `make-exe.sh` next to those executables before you ship or install.

Typical Windows release build order:

```
./make-exe.sh
python make-pyinstaller.py
```

Typical Linux tree (run from source or after install):

```
./make-bin.sh
```

## Installation
Build helpers (and on Windows, the PyInstaller exes) as in **Building** above.

Install from the tree that holds the release (often the directory named by `update_path` in `config.json`). One optional argument is the install directory. If it is omitted, the installer asks.

Windows (default `C:/Program Files/Cirdan`):

```
python winstaller.py
python winstaller.py "C:/Program Files/Cirdan"
```

Or run `winstaller.exe`. The Windows installer mirrors with `robocopy /mir`. It leaves out dot names, `__pycache__` (including `classes/__pycache__`), `c/`, `test/`, build scripts (`*.sh`, `*.spec`, `make-*.py`), the Linux installer, and Linux ELF binaries. Leftover `__pycache__` dirs under the install path are removed after the mirror. If `Cirdan.lnk` is missing, or if it does not point at `cirdan.exe` in this install directory, the installer asks whether to create the desktop shortcut. Enter accepts Yes. Program Files installs may prompt to restart elevated.

Linux (default `/opt/Cirdan`):

```
python linstaller.py
python linstaller.py /opt/Cirdan
```

The Linux installer copies with `rsync -a` and matching exclusions (plus Windows `*.exe` / `winstaller.py`). It uses `sudo` only when the destination is not writable by the current user. After the copy it purges any `__pycache__` under the install tree. A desktop entry is offered; a system-wide `/usr/share/applications/cirdan.desktop` is written only when the install needed root. Enter accepts Yes.

On Windows, a running `cirdan.exe` compares `version.txt` in `update_path` with its own version. When a newer build is available and `winstaller.exe` is next to that `version.txt`, the GUI can start the installer. The install path must not be a UNC path.

## Configuration
`config.json` in the application directory is the admin configuration. `-c` / `--config` selects another file. Labels come from the JSON file named by `labels_path`. English and German packs are `labels_en.json` and `labels_de.json`.

Paths are chosen by operating system. A value that starts with `$HOME/` is under the user home directory. A value that starts with `$APP/` is under the application directory. Other values are used as given.

`destinations` lists the import directories shown in the GUI. Only a directory that exists and can be listed is offered. Each entry has:

- `path`: the name of a path from the `paths` section, such as `import1_path`
- `todo`: the name of a set in the `todo` section, such as `options1`

A todo entry describes how the upload is staged and what is written afterward:

- `upload_prefix`: if set (for example `~blocked~`), files are copied under `<destination>/<prefix><source name>/` and then moved to `<destination>/<source name>/` with `moveto`
- `trigger_name`: file written when the task is applied; content is hostname and username as JSON (`settings.id`)
- `todo_name`: optional file whose content is the `task` string
- `task`: value written into `todo_name` (may be `null`)
- `meta_name`: metadata filename; `strftime` codes are expanded (for example `%y%m%d_%H%M%S_metadata.json`). Content is JSON built from the source size, file counts, and optional `count_paths` tallies
- `delete_name`: file removed before the new trigger is written
- `check_box`: `false` marks the “do nothing” task (also what the ↔ checkbox in the GUI selects); `true` marks real further-processing tasks

`halted_name` is the trigger file of a held upload. “Trigger further processing” lists subdirectories of the selected destination that contain this file and whose stored username is the current user.

`count_paths` is a list of regular expressions. Matches are counted while each subdirectory is scanned and included in the metadata JSON under `paths_count`.

`tsv_name` is the MD5 table written under the log tree for the job. `strftime` codes are expanded. `tsv_header` is the first line of that file.

Source policy (unless `-n` / `--nocheck`):

- `source_top_dir_whitelist`: top-level directory name
- `source_sub_dir_whitelist`: subdirectory names under the top
- `source_sub_filetypes`: allowed loose-file suffixes (map of extension → label)
- `source_sub_wishlist`: patterns for required loose files (`-w` / wishlist check)
- `source_blacklist` and `max_path_length`: checked while scanning; in the GUI a hit can be ignored for the rest of that check

`destination_blacklist` is reserved in `config.json` for admin documentation of names that must not already exist in a destination; it is not enforced by the current code.

Mail is sent only when the SMTP server accepts a connection. The address field is the local part; `@domain` is appended. Each `%` in `mail.body` is replaced, in order, with: directory name, size, file count, read errors, write errors, size mismatches.

The last destination, username, mail address, subject, and the send-mail choice are stored in `local_path` / `settings_name`.

`app` holds product name, description, install directory name, Windows `exe`, Linux `script`, icon/pixmap paths, and desktop `categories`.

`gui` sets padding (`pad_factor`), the window size factors, and the green and red status colours.

## Legal Notice
### License
MIT License

Copyright (c) 2026 Markus Thilo

https://opensource.org/license/MIT

### Disclaimer
This is not a commercial product with an army of developers and a department for quality control behind it. The author is not responsible for any malfunction and/or lost data. Use the software at your own risk.
