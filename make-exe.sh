#!/bin/sh
# Build Windows binary: copymd5.exe (MinGW).
set -e
cd "$(dirname "$0")"

x86_64-w64-mingw32-gcc -O2 -o copymd5.exe copymd5_win.c -lshell32

echo "Built copymd5.exe"
