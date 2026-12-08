"""Check DNS, the miniapp HTML, MAX SDK and API readiness independently."""

import argparse
import concurrent.futures
import socket
import time
from urllib.parse import urlsplit

import httpx


def check_dns(host: str) -> str:
    addresses = {address[4][0] for address in socket.getaddrinfo(host, 443)}
    return f"{len(addresses)} addresses"


def check_url(url: str, *, marker: bytes | None = None) -> str:
    with httpx.Client(timeout=8, follow_redirects=True) as client:
        response = client.get(url)
        response.raise_for_status()
    if marker and marker not in response.content:
        raise ValueError("unexpected response content")
    return f"HTTP {response.status_code}"


def timed(name, probe, *args, **kwargs):
    start = time.monotonic()
    try:
        detail = probe(*args, **kwargs)
    except Exception as error:
        return False, f"{name}: {type(error).__name__} ({time.monotonic() - start:.2f} s)"
    return True, f"{name}: {detail} ({time.monotonic() - start:.2f} s)"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Application origin, for example https://algo52.ru")
    args = parser.parse_args()
    url = urlsplit(args.origin)
    if url.scheme not in {"https", "http"} or not url.hostname or url.path not in {"", "/"}:
        parser.error("Provide the application origin without a path")
    origin = f"{url.scheme}://{url.netloc}"
    sdk = "https://st.max.ru/js/max-web-app.js"
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        probes = [
            pool.submit(timed, "DNS", check_dns, url.hostname),
            pool.submit(timed, "Miniapp HTML", check_url, origin + "/miniapp", marker=b"accessGate"),
            pool.submit(timed, "MAX SDK", check_url, sdk, marker=b"WebApp"),
            pool.submit(timed, "API", check_url, origin + "/api/v1/ready", marker=b'"database"'),
        ]
    results = [probe.result() for probe in probes]
    for _, message in results:
        print(message)
    raise SystemExit(0 if all(passed for passed, _ in results) else 1)


if __name__ == "__main__":
    main()
