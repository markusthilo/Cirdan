#!/bin/sh
# Build Linux binaries: copymd5 and fwrite.
set -e
cd "$(dirname "$0")"

gcc -O2 -o copymd5 copymd5_lin.c -pthread
gcc -O2 -o fwrite fwrite.c

echo "Built copymd5 and fwrite"
