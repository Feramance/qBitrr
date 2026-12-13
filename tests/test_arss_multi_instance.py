"""Unit tests for multi-qBittorrent delete and recheck routing in arss.py."""

from __future__ import annotations

import re
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pathos
import qbittorrentapi

from qBitrr.arss import (
    Arr,
    PlaceHolderArr,
    TorrentPolicyManager,
)
from qBitrr.arss.arr_shared import (
    _collect_instance_hash_map_hashes,
    _prune_instance_hash_map,
)
from qBitrr.errors import DelayLoopException


def _probe_dedicated_qbit_client_gate(queue: object) -> None:
    """Child target for pathos Process: report Arr dedicated-client gate result."""
    arr = Arr.__new__(Arr)
    queue.put(arr._should_use_dedicated_qbit_client())


class TestPruneInstanceHashMap(unittest.TestCase):
    """Tests for the per-instance hash map pruning helper."""

    def test_prunes_only_specified_hashes(self) -> None:
        mapping = {"vpn": {"a", "b", "c"}, "default": {"d"}}
        _prune_instance_hash_map(mapping, {"a", "d"})
        self.assertEqual(mapping, {"vpn": {"b", "c"}})

    def test_drops_empty_instance_buckets(self) -> None:
        mapping = {"vpn": {"a"}}
        _prune_instance_hash_map(mapping, {"a"})
        self.assertEqual(mapping, {})

    def test_noop_when_hashes_empty(self) -> None:
        mapping = {"vpn": {"a"}}
        _prune_instance_hash_map(mapping, set())
        self.assertEqual(mapping, {"vpn": {"a"}})


class TestCollectInstanceHashMapHashes(unittest.TestCase):
    """Tests for collecting pending hashes across per-instance maps."""

    def test_collects_across_multiple_maps(self) -> None:
        pending = _collect_instance_hash_map_hashes(
            {"vpn": {"a", "b"}},
            {"seedbox": {"c"}},
        )
        self.assertEqual(pending, {"a", "b", "c"})


def _bare_arr() -> Arr:
    """Build an Arr with only the attributes needed for _process_failed / _process_errored."""
    arr = Arr.__new__(Arr)
    arr.logger = MagicMock()
    arr.delete = set()
    arr.delete_by_instance = {}
    arr.remove_from_qbit_by_instance = {}
    arr.remove_from_qbit = set()
    arr.skip_blacklist = set()
    arr.missing_files_post_delete = set()
    arr.downloads_with_bad_error_message_blocklist = set()
    arr.cleaned_torrents = set()
    arr.sent_to_scan_hashes = set()
    arr.needs_cleanup = False
    arr.change_priority = {}
    arr.change_priority_by_instance = defaultdict(dict)
    arr.recheck_by_instance = {}
    arr.pause = set()
    arr.pause_by_instance = defaultdict(set)
    arr.resume = set()
    arr.resume_by_instance = defaultdict(set)
    arr.timed_ignore_cache = MagicMock()
    arr.timed_ignore_cache_2 = MagicMock()
    arr.manager = MagicMock()
    arr.manager.qbit_manager.name_cache = {}
    arr.manager.qbit_manager.cache = {}
    arr.manager.qbit_manager.get_all_instances.return_value = ["default"]
    arr._dedicated_qbit_clients = {}
    arr._log_deletion_summary_line = MagicMock()
    arr._log_deletion_sample_debug = MagicMock()
    arr._process_failed_dispatch_queue_deletes = MagicMock()
    arr._evict_hashes_from_qbit_side_caches = MagicMock()
    return arr


