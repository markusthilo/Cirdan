#!/bin/sh
# Build Linux binaries: copymd5, fwrite, and moveto.
set -e
cd "$(dirname "$0")"

gcc -O2 -o copymd5 c/copymd5_lin.c -pthread
gcc -O2 -o fwrite c/fwrite.c
gcc -O2 -o moveto c/moveto_lin.c

echo "Built copymd5, fwrite, and moveto"
