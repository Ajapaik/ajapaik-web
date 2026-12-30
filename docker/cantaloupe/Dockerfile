FROM eclipse-temurin:21-jre-jammy

ENV CANTALOUPE_VERSION=5.0.7 \
    PG_JDBC_VERSION=42.7.5 \
    CANTALOUPE_HOME=/opt/cantaloupe \
    LD_LIBRARY_PATH="/usr/lib/x86_64-linux-gnu"

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    liblcms2-2 \
    libopenjp2-7 \
    libturbojpeg \
    libturbojpeg0-dev \
    unzip \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p "${CANTALOUPE_HOME}/lib" /var/cache/cantaloupe /var/log/cantaloupe

ADD https://github.com/cantaloupe-project/cantaloupe/releases/download/v${CANTALOUPE_VERSION}/cantaloupe-${CANTALOUPE_VERSION}.zip /tmp/cantaloupe.zip
ADD https://jdbc.postgresql.org/download/postgresql-${PG_JDBC_VERSION}.jar ${CANTALOUPE_HOME}/lib/postgresql.jar
COPY --chmod=0755 entrypoint.sh /usr/local/bin/entrypoint.sh

RUN unzip -q /tmp/cantaloupe.zip -d /tmp \
    && cp -r "/tmp/cantaloupe-${CANTALOUPE_VERSION}/"* "${CANTALOUPE_HOME}/" \
    && rm -rf /tmp/cantaloupe.zip "/tmp/cantaloupe-${CANTALOUPE_VERSION}" \
    && useradd -r -u 1000 -m cantaloupe \
    && chown -R cantaloupe:cantaloupe "${CANTALOUPE_HOME}" /var/cache/cantaloupe /var/log/cantaloupe

USER cantaloupe
WORKDIR /opt/cantaloupe

EXPOSE 8182

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
