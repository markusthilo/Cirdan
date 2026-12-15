#!/bin/sh
# Build Windows binaries: copymd5.exe and moveto.exe (MinGW).
set -e
cd "$(dirname "$0")"

x86_64-w64-mingw32-gcc -O2 -o copymd5.exe c/copymd5_win.c -lshell32
x86_64-w64-mingw32-gcc -O2 -o moveto.exe c/moveto_win.c -lshell32

echo "Built copymd5.exe and moveto.exe"