class TestProcessFailedRetention(unittest.TestCase):
    """Ensure failed per-instance deletes are retained for retry."""

    def test_retains_hashes_when_per_instance_delete_fails(self) -> None:
        arr = _bare_arr()
        arr.delete = {"hash1"}
        arr.delete_by_instance = {"vpn": {"hash1"}}
        client = MagicMock()
        client.torrents_delete.side_effect = qbittorrentapi.exceptions.APIError("offline")
        arr.manager.qbit_manager.get_client.return_value = client

        with patch.object(arr, "_qbit_retry", side_effect=lambda fn, **_: fn()):
            arr._process_failed()

        self.assertIn("hash1", arr.delete_by_instance.get("vpn", set()))
        self.assertIn("hash1", arr.delete)

    def test_prunes_hashes_after_successful_per_instance_delete(self) -> None:
        """Verify prunes hashes after successful per instance delete."""
        arr = _bare_arr()
        arr.delete = {"hash1", "hash2"}
        arr.delete_by_instance = {"vpn": {"hash1"}, "default": {"hash2"}}
        vpn_client = MagicMock()
        default_client = MagicMock()
        for client, hash_ in ((vpn_client, "hash1"), (default_client, "hash2")):
            client.torrents_info.return_value = [
                SimpleNamespace(hash=hash_, save_path="/downloads")
            ]
            client.torrents_files.return_value = [SimpleNamespace(name=hash_)]
        arr._deletion_rules_allow = MagicMock(return_value=True)

        def get_client(name: str) -> MagicMock | None:
            return {"vpn": vpn_client, "default": default_client}.get(name)

        arr.manager.qbit_manager.get_client.side_effect = get_client

        with (
            patch.object(arr, "_qbit_retry", side_effect=lambda fn, **_: fn()),
            patch("qBitrr.arss.qbit_side_effects.content_removal_allowed", return_value=True),
        ):
            arr._process_failed()

        self.assertNotIn("hash1", arr.delete_by_instance.get("vpn", set()))
        self.assertNotIn("hash2", arr.delete_by_instance.get("default", set()))
        self.assertNotIn("hash1", arr.delete)
        self.assertNotIn("hash2", arr.delete)
        vpn_client.torrents_delete.assert_called_once()
        default_client.torrents_delete.assert_called_once()
        arr._process_failed_dispatch_queue_deletes.assert_called_once()

    def test_defers_queue_dispatch_until_qbit_delete_succeeds(self) -> None:
        arr = _bare_arr()
        arr.delete = {"hash1"}
        arr.delete_by_instance = {"vpn": {"hash1"}}
        client = MagicMock()
        client.torrents_delete.side_effect = qbittorrentapi.exceptions.APIError("offline")
        arr.manager.qbit_manager.get_client.return_value = client

        with patch.object(arr, "_qbit_retry", side_effect=lambda fn, **_: fn()):
            arr._process_failed()

        arr._process_failed_dispatch_queue_deletes.assert_not_called()
        self.assertIn("hash1", arr.delete_by_instance.get("vpn", set()))

    def test_skips_default_delete_for_pending_per_instance_hashes(self) -> None:
        arr = _bare_arr()
        arr.delete = {"hash1"}
        arr.delete_by_instance = {"vpn": {"hash1"}}
        vpn_client = MagicMock()
        vpn_client.torrents_delete.side_effect = qbittorrentapi.exceptions.APIError("offline")
        arr.manager.qbit_manager.get_client.return_value = vpn_client
        legacy_client = MagicMock()

        with (
            patch.object(arr, "_qbit_retry", side_effect=lambda fn, **_: fn()),
            patch.object(arr, "_get_primary_qbit_client", return_value=legacy_client),
        ):
            arr._process_failed()

        legacy_client.torrents_delete.assert_not_called()
        self.assertIn("hash1", arr.delete)


class TestProcessErroredRouting(unittest.TestCase):
    """Ensure recheck operations target the owning qBittorrent instance."""

    def test_recheck_uses_owning_client(self) -> None:
        arr = _bare_arr()
        arr.recheck_by_instance = {"vpn": {"hash1"}}
        client = MagicMock()
        arr.manager.qbit_manager.get_client.return_value = client

        with patch.object(arr, "_qbit_retry", side_effect=lambda fn, **_: fn()):
            arr._process_errored()

        arr.manager.qbit_manager.get_client.assert_called_once_with("vpn")
        client.torrents_recheck.assert_called_once_with(torrent_hashes=["hash1"])
        self.assertEqual(arr.recheck_by_instance, {})
        arr.timed_ignore_cache.add.assert_called_once_with(("vpn", "hash1"))
        arr.timed_ignore_cache_2.add.assert_called_once_with(("vpn", "hash1"))

    def test_retains_recheck_on_failure(self) -> None:
        arr = _bare_arr()
        arr.recheck_by_instance = {"vpn": {"hash1"}}
        client = MagicMock()
        arr.manager.qbit_manager.get_client.return_value = client

        def fail_retry(fn, **_) -> None:
            fn()

        with patch.object(arr, "_qbit_retry", side_effect=fail_retry):
            client.torrents_recheck.side_effect = qbittorrentapi.exceptions.APIConnectionError(
                "timeout"
            )
            arr._process_errored()

        self.assertEqual(arr.recheck_by_instance, {"vpn": {"hash1"}})


class TestArrPauseResumeRouting(unittest.TestCase):
    """Ensure pause/resume operations target the owning qBittorrent instance."""

    def test_pause_uses_owning_client(self) -> None:
        arr = _bare_arr()
        arr.pause_by_instance = defaultdict(set, {"vpn": {"hash1"}})
        client = MagicMock()
        arr.manager.qbit_manager.get_client.return_value = client

        with patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()):
            arr._process_paused()

        arr.manager.qbit_manager.get_client.assert_called_once_with("vpn")
        client.torrents_pause.assert_called_once_with(torrent_hashes=["hash1"])
        self.assertEqual(dict(arr.pause_by_instance), {})

    def test_retains_pause_on_failure(self) -> None:
        arr = _bare_arr()
        arr.pause_by_instance = defaultdict(set, {"vpn": {"hash1"}})
        client = MagicMock()
        client.torrents_pause.side_effect = qbittorrentapi.exceptions.APIConnectionError("timeout")
        arr.manager.qbit_manager.get_client.return_value = client

        with patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()):
            arr._process_paused()

        self.assertEqual(dict(arr.pause_by_instance), {"vpn": {"hash1"}})

    def test_resume_uses_owning_client(self) -> None:
        arr = _bare_arr()
        arr.resume_by_instance = defaultdict(set, {"vpn": {"hash1"}})
        client = MagicMock()
        arr.manager.qbit_manager.get_client.return_value = client

        with patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()):
            arr._process_resume()

        arr.manager.qbit_manager.get_client.assert_called_once_with("vpn")
        client.torrents_resume.assert_called_once_with(torrent_hashes=["hash1"])
        self.assertEqual(dict(arr.resume_by_instance), {})

    def test_pause_by_instance_stays_defaultdict_after_success(self) -> None:
        arr = _bare_arr()
        arr.pause_by_instance = defaultdict(set, {"vpn": {"hash1"}})
        client = MagicMock()
        arr.manager.qbit_manager.get_client.return_value = client

        with patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()):
            arr._process_paused()

        arr.pause_by_instance["vpn"].add("hash2")
        self.assertEqual(arr.pause_by_instance["vpn"], {"hash2"})

    def test_resume_by_instance_stays_defaultdict_after_success(self) -> None:
        arr = _bare_arr()
        arr.resume_by_instance = defaultdict(set, {"vpn": {"hash1"}})
        client = MagicMock()
        arr.manager.qbit_manager.get_client.return_value = client

        with patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()):
            arr._process_resume()

        arr.resume_by_instance["seedbox"].add("hash2")
        self.assertEqual(arr.resume_by_instance["seedbox"], {"hash2"})


