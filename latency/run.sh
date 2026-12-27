#!/bin/zsh
# Build and start the latency clock. The log goes to out/latency/. Extra arguments go to lag_clock.
set -e
here=${0:A:h}
out=$here/../out/latency
mkdir -p $out
program=$(mktemp -d)/lag_clock
swiftc -O $here/lag_clock.swift -o $program
$program ${out:A}/$(date +%Y%m%d-%H%M%S).csv "$@"
