"""Load the place list and station index once at start-up, so the first request is as fast as the rest."""
import logging

log = logging.getLogger(__name__)


def warm_up():
    try:
        from stations.index import get_index

        from .places import _by_name, _index

        _index()
        _by_name()
        n = len(get_index())
        log.info("Warm-up done: %s stations indexed", n)
    except Exception as exc:  # noqa: BLE001 - the app must still start before data is loaded
        log.warning("Warm-up skipped: %s", exc)