def _bare_placeholder_arr() -> PlaceHolderArr:
    """Build a PlaceHolderArr with only the attributes needed for pause tests."""
    arr = PlaceHolderArr.__new__(PlaceHolderArr)
    arr.logger = MagicMock()
    arr.needs_cleanup = False
    arr.pause = set()
    arr.pause_by_instance = defaultdict(set)
    arr.resume = set()
    arr.resume_by_instance = defaultdict(set)
    arr.import_torrents = []
    arr.timed_ignore_cache = MagicMock()
    arr.timed_ignore_cache_2 = MagicMock()
    arr.manager = MagicMock()
    arr.manager.qbit_manager.get_all_instances.return_value = ["default"]
    arr._dedicated_qbit_clients = {}
    arr.recheck_by_instance = {}
    return arr


def _bare_arr_for_imports() -> Arr:
    """Build an Arr with only the attributes needed for _process_imports."""
    arr = Arr.__new__(Arr)
    arr.logger = MagicMock()
    arr.folder_exclusion_regex = None
    arr.folder_exclusion_regex_re = None
    arr.file_name_exclusion_regex = None
    arr.file_name_exclusion_regex_re = None
    arr.needs_cleanup = False
    arr.delete = set()
    arr.delete_by_instance = {}
    arr.import_torrents = []
    arr.sent_to_scan = set()
    arr.sent_to_scan_hashes = set()
    arr.cleaned_torrents = set()
    arr.timed_ignore_cache = set()
    arr.allowlist_import_warning_cache = set()
    arr.monitored_trackers = set()
    arr.file_extension_allowlist = [r"\.mkv"]
    arr.file_extension_allowlist_re = re.compile(r"\.mkv", re.IGNORECASE)
    arr.auto_delete = False
    arr.type = "radarr"
    arr.import_mode = "Auto"
    arr.client = MagicMock()
    return arr


