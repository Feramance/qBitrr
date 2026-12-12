"""Regression tests for inspection and resume of finished paused torrents."""

from __future__ import annotations

import re
import time
import unittest
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from qbittorrentapi import APIConnectionError, TorrentStates

from qBitrr.arss.arr_base import ArrBase
from qBitrr.arss.arr_shared import _TrackerDataUnavailable
from qBitrr.arss.torrent_limits import HnRStatus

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
        files=[SimpleNamespace(name="Show S01E01.mkv", id=0, priority=1)],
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
        self.arr.tracker_delay = set()
        self.arr._torrent_important_trackers_cache = {}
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
        self.arr.resume = set()
        self.arr.maximum_deletable_percentage = 0.99
        self.arr.change_priority = {}
        self.arr.change_priority_by_instance = defaultdict(dict)
        self.arr.folder_exclusion_regex = False
        self.arr.file_name_exclusion_regex = False
        self.arr.file_extension_allowlist = True
        self.arr.file_extension_allowlist_re = re.compile(r"\.mkv$")
        self.arr._process_single_torrent_fully_completed_torrent = MagicMock()

    def _use_real_seeding_limits(self) -> None:
        """Enable ratio-based removal and leave client-facing side effects mocked."""
        del self.arr._should_leave_alone
        self.arr.seeding_mode_global_remove_torrent = 1
        self.arr.maximum_eta = -1
        self.arr._touch_stalled_up_since = MagicMock()
        self.arr._stalled_upload_idle_exceeds_limit = MagicMock(return_value=False)
        self.arr._mark_for_deletion = MagicMock()

    def test_uninspected_stopped_upload_is_inspected_not_resumed(self) -> None:
        """A finished ``stoppedUP`` torrent goes through file inspection before any resume."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)

        self.arr._process_single_torrent(torrent, "default")

        self.assertNotIn(torrent.hash, self.arr.resume_by_instance["default"])
        self.assertIn(("default", torrent.hash.lower()), self.arr.cleaned_torrents)

    def test_inspected_stopped_upload_is_resumed_to_keep_seeding(self) -> None:
        """Once inspected, a ``stoppedUP`` torrent under its limits is resumed as before."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        self.arr.cleaned_torrents.add(("default", torrent.hash.lower()))

        with patch.object(self.arr, "_process_single_torrent_process_files") as inspect_files:
            self.arr._process_single_torrent(torrent, "default")
            self.assertIn(torrent.hash, self.arr.resume_by_instance["default"])
            inspect_files.assert_not_called()

    def test_recently_resumed_stopped_upload_is_still_inspected_first(self) -> None:
        """A ``stoppedUP`` torrent in the resume cache is not resumed again before inspection."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        self.arr.timed_ignore_cache.add(("default", torrent.hash.lower()))

        self.arr._process_single_torrent(torrent, "default")

        self.assertNotIn(torrent.hash, self.arr.resume_by_instance["default"])
        self.assertIn(("default", torrent.hash.lower()), self.arr.cleaned_torrents)

    def test_ignored_finished_torrent_skips_inspection_and_pending_actions(self) -> None:
        """Ignore automatic file changes and resume for fresh and already inspected copies."""
        self.arr.in_tags = MagicMock(side_effect=lambda _t, tag, *_a: tag == "qBitrr-ignored")
        for state in (*FINISHED_STOPPED_STATES, TorrentStates.UPLOADING):
            with self.subTest(state=state):
                torrent = _finished_torrent(state)
                torrent.files.append(SimpleNamespace(name="bonus.zip", id=1, priority=1))
                self.arr.cleaned_torrents.clear()
                self.arr._process_single_torrent(torrent, "default")
                self.assertFalse(self.arr.change_priority_by_instance.get("default"))
                self.assertFalse(self.arr.cleaned_torrents)

                self.arr.cleaned_torrents.add(("default", torrent.hash.lower()))
                self.arr.change_priority_by_instance["default"][torrent.hash] = [1]
                self.arr.resume_by_instance["default"].add(torrent.hash)
                self.arr._process_single_torrent(torrent, "default")
                self.assertFalse(self.arr.change_priority_by_instance["default"])
                self.assertNotIn(torrent.hash, self.arr.resume_by_instance["default"])
        self.arr._process_single_torrent_fully_completed_torrent.assert_not_called()

    def test_same_hash_on_two_clients_waits_for_each_priority_update(self) -> None:
        """A successful inspection on one client cannot unlock another client's resume."""
        first = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        second = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        second.hash = second.hash.lower()
        second.files.append(SimpleNamespace(name="bonus.zip", id=1, priority=1))

        self.arr._process_single_torrent(first, "one")
        self.arr._process_single_torrent(second, "two")
        self.assertIn(("one", first.hash.lower()), self.arr.cleaned_torrents)
        self.assertNotIn(second.hash, self.arr.resume_by_instance["two"])

        with (
            patch.object(self.arr, "_get_qbit_client", return_value=MagicMock()),
            patch.object(
                self.arr, "_apply_file_priority_update", side_effect=[APIConnectionError(), None]
            ) as update,
        ):
            self.arr._process_file_priority()
            self.arr._process_single_torrent(second, "two")
            self.assertNotIn(second.hash, self.arr.resume_by_instance["two"])
            self.assertEqual(self.arr.change_priority_by_instance["two"], {second.hash: [1]})

            self.arr._process_file_priority()
            self.arr._process_single_torrent(second, "two")
            self.assertIn(second.hash, self.arr.resume_by_instance["two"])
            self.assertEqual(update.call_count, 2)

    def test_free_space_tag_cancels_pending_resume(self) -> None:
        """A previously queued retry must respect the current free-space pause."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        self.arr.cleaned_torrents.add(("vpn", torrent.hash.lower()))
        self.arr.resume_by_instance["vpn"].add(torrent.hash)
        self.arr.timed_ignore_cache.add(("vpn", torrent.hash.lower()))
        self.arr.in_tags = MagicMock(
            side_effect=lambda _t, tag, *_a: tag == "qBitrr-free_space_paused"
        )

        self.arr._process_single_torrent(torrent, "vpn")

        self.assertNotIn(torrent.hash, self.arr.resume_by_instance["vpn"])

    def test_resume_obeys_auto_pause_resume_setting(self) -> None:
        """The batch skips writing resume when AutoPauseResume is disabled."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        self.arr.cleaned_torrents.add(("vpn", torrent.hash.lower()))
        self.arr._process_single_torrent(torrent, "vpn")
        with (
            patch.object(self.arr, "_get_qbit_client") as get_client,
            patch(
                "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=False
            ),
        ):
            self.arr._process_resume()
        get_client.assert_not_called()

    def test_stopped_download_is_not_removed_for_a_high_eta(self) -> None:
        """A stopped download's ETA must not trigger slow-download removal."""
        torrent = _finished_torrent(TorrentStates.STOPPED_DOWNLOAD)
        torrent.progress = 0.995
        torrent.amount_left = 100
        torrent.availability = 1.0
        self.arr.cleaned_torrents.add(("vpn", torrent.hash.lower()))
        self.arr._should_leave_alone.return_value = (False, 60, False, None, None)
        self.arr.do_not_remove_slow = False

        with patch.object(self.arr, "_process_single_torrent_delete_slow") as delete_slow:
            self.arr._process_single_torrent(torrent, "vpn")

        delete_slow.assert_not_called()

    def test_hnr_outcome_controls_resume_at_the_removal_limit(self) -> None:
        """Use actual seeding and HnR evaluation for both qBittorrent states."""
        self._use_real_seeding_limits()
        self.arr._get_torrent_limit_meta = MagicMock(return_value=({"ratio_limit": 1.0}, {}))
        self.arr._removal_arr_section = MagicMock(return_value=None)
        self.arr.monitored_trackers = []
        seeding = {
            "default_seeding": {"HitAndRunMode": "and", "MinSeedRatio": 2.0},
            "category_overrides": {},
            "trackers": [],
        }
        client = MagicMock()
        client.torrents_properties.return_value = {"is_private": True}
        tracker = SimpleNamespace(url="https://tracker.example/announce", status=2, msg="")
        with (
            patch.object(self.arr, "_get_qbit_client", return_value=client) as get_client,
            patch("qBitrr.qbit_seeding_config.load_qbit_seeding_config", return_value=seeding),
        ):
            for state in FINISHED_STOPPED_STATES:
                for ratio, tracker_status, resume, remove in (
                    (0.5, 2, True, False),
                    (1.0, 2, True, False),
                    (1.0, 0, False, False),
                    (2.0, 2, False, True),
                ):
                    with self.subTest(state=state, ratio=ratio, tracker_status=tracker_status):
                        torrent = _finished_torrent(state)
                        torrent.ratio = ratio
                        tracker.status = tracker_status
                        client.torrents_info.return_value = [torrent]
                        client.torrents_trackers.return_value = [tracker]
                        self.arr.cleaned_torrents.clear()
                        self.arr._mark_for_deletion.reset_mock()
                        self.arr.timed_ignore_cache.add(("vpn", torrent.hash.lower()))
                        self.arr.resume_by_instance["vpn"].add(torrent.hash)

                        self.arr._process_single_torrent(torrent, "vpn")
                        self.assertNotIn(torrent.hash, self.arr.resume_by_instance["vpn"])
                        self.assertEqual(
                            ("vpn", torrent.hash.lower()) in self.arr.cleaned_torrents, not remove
                        )
                        self.arr._process_single_torrent(torrent, "vpn")
                        self.assertEqual(
                            torrent.hash in self.arr.resume_by_instance["vpn"], resume
                        )
                        self.assertEqual(self.arr._mark_for_deletion.called, remove)
            get_client.assert_called_with("vpn")

    def test_tracker_limits_and_cache_are_isolated_by_client(self) -> None:
        """Scan order and tracker edits must not change another client's decision."""
        self._use_real_seeding_limits()
        first_url = "https://first.example/announce"
        second_url = "https://second.example/announce"
        self.arr._host_to_config_uri = {
            "first.example": first_url,
            "second.example": second_url,
        }
        self.arr._add_trackers_if_missing = set()
        self.arr.monitored_trackers = [
            {"URI": first_url, "MaxUploadRatio": 2.0},
            {"URI": second_url, "MaxUploadRatio": 1.0},
        ]
        self.arr._hnr_status = MagicMock(return_value=HnRStatus.CLEARED)
        first = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        second = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        first.trackers = [SimpleNamespace(url=first_url)]
        second.trackers = [SimpleNamespace(url=second_url)]
        second.hash = second.hash.lower()
        first.ratio = second.ratio = 1.0
        copies = [("one", first), ("two", second)]
        self.arr.cleaned_torrents = {(instance, t.hash.lower()) for instance, t in copies}
        for order in (copies, list(reversed(copies))):
            with self.subTest(order=[instance for instance, _ in order]):
                self.arr._torrent_important_trackers_cache.clear()
                self.arr.resume_by_instance.clear()
                self.arr._mark_for_deletion.reset_mock()
                for instance, torrent in order:
                    self.arr._process_single_torrent(torrent, instance)

                self.assertEqual(self.arr.resume_by_instance, {"one": {first.hash}})
                self.arr._mark_for_deletion.assert_called_once()
                self.assertEqual(
                    self.arr._mark_for_deletion.call_args.kwargs["instance_name"], "two"
                )

        del self.arr._process_single_torrent_trackers
        self.arr.remove_dead_trackers = False
        self.arr._remove_tracker_hosts = {"first.example"}
        self.arr._hnr_allows_delete = MagicMock(return_value=True)
        self.arr.seeding_mode_global_download_limit = self.arr.seeding_mode_global_upload_limit = 0
        first.remove_trackers = MagicMock(side_effect=lambda _urls: first.trackers.clear())
        self.arr._process_single_torrent_trackers(first, "one", frozenset())
        self.arr._process_single_torrent_trackers(second, "two", frozenset())
        first.remove_trackers.assert_called_once_with({first_url})
        self.assertNotIn(("one", first.hash.lower()), self.arr._torrent_important_trackers_cache)
        self.assertEqual(
            self.arr._torrent_important_trackers_cache[("two", second.hash)], (set(), {second_url})
        )
        self.assertEqual(
            self.arr.tracker_delay, {("one", first.hash.lower()), ("two", second.hash)}
        )
        self.assertEqual(self.arr._get_torrent_important_trackers(first), (set(), set()))
        self.assertEqual(len(self.arr._torrent_important_trackers_cache), 1)

    def test_unavailable_limits_hold_resume_until_lookup_recovers(self) -> None:
        """Both paused states can be inspected during a tracker lookup failure."""
        self._use_real_seeding_limits()
        for state in FINISHED_STOPPED_STATES:
            for mode in (1, -1):
                with self.subTest(state=state, remove_mode=mode):
                    self.arr.cleaned_torrents.clear()
                    self.arr.resume_by_instance.clear()
                    self.arr.seeding_mode_global_remove_torrent = mode
                    self.arr._get_torrent_limit_meta = MagicMock(
                        side_effect=[
                            _TrackerDataUnavailable("tracker API unavailable"),
                            _TrackerDataUnavailable("tracker API unavailable"),
                            ({"ratio_limit": 2.0}, {}),
                        ]
                    )
                    torrent = _finished_torrent(state)
                    torrent.ratio = 1.0

                    self.arr._process_single_torrent(torrent, "vpn")
                    self.assertIn(("vpn", torrent.hash.lower()), self.arr.cleaned_torrents)
                    self.arr._process_single_torrent(torrent, "vpn")
                    self.assertEqual(
                        torrent.hash in self.arr.resume_by_instance["vpn"], mode == -1
                    )
                    self.arr._process_single_torrent(torrent, "vpn")
                    self.assertIn(torrent.hash, self.arr.resume_by_instance["vpn"])
        self.arr._mark_for_deletion.assert_not_called()

    def test_custom_format_veto_can_allow_resume_after_inspection(self) -> None:
        """A custom-format candidate uses one HnR decision even at the ratio limit."""
        self.arr.custom_format_unmet_search = True
        self.arr.custom_format_unmet_check = MagicMock(return_value=True)
        self.arr._should_leave_alone.return_value = (False, -1, True, {"ratio_limit": 1.0}, {})
        self.arr._mark_for_deletion = MagicMock()
        for state in FINISHED_STOPPED_STATES:
            for status in HnRStatus:
                with self.subTest(state=state, hnr=status):
                    self.arr.cleaned_torrents.clear()
                    self.arr.resume_by_instance.clear()
                    self.arr._mark_for_deletion.reset_mock()
                    self.arr._hnr_status = MagicMock(return_value=status)
                    torrent = _finished_torrent(state)
                    torrent.ratio = 1.0

                    self.arr._process_single_torrent(torrent, "vpn")
                    self.arr._hnr_status.assert_called_once_with(
                        torrent, "CF unmet deletion", instance_name="vpn"
                    )
                    self.assertNotIn(torrent.hash, self.arr.resume_by_instance["vpn"])
                    if status is HnRStatus.CLEARED:
                        self.arr._mark_for_deletion.assert_called_once_with(
                            torrent, "CF unmet deletion", instance_name="vpn"
                        )
                        self.assertFalse(self.arr.cleaned_torrents)
                    else:
                        self.assertIn(("vpn", torrent.hash.lower()), self.arr.cleaned_torrents)
                        self.arr._process_single_torrent(torrent, "vpn")
                        self.assertEqual(
                            torrent.hash in self.arr.resume_by_instance["vpn"],
                            status is HnRStatus.UNMET,
                        )
                        self.arr._mark_for_deletion.assert_not_called()

    def test_resume_retry_requires_eligibility_in_the_current_arr_poll(self) -> None:
        """A missed listing cannot replay a failed resume while another client is scanned."""
        torrent = _finished_torrent(TorrentStates.STOPPED_UPLOAD)
        self._check_resume_retry(torrent, miss_next_poll=True)

    def test_failed_paused_download_resume_retries_on_next_poll(self) -> None:
        """A failed resume must leave the download eligible for the next poll."""
        torrent = _finished_torrent(TorrentStates.PAUSED_DOWNLOAD)
        torrent.progress = 0.5
        torrent.amount_left = 100
        self._check_resume_retry(torrent, miss_next_poll=False)

    def test_successful_resume_on_another_client_does_not_block_retry(self) -> None:
        """A successful resume applies grace only to the client that accepted it."""
        torrent = _finished_torrent(TorrentStates.PAUSED_DOWNLOAD)
        torrent.progress = 0.5
        torrent.amount_left = 100
        peer = SimpleNamespace(**vars(torrent))
        self._check_resume_retry(torrent, miss_next_poll=False, peer=peer)

    def _check_resume_retry(
        self,
        torrent: SimpleNamespace,
        *,
        miss_next_poll: bool,
        peer: SimpleNamespace | None = None,
    ) -> None:
        other = _finished_torrent(TorrentStates.PAUSED_UPLOAD)
        other.hash = "other"
        other.tags = "qBitrr-ignored"
        if peer is not None:
            other = peer
        full_poll = [("other", other), ("vpn", torrent)]
        polls = [full_poll, [("other", other)], full_poll] if miss_next_poll else [full_poll] * 2
        self.arr.in_tags = MagicMock(side_effect=lambda t, tag, _instance: tag in t.tags)
        self.arr.cleaned_torrents.add(("vpn", torrent.hash.lower()))
        self.arr.cleaned_torrents.add(("other", other.hash.lower()))
        client = MagicMock()
        other_client = MagicMock()
        clients = {"vpn": client, "other": other_client}
        client.torrents_resume.side_effect = [APIConnectionError(), None]
        self.arr.manager.qbit_manager.should_delay_torrent_scan = False
        with (
            patch.multiple(
                self.arr,
                _sync_loop_settings_from_config=MagicMock(),
                _reset_removal_requests=MagicMock(),
                _ensure_database_error_tracking=MagicMock(),
                _reset_database_error_tracking=MagicMock(),
                _get_primary_qbit_client=MagicMock(return_value=client),
                _get_qbit_client=MagicMock(side_effect=clients.__getitem__),
                api_calls=MagicMock(),
                refresh_download_queue=MagicMock(),
                process=self.arr._process_resume,
            ),
            patch.object(self.arr, "_get_torrents_from_all_instances", side_effect=polls),
            patch.object(
                ArrBase, "merge_global_tracker_configured_add_tags", return_value=frozenset()
            ),
            patch("qBitrr.arss.arr_base.has_internet", return_value=True),
            patch(
                "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
            ),
            patch("qBitrr.arss.qbit_side_effects.with_retry", side_effect=lambda fn, **_: fn()),
        ):
            self.arr.process_torrents()
            client.torrents_resume.assert_called_once_with(torrent_hashes=[torrent.hash])
            self.assertIn(torrent.hash, self.arr.resume_by_instance["vpn"])
            self.assertNotIn(("vpn", torrent.hash.lower()), self.arr.timed_ignore_cache)
            if miss_next_poll:
                self.arr.process_torrents()
                self.assertEqual(client.torrents_resume.call_count, 1)
                self.assertFalse(self.arr.resume_by_instance)
            self.arr.process_torrents()
            self.assertEqual(client.torrents_resume.call_count, 2)
            self.assertIn(("vpn", torrent.hash.lower()), self.arr.timed_ignore_cache)
            if peer is not None:
                other_client.torrents_resume.assert_called_once_with(torrent_hashes=[peer.hash])
                self.assertIn(("other", peer.hash.lower()), self.arr.timed_ignore_cache)


if __name__ == "__main__":
    unittest.main()
