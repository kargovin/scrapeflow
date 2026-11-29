# Nightly Postgres backup: pg_dump → age → rclone (S3-compatible; Cloudflare R2 in production).
# pg_dump's major must be >= the servers' (both run postgres:16).
FROM postgres:16.14-trixie

# ⚠️ Bump each version and its SHA-256 together (the GitHub release asset's digest).
ARG AGE_VERSION=v1.3.2
ARG AGE_SHA256=cbe24006683f8eb669266162894b9a522a1af52f2665fbc63a4bb032ed26ac10
ARG RCLONE_VERSION=v1.76.0
ARG RCLONE_SHA256=9db7ee9b725bce7cdd195b9183449a4c6fb93cad3e6578e70b87c0bc7f6062e9

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl; \
    cd /tmp; \
    curl -fsSLo age.tar.gz "https://github.com/FiloSottile/age/releases/download/${AGE_VERSION}/age-${AGE_VERSION}-linux-amd64.tar.gz"; \
    echo "${AGE_SHA256}  age.tar.gz" | sha256sum -c -; \
    tar -xzf age.tar.gz; \
    install -m 0755 age/age age/age-keygen /usr/local/bin/; \
    curl -fsSLo rclone.deb "https://github.com/rclone/rclone/releases/download/${RCLONE_VERSION}/rclone-${RCLONE_VERSION}-linux-amd64.deb"; \
    echo "${RCLONE_SHA256}  rclone.deb" | sha256sum -c -; \
    dpkg -i rclone.deb; \
    rm -rf /tmp/age /tmp/age.tar.gz /tmp/rclone.deb; \
    apt-get purge -y curl; \
    apt-get autoremove -y; \
    rm -rf /var/lib/apt/lists/*; \
    age --version; rclone version | head -1; pg_dump --version

COPY backup.sh fetch.sh /usr/local/bin/
RUN install -d -o postgres -g postgres /work

# Configured from RCLONE_CONFIG_<REMOTE>_* env only; /dev/null silences the missing-file notice.
ENV RCLONE_CONFIG=/dev/null
USER postgres
WORKDIR /work
ENTRYPOINT []
CMD ["backup.sh"]
