#!/bin/sh
# Build Linux binaries: copymd5, moveto, and fwrite.
set -e
cd "$(dirname "$0")"

if ! command -v gcc >/dev/null 2>&1; then
	echo "error: gcc not found" >&2
	exit 1
fi

for src in c/copymd5_lin.c c/moveto_lin.c c/fwrite.c; do
	if [ ! -f "$src" ]; then
		echo "error: missing source $src" >&2
		exit 1
	fi
done

gcc -O2 -o copymd5 c/copymd5_lin.c -pthread
gcc -O2 -o moveto c/moveto_lin.c
gcc -O2 -o fwrite c/fwrite.c

echo "Built copymd5, moveto, and fwrite"
