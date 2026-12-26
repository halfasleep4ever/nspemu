#!/bin/zsh
# run_on_calc.sh PROBE [OPEN_KEYS...]
#   Sends tns/PROBE.tns to the calculator (top of My Documents), presses OPEN_KEYS (key names of the
#   USB tool,
#   for example: home 2 down down enter), waits for the probe's first result page, then saves one
#   screenshot per page (enter = next page) and decodes them into results/PROBE_<time>.json.
#   Without OPEN_KEYS it asks you to open the document by hand.
#   PROBE: P1 P2a P2b P2c P3 P4 P5 P6 PK PC PD (PC = the battery run: unplug and replug when it says so;
#   PD = the timer diagnostic, polled every 4 s). v0.3: P7a P7b (micro probes), AC AT (app-timing probes,
#   from apps/tns/). v0.4: P8 (call frames, varargs, metatable steps, code and data footprint), P9 (drawing as the apps draw).
#   v0.5: P10 (short app-like cases on a resident heap of about 0, 2, 4, 6 MB, the collector at its default and stopped).
#   v0.8: PG (the collector settings and steps per cycle, a few seconds; one page in big text + a code page).
#   v0.8: P11 (new strings that do / do not share a Lua 5.1 hash; full collects against incremental steps; heap 0 and 6 MB).
# Shots: results/shots/PROBE_<time>/.
# USB tool: NSP_TOOL = a command (for example "python3 /path/to/tool.py") with these subcommands:
#   send FILE.tns        copy a document to the top of My Documents
#   keys NAME...         press keys (home enter esc tab up down left right, digits, letters)
#   shot NAME            save a screenshot as $NSP_SHOTS/NAME.png (640x480 = 2x nearest, or 320x240)
#   ls                   exit 0 while the calculator answers on USB
# No such tool is included; see docs/CALIBRATION.md.
set -u
HERE=${0:A:h}
NSP=${NSP_TOOL:?set NSP_TOOL to the USB tool command (see the header of this script)}
probe=${1:?usage: run_on_calc.sh PROBE [OPEN_KEYS...]}; shift
TNS=$HERE/tns/$probe.tns
[[ -f $TNS ]] || TNS=$HERE/apps/tns/$probe.tns     # v0.3: the app-timing probes (apps/build_apps.py)
[[ -f $TNS ]] || { echo "no $TNS (run gen/build.py)"; exit 1; }
typeset -A EST   # estimated seconds on the handheld until the first result page
EST=(P1 60 P2a 400 P2b 380 P2c 330 P3 320 P4 200 P5 360 P6 30 PK 20 PC 0 PD 30 P7a 240 P7b 180 AC 90 AT 40 P8 180 P9 100 P10 270 P11 60 PG 10)
# While it waits, the driver presses tab (the wake key) after every poll shot that shows no result page.
# A probe whose timer has had no tick for 3 s records stall.<n> and restarts its timer; otherwise tab is ignored.
POLL=20; [[ $probe == PD ]] && POLL=4
wake() { ${=NSP} keys tab > /dev/null && log "wake key tab"; }
est=${EST[$probe]:-600}
STAMP=$(date +%Y%m%d_%H%M%S)
RUN=${probe}_$STAMP
SH=$HERE/results/shots/$RUN
mkdir -p $SH
log() { echo "[$(date +%H:%M:%S)] $*"; echo "$(date +%s) $*" >> $SH/times.txt; }
shot() {  # shot NAME -> $SH/NAME.png (one plain screenshot, no settling)
  NSP_SHOTS=$SH ${=NSP} shot $1 > /dev/null && log "shot $1"
}
settled() {  # settled NAME -> $SH/NAME.png: shots until two in a row show the same Lua window
  local a b i
  for i in 1 2 3 4 5 6; do
    NSP_SHOTS=$SH ${=NSP} shot _settle_a > /dev/null || return 1
    sleep 1.5
    NSP_SHOTS=$SH ${=NSP} shot _settle_b > /dev/null || return 1
    a=$(python3 $HERE/decode.py --hash $SH/_settle_a.png); b=$(python3 $HERE/decode.py --hash $SH/_settle_b.png)
    if [[ $a == $b ]]; then mv $SH/_settle_b.png $SH/$1.png; log "settled shot $1"; return 0; fi
  done
  mv $SH/_settle_b.png $SH/$1.png; log "shot $1 (the screen was still changing)"
}
status() { python3 $HERE/decode.py --status $1 2>/dev/null }

