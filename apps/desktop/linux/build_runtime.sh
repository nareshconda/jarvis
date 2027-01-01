#!/bin/bash
# Needs: libsquashfuse-dev zlib1g-dev libzstd-dev liblzma-dev liblz4-dev
set -euo pipefail; cd "$(dirname "$0")"
gcc -O2 -Wall -static -s -D_FILE_OFFSET_BITS=64 -o "$1" runtime.c -lsquashfuse -lz -llzma -llz4 -lzstd $( [ -f /usr/lib/x86_64-linux-gnu/liblzo2.a ] && echo -llzo2 )
printf 'AI\x02' | dd of="$1" bs=1 seek=8 conv=notrunc status=none      # the mark that says: this is an AppImage, type 2
