# Linux container to build and test the firmware tool, the emulator, the Python module and the compiler. See README.md here.
FROM rust:1.98.1-slim-trixie AS rust

FROM python:3.15-slim-trixie

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential ca-certificates cmake git ninja-build \
 && rm -rf /var/lib/apt/lists/*

# Rust from its own image: nothing is piped from the network into a shell.
COPY --from=rust /usr/local/rustup /usr/local/rustup
COPY --from=rust /usr/local/cargo/bin /usr/local/cargo/bin
# emulator-rs/rust-toolchain.toml asks for "stable"; RUSTUP_TOOLCHAIN keeps the version above instead of loading another.
ENV RUSTUP_HOME=/usr/local/rustup RUSTUP_TOOLCHAIN=1.98.1 PATH=/usr/local/cargo/bin:$PATH
RUN rustup component add clippy rustfmt

RUN pip install --no-cache-dir poetry==2.5.1 \
 && install -d -m 0777 /container-home

# Downloads, the Python environment and everything Rust builds go to the volume in /container-home, not into the repository. So a
# container on a Mac does not replace the Mac's own build.
ENV HOME=/container-home CARGO_HOME=/container-home/cargo CARGO_TARGET_DIR=/container-home/target EMU_BIN=/container-home/target/release/emu
