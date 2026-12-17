# SPDX-License-Identifier: GPL-3.0-only
"""Try IPv4 before IPv6 in the Python downloads of the speech setup.

Some networks advertise IPv6 that goes nowhere. curl falls back at once, but
pip and the Hugging Face client wait for every IPv6 address to time out, which
can take longer than the whole setup may. IPv6 stays as the fallback, so an
IPv6-only network still works.

Import it to change this process, or run it in place of `-m pip`.
"""

import socket

_lookup = socket.getaddrinfo


def ipv4_first(*args, **kwargs):
    return sorted(_lookup(*args, **kwargs), key=lambda found: found[0] != socket.AF_INET)


socket.getaddrinfo = ipv4_first

if __name__ == "__main__":
    import runpy

    runpy.run_module("pip", run_name="__main__", alter_sys=True)
