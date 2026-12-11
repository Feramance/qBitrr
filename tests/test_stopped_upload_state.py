"""Regression tests for qBittorrent 5 ``stoppedUP`` handling.

qBittorrent 5 reports finished, stopped torrents as ``stoppedUP`` instead of ``pausedUP``.
qBitrr must treat both the same way: as complete (so files are inspected and the Arr is told to
import) and as uploading (so seeding limits are evaluated and the torrent is not resumed forever).
"""

from __future__ import annotations

import time
import unittest
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import MagicMock

from qbittorrentapi import TorrentStates

from qBitrr.arss.arr_base import ArrBase

FINISHED_STOPPED_STATES = (TorrentStates.PAUSED_UPLOAD, TorrentStates.STOPPED_UPLOAD)


def _finished_torrent(state: TorrentStates) -> SimpleNamespace:
    """Return a finished torrent stub in ``state``."""
    now = time.time()
    return SimpleNamespace(
        name="Show S01E01",
        hash="HASH123",
        added_on=now - 3600,
        completion_on=now - 600,
        last_activity=now - 600,
        state_enum=state,
        tags="",
        category="tv",
        progress=1.0,
        availability=-1,
        amount_left=0,
        eta=8640000,
        content_path="/downloads/Show S01E01",
        super_seeding=False,
        seeding_time=600,
        ratio=0.0,
    )


class TestStoppedUploadIsComplete(unittest.TestCase):
    def test_stopped_upload_counts_as_complete_and_seeding(self) -> None:
        """``stoppedUP`` is classified like ``pausedUP``."""
        for state in FINISHED_STOPPED_STATES:
            with self.subTest(state=state):
                torrent = _finished_torrent(state)
                self.assertTrue(ArrBase.is_complete_state(torrent))
                self.assertTrue(ArrBase.is_queue_seeding_for_sort(torrent))


class TestStoppedUploadSeedingLimits(unittest.TestCase):
    def setUp(self) -> None:
        """Build an Arr whose seeding limits are already met."""
        self.arr = ArrBase.__new__(ArrBase)
        self.arr.logger = MagicMock()
        self.arr.seeding_mode_global_remove_torrent = 3
        self.arr.maximum_eta = -1
        self.arr._touch_stalled_up_since = MagicMock()
        self.arr._get_torrent_limit_meta = MagicMock(
            return_value=({"ratio_limit": 2.0, "seeding_time_limit": 604800}, {})
        )
        self.arr.torrent_limit_check = MagicMock(return_value=True)
        self.arr._hnr_safe_to_remove = MagicMock(return_value=True)
        self.arr.in_tags = MagicMock(return_value=False)
        self.arr.add_tags = MagicMock()
        self.arr.remove_tags = MagicMock()

    def test_stopped_upload_past_limits_is_released_for_removal(self) -> None:
        """A stopped torrent past its limits is not left alone (and so not resumed)."""
        for state in FINISHED_STOPPED_STATES:
            with self.subTest(state=state):
                leave_alone, _, remove_torrent, _, _ = self.arr._should_leave_alone(
                    _finished_torrent(state)
                )
                self.assertFalse(leave_alone)
                self.assertTrue(remove_torrent)


class TestStoppedUploadDispatch(unittest.TestCase):
    def setUp(self) -> None:
        """Set up an Arr pipeline where seeding limits are not yet met (leave_alone=True)."""
        self.arr = ArrBase.__new__(ArrBase)
        self.arr.logger = MagicMock()
        self.arr.cleaned_torrents = set()
        self.arr.re_search_stalled = False
        self.arr.ignore_torrents_younger_than = 60
        self.arr.tracker_delay = {}
        self.arr.custom_format_unmet_search = False
        self.arr.manager = SimpleNamespace(
            qbit_manager=SimpleNamespace(cache={}, name_cache={}),
            policy_manager_owns_tracker_sync_for_category=lambda *a, **k: False,
            resolve_owning_category=lambda *a, **k: None,
        )
        self.arr._process_single_torrent_trackers = MagicMock()
        self.arr._should_leave_alone = MagicMock(return_value=(True, -1, False, None, None))
        self.arr._is_missing_files_torrent = MagicMock(return_value=False)
        self.arr.is_ignored_state = MagicMock(return_value=False)
        self.arr.in_tags = MagicMock(return_value=False)
        self.arr.remove_tags = MagicMock()
        self.arr.add_tags = MagicMock()
        self.arr.special_casing_file_check = set()
        self.arr.timed_ignore_cache = set()
        self.arr.resume_by_instance = defaultdict(set)
        self.arr.maximum_deletable_percentage = 0.99
        self.arr._process_single_torrent_process_files = MagicMock()
        self.arr._process_single_torrent_fully_completed_torrent = MagicMock()

    def test_uninspected_stopped_upload_is_inspected_not_resumed(self) -> None:
        """A finished ``stoppedUP`` torrent goes through file inspection before any resume."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)

        self.arr._process_single_torrent(torrent, "default")

        self.assertNotIn(torrent.hash, self.arr.resume_by_instance["default"])
        self.arr._process_single_torrent_process_files.assert_called_once()

    def test_inspected_stopped_upload_is_resumed_to_keep_seeding(self) -> None:
        """Once inspected, a ``stoppedUP`` torrent under its limits is resumed as before."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        self.arr.cleaned_torrents.add(torrent.hash)

        self.arr._process_single_torrent(torrent, "default")

        self.assertIn(torrent.hash, self.arr.resume_by_instance["default"])
        self.arr._process_single_torrent_process_files.assert_not_called()

    def test_recently_resumed_stopped_upload_is_still_inspected_first(self) -> None:
        """A ``stoppedUP`` torrent in the resume cache is not resumed again before inspection."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        self.arr.timed_ignore_cache.add(torrent.hash)

        self.arr._process_single_torrent(torrent, "default")

        self.assertNotIn(torrent.hash, self.arr.resume_by_instance["default"])
        self.arr._process_single_torrent_process_files.assert_called_once()

    def test_ignored_finished_torrent_is_not_resumed(self) -> None:
        """A finished stopped torrent tagged ``qBitrr-ignored`` is never resumed."""
        for state in FINISHED_STOPPED_STATES:
            with self.subTest(state=state):
                torrent = _finished_torrent(state)
                self.arr.cleaned_torrents = {torrent.hash}
                self.arr.resume_by_instance = defaultdict(set)
                self.arr.in_tags = MagicMock(
                    side_effect=lambda _t, tag, *_a: tag == "qBitrr-ignored"
                )
                self.arr._process_single_torrent_unprocessed = MagicMock()

                self.arr._process_single_torrent(torrent, "default")

                self.assertNotIn(torrent.hash, self.arr.resume_by_instance["default"])


if __name__ == "__main__":
    unittest.main()
