# Crucible v0.51.2, gfx1151. Keep the release server and replace only the Nano plugin.
FROM ghcr.io/jaedync/crucible-strix-halo@sha256:06ba61638f3543bd289eba48d44277c5e7c892373daa048c3d9ce6241cc284b4 AS runtime

FROM runtime AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ ninja-build cmake make python3 amdrocm-runtime-dev10.2 amdrocm-llvm-dev10.2 \
    && rm -rf /var/lib/apt/lists/*
ADD https://github.com/jaedync/crucible-strix-halo.git#17d308f89cd9108dcc0ac94118c3da2b4d0e8307 /src/
RUN cmake -S /src -B /build -G Ninja -DROCM_PATH=/opt/rocm/core-10.2 \
    -DGPU_ARCH=gfx1151 -DNEMOCHONK_REUSE_REPLY=ON -DCRUCIBLE_EMBED_RPATH=OFF \
    -DQWEN4_MODEL_TARGET=OFF \
    && cmake --build /build -j 4 --target crucible_plugin_nemochonk

FROM runtime
LABEL io.crucible.nemochonk.reuse-reply="on"
COPY --from=build /build/lib/libcrucible_nemochonk.so /opt/crucible/lib/crucible/
