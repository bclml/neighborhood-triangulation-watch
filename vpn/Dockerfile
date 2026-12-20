# WireGuard sidecar for the tracker (compose profile "vpn").
#
# It shares the tracker container's network namespace
# (network_mode: service:tracker), so the wg0 interface it creates is the
# tracker's own interface: requests arriving over the tunnel reach the API
# with the node's tunnel address as their source.
#
# The tracker writes /data/wireguard/wg0.conf; this container only applies
# it. That keeps NET_ADMIN out of the main server container.
FROM alpine:3.20
RUN apk add --no-cache wireguard-tools iproute2 bash
COPY run.sh /run.sh
RUN chmod +x /run.sh
CMD ["/run.sh"]
