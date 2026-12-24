#!/bin/sh
# Runs a command where it sees the image in ci/Dockerfile and one folder of its own, but nothing else of
# this machine: no home directory, no keys, no other processes. It does have the network.
#
# usage: sandbox.sh FOLDER COMMAND...    FOLDER has `rootfs` and `runner`
set -eu
base=$1
shift
mkdir -p "$base/runner/home" "$base/tmp"
exec bwrap --unshare-all --share-net --die-with-parent --new-session --clearenv \
    --ro-bind "$base/rootfs" / --proc /proc --dev /dev --tmpfs /run --tmpfs /home --tmpfs /root \
    --ro-bind "$(readlink -f /etc/resolv.conf)" /etc/resolv.conf \
    --bind "$base/tmp" /tmp --bind "$base/runner" /runner --chdir /runner \
    --setenv HOME /runner/home --setenv PATH /usr/local/bin:/usr/bin:/bin --setenv LANG C.UTF-8 \
    -- "$@"
