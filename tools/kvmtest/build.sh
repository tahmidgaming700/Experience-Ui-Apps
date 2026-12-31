#!/bin/sh
# Builds kvmtest for ARM64. Needs clang, lld and the arm64 kernel headers (Debian/Ubuntu: linux-libc-dev-arm64-cross).
set -e
cd "$(dirname "$0")"
clang --target=aarch64-linux-gnu -march=armv8-a -O2 -Wall -Wextra -ffreestanding -fno-stack-protector -fno-pic \
    -mgeneral-regs-only -nostdlib -static -fuse-ld=lld -Wl,-z,max-page-size=65536 \
    -isystem "${ARM64_HEADERS:-/usr/aarch64-linux-gnu/include}" -o "${1:-kvmtest}" kvmtest.c
