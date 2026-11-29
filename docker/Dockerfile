# CKPool (GPLv3, Con Kolivas) pinned, plus the Solo45CK dashboard.
# https://github.com/ckolivas/ckpool
FROM debian:bookworm-slim AS build

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates git build-essential autoconf automake libtool \
        pkg-config yasm g++ libzmq3-dev patch \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
ARG CKPOOL_REF=bb7991c6c0a6dd4862f6ca1109586a6778899ce5
RUN git init \
    && git remote add origin https://github.com/ckolivas/ckpool.git \
    && git fetch --depth 1 origin ${CKPOOL_REF} \
    && git checkout --detach FETCH_HEAD

# CFLAGS set so configure does not add -march=native (that binary only
# runs on the build CPU). aarch64 still gets armv8-a+crypto from configure.
ENV CFLAGS="-O2" CXXFLAGS="-O2"
COPY docker/patches/zmq-no-quit.patch /tmp/zmq-no-quit.patch
RUN patch -p1 < /tmp/zmq-no-quit.patch \
    && ./autogen.sh && ./configure --disable-sv2 && make -j"$(nproc)" \
    && test -x src/ckpool

FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates libzmq5 libstdc++6 python3 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /src/src/ckpool /usr/local/bin/ckpool
COPY docker/entrypoint.sh /entrypoint.sh
COPY docker/dashboard/server.py /opt/solo45ck/server.py
RUN chmod 0755 /entrypoint.sh /usr/local/bin/ckpool

EXPOSE 3345 8080
ENTRYPOINT ["/entrypoint.sh"]