class TestProcessImportsScanFailure(unittest.TestCase):
    """Ensure failed Arr import scans can be retried on a later loop."""

    def test_missing_import_path_starts_grace_only_for_owning_client(self) -> None:
        arr = _bare_arr_for_imports()
        with tempfile.TemporaryDirectory() as tmpdir:
            torrent = MagicMock(hash="HASH1", name="Movie.2024")
            torrent.content_path = str(Path(tmpdir) / "missing")
            arr.import_torrents = [(torrent, "vpn")]

            arr._process_imports()

        self.assertEqual(arr.timed_ignore_cache, {("vpn", "hash1")})

    def test_does_not_mark_imported_when_scan_fails(self) -> None:
        arr = _bare_arr_for_imports()
        with tempfile.TemporaryDirectory() as tmpdir:
            content_path = Path(tmpdir) / "Movie.2024" / "Movie.2024.mkv"
            content_path.parent.mkdir()
            content_path.touch()
            torrent = MagicMock()
            torrent.hash = "abc123"
            torrent.name = "Movie.2024"
            torrent.content_path = str(content_path)
            arr.cleaned_torrents.add(("default", torrent.hash))
            arr.import_torrents = [(torrent, "default")]

            with patch(
                "qBitrr.arss.torrent_batch.execute_command",
                side_effect=ConnectionError("arr offline"),
            ):
                with patch.object(arr, "add_tags") as add_tags:
                    with patch(
                        "qBitrr.arss.torrent_batch.with_retry",
                        side_effect=lambda fn, **_: fn(),
                    ):
                        arr._process_imports()

            add_tags.assert_not_called()
            self.assertNotIn("abc123", arr.sent_to_scan_hashes)
            self.assertNotIn(content_path.parent, arr.sent_to_scan)
            self.assertEqual(arr.import_torrents, [])

    def test_marks_imported_only_after_successful_scan(self) -> None:
        arr = _bare_arr_for_imports()
        with tempfile.TemporaryDirectory() as tmpdir:
            content_path = Path(tmpdir) / "Movie.2024" / "Movie.2024.mkv"
            content_path.parent.mkdir()
            content_path.touch()
            torrent = MagicMock()
            torrent.hash = "abc123"
            torrent.name = "Movie.2024"
            torrent.content_path = str(content_path)
            arr.cleaned_torrents.add(("vpn", torrent.hash))
            arr.import_torrents = [(torrent, "vpn")]

            with patch("qBitrr.arss.torrent_batch.execute_command") as execute_command:
                with patch.object(arr, "add_tags") as add_tags:
                    with patch(
                        "qBitrr.arss.torrent_batch.with_retry",
                        side_effect=lambda fn, **_: fn(),
                    ):
                        arr._process_imports()
            execute_command.assert_called_once()
            add_tags.assert_called_once_with(torrent, ["qBitrr-imported"], "vpn")
            self.assertIn("abc123", arr.sent_to_scan_hashes)
            self.assertIn(content_path.parent, arr.sent_to_scan)

    def test_blocks_import_when_disallowed_file_remains(self) -> None:
        arr = _bare_arr_for_imports()
        with tempfile.TemporaryDirectory() as tmpdir:
            content_path = Path(tmpdir) / "Movie.2024"
            content_path.mkdir()
            (content_path / "Movie.2024.mkv").touch()
            unwanted = content_path / "setup.exe"
            unwanted.touch()
            torrent = MagicMock(hash="abc123", name="Movie.2024", seeding_time=0)
            torrent.content_path = str(content_path)
            torrent.files = [
                SimpleNamespace(name="Movie.2024.mkv"),
                SimpleNamespace(name="setup.exe"),
            ]
            arr.cleaned_torrents.add(("default", torrent.hash))
            arr.import_torrents = [(torrent, "default")]

            with patch("qBitrr.arss.torrent_batch.execute_command") as execute_command:
                arr._process_imports()

            execute_command.assert_not_called()
            self.assertTrue(unwanted.exists())
            arr.logger.warning.assert_called_once()

    def test_auto_delete_removes_disallowed_file_before_import(self) -> None:
        arr = _bare_arr_for_imports()
        arr.auto_delete = True
        arr.remove_and_maybe_blocklist = lambda _downloads_id, path: path.unlink()
        with tempfile.TemporaryDirectory() as tmpdir:
            content_path = Path(tmpdir) / "Movie.2024"
            content_path.mkdir()
            (content_path / "Movie.2024.mkv").touch()
            unwanted = content_path / "setup.exe"
            unwanted.touch()
            torrent = MagicMock(hash="abc123", name="Movie.2024", seeding_time=0)
            torrent.content_path = str(content_path)
            torrent.files = [
                SimpleNamespace(name="Movie.2024.mkv"),
                SimpleNamespace(name="setup.exe"),
            ]
            arr.cleaned_torrents.add(("default", torrent.hash))
            arr.import_torrents = [(torrent, "default")]

            with (
                patch("qBitrr.arss.torrent_batch.execute_command") as execute_command,
                patch.object(arr, "add_tags"),
                patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()),
            ):
                arr._process_imports()

            execute_command.assert_called_once()
            self.assertFalse(unwanted.exists())

    def test_import_allowlist_ignores_files_from_other_torrents(self) -> None:
        arr = _bare_arr_for_imports()
        arr.auto_delete = True
        arr.remove_and_maybe_blocklist = lambda _downloads_id, path: path.unlink()
        with tempfile.TemporaryDirectory() as tmpdir:
            content_path = Path(tmpdir)
            (content_path / "Movie.2024.mkv").touch()
            unrelated = content_path / "Other.Movie.setup.exe"
            unrelated.touch()
            torrent = MagicMock(hash="abc123", name="Movie.2024", seeding_time=0)
            torrent.content_path = str(content_path)
            torrent.files = [SimpleNamespace(name="Movie.2024.mkv")]
            arr.cleaned_torrents.add(("default", torrent.hash))
            arr.import_torrents = [(torrent, "default")]

            with (
                patch("qBitrr.arss.torrent_batch.execute_command") as execute_command,
                patch.object(arr, "add_tags"),
                patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()),
            ):
                arr._process_imports()

            execute_command.assert_called_once()
            self.assertTrue(unrelated.exists())

    def test_import_allowlist_applies_name_and_folder_exclusions(self) -> None:
        arr = _bare_arr_for_imports()
        arr.folder_exclusion_regex = r"sample"
        arr.folder_exclusion_regex_re = re.compile(arr.folder_exclusion_regex, re.IGNORECASE)
        arr.file_name_exclusion_regex = r"sample"
        arr.file_name_exclusion_regex_re = re.compile(arr.file_name_exclusion_regex, re.IGNORECASE)
        with tempfile.TemporaryDirectory() as tmpdir:
            content_path = Path(tmpdir) / "Movie.2024"
            content_path.mkdir()
            excluded_folder = content_path / "sample"
            excluded_folder.mkdir()
            excluded_file = excluded_folder / "clip.mkv"
            excluded_file.touch()
            torrent = MagicMock(hash="abc123", name="Movie.2024", seeding_time=0)
            torrent.content_path = str(content_path)
            torrent.files = [SimpleNamespace(name="Movie.2024/sample/clip.mkv")]
            arr.cleaned_torrents.add(("default", torrent.hash))
            arr.import_torrents = [(torrent, "default")]

            with patch("qBitrr.arss.torrent_batch.execute_command") as execute_command:
                arr._process_imports()

            execute_command.assert_not_called()
            self.assertTrue(excluded_file.exists())

    def test_does_not_import_until_owning_clients_priority_update_succeeds(self) -> None:
        arr = _bare_arr_for_imports()
        with tempfile.TemporaryDirectory() as tmpdir:
            content_path = Path(tmpdir) / "Movie.2024.mkv"
            content_path.touch()
            torrent = MagicMock(hash="abc123", name="Movie.2024")
            torrent.content_path = str(content_path)
            arr.cleaned_torrents.add(("vpn", torrent.hash))
            arr.import_torrents = [(torrent, "default")]

            with patch("qBitrr.arss.torrent_batch.execute_command") as execute_command:
                arr._process_imports()

            execute_command.assert_not_called()


