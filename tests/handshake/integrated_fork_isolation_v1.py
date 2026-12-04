"""Fork isolation support for Linux ownership research.

Supports controlled Python os.fork calls at quiescent
lifecycle boundaries only.

Concurrent fork and ownership lifecycle operations,
native fork, and duplicated descriptors are unsupported.
"""

import os
import weakref


_owners = weakref.WeakSet()


def register_owner(owner):
    """Track an owner without extending its lifetime."""

    _owners.add(owner)


def unregister_owner(owner):
    """Remove an owner from fork cleanup tracking."""

    _owners.discard(owner)


def _after_in_child():
    """Invalidate inherited owners and close child descriptors.

    Cleanup must never explicitly unlock the parent's flock.
    Failure to isolate inherited ownership is fatal to the child.
    """

    try:
        inherited = tuple(_owners)

        _owners.clear()

        for owner in inherited:
            owner._isolate_after_fork()

    except BaseException:
        os._exit(125)


os.register_at_fork(
    after_in_child=_after_in_child,
)
