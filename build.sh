#!/bin/sh
# build.sh: rebuild the browser core (nspemu64.js/.wasm and nspemu32.js/.wasm) from the nspemu sources,
# and the native core used by the comparison test (build/native/nspemu).
#
#   ./build.sh                 both WebAssembly builds + the native core
#   ./build.sh wasm            only the WebAssembly builds
#   ./build.sh native          only the native core (macOS or Linux, cc)
#
# Environment:
#   NSPEMU_SRC   the nspemu source tree (default: ../nspemu, a clone of the nspemu repository)
#   EMSDK        an activated emsdk (default: ../tools/emsdk); emcc must be on PATH after emsdk_env.sh
#   ARENA_MB     the Lua arena of the WebAssembly builds in MB (default 256)
#
# The core's C and Lua files are used as they are. Three compile-time hooks adapt them to the browser
# (see src/ and README_web.md): emu_main.c reads its commands through web_getline (-Dgetline=web_getline),
# emu_cwrap.c sleeps through web_usleep (-Dusleep=web_usleep), and emu_alloc.c / emu_fb.c are compiled
# inside src/web_alloc.c / src/web_fb.c.
set -e
cd "$(dirname "$0")"
HERE=$(pwd)
SRC=${NSPEMU_SRC:-$HERE/../nspemu}
SRC=$(cd "$SRC" && pwd)
ARENA_MB=${ARENA_MB:-256}
WHAT=${1:-all}
LUA=$SRC/core/lua-5.1.5/src
LIB_C="lapi lcode ldebug ldo ldump lfunc lgc llex lmem lobject lopcodes lparser lstate lstring ltable ltm lundump lvm lzio lauxlib lbaselib ldblib liolib lmathlib loslib ltablib lstrlib loadlib linit lnspemu"
LUAFLAGS="-O2 -Wall -DLUA_USE_POSIX"

# ---- the data the core reads at run time: build/root (embedded into the wasm as /nspemu)
stage() {
  mkdir -p build/root/api build/root/fonts build/root/costs build/root/examples
  cp "$SRC"/api/boot.lua "$SRC"/api/host.lua "$SRC"/api/nspire_api.lua build/root/api/
  cp "$SRC"/fonts/metrics.txt build/root/fonts/metrics.txt
  cp fonts/glyphs_liberation.bin build/root/fonts/glyphs.bin
  cp "$SRC"/costs/device_fit_v07.json "$SRC"/costs/device_fit_v04.json "$SRC"/costs/device_v0.json build/root/costs/
  cp "$SRC"/examples/demo.lua build/root/examples/
  mkdir -p build/root/sandbox/docs
}

