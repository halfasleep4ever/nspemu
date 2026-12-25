#!/bin/zsh
# build.sh: builds lua_count = stock Lua 5.1.5 (the files of core/lua-5.1.5.orig/src) + execution counters
# (nspcount.c, and the small patches marked nsp_ in lvm.c, lobject.c, lauxlib.c, lgc.c, linit.c; see counters.diff).
cd ${0:A:h}
: "${SDKROOT:=$(xcrun --show-sdk-path 2>/dev/null)}"
export SDKROOT PATH=/usr/bin:/bin:/usr/sbin:/sbin:$PATH
nice -n 19 cc -O2 -w -o lua_count $(ls *.c | grep -v -e luac.c -e print.c) -lm
