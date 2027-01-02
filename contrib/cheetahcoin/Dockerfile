FROM ubuntu:22.04

WORKDIR /

RUN apt-get update && \
        apt-get -y install python3-setuptools python3-multidict python3.10 python3.10-dev libleveldb-dev python3-setuptools python3-multidict gcc g++ libsnappy-dev zlib1g-dev libbz2-dev libgflags-dev build-essential python3-pip git

RUN python3.10 -m pip install --upgrade pip
RUN python3.10 -m pip install aiohttp==3.11.15 pylru==1.2.1 Cython==3.0.12 uvloop==0.21.0 websockets==12.0 "aiorpcX[ws]==0.23.1" quark_hash
RUN python3.10 -m pip install plyvel
RUN git clone https://github.com/ShorelineCrypto/electrumx-1 /opt/electrumx

ENV COIN=Cheetahcoin
ENV DB_DIRECTORY=/db
ENV DAEMON_URL="http://RPCUSER:RPCPASSWORD@IP:RPCPORT/"
ENV SERVICES="tcp://:10007,rpc://127.0.0.1:8007,ssl://:10008,wss://:10009"
ENV EVENT_LOOP_POLICY=uvloop
ENV PEER_DISCOVERY=self
ENV INITIAL_CONCURRENT=50
ENV COST_SOFT_LIMIT=10000
ENV COST_HARD_LIMIT=100000
ENV BANDWIDTH_UNIT_COST=10000
ENV SSL_CERTFILE=/ssl/fullchain.pem
ENV SSL_KEYFILE=/ssl/privkey.pem
# ElectrumX treats ANY non-empty ALLOW_ROOT value (including "0" or "false") as True.
ENV ALLOW_ROOT=""
ENV MAX_SEND=10000000
ENV CACHE_MB=2000

WORKDIR /opt/electrumx
RUN python3.10 -m pip install --no-deps --no-build-isolation .
RUN python3.10 setup.py install

# Run as non-root user electrumx (UID 1000, GID 1000).
# Host bind mounts must be owned/readable by 1000:1000, e.g.:
#   chown -R 1000:1000 /opt/electrumx/db-CHTA /opt/electrumx/ssl
RUN groupadd -g 1000 electrumx && \
    useradd -m -u 1000 -g 1000 -s /usr/sbin/nologin electrumx && \
    mkdir -p "$DB_DIRECTORY" /ssl && \
    chown -R electrumx:electrumx "$DB_DIRECTORY" /ssl /opt/electrumx

VOLUME /db
VOLUME /ssl

USER electrumx

STOPSIGNAL SIGTERM

CMD ["/usr/bin/python3.10", "/opt/electrumx/contrib/electrumx_entrypoint.py"]

