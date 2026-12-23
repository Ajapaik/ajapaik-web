FROM eclipse-temurin:21-jre-jammy

ENV CANTALOUPE_VERSION=5.0.7 \
    PG_JDBC_VERSION=42.7.5 \
    CANTALOUPE_HOME=/opt/cantaloupe

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    unzip \
    ca-certificates \
    libturbojpeg \
    libturbojpeg0-dev \
    libopenjp2-7 \
    liblcms2-2 \
    && rm -rf /var/lib/apt/lists/*

ENV LD_LIBRARY_PATH="/usr/lib/x86_64-linux-gnu"

RUN mkdir -p "${CANTALOUPE_HOME}/lib" /var/cache/cantaloupe /var/log/cantaloupe

RUN curl -fSL "https://github.com/cantaloupe-project/cantaloupe/releases/download/v${CANTALOUPE_VERSION}/cantaloupe-${CANTALOUPE_VERSION}.zip" \
      -o /tmp/cantaloupe.zip \
    && unzip -q /tmp/cantaloupe.zip -d /tmp \
    && cp -r "/tmp/cantaloupe-${CANTALOUPE_VERSION}/"* "${CANTALOUPE_HOME}/" \
    && rm -rf /tmp/cantaloupe.zip "/tmp/cantaloupe-${CANTALOUPE_VERSION}"

RUN curl -fSL "https://jdbc.postgresql.org/download/postgresql-${PG_JDBC_VERSION}.jar" \
      -o "${CANTALOUPE_HOME}/lib/postgresql.jar"

RUN useradd -r -u 1000 -m cantaloupe \
    && chown -R cantaloupe:cantaloupe "${CANTALOUPE_HOME}" /var/cache/cantaloupe /var/log/cantaloupe

USER cantaloupe
WORKDIR /opt/cantaloupe

EXPOSE 8182

ENTRYPOINT ["sh", "-c", "exec java ${JAVA_OPTS:--Xms512m -Xmx2g} -Dcantaloupe.config=/opt/cantaloupe/cantaloupe.properties -jar /opt/cantaloupe/cantaloupe-${CANTALOUPE_VERSION}.jar"]