native() {
  OUT=build/native
  mkdir -p $OUT/obj
  if [ "$(uname)" = Darwin ]; then
    CC=/usr/bin/clang
    PATH=/usr/bin:/bin:/usr/sbin:/sbin:$PATH
    if [ -z "$SDKROOT" ]; then
      # the default SDK first, then the others: some Command Line Tools releases ship an SDK the linker rejects
      printf 'int main(void){return 0;}\n' > $OUT/sdk_test.c
      for s in "$(xcrun --show-sdk-path 2>/dev/null)" $(ls -d /Library/Developer/CommandLineTools/SDKs/MacOSX*.*.sdk 2>/dev/null | sort -r); do
        if SDKROOT="$s" $CC $OUT/sdk_test.c -o $OUT/sdk_test 2>/dev/null; then SDKROOT="$s"; break; fi
      done
      echo "native core: SDK $SDKROOT"
    fi
    export SDKROOT PATH
  else
    CC=${CC:-cc}
  fi
  for f in $LIB_C; do $CC $LUAFLAGS -c "$LUA/$f.c" -o $OUT/obj/$f.o; done
  for f in emu_main emu_alloc emu_cwrap emu_fb; do $CC $LUAFLAGS -I"$LUA" -c "$SRC/core/src/$f.c" -o $OUT/obj/$f.o; done
  $CC -O2 -Wall -W -ffp-contract=off -DCLFAST_HOST -Dmain=clfast_init -include "$SRC/core/clfast/docdir.h" \
    '-DCLFAST_DOCDIR=nsp_docdir()' -I"$SRC/core/clfast/shim" -I"$LUA" -c "$SRC/core/clfast/clfast.c" -o $OUT/obj/clfast.o
  $CC -O2 $OUT/obj/*.o -lm -o $OUT/nspemu
  echo "native core: $OUT/nspemu"
}

# the data-cache set of luaO_nilobject_ in the native core (src/web_alloc.c): read from build/native/nspemu
# when it is there, else 43 (the macOS arm64 build); NIL_SET=<n> overrides it
nil_set() {
  if [ -z "$NIL_SET" ] && [ -x build/native/nspemu ]; then
    A=$(nm build/native/nspemu 2>/dev/null | awk '$3 == "_luaO_nilobject_" || $3 == "luaO_nilobject_" {print $1; exit}')
    if [ -n "$A" ]; then NIL_SET=$(( (0x$A >> 5) & 127 )); fi
  fi
  NIL_SET=${NIL_SET:-43}
  echo "data-cache set of luaO_nilobject_ in the native core: $NIL_SET"
}

# one WebAssembly build: $1 = 64 or 32
wasm() {
  BITS=$1
  OUT=build/wasm$BITS
  mkdir -p $OUT/obj
  if [ "$BITS" = 64 ]; then M="-sMEMORY64=1"; else M=""; fi
  for f in $LIB_C; do emcc $M $LUAFLAGS -c "$LUA/$f.c" -o $OUT/obj/$f.o; done
  emcc $M $LUAFLAGS -I"$LUA" -Dgetline=web_getline -c "$SRC/core/src/emu_main.c" -o $OUT/obj/emu_main.o
  emcc $M $LUAFLAGS -I"$LUA" -Dusleep=web_usleep -c "$SRC/core/src/emu_cwrap.c" -o $OUT/obj/emu_cwrap.o
  emcc $M $LUAFLAGS -I"$LUA" -I"$SRC/core/src" -DWEB_ARENA_MB=$ARENA_MB -DWEB_NIL_SET=$NIL_SET -c src/web_alloc.c -o $OUT/obj/web_alloc.o
  emcc $M $LUAFLAGS -I"$LUA" -I"$SRC/core/src" -c src/web_fb.c -o $OUT/obj/web_fb.o
  emcc $M $LUAFLAGS -c src/web_glue.c -o $OUT/obj/web_glue.o
  emcc $M -O2 -Wall -W -ffp-contract=off -DCLFAST_HOST -Dmain=clfast_init -include "$SRC/core/clfast/docdir.h" \
    '-DCLFAST_DOCDIR=nsp_docdir()' -I"$SRC/core/clfast/shim" -I"$LUA" -c "$SRC/core/clfast/clfast.c" -o $OUT/obj/clfast.o
  emcc $M -O2 $OUT/obj/*.o -o nspemu$BITS.js \
    -sMODULARIZE=1 -sEXPORT_NAME=createNspemu -sENVIRONMENT=web,worker,node \
    -sALLOW_MEMORY_GROWTH=1 -sINITIAL_MEMORY=33554432 -sSTACK_SIZE=4194304 \
    -sASYNCIFY=1 -sASYNCIFY_IMPORTS=js_line_wait -sASYNCIFY_ONLY=@src/asyncify_only.txt \
    -sEXPORTED_FUNCTIONS=_main,_web_fb,_web_take_slept \
    -sEXPORTED_RUNTIME_METHODS=FS,ENV,HEAPU8,HEAPU16 \
    -sEXIT_RUNTIME=0 -sINVOKE_RUN=1 \
    --embed-file build/root@/nspemu
  echo "wasm$BITS core: nspemu$BITS.js nspemu$BITS.wasm"
}

case "$WHAT" in
  all) stage; native; nil_set; wasm 64; wasm 32 ;;
  wasm) stage; nil_set; wasm 64; wasm 32 ;;
  native) stage; native ;;
  *) echo "usage: build.sh [all|wasm|native]"; exit 2 ;;
esac
emcc --version 2>/dev/null | head -1 > build/emcc_version.txt || true
