#!/bin/sh
# One-time step (macOS): build fonts/make_fonts (CoreText) and render fonts/glyphs.bin from the
# fonts installed on this Mac, fitted to fonts/metrics.txt (the handheld's measured metrics).
# The glyph file is a rendering of those fonts: keep it local.
# `make` in core/ runs this script once; `make fonts` runs it again.
set -e
cd "$(dirname "$0")"
: "${SDKROOT:=$(xcrun --show-sdk-path 2>/dev/null)}"
export SDKROOT
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
/usr/bin/clang -O1 -fobjc-arc make_fonts.m -framework Foundation -framework CoreText -framework CoreGraphics -o make_fonts
./make_fonts codepoints.txt metrics.txt glyphs.bin
