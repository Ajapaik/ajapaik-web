#!/bin/sh
set -eu
exec java ${JAVA_OPTS:--Xms512m -Xmx2g} \
    -Dcantaloupe.config=/opt/cantaloupe/cantaloupe.properties \
    -jar "/opt/cantaloupe/cantaloupe-${CANTALOUPE_VERSION}.jar"
