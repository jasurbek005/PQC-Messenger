"""Fork isolation support for Linux ownership research.

Supports controlled Python os.fork calls at quiescent
lifecycle boundaries only.

Concurrent fork and ownership lifecycle operations,
native fork, and duplicated descriptors are unsupported.
"""

import os
import weakref
from threading import RLock


_owners = weakref.WeakSet()
_retained_owners = set()
_registry_mutex = RLock()


def register_owner(owner):
    """Track an owner without extending its lifetime."""

    with _registry_mutex:
        _owners.add(owner)


def retain_owner(owner):
    """Retain an owner before descriptor acquisition."""

    with _registry_mutex:
        _owners.add(owner)
        _retained_owners.add(owner)


def release_retention(owner):
    """Release retention after successful resource cleanup."""

    with _registry_mutex:
        _retained_owners.discard(owner)


def unregister_owner(owner):
    """Remove a successfully closed owner from tracking."""

    with _registry_mutex:
        _retained_owners.discard(owner)
        _owners.discard(owner)


def _after_in_child():
    """Invalidate inherited owners and close child descriptors.

    Cleanup must never explicitly unlock the parent's flock.
    Failure to isolate inherited ownership is fatal to the child.
    """

    global _registry_mutex

    try:
        # Controlled quiescent fork only.
        # Do not acquire an inherited mutex in the child.
        inherited = tuple(
            set(_owners) | _retained_owners
        )

        _owners.clear()
        _retained_owners.clear()
        _registry_mutex = RLock()

        for owner in inherited:
            owner._isolate_after_fork()

    except BaseException:
        os._exit(125)


os.register_at_fork(
    after_in_child=_after_in_child,
)
