# SPDX-License-Identifier: GPL-3.0-only
"""Operation-local reporting for console and graphical sessions."""

from contextlib import contextmanager
from contextvars import ContextVar

_receiver = ContextVar('diagnostic_receiver', default=None)


@contextmanager
def report_to(receiver):
    token = _receiver.set(receiver)
    try:
        yield
    finally:
        _receiver.reset(token)


def report(message, *, wire=False):
    receiver = _receiver.get()
    if receiver is None:
        print(message, flush=True)
    elif not wire:
        receiver(message)
