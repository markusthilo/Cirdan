#!/bin/sh
# Build Windows binaries: copymd5.exe and moveto.exe (MinGW cross-compiler).
set -e
cd "$(dirname "$0")"

CC="${MINGW_CC:-x86_64-w64-mingw32-gcc}"
if ! command -v "$CC" >/dev/null 2>&1; then
	echo "error: MinGW cross-compiler not found ($CC)" >&2
	echo "hint: install mingw-w64, or set MINGW_CC" >&2
	exit 1
fi

for src in c/copymd5_win.c c/moveto_win.c; do
	if [ ! -f "$src" ]; then
		echo "error: missing source $src" >&2
		exit 1
	fi
done

"$CC" -O2 -o copymd5.exe c/copymd5_win.c -lshell32
"$CC" -O2 -o moveto.exe c/moveto_win.c -lshell32

echo "Built copymd5.exe and moveto.exe"
