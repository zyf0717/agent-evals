# Crucible v0.51.4, gfx1151. Keep the release server and replace only the Nano plugin.
FROM ghcr.io/jaedync/crucible-strix-halo@sha256:c746345b848183f8a91b930df84fc1c005318b6856db5e8c2cb6b14d619d5baa AS runtime

FROM runtime AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ ninja-build cmake make python3 amdrocm-runtime-dev10.2 amdrocm-llvm-dev10.2 \
    && rm -rf /var/lib/apt/lists/*
ADD https://github.com/jaedync/crucible-strix-halo.git#329454dc60c4f3a467d441488b46e78ef7752604 /src/
RUN cmake -S /src -B /build -G Ninja -DROCM_PATH=/opt/rocm/core-10.2 \
    -DGPU_ARCH=gfx1151 -DNEMOCHONK_REUSE_REPLY=ON -DCRUCIBLE_EMBED_RPATH=OFF \
    -DQWEN4_MODEL_TARGET=OFF \
    && cmake --build /build -j 4 --target crucible_plugin_nemochonk

FROM runtime
LABEL io.crucible.nemochonk.reuse-reply="on"
COPY --from=build /build/lib/libcrucible_nemochonk.so /opt/crucible/lib/crucible/
