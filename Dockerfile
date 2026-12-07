FROM rust:1.100.1-trixie AS toolchain
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake libboost-dev libsqlite3-dev ninja-build python3 \
    && rm -rf /var/lib/apt/lists/*

FROM toolchain AS build
WORKDIR /src
COPY . .
ARG BUILD_JOBS=2
RUN cmake -S . -B /build -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_TESTS=OFF -DENABLE_IPC=OFF -DBUILD_BITCOIN_BIN=OFF -DENABLE_WALLET=ON \
    && cmake --build /build --parallel "$BUILD_JOBS" --target qbitd qbit-cli \
    && strip /build/bin/qbitd /build/bin/qbit-cli

FROM debian:trixie-slim
# git archive substitutes the commit when packaging a production build.
ARG QBIT_REVISION=$Format:%H$
LABEL org.opencontainers.image.revision="${QBIT_REVISION}"
RUN apt-get update && apt-get install -y --no-install-recommends libsqlite3-0 libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 qbitcoin \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /var/lib/qbitcoin qbitcoin \
    && install -d -m 0700 -o qbitcoin -g qbitcoin /var/lib/qbitcoin
COPY --from=build /build/bin/qbitd /build/bin/qbit-cli /usr/local/bin/
COPY --from=build /src/COPYING /src/src/crypto/mldsa-native/LICENSE /usr/share/doc/qbitcoin/
COPY contrib/caprover/node.sh /usr/local/bin/qbitcoin-node
RUN chmod 0755 /usr/local/bin/qbitcoin-node
USER 10001:10001
EXPOSE 9333/tcp 49333/tcp
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=10s --start-period=2m --retries=5 CMD ["qbitcoin-node", "health"]
ENTRYPOINT ["qbitcoin-node"]
CMD ["node"]
