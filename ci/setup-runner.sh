#!/bin/bash
# Makes HOST run the checks in .github/workflows, in a sandbox (ci/sandbox.sh). Needs Docker and `gh` here,
# and SSH, bubblewrap and a systemd user session with lingering there. Run it again to update the image.
#
# usage: ci/setup-runner.sh HOST OWNER/REPO
set -euo pipefail
host=$1 repo=$2
here=$(cd "$(dirname "$0")" && pwd)
on_host() { ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "$host" "$@"; }

docker build -t bloodcomp-ci "$here"
container=$(docker create bloodcomp-ci)
trap 'docker rm "$container" >/dev/null' EXIT
on_host 'systemctl --user stop bloodcomp-ci 2>/dev/null; mkdir -p ~/bloodcomp-ci && cd ~/bloodcomp-ci && rm -rf rootfs.new && mkdir rootfs.new'
docker export "$container" | zstd -T0 -3 | on_host 'cd ~/bloodcomp-ci && zstd -d | tar -x -C rootfs.new --no-same-owner --exclude="dev/*" && mkdir -p rootfs.new/runner && { [ ! -e rootfs ] || { chmod -R u+w rootfs && rm -rf rootfs; }; } && mv rootfs.new rootfs'
on_host 'cat > ~/bloodcomp-ci/sandbox.sh && chmod +x ~/bloodcomp-ci/sandbox.sh' < "$here/sandbox.sh"

if ! on_host 'test -e ~/bloodcomp-ci/runner/.runner'; then
    on_host 'cd ~/bloodcomp-ci && mkdir -p runner && cp -r rootfs/opt/runner/. runner/'
    # The token is good for one hour. It goes through a pipe, so that it shows in no list of processes here.
    gh api -X POST "repos/$repo/actions/runners/registration-token" --jq .token |
        on_host "read -r token; ~/bloodcomp-ci/sandbox.sh ~/bloodcomp-ci ./config.sh --unattended --replace --url https://github.com/$repo --token \"\$token\" --name bloodcomp-ci --labels bloodcomp"
fi

on_host 'mkdir -p ~/.config/systemd/user && cat > ~/.config/systemd/user/bloodcomp-ci.service' <<'UNIT'
[Unit]
Description=Checks for bloodcomp pull requests, in a sandbox

[Service]
ExecStartPre=/usr/bin/find %h/bloodcomp-ci/tmp -mindepth 1 -delete
ExecStart=%h/bloodcomp-ci/sandbox.sh %h/bloodcomp-ci ./run.sh
Restart=always
RestartSec=10
# Whoever sits at this machine comes first.
CPUWeight=20
MemoryMax=12G
MemorySwapMax=0
TasksMax=4096

[Install]
WantedBy=default.target
UNIT
on_host 'mkdir -p ~/bloodcomp-ci/tmp && systemctl --user daemon-reload && systemctl --user enable bloodcomp-ci && systemctl --user restart bloodcomp-ci && sleep 5 && systemctl --user --no-pager status bloodcomp-ci | head -12'