class TestRunPeriodicCommand(unittest.TestCase):
    """Ensure periodic Arr commands report success/failure without raising."""

    def test_returns_false_on_command_failure(self) -> None:
        arr = Arr.__new__(Arr)
        arr._name = "Sonarr"
        arr.type = "sonarr"
        arr.logger = MagicMock()
        arr.client = MagicMock()
        with patch(
            "qBitrr.arss.arr_base.execute_command",
            side_effect=ValueError("Expected a dictionary response from the 'command' endpoint"),
        ):
            with patch("qBitrr.arss.arr_base.with_retry", side_effect=lambda fn, **_: fn()):
                result = arr._run_periodic_command("RssSync")

        self.assertFalse(result)
        arr.logger.warning.assert_called()

    def test_returns_true_on_success(self) -> None:
        arr = Arr.__new__(Arr)
        arr._name = "Sonarr"
        arr.type = "sonarr"
        arr.logger = MagicMock()
        arr.client = MagicMock()
        with patch("qBitrr.arss.arr_base.execute_command", return_value={"status": "ok"}):
            with patch("qBitrr.arss.arr_base.with_retry", side_effect=lambda fn, **_: fn()):
                result = arr._run_periodic_command("RssSync")

        self.assertTrue(result)


class TestQbitInstanceReachability(unittest.TestCase):
    """Ensure reachability probes use the worker's own qBit client."""

    def test_uses_get_qbit_client_not_manager_is_instance_alive(self) -> None:
        arr = Arr.__new__(Arr)
        arr._name = "Radarr"
        arr.logger = MagicMock()
        arr._dedicated_qbit_clients = {}
        arr.manager = MagicMock()
        client = MagicMock()
        client.app_version.return_value = "v5.0.0"

        with patch.object(arr, "_get_qbit_client", return_value=client) as get_client:
            self.assertTrue(arr._is_qbit_instance_reachable("vpn"))

        get_client.assert_called_once_with("vpn")
        arr.manager.is_instance_alive.assert_not_called()


class TestDedicatedQbitClientGate(unittest.TestCase):
    """Regression for #540: gate must use pathos/multiprocess process identity."""

    def test_false_in_main_process(self) -> None:
        arr = Arr.__new__(Arr)
        self.assertFalse(arr._should_use_dedicated_qbit_client())

    def test_true_inside_pathos_worker(self) -> None:
        queue = pathos.helpers.mp.Queue()
        proc = pathos.helpers.mp.Process(
            target=_probe_dedicated_qbit_client_gate,
            args=(queue,),
        )
        proc.start()
        try:
            result = queue.get(timeout=30)
        finally:
            proc.join(timeout=30)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=5)
        self.assertTrue(result)

    def test_get_qbit_client_uses_shared_session_in_main_process(self) -> None:
        arr = Arr.__new__(Arr)
        arr._name = "Radarr"
        arr.logger = MagicMock()
        arr._dedicated_qbit_clients = {}
        arr.manager = MagicMock()
        shared = MagicMock()
        arr.manager.qbit_manager.get_client.return_value = shared

        client = arr._get_qbit_client("vpn")

        self.assertIs(client, shared)
        arr.manager.qbit_manager.get_client.assert_called_once_with("vpn")
        arr.manager.qbit_manager.create_client_for_instance.assert_not_called()

    def test_get_qbit_client_creates_dedicated_when_gate_true(self) -> None:
        arr = Arr.__new__(Arr)
        arr._name = "Radarr"
        arr.logger = MagicMock()
        arr._dedicated_qbit_clients = {}
        arr.manager = MagicMock()
        dedicated = MagicMock()
        arr.manager.qbit_manager.create_client_for_instance.return_value = dedicated

        with patch.object(arr, "_should_use_dedicated_qbit_client", return_value=True):
            client = arr._get_qbit_client("vpn")

        self.assertIs(client, dedicated)
        arr.manager.qbit_manager.create_client_for_instance.assert_called_once_with("vpn")
        arr.manager.qbit_manager.get_client.assert_not_called()
        self.assertIs(arr._dedicated_qbit_clients["vpn"], dedicated)


class TestLegacyDefaultClientRouting(unittest.TestCase):
    """Ensure legacy pause/delete paths use the primary qBit client helper."""

    def test_legacy_pause_uses_primary_client(self) -> None:
        arr = _bare_arr()
        arr.pause = {"hash1"}
        legacy_client = MagicMock()
        arr.manager.qbit_manager.name_cache = {"hash1": "Example"}

        with (
            patch(
                "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
            ),
            patch("qBitrr.arss.qbit_side_effects.with_retry", side_effect=lambda fn, **_: fn()),
            patch.object(
                arr, "_get_primary_qbit_client_with_instance", return_value=("vpn", legacy_client)
            ),
        ):
            arr._process_paused()

        legacy_client.torrents_pause.assert_called_once_with(torrent_hashes=["hash1"])
        self.assertEqual(arr.pause, set())

    def test_legacy_delete_cannot_guess_primary_client(self) -> None:
        """Verify legacy delete cannot guess primary client."""
        arr = _bare_arr()
        arr.delete = {"hash1"}
        arr.remove_from_qbit = set()
        arr.skip_blacklist = set()
        arr.delete_by_instance = {}
        arr.remove_from_qbit_by_instance = {}
        arr.missing_files_post_delete = set()
        arr.downloads_with_bad_error_message_blocklist = set()
        legacy_client = MagicMock()

        with (
            patch.object(arr, "_qbit_retry", side_effect=lambda fn, **_: fn()),
            patch.object(arr, "_get_primary_qbit_client", return_value=legacy_client),
        ):
            arr._process_failed()

        legacy_client.torrents_delete.assert_not_called()
        self.assertIn("hash1", arr.delete)


