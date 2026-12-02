# CKPool (GPLv3, Con Kolivas) pinned, plus the Solo45CK dashboard.
# https://github.com/ckolivas/ckpool
FROM debian:bookworm-slim AS build

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates git build-essential autoconf automake libtool \
        pkg-config yasm g++ libzmq3-dev patch \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
ARG CKPOOL_REF=e5f81d8dca1185176a1a6ef61c30a608e7633ea3
RUN git init \
    && git remote add origin https://github.com/ckolivas/ckpool.git \
    && git fetch --depth 1 origin ${CKPOOL_REF} \
    && git checkout --detach FETCH_HEAD

# CFLAGS set so configure does not add -march=native (that binary only
# runs on the build CPU).
ENV CFLAGS="-O2" CXXFLAGS="-O2"
# Build for ANY CPU. CKPool's configure picks SHA-NI / AVX2 / AVX / SSE4 (x86) or ARMv8 crypto (arm64) from the
# BUILD machine's /proc/cpuinfo, so the image built on GitHub (SHA-NI) died with "illegal instruction" (exit 132)
# on CPUs without it, e.g. a Xeon E5 or a Raspberry Pi 4. Blank the detection: plain C sha256 everywhere, which is
# plenty at home share rates. The check after make fails the build if SHA instructions still got in.
RUN sed -i -e 's#cpuinfo=$(cat /proc/cpuinfo 2>/dev/null)#cpuinfo=""#' \
           -e 's#CFLAGS="$CFLAGS -march=armv8-a+crypto"#:#' \
           -e 's#sha2=`cat /proc/cpuinfo | grep -o -m 1 sha2`#sha2=#' configure.ac \
    && ! grep -n -E 'cat /proc/cpuinfo|armv8-a\+crypto' configure.ac
COPY docker/patches/zmq-no-quit.patch /tmp/zmq-no-quit.patch
RUN patch -p1 < /tmp/zmq-no-quit.patch \
    && ./autogen.sh && ./configure --disable-sv2 && make -j"$(nproc)" \
    && test -x src/ckpool \
    && ! objdump -d src/ckpool | grep -q -E 'sha256rnds2|sha256h|sha256su'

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
