"""Reaching addresses that someone else chose (a link in a page or an email, an address typed by an invited person)
without letting them point Harbour at itself or at other machines on its network."""

import ipaddress
import socket

import httpx

# IPv6 ranges that carry an IPv4 address in their last 32 bits: NAT64, and the old "IPv4-compatible" form.
_CARRIES_V4 = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "::/96")]


class NotPublic(httpx.ConnectError):
    """The address isn't on the public internet, or can't be found."""


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour
        if not inner and any(ip in net for net in _CARRIES_V4):
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner:
            return is_public(str(inner))
        if ip.is_site_local:
            return False
    return ip.is_global and not ip.is_multicast


def addresses(host: str, port: int) -> list[str]:
    """The IP addresses of `host` to connect to. Raises NotPublic unless every one it has is public."""
    try:
        found = [info[4][0] for info in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)]
    except (OSError, UnicodeError) as e:
        raise NotPublic(f"can't find {host}") from e
    if not found or not all(is_public(a) for a in found):
        raise NotPublic(f"{host} is on a private network")
    return list(dict.fromkeys(found))


def resolve(host: str, port: int) -> str:
    """An IP address of `host` to connect to, as `addresses` finds them."""
    return addresses(host, port)[0]


class PublicTransport(httpx.HTTPTransport):
    """Connects only to public addresses. The address checked is the one connected to, so a second DNS lookup can't
    swap in a private one. Use with `trust_env=False`: a proxy would do its own lookup."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        ip = resolve(url.host, url.port or (443 if url.scheme == "https" else 80))
        # The Host header was set from the original address, and TLS still checks the original name.
        return super().handle_request(httpx.Request(
            request.method, url.copy_with(host=ip), headers=request.headers, stream=request.stream,
            extensions={**request.extensions, "sni_hostname": url.host}))
