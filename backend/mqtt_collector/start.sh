#!/bin/bash
set -e

# Start REST API in background
python -u rest_app.py &
REST_PID=$!

# Start MQTT collector in background
python -u mqtt_app.py &
MQTT_PID=$!

# Start UDP Discovery service in background
python -u discovery.py &
DISCOVERY_PID=$!

# Trap termination signals and forward to child processes
trap 'kill -TERM $REST_PID $MQTT_PID $DISCOVERY_PID 2>/dev/null' SIGTERM SIGINT

# Wait for any process to exit. If any fails, exit script so Docker can restart container.
wait -n $REST_PID $MQTT_PID $DISCOVERY_PID
EXIT_CODE=$?

kill -TERM $REST_PID $MQTT_PID $DISCOVERY_PID 2>/dev/null || true
exit $EXIT_CODE
