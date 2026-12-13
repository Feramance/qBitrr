from __future__ import annotations

import contextlib
import pathlib
import sys
from collections import defaultdict
from typing import TYPE_CHECKING

import qbittorrentapi

from qBitrr.arss.arr_base import ArrBase
from qBitrr.arss.arr_shared import (
    _QBIT_READ_RETRY_EXCEPTIONS,
    _QBIT_TORRENT_DELETE_EXCEPTIONS,
    CONFIG,
    TAGLESS,
    DelayLoopException,
    ExpiringSet,
    NoConnectionrException,
    TorrentLibrary,
    build_tracker_index,
    get_completed_download_folder_effective,
    get_ignore_torrents_younger_than_effective,
    get_loop_sleep_timer_effective,
    get_no_internet_sleep_timer_effective,
    has_internet,
    load_qbit_seeding_config,
    normalize_category,
    sync_config_from_disk,
    with_retry,
)

if TYPE_CHECKING:
    from qBitrr.arss.manager import ArrManager


class PlaceHolderArr(ArrBase):
    stall_minimum_download_speed = None

    def __init__(self, name: str, manager: ArrManager):
        self.type = "placeholder"
        # Subcategory paths: titlecase each segment for logs/UI; use spaced slashes
        # so ``seed/tleech`` reads as ``Seed / Tleech``.
        display = normalize_category(name) or name
        self._name = " / ".join(s.title() for s in display.split("/")) if display else name
        self.category = normalize_category(name) or name
        self.manager = manager
        self.queue = []
        self.cache = {}
        self.requeue_cache = {}
        self.sent_to_scan = set()
        self.sent_to_scan_hashes = set()
        self.files_probed = set()
        self.files_to_cleanup = set()
        self.import_torrents = []
        self.change_priority = {}
        self.change_priority_by_instance: dict[str, dict[str, list]] = defaultdict(dict)
        self._init_qbit_action_buckets(include_recheck=True, include_delete=True)
        self.expiring_bool = ExpiringSet(max_age_seconds=10)
        self.ignore_torrents_younger_than = get_ignore_torrents_younger_than_effective()
        self.timed_ignore_cache = ExpiringSet(max_age_seconds=self.ignore_torrents_younger_than)
        self.timed_ignore_cache_2 = ExpiringSet(
            max_age_seconds=self.ignore_torrents_younger_than * 2
        )
        self.timed_skip = ExpiringSet(max_age_seconds=self.ignore_torrents_younger_than)
        self.tracker_delay = ExpiringSet(max_age_seconds=600)
        self.special_casing_file_check = ExpiringSet(max_age_seconds=10)
        self.cleaned_torrents: set[tuple[str, str]] = set()
        self.missing_files_post_delete = set()
        self.downloads_with_bad_error_message_blocklist = set()
        self.needs_cleanup = False
        self._warned_no_seeding_limits = False
        self._torrent_important_trackers_cache: dict[
            tuple[str, str], tuple[set[str], set[str]]
        ] = {}
        self._dedicated_qbit_clients: dict[str, qbittorrentapi.Client] = {}
        self.custom_format_unmet_search = False
        self.do_not_remove_slow = False
        self.maximum_eta = CONFIG.get_duration("Settings.Torrent.MaximumETA", fallback=86400)
        self.maximum_deletable_percentage = CONFIG.get(
            "Settings.Torrent.MaximumDeletablePercentage", fallback=0.95
        )
        self.folder_exclusion_regex = None
        self.file_name_exclusion_regex = None
        self.file_extension_allowlist = None
        self.folder_exclusion_regex_re = None
        self.file_name_exclusion_regex_re = None
        self.file_extension_allowlist_re = None
        self.re_search_stalled = False
        self.monitored_trackers = []
        self._host_to_config_uri = {}
        self._add_trackers_if_missing = set()
        self._remove_trackers_if_exists = set()
        self._monitored_tracker_urls = set()
        self.remove_dead_trackers = False
        self._remove_tracker_hosts = set()
        self._normalized_bad_tracker_msgs = set()
        self.seeding_mode_global_remove_torrent = -1
        self.seeding_mode_global_max_upload_ratio = -1
        self.seeding_mode_global_max_seeding_time = -1
        self.seeding_mode_global_download_limit = -1
        self.seeding_mode_global_upload_limit = -1
        self.seeding_mode_global_bad_tracker_msg = []
        self.completed_folder = pathlib.Path(get_completed_download_folder_effective()).joinpath(
            self.category
        )
        self._configure_worker_logging(self._name)
        self.manager.completed_folders.add(self.completed_folder)
        self.manager.category_allowlist.add(self.category)
        self.stalled_delay = -1
        # The qBit default is -1: stalled cleanup disabled with infinite grace.
        self.allowed_stalled = True
        if self.category in self.manager.qbit_managed_categories:
            self._apply_qbit_seeding_config()
        self.search_missing = False
        self.session = None
        self.search_setup_completed = False
        self.last_search_description: str | None = None
        self.last_search_timestamp: str | None = None
        self.queue_active_count: int = 0
        self.category_torrent_count: int = 0
        self.free_space_tagged_count: int = 0
        if TAGLESS:
            self.register_search_mode()
        else:
            self.torrents = None
            self.db = None
            self.search_setup_completed = True
        self.logger.hnotice("Starting %s monitor", self._name)

    def _get_models(
        self,
    ) -> tuple[
        None,
        None,
        None,
        None,
        type[TorrentLibrary] | None,
    ]:
        """PlaceHolderArr has no file/queue models; only TorrentLibrary when TAGLESS."""
        return None, None, None, None, (TorrentLibrary if TAGLESS else None)

    def custom_format_unmet_check(self, torrent: qbittorrentapi.TorrentDictionary) -> bool:
        """PlaceHolderArr does not use Arr queue; never trigger custom-format branch."""
        return False

    def _apply_qbit_seeding_config(self) -> None:
        """Load qBit CategorySeeding/Trackers for this category's owning qBit section."""
        section = self.manager.qbit_managed_category_sections.get(self.category, "qBit")
        seeding = load_qbit_seeding_config(section, include_ignore_younger=False)
        effective = dict(seeding["default_seeding"])
        if self.category in seeding["category_overrides"]:
            effective.update(seeding["category_overrides"][self.category])
        self.seeding_mode_global_remove_torrent = effective.get("RemoveTorrent", -1)
        self.seeding_mode_global_max_upload_ratio = effective.get("MaxUploadRatio", -1)
        self.seeding_mode_global_max_seeding_time = effective.get("MaxSeedingTime", -1)
        self.seeding_mode_global_download_limit = effective.get("DownloadRateLimitPerTorrent", -1)
        self.seeding_mode_global_upload_limit = effective.get("UploadRateLimitPerTorrent", -1)
        self.stalled_delay = seeding["stalled_delay"]
        # -1 disables stalled cleanup (infinite grace); 0 means immediate cleanup.
        self.allowed_stalled = self.stalled_delay != 0
        self.monitored_trackers = seeding["trackers"]
        self._install_tracker_index(
            build_tracker_index(
                self.monitored_trackers,
                bad_tracker_messages=self.seeding_mode_global_bad_tracker_msg,
            )
        )
        self.logger.debug(
            "Applied qBit seeding config from section '%s' for category '%s': "
            "RemoveTorrent=%s, StalledDelay=%s",
            section,
            self.category,
            self.seeding_mode_global_remove_torrent,
            self.stalled_delay,
        )

    def _process_failed(self) -> None:
        """Delete torrents from the correct qBit instance and log any delete failures."""
        self._process_failed_deletes(
            use_qbit_retry=False,
            warn_if_missing=True,
            cross_arr=True,
        )

    def _process_errored(self):
        # Recheck all torrents marked for rechecking on their owning qBit instance.
        if not self.recheck_by_instance:
            return
        qbit_manager = self.manager.qbit_manager
        still_pending: dict[str, set[str]] = {}
        for instance_name, hashes in self.recheck_by_instance.items():
            if not hashes:
                continue
            client = self._get_qbit_client(instance_name)
            if client is None:
                self.logger.warning(
                    "Cannot recheck %d torrent(s) on qBit instance '%s': no client",
                    len(hashes),
                    instance_name,
                )
                still_pending[instance_name] = set(hashes)
                continue
            temp = defaultdict(list)
            updated_recheck = list(hashes)
            for h in updated_recheck:
                if c := qbit_manager.cache.get(h):
                    temp[c].append(h)
            try:
                with_retry(
                    lambda c=client, h=updated_recheck: c.torrents_recheck(torrent_hashes=h),
                    retries=3,
                    backoff=0.5,
                    max_backoff=3,
                    exceptions=_QBIT_TORRENT_DELETE_EXCEPTIONS,
                )
            except _QBIT_TORRENT_DELETE_EXCEPTIONS as e:
                self.logger.error(
                    "Failed to recheck %d torrent(s) on qBit instance '%s': %s",
                    len(updated_recheck),
                    instance_name,
                    e,
                )
                still_pending[instance_name] = set(hashes)
                continue
            for category, torrent_hashes in temp.items():
                with contextlib.suppress(Exception):
                    with_retry(
                        lambda c=client, cat=category, hs=torrent_hashes: c.torrents_set_category(
                            torrent_hashes=hs, category=cat
                        ),
                        retries=3,
                        backoff=0.5,
                        max_backoff=3,
                        exceptions=_QBIT_TORRENT_DELETE_EXCEPTIONS,
                    )
            for hash_ in updated_recheck:
                self.timed_ignore_cache.add((instance_name, hash_.lower()))
        self.recheck_by_instance = still_pending

    def process(self):
        self._process_resume()
        self._process_paused()
        self._process_errored()
        self._process_file_priority()
        self._process_failed()
        self.import_torrents.clear()
        with contextlib.suppress(AttributeError):
            self.files_to_cleanup.clear()

    def _sync_loop_settings_from_config(self) -> None:
        """Refresh PlaceHolder age window, completed folder, and qBit seeding from live config."""
        sync_config_from_disk()
        ignore_seconds = get_ignore_torrents_younger_than_effective()
        if ignore_seconds != self.ignore_torrents_younger_than:
            self.ignore_torrents_younger_than = ignore_seconds
            self.timed_ignore_cache = ExpiringSet(max_age_seconds=ignore_seconds)
            self.timed_ignore_cache_2 = ExpiringSet(max_age_seconds=ignore_seconds * 2)
            self.timed_skip = ExpiringSet(max_age_seconds=ignore_seconds)
        new_completed = pathlib.Path(get_completed_download_folder_effective()).joinpath(
            self.category
        )
        if new_completed != self.completed_folder:
            self.manager.completed_folders.discard(self.completed_folder)
            self.completed_folder = new_completed
            self.manager.completed_folders.add(self.completed_folder)
        if self.category in self.manager.qbit_managed_categories:
            self._apply_qbit_seeding_config()

    def process_torrents(self) -> None:
        """Classify current placeholder-category torrents and rebuild action requests."""
        try:
            try:
                self._sync_loop_settings_from_config()
                self.resume_by_instance.clear()
                self.resume.clear()
                self._reset_removal_requests(cross_arr=True)
                torrents_with_instances = with_retry(
                    lambda: self._get_torrents_from_all_instances(),
                    retries=5,
                    backoff=0.5,
                    max_backoff=5,
                    exceptions=_QBIT_READ_RETRY_EXCEPTIONS,
                )

                torrents_with_instances = [
                    (instance, t)
                    for instance, t in torrents_with_instances
                    if getattr(t, "category", None) == self.category
                ]
                self._warned_no_seeding_limits = False
                self.category_torrent_count = len(torrents_with_instances)
                self._torrent_important_trackers_cache.clear()
                if not torrents_with_instances:
                    raise DelayLoopException(
                        length=get_loop_sleep_timer_effective(), error_type="no_downloads"
                    )

                if not has_internet(self._get_primary_qbit_client()):
                    self.manager.qbit_manager.should_delay_torrent_scan = True
                    raise DelayLoopException(
                        length=get_no_internet_sleep_timer_effective(), error_type="internet"
                    )
                if self.manager.qbit_manager.should_delay_torrent_scan:
                    raise DelayLoopException(
                        length=get_no_internet_sleep_timer_effective(), error_type="delay"
                    )

                managed_tag_pool = ArrBase.merge_global_tracker_configured_add_tags()
                for instance_name, torrent in torrents_with_instances:
                    with contextlib.suppress(qbittorrentapi.NotFound404Error):
                        self._process_single_torrent(
                            torrent,
                            instance_name=instance_name,
                            managed_tag_pool=managed_tag_pool,
                        )
                self.process()
            except NoConnectionrException as e:
                self.logger.error(e.message)
            except qbittorrentapi.exceptions.APIError as e:
                self.logger.error("The qBittorrent API returned an unexpected error")
                self.logger.debug("Unexpected APIError from qBitTorrent", exc_info=e)
                raise DelayLoopException(length=300, error_type="qbit")
            except qbittorrentapi.exceptions.APIConnectionError:
                self.logger.warning("Max retries exceeded")
                raise DelayLoopException(length=300, error_type="qbit")
            except DelayLoopException:
                raise
            except KeyboardInterrupt:
                self.logger.hnotice("Detected Ctrl+C - Terminating process")
                sys.exit(0)
            except Exception as e:
                self.logger.error(e, exc_info=sys.exc_info())
        except KeyboardInterrupt:
            self.logger.hnotice("Detected Ctrl+C - Terminating process")
            sys.exit(0)
        except DelayLoopException:
            raise
