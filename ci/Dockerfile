# Everything the checks need. ci/setup-runner.sh turns this into a plain folder, so the machine that runs
# the checks needs neither Docker nor root.
FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates curl git python3 python3-pyelftools ripgrep \
        gcc g++ clang libc6-dev libc6-dev-i386 lib32gcc-13-dev \
        gcc-aarch64-linux-gnu g++-aarch64-linux-gnu gcc-arm-linux-gnueabihf g++-arm-linux-gnueabihf \
        gcc-mips-linux-gnu gcc-mipsel-linux-gnu libc6-dev-mips-cross libc6-dev-mipsel-cross \
        gcc-arm-none-eabi libnewlib-arm-none-eabi qemu-user \
        libicu74 libssl3t64 zlib1g \
    && rm -rf /var/lib/apt/lists/*
# `gcc -m32` looks for the headers of the kernel here. gcc-multilib does the same, but doesn't go with the cross compilers.
RUN ln -s x86_64-linux-gnu/asm /usr/include/asm
RUN curl -fsSL -o /tmp/blood.tar.gz https://github.com/anomalyco/blood/releases/download/v0.0.25/blood-0.0.25-linux-x86_64.tar.gz \
    && echo "0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84  /tmp/blood.tar.gz" | sha256sum -c \
    && mkdir /opt/blood && tar -xzf /tmp/blood.tar.gz -C /opt/blood && rm /tmp/blood.tar.gz && ln -s /opt/blood/blood /usr/local/bin/blood
RUN curl -fsSL -o /tmp/runner.tar.gz https://github.com/actions/runner/releases/download/v2.339.1/actions-runner-linux-x64-2.339.1.tar.gz \
    && echo "54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f  /tmp/runner.tar.gz" | sha256sum -c \
    && mkdir /opt/runner && tar -xzf /tmp/runner.tar.gz -C /opt/runner && rm /tmp/runner.tar.gz