log "send $TNS"
${=NSP} send $TNS || exit 1
if (( $# )); then
  log "open keys: $*"; ${=NSP} keys "$@" > /dev/null
else
  [[ -t 0 ]] || { echo "no OPEN_KEYS and no terminal to wait on: give the keys that open $probe"; exit 1; }
  echo "Open $probe on the calculator now, then press return here."; read
fi
log "opened"

if [[ $probe == PK ]]; then
  sleep 3
  log "keys: k, then ten a (sent in one batch while the probe is busy)"
  ${=NSP} keys k a a a a a a a a a a > /dev/null
  sleep 12
fi

if [[ $probe == PC ]]; then
  sleep 20; wake; sleep 2; settled usb_a
  sleep 40; wake; sleep 2; settled usb_b
  python3 $HERE/decode.py $SH/usb_a.png --out $HERE/results/${RUN}_usb_a.json
  python3 $HERE/decode.py $SH/usb_b.png --out $HERE/results/${RUN}_usb.json
  echo
  echo ">>> UNPLUG the USB cable now. Leave the calculator alone for about 90 s (the probe keeps measuring),"
  echo ">>> then plug it back in. Do not press any calculator key. This script sees both by itself."
  until ! ${=NSP} ls > /dev/null 2>&1; do sleep 2; done
  log "unplugged"   # seen up to about 20 s late (the USB tool may retry before it gives up)
  until ${=NSP} ls > /dev/null 2>&1; do sleep 3; done
  log "replugged"
  sleep 12
  wake; sleep 6
  settled final
  python3 $HERE/decode.py $SH/final.png --out $HERE/results/${RUN}.json
  python3 $HERE/pc_summary.py $HERE/results/${RUN}_usb.json $HERE/results/${RUN}.json $SH/times.txt $HERE/results/${RUN}_usb_a.json
  echo "PC keeps running on the calculator: close the document by hand when done."
  exit 0
fi

# wait for the first result page. Timeout = no change in the Lua window for STILL_S seconds (every
# probe repaints at least every few seconds while it runs: P2/P3/P4/P5 show "t = N s"), or MAX_S in all.
STILL_S=${STILL_S:-180}; MAX_S=${MAX_S:-5400}
sleep $(( est < POLL ? est : POLL ))
t0=$(date +%s); i=0; lasth=""; tchange=$t0
while true; do
  i=$((i + 1)); shot poll_$i
  st=$(status $SH/poll_$i.png)
  if [[ $? -eq 0 && $st != none* ]]; then log "results up: $st"; break; fi
  h=$(python3 $HERE/decode.py --hash $SH/poll_$i.png)
  now=$(date +%s)
  if [[ $h != $lasth ]]; then lasth=$h; tchange=$now; fi
  if (( now - tchange > STILL_S )); then
    log "TIMEOUT: the screen has not changed for $(( now - tchange )) s (after tab presses); shots in $SH"; exit 1
  fi
  if (( now - t0 > MAX_S )); then log "TIMEOUT: $MAX_S s in all; shots in $SH"; exit 1; fi
  wake
  sleep $POLL
done

# one settled shot per page
typeset -A SEEN
np=0; k=0
while true; do
  k=$((k + 1))
  settled page_$k || exit 1
  st=$(status $SH/page_$k.png)
  if [[ $st == none* ]]; then log "page_$k: no code found ($st)"
  else
    pg=${${(s: :)st}[2]}; np=${${(s: :)st}[3]}; SEEN[$pg]=1
    log "page_$k shows page $pg of $np"
  fi
  if (( np > 0 && ${#SEEN} >= np )); then break; fi
  if (( k > np + 4 && np > 0 )) || (( k > 40 )); then log "stopped after $k shots; pages seen: ${(k)SEEN}"; break; fi
  ${=NSP} keys enter > /dev/null; sleep 1
done
python3 $HERE/decode.py $SH/page_*.png --out $HERE/results/${RUN}.json
