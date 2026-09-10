#!/bin/sh
# Generate the password file from MQTT_USERS, then start the broker.
#
# The passwd file holds salted hashes and is regenerated on every start from the
# environment, so no credential is ever committed (NFR-8) and `docker compose up`
# on a clean machine still produces a broker that refuses anonymous clients.
#
# MQTT_USERS format:  user1:pass1,user2:pass2,...
set -e

PASSWD=/mosquitto/data/passwd

if [ -z "$MQTT_USERS" ]; then
  echo "mosquitto-entrypoint: MQTT_USERS is empty; refusing to start a broker with no accounts" >&2
  exit 1
fi

rm -f "$PASSWD"
touch "$PASSWD"
chmod 0700 "$PASSWD"

echo "$MQTT_USERS" | tr ',' '\n' | while IFS=: read -r username password; do
  [ -z "$username" ] && continue
  if [ -z "$password" ]; then
    echo "mosquitto-entrypoint: no password for user '$username'" >&2
    exit 1
  fi
  mosquitto_passwd -b "$PASSWD" "$username" "$password"
  echo "mosquitto-entrypoint: account ready for $username"
done

chown mosquitto:mosquitto "$PASSWD" 2>/dev/null || true

exec /docker-entrypoint.sh /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