class TestWorkerQbitPreflight(unittest.TestCase):
    """Ensure worker loops probe qBit via dedicated clients, not parent sessions."""

    def test_is_any_qbit_instance_reachable_checks_configured_instances(self) -> None:
        arr = Arr.__new__(Arr)
        arr._name = "Radarr"
        arr.logger = MagicMock()
        arr.manager = MagicMock()
        arr.manager.qbit_manager.get_all_instances.return_value = ["vpn", "seedbox"]

        with patch.object(
            arr,
            "_is_qbit_instance_reachable",
            side_effect=lambda name: name == "seedbox",
        ) as reachable:
            self.assertTrue(arr._is_any_qbit_instance_reachable())

        self.assertEqual(reachable.call_count, 2)

    def test_validate_qbit_preflight_uses_worker_reachability(self) -> None:
        arr = TorrentPolicyManager.__new__(TorrentPolicyManager)
        arr.logger = MagicMock()
        arr.manager = MagicMock()

        with (
            patch.object(arr, "_is_any_qbit_instance_reachable", return_value=False),
            patch.object(arr, "_get_primary_qbit_client"),
        ):
            with self.assertRaises(DelayLoopException) as ctx:
                arr._validate_qbit_preflight()

        self.assertEqual(ctx.exception.error_type, "no_downloads")

    def test_sync_free_space_settings_updates_threshold_live(self) -> None:
        arr = TorrentPolicyManager.__new__(TorrentPolicyManager)
        arr.enable_free_space = True
        arr.categories = {"movies"}
        arr.manager = MagicMock()
        arr.manager.arr_categories = {"movies"}
        arr.min_free_space = "1GB"
        arr._min_free_space_bytes = 1024**3
        arr.completed_folder = Path("/tmp/old")
        arr._disk_usage_path = Path("/tmp/old")
        arr._path_for_disk_usage = Path("/tmp/old")
        arr._free_space_folder_is_auto = False

        with (
            patch("qBitrr.arss.torrent_policy.sync_config_from_disk"),
            patch(
                "qBitrr.arss.torrent_policy.get_free_space_guard_settings",
                return_value=("5GB", "/data/downloads"),
            ),
            patch("qBitrr.arss.torrent_policy.get_auto_pause_resume_effective", return_value=True),
            patch("qBitrr.arss.torrent_policy.get_effective_qbit_disabled", return_value=False),
            patch("qBitrr.arss.torrent_policy.parse_size", return_value=5 * 1024**3),
        ):
            arr._sync_free_space_settings_from_config()

        self.assertTrue(arr.enable_free_space)
        self.assertEqual(arr.min_free_space, "5GB")
        self.assertEqual(arr._min_free_space_bytes, 5 * 1024**3)
        self.assertEqual(arr.completed_folder, Path("/data/downloads"))

    def test_sync_free_space_settings_disables_when_minus_one(self) -> None:
        arr = TorrentPolicyManager.__new__(TorrentPolicyManager)
        arr.enable_free_space = True
        arr.min_free_space = "5GB"
        arr._min_free_space_bytes = 5 * 1024**3
        arr.manager = MagicMock()

        with (
            patch("qBitrr.arss.torrent_policy.sync_config_from_disk"),
            patch(
                "qBitrr.arss.torrent_policy.get_free_space_guard_settings",
                return_value=("-1", ""),
            ),
            patch("qBitrr.arss.torrent_policy.get_auto_pause_resume_effective", return_value=True),
            patch("qBitrr.arss.torrent_policy.get_effective_qbit_disabled", return_value=False),
        ):
            arr._sync_free_space_settings_from_config()

        self.assertFalse(arr.enable_free_space)
        self.assertEqual(arr.min_free_space, "-1")
        self.assertEqual(arr._min_free_space_bytes, 0)


class TestFreeSpaceGuard(unittest.TestCase):
    """Cover pause and resume across qBittorrent download state names."""

    def test_keeps_space_paused_downloads_stopped_until_they_fit(self) -> None:
        for state in ("pausedDL", "stoppedDL"):
            with self.subTest(state=state):
                worker = TorrentPolicyManager.__new__(TorrentPolicyManager)
                worker.current_free_space = 10
                worker.pause_by_instance = defaultdict(set)
                worker.resume_by_instance = defaultdict(set)
                torrent = qbittorrentapi.TorrentDictionary(
                    {"hash": "hash1", "state": "stalledDL", "amount_left": 10}, client=MagicMock()
                )
                tag = "qBitrr-free_space_paused"

                with (
                    patch.object(worker, "add_tags") as add_tags,
                    patch.object(worker, "remove_tags") as remove_tags,
                    patch.object(worker, "in_tags", return_value=True) as in_tags,
                ):
                    worker._process_single_torrent(torrent, "vpn")
                    add_tags.assert_called_once_with(torrent, [tag], "vpn")
                    self.assertEqual(worker.pause_by_instance.pop("vpn"), {"hash1"})

                    torrent["state"] = state
                    add_tags.reset_mock()
                    remove_tags.reset_mock()
                    worker._process_single_torrent(torrent, "vpn")
                    remove_tags.assert_called_once_with(torrent, ["qBitrr-allowed_seeding"], "vpn")
                    add_tags.assert_called_once_with(torrent, [tag], "vpn")
                    self.assertFalse(worker.pause_by_instance)
                    self.assertFalse(worker.resume_by_instance)
                    self.assertEqual(worker.current_free_space, 10)

                    worker.current_free_space = 11
                    worker._process_single_torrent(torrent, "vpn")
                    in_tags.assert_called_once_with(torrent, tag, "vpn")
                    self.assertEqual(worker.resume_by_instance["vpn"], {"hash1"})
                    self.assertEqual(worker.current_free_space, 1)


