#!/bin/bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# run_timeout.sh <seconds> <command> [arg ...]: run the command and end it,
# with everything it started, after <seconds>; exit 124 when it had to, else
# the command's own status, as GNU timeout does.
#
# The tests that run an entrypoint to a deadline need this on Linux and macOS
# alike, and macOS has no timeout. GNU timeout runs where the host has it; else
# perl does the same: the command gets its own process group, which is sent
# TERM at the deadline and KILL two seconds later if anything is still running.

set -euo pipefail

if [ $# -lt 2 ]; then
    echo "usage: run_timeout.sh <seconds> <command> [arg ...]" >&2
    exit 125
fi
if command -v timeout > /dev/null 2>&1; then
    exec timeout "$@"
fi
exec perl -e '
    my $secs = shift @ARGV;
    my $pid = fork();
    die "run_timeout.sh: fork failed: $!\n" unless defined $pid;
    if ($pid == 0) { setpgrp(0, 0); exec @ARGV or do { warn "run_timeout.sh: exec $ARGV[0]: $!\n"; exit 127; }; }
    my $fired = 0;
    $SIG{ALRM} = sub {
        if ($fired++) { kill "KILL", -$pid; } else { kill "TERM", -$pid; alarm 2; }
    };
    $SIG{INT} = $SIG{TERM} = sub { kill "TERM", -$pid; exit 130; };
    alarm $secs;
    1 while waitpid($pid, 0) == -1 && $!{EINTR};
    my $status = $?;
    alarm 0;
    exit 124 if $fired;
    exit(($status & 127) ? 128 + ($status & 127) : $status >> 8);
' "$@"
