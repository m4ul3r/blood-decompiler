# Shared by the build and all verification jobs in .github/workflows/checks.yml.
FROM ubuntu:24.04
ENV LANG=C.UTF-8
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates curl git python3 python3-pyelftools ripgrep zstd \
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