class TestFilePriorityRouting(unittest.TestCase):
    """Ensure file-priority updates target the owning qBittorrent instance."""

    def test_file_priority_uses_owning_client(self) -> None:
        arr = _bare_arr()
        arr.change_priority = {}
        arr.change_priority_by_instance = defaultdict(dict, {"vpn": {"hash1": [1, 2]}})
        arr.manager.qbit_manager.name_cache = {"hash1": "Example"}
        client = MagicMock()

        with (
            patch.object(arr, "_get_qbit_client", return_value=client) as get_client,
            patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()),
        ):
            arr._process_file_priority()

        get_client.assert_called_once_with("vpn")
        client.torrents_file_priority.assert_called_once_with(
            torrent_hash="hash1", file_ids=[1, 2], priority=0
        )
        self.assertEqual(arr.change_priority_by_instance, {})
        self.assertIn(("vpn", "hash1"), arr.cleaned_torrents)

    def test_file_priority_retains_hash_on_failure(self) -> None:
        arr = _bare_arr()
        arr.change_priority = {}
        arr.change_priority_by_instance = defaultdict(dict, {"vpn": {"hash1": [1, 2]}})
        arr.manager.qbit_manager.name_cache = {"hash1": "Example"}
        client = MagicMock()
        client.torrents_file_priority.side_effect = qbittorrentapi.exceptions.APIConnectionError(
            "timeout"
        )

        with (
            patch.object(arr, "_get_qbit_client", return_value=client),
            patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()),
        ):
            arr._process_file_priority()

        self.assertEqual(dict(arr.change_priority_by_instance), {"vpn": {"hash1": [1, 2]}})
        self.assertNotIn(("vpn", "hash1"), arr.cleaned_torrents)

    def test_legacy_file_priority_retains_hash_on_failure(self) -> None:
        arr = _bare_arr()
        arr.change_priority = {"hash1": [1, 2]}
        arr.change_priority_by_instance = defaultdict(dict)
        arr.manager.qbit_manager.name_cache = {"hash1": "Example"}
        legacy_client = MagicMock()
        legacy_client.torrents_file_priority.side_effect = (
            qbittorrentapi.exceptions.APIConnectionError("timeout")
        )

        with (
            patch.object(
                arr, "_get_primary_qbit_client_with_instance", return_value=("vpn", legacy_client)
            ),
            patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()),
        ):
            arr._process_file_priority()

        self.assertEqual(arr.change_priority, {"hash1": [1, 2]})

    def test_file_priority_retains_hash_when_name_missing(self) -> None:
        arr = _bare_arr()
        arr.change_priority = {}
        arr.change_priority_by_instance = defaultdict(dict, {"vpn": {"hash1": [1, 2]}})
        client = MagicMock()

        with patch.object(arr, "_get_qbit_client", return_value=client):
            arr._process_file_priority()

        self.assertEqual(dict(arr.change_priority_by_instance), {"vpn": {"hash1": [1, 2]}})
        client.torrents_file_priority.assert_not_called()
        arr.logger.error.assert_called_once_with("Torrent does not exist? %s", "hash1")

    def test_legacy_file_priority_retains_hash_when_name_missing(self) -> None:
        arr = _bare_arr()
        arr.change_priority = {"hash1": [1, 2]}
        arr.change_priority_by_instance = defaultdict(dict)
        legacy_client = MagicMock()

        with patch.object(
            arr, "_get_primary_qbit_client_with_instance", return_value=("vpn", legacy_client)
        ):
            arr._process_file_priority()

        self.assertEqual(arr.change_priority, {"hash1": [1, 2]})
        legacy_client.torrents_file_priority.assert_not_called()
        arr.logger.error.assert_called_once_with("Torrent does not exist? %s", "hash1")


