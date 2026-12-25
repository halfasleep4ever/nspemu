/* host shim: lets clfast.c compile on the Mac for a logic check */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <unistd.h>
#include <sys/stat.h>
#include "lua.h"
#include "lauxlib.h"
void clfast_host_exit(int);
#define _exit(c) clfast_host_exit(c)
