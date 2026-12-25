# nspemu core build (macOS).
#   make              the core (core/nspemu), a stock Lua 5.1.5 (core/bin/lua, core/bin/luac) and,
#                     once, the glyph file fonts/glyphs.bin (rendered from the system fonts)
#   make fonts        render fonts/glyphs.bin again
#   make clean        remove the build outputs
# The SDK defaults to `xcrun --show-sdk-path`. Override it with SDKROOT=/path/to/MacOSX.sdk if the
# default SDK does not link (some Command Line Tools releases ship an SDK that the linker rejects).
SDKROOT ?= $(shell xcrun --show-sdk-path 2>/dev/null)
export SDKROOT
# the system clang and linker first (a linker from another toolchain on PATH can fail)
export PATH := /usr/bin:/bin:/usr/sbin:/sbin:$(PATH)
CC = /usr/bin/clang
LUA = lua-5.1.5/src
ORIG = lua-5.1.5.orig/src
# the Lua files use the same flags as a stock "make macosx" build, so numbers match plain Lua 5.1.5
LUAFLAGS = -O2 -Wall -DLUA_USE_POSIX
LIB_C = lapi lcode ldebug ldo ldump lfunc lgc llex lmem lobject lopcodes lparser lstate lstring \
  ltable ltm lundump lvm lzio lauxlib lbaselib ldblib liolib lmathlib loslib ltablib lstrlib loadlib linit
OBJ = $(addprefix build/,$(addsuffix .o,$(LIB_C) lnspemu)) build/emu_main.o build/emu_alloc.o \
  build/emu_cwrap.o build/emu_fb.o build/clfast.o
ORIG_OBJ = $(addprefix build/orig/,$(addsuffix .o,$(LIB_C)))
GLYPHS = ../fonts/glyphs.bin

all: nspemu bin/lua bin/luac $(GLYPHS)

build build/orig bin:
	mkdir -p $@

build/%.o: $(LUA)/%.c $(wildcard $(LUA)/*.h) | build
	$(CC) $(LUAFLAGS) -c $< -o $@

build/emu_%.o: src/emu_%.c src/emu.h $(LUA)/lnspemu.h | build
	$(CC) $(LUAFLAGS) -I$(LUA) -c $< -o $@

# clfast: a small C extension for Ndless, built the way its Mac host check builds it
# (-DCLFAST_HOST, -ffp-contract=off); its save folder is the sandbox (nsp_docdir()).
build/clfast.o: clfast/clfast.c clfast/shim/os.h | build
	$(CC) -O2 -Wall -W -ffp-contract=off -DCLFAST_HOST -Dmain=clfast_init -include clfast/docdir.h \
	  '-DCLFAST_DOCDIR=nsp_docdir()' -Iclfast/shim -I$(LUA) -c $< -o $@

nspemu: $(OBJ)
	$(CC) -O2 $(OBJ) -lm -o $@.tmp && mv -f $@.tmp $@

# stock Lua 5.1.5 (unpatched): the reference interpreter for the tests and the probe tools
build/orig/%.o: $(ORIG)/%.c $(wildcard $(ORIG)/*.h) | build/orig
	$(CC) $(LUAFLAGS) -c $< -o $@

bin/lua: $(ORIG_OBJ) build/orig/lua.o | bin
	$(CC) -O2 $^ -lm -o $@

bin/luac: $(ORIG_OBJ) build/orig/luac.o build/orig/print.o | bin
	$(CC) -O2 $^ -lm -o $@

# The glyph file is rendered on this Mac from its own fonts (CoreText), fitted to the handheld's
# measured metrics (fonts/metrics.txt). It is not part of the
# repository. If it cannot be made, the core still runs and draws text as outline boxes.
$(GLYPHS): ../fonts/make_fonts.m ../fonts/codepoints.txt ../fonts/metrics.txt
	-sh ../fonts/build.sh || echo "warning: fonts/glyphs.bin was not made; text will be drawn as boxes"

fonts:
	sh ../fonts/build.sh

diff:
	cd .. && diff -ruN core/lua-5.1.5.orig/src core/lua-5.1.5/src > core/lua51_patch.diff; true

clean:
	rm -rf build bin nspemu

.PHONY: all fonts diff clean