class TestLegacyResumeRetry(unittest.TestCase):
    """Ensure legacy resume path retries like legacy pause."""

    def test_legacy_resume_uses_with_retry(self) -> None:
        arr = _bare_arr()
        arr.resume = {"hash1"}
        legacy_client = MagicMock()

        with (
            patch(
                "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
            ),
            patch(
                "qBitrr.arss.qbit_side_effects.with_retry", side_effect=lambda fn, **_: fn()
            ) as with_retry_mock,
            patch.object(
                arr, "_get_primary_qbit_client_with_instance", return_value=("vpn", legacy_client)
            ),
        ):
            arr._process_resume()

        with_retry_mock.assert_called()
        legacy_client.torrents_resume.assert_called_once_with(torrent_hashes=["hash1"])
        self.assertEqual(arr.resume, set())
        arr.timed_ignore_cache.add.assert_called_once_with(("vpn", "hash1"))

    def test_legacy_resume_failure_does_not_start_grace_period(self) -> None:
        arr = _bare_arr()
        arr.resume = {"hash1"}
        legacy_client = MagicMock()
        legacy_client.torrents_resume.side_effect = qbittorrentapi.exceptions.APIConnectionError(
            "timeout"
        )

        with (
            patch(
                "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
            ),
            patch("qBitrr.arss.qbit_side_effects.with_retry", side_effect=lambda fn, **_: fn()),
            patch.object(
                arr, "_get_primary_qbit_client_with_instance", return_value=("vpn", legacy_client)
            ),
        ):
            arr._process_resume()

        arr.timed_ignore_cache.add.assert_not_called()


class TestPlaceHolderRecheckRegression(unittest.TestCase):
    """Regression guard for PlaceHolderArr recheck client assignment."""

    def test_process_errored_assigns_client_when_hashes_present(self) -> None:
        arr = _bare_placeholder_arr()
        arr.recheck_by_instance = {"vpn": {"hash1"}}
        arr.manager.qbit_manager.cache = {}
        client = MagicMock()

        with (
            patch.object(arr, "_get_qbit_client", return_value=client) as get_client,
            patch("qBitrr.arss.torrent_batch.with_retry", side_effect=lambda fn, **_: fn()),
        ):
            arr._process_errored()

        get_client.assert_called_once_with("vpn")
        client.torrents_recheck.assert_called_once_with(torrent_hashes=["hash1"])
        self.assertEqual(arr.recheck_by_instance, {})
        arr.timed_ignore_cache.add.assert_called_once_with(("vpn", "hash1"))


class TestPlaceHolderArrPauseRetention(unittest.TestCase):
    """Ensure free-space pause requests survive transient qBit failures."""

    def test_process_with_empty_pause_resume_queues_does_not_raise(self) -> None:
        arr = _bare_placeholder_arr()

        with (
            patch(
                "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
            ),
            patch.object(arr, "_process_errored"),
            patch.object(arr, "_process_file_priority"),
            patch.object(arr, "_process_failed"),
        ):
            arr.process()

    def test_retains_pause_when_client_unavailable(self) -> None:
        arr = _bare_placeholder_arr()
        arr.pause_by_instance = defaultdict(set, {"vpn": {"hash1"}})
        arr.manager.qbit_manager.get_client.return_value = None

        with patch(
            "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
        ):
            arr._process_paused()

        self.assertEqual(dict(arr.pause_by_instance), {"vpn": {"hash1"}})

    def test_retains_resume_when_client_unavailable(self) -> None:
        arr = _bare_placeholder_arr()
        arr.resume_by_instance = defaultdict(set, {"vpn": {"hash1"}})
        arr.manager.qbit_manager.get_client.return_value = None

        with patch(
            "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
        ):
            arr._process_resume()

        self.assertEqual(dict(arr.resume_by_instance), {"vpn": {"hash1"}})

    def test_resume_retry_requires_current_placeholder_category(self) -> None:
        """A failed resume may retry only after the torrent is classified again."""
        arr = _bare_placeholder_arr()
        arr.category = "managed"
        arr._torrent_important_trackers_cache = {}
        arr.manager.qbit_manager.should_delay_torrent_scan = False
        torrent = SimpleNamespace(hash="hash1", category=arr.category)
        other = SimpleNamespace(hash="other", category=arr.category)
        client = MagicMock()
        client.torrents_resume.side_effect = [qbittorrentapi.APIConnectionError(), None]

        def classify(candidate: SimpleNamespace, instance_name: str, **_kwargs: object) -> None:
            if candidate is torrent:
                arr.resume_by_instance[instance_name].add(candidate.hash)

        with (
            patch.multiple(
                arr,
                _sync_loop_settings_from_config=MagicMock(),
                _reset_removal_requests=MagicMock(),
                _get_torrents_from_all_instances=MagicMock(
                    return_value=[("vpn", torrent), ("vpn", other)]
                ),
                _get_qbit_client=MagicMock(return_value=client),
                _process_single_torrent=MagicMock(side_effect=classify),
                process=arr._process_resume,
            ),
            patch.object(
                Arr, "merge_global_tracker_configured_add_tags", return_value=frozenset()
            ),
            patch("qBitrr.arss.placeholder_arr.has_internet", return_value=True),
            patch(
                "qBitrr.arss.qbit_side_effects.get_auto_pause_resume_effective", return_value=True
            ),
            patch("qBitrr.arss.qbit_side_effects.with_retry", side_effect=lambda fn, **_: fn()),
        ):
            arr.process_torrents()
            client.torrents_resume.assert_called_once_with(torrent_hashes=[torrent.hash])
            self.assertEqual(arr.resume_by_instance, {"vpn": {torrent.hash}})

            torrent.category = "moved"
            arr.resume.add(torrent.hash)
            arr.process_torrents()
            client.torrents_resume.assert_called_once()
            self.assertFalse(arr.resume_by_instance)
            self.assertFalse(arr.resume)

            torrent.category = arr.category
            arr.process_torrents()
            self.assertEqual(client.torrents_resume.call_count, 2)


if __name__ == "__main__":
    unittest.main()
