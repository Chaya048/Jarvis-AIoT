#!/usr/bin/env python3
"""
UDP Discovery Service for CN466 Cucumber ESP32-S2 IoT System.
Enables ESP32 boards to dynamically discover the server's LAN IPv4 address
without hardcoding IPs or recompiling firmware when switching Wi-Fi networks.
"""

import os
import sys
import time
import json
import socket
import select
import signal
import logging

logging.basicConfig(
    format="%(asctime)s [Discovery] %(levelname)s: %(message)s",
    level=logging.INFO
)
logger = logging.getLogger("discovery")

DISCOVERY_PORT = int(os.environ.get("DISCOVERY_PORT", 5005))
MQTT_PORT = int(os.environ.get("MQTT_PORT", 1883))
REST_PORT = int(os.environ.get("REST_PORT", 5000))
SERVER_IP_OVERRIDE = os.environ.get("HOST_IP") or os.environ.get("SERVER_IP") or ""

running = True


def signal_handler(signum, frame):
    global running
    logger.info("Signal %d received, shutting down discovery service...", signum)
    running = False


def resolve_lan_ip_for(client_ip):
    if SERVER_IP_OVERRIDE:
        return SERVER_IP_OVERRIDE
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((client_ip, 80))
        ip = s.getsockname()[0]
        s.close()
        # Filter out loopback and Docker bridge ranges (172.17.x - 172.31.x)
        if ip and not ip.startswith("127.") and not ip.startswith("172.17.") and not ip.startswith("172.18.") and not ip.startswith("172.19."):
            return ip
    except Exception:
        pass
    return None


def main():
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    except OSError as err:
        logger.warning("Could not set SO_BROADCAST: %s", err)

    server_address = ("0.0.0.0", DISCOVERY_PORT)
    try:
        sock.bind(server_address)
    except OSError as exc:
        logger.error("Failed to bind UDP socket to port %d: %s", DISCOVERY_PORT, exc)
        sys.exit(1)

    logger.info(
        "UDP Discovery service listening on 0.0.0.0:%d (MQTT: %d, REST: %d)",
        DISCOVERY_PORT, MQTT_PORT, REST_PORT
    )
    if SERVER_IP_OVERRIDE:
        logger.info("Static Server IP Override configured: %s", SERVER_IP_OVERRIDE)

    last_broadcast_time = 0.0
    broadcast_interval = 10.0  # seconds

    while running:
        current_time = time.time()

        # Optional periodic heartbeat broadcast
        if current_time - last_broadcast_time >= broadcast_interval:
            last_broadcast_time = current_time
            heartbeat_payload = json.dumps({
                "service": "cn466_server",
                "status": "alive",
                "mqtt_port": MQTT_PORT,
                "rest_port": REST_PORT,
                "server_ip": SERVER_IP_OVERRIDE if SERVER_IP_OVERRIDE else None
            }).encode("utf-8")

            # Try global and subnet broadcasts
            targets = ["255.255.255.255"]
            try:
                hostname = socket.gethostname()
                host_ips = socket.gethostbyname_ex(hostname)[2]
                for h_ip in host_ips:
                    if h_ip.startswith("192.168.") or h_ip.startswith("10."):
                        parts = h_ip.split(".")
                        targets.append(f"{parts[0]}.{parts[1]}.{parts[2]}.255")
            except Exception:
                pass

            for bcast_target in set(targets):
                try:
                    sock.sendto(heartbeat_payload, (bcast_target, DISCOVERY_PORT))
                except Exception:
                    pass

        # Wait for incoming packets with 1 second timeout
        try:
            readable, _, _ = select.select([sock], [], [], 1.0)
        except (select.error, ValueError):
            break

        if not readable:
            continue

        try:
            data, client_addr = sock.recvfrom(2048)
            msg_str = data.decode("utf-8", errors="replace").strip()
            logger.debug("Received packet from %s: %s", client_addr, msg_str)

            # Check if probe is for cn466
            is_probe = False
            client_node = "unknown"
            try:
                parsed = json.loads(msg_str)
                if isinstance(parsed, dict):
                    cmd = parsed.get("cmd", "")
                    if "DISCOVER" in cmd.upper():
                        is_probe = True
                        client_node = str(parsed.get("node", "unknown"))
            except Exception:
                if "DISCOVER" in msg_str.upper() or "CN466" in msg_str.upper():
                    is_probe = True

            if is_probe:
                logger.info(
                    "Discovery probe received from %s (Node: %s). Sending response...",
                    client_addr, client_node
                )
                detected_ip = resolve_lan_ip_for(client_addr[0])
                response = {
                    "service": "cn466_server",
                    "status": "ok",
                    "mqtt_port": MQTT_PORT,
                    "rest_port": REST_PORT
                }
                if detected_ip:
                    response["server_ip"] = detected_ip

                resp_bytes = json.dumps(response).encode("utf-8")
                sock.sendto(resp_bytes, client_addr)
                logger.info("Sent discovery response to %s (explicit server_ip: %s)", client_addr, detected_ip)
        except Exception as exc:
            if running:
                logger.warning("Error processing UDP packet: %s", exc)

    sock.close()
    logger.info("Discovery service stopped.")


if __name__ == "__main__":
    main()
