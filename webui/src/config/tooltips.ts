export const FIELD_TOOLTIPS: Record<string, string> = {
  "Settings.ConfigVersion":
    "Internal schema version managed automatically by qBitrr for config migrations. DO NOT manually modify this value.",
  "Settings.ConsoleLevel":
    "Level of logging; choose between CRITICAL, ERROR, WARNING, NOTICE, INFO, DEBUG, TRACE.",
  "Settings.Logging": "Enable writing log output to files.",
  "Settings.CompletedDownloadFolder":
    "Folder where completed downloads are stored. Replace backslashes with forward slashes.",
  "Settings.FreeSpace":
    "Desired free space threshold (use K, M, G, T suffix). Set to -1 to disable the free space guard.",
  "Settings.FreeSpaceFolder":
    "Path used when checking free space. Replace backslashes with forward slashes.",
  "Settings.AutoPauseResume":
    "Automatically pause and resume torrents in response to the free space guard.",
  "Settings.NoInternetSleepTimer":
    "Delay, in seconds, before retrying when no internet connectivity is detected.",
  "Settings.LoopSleepTimer":
    "Delay, in seconds, between processing passes when monitoring torrents.",
  "Settings.SearchLoopDelay":
    "Delay, in seconds, between media search requests.",
  "Settings.FailedCategory": "Category that marks torrents as failed.",
  "Settings.RecheckCategory": "Category that triggers recheck handling.",
  "Settings.Tagless": "Enable tagless operation when categories are not used.",
  "Settings.IgnoreTorrentsYoungerThan":
    "Ignore torrents younger than this many seconds when evaluating failures.",
  "Settings.PingURLS":
    "Hostnames used to test for internet connectivity. They are pinged frequently.",
  "Settings.FFprobeAutoUpdate":
    "Download and update the bundled ffprobe binary automatically.",
  "Settings.AutoUpdateEnabled":
    "Enable the background worker that periodically checks for qBitrr updates. Ignored for source builds (.git checkout or QBITRR_SOURCE_BUILD).",
  "Settings.AutoUpdateCron":
    "Cron expression describing when to check for updates (default weekly Sunday at 03:00).",
  "Settings.AutoUpdateChannel":
    "Release channel for updates: latest (newest release including builds), stable (newest non-build release), or nightly (tip of master; not supported for binary installs). Source builds never auto-update.",
  "Settings.AutoRestartProcesses":
    "Automatically restart worker processes that crash unexpectedly. Recommended to keep enabled for reliability.",
  "Settings.MaxProcessRestarts":
    "Maximum number of times a worker process can be restarted within the restart window before auto-restart is disabled. Prevents infinite crash loops.",
  "Settings.ProcessRestartWindow":
    "Time window in seconds for tracking restart attempts. If MaxProcessRestarts is exceeded within this window, auto-restart is disabled for that process.",
  "Settings.ProcessRestartDelay":
    "Delay in seconds before restarting a crashed worker process. Gives time for transient issues to resolve.",
  "WebUI.Host":
    "Interface address for the built-in WebUI. 0.0.0.0 binds on all interfaces.",
  "WebUI.Port": "Port number for the built-in WebUI.",
  "WebUI.Token":
    "Bearer token used when authentication is enabled. Does not enable auth by itself. Available via /api/token and /web/token when authorized.",
  "WebUI.AuthDisabled":
    "When true, no login is required and the full admin API is open (including token retrieval, config, and self-update). Set false to require login.",
  "WebUI.AllowInsecureExposure":
    "Required when AuthDisabled is true and Host is 0.0.0.0 or ::. Acknowledge intentional unauthenticated exposure (e.g. behind a reverse proxy).",
  "WebUI.AllowInsecureTokenQuery":
    "Allow ?token= query auth (insecure; leaks in logs/history). Prefer Authorization: Bearer.",
  "WebUI.BehindHttpsProxy":
    "Set to true when the WebUI is reached over HTTPS behind a trusted reverse proxy that overwrites X-Forwarded-* headers. Enables Secure session cookies.",
  "WebUI.LocalAuthEnabled": "Enable username/password login (requires Username and Set Password).",
  "WebUI.OIDCEnabled": "Enable OpenID Connect login. Configure OIDC Authority and Client ID/Secret.",
  "WebUI.Username":
    "Username for local auth login. Used together with the password set via Set Password.",
  "WebUI.LiveArr": "Enable live updates for Arr catalogs and the qBittorrent overview.",
  "WebUI.Theme": "Choose the visual theme for the WebUI (light or dark).",
  "WebUI.ViewDensity":
    "View density for lists in the WebUI: Comfortable (more spacing) or Compact (more rows on screen).",

  "qBit.Trackers":
    "Tracker configs shared by all Arr instances on this qBit instance. Define tracker-specific rate limits, HnR protection, and management rules here. Arr instances inherit these and can optionally override per-tracker settings.",
  "qBit.Disabled":
    "Skip connecting this qBit instance while keeping its config. Not global headless — omit all [qBit] sections (or use QBITRR_QBIT_DISABLED / SEARCH_ONLY) for search-only without torrent management.",
  "qBit.Host": "qBittorrent WebUI host or IP address.",
  "qBit.Port": "qBittorrent WebUI port.",
  "qBit.UserName": "qBittorrent WebUI username.",
  "qBit.Password":
    "qBittorrent WebUI password. Remove this if authentication is bypassed for the host.",

  "Disabled":
    "Skip connecting this qBit instance while keeping its config. Not global headless — omit all [qBit] sections (or use QBITRR_QBIT_DISABLED / SEARCH_ONLY) for search-only without torrent management.",
  "Host": "qBittorrent WebUI host or IP address.",
  "Port": "qBittorrent WebUI port.",
  "UserName": "qBittorrent WebUI username.",
  "Password":
    "qBittorrent WebUI password. Remove this if authentication is bypassed for the host.",

  "ARR.Managed": "Toggle whether this Servarr instance is actively managed by qBitrr.",
  "ARR.URI":
    "Servarr URL, including protocol and port if needed (for example http://localhost:8989).",
  "ARR.APIKey": "Servarr API key from Settings > General > Security.",
  "ARR.Category":
    "qBittorrent category applied by the Servarr instance to its downloads.",
  "ARR.ReSearch": "Re-run searches for failed torrents that qBitrr removes.",
  "ARR.importMode":
    "Preferred import mode (Move, Copy, or Auto) when Servarr grabs completed files.",
  "ARR.RssSyncTimer":
    "Interval, in minutes, between RSS sync requests (0 disables the task).",
  "ARR.RefreshDownloadsTimer":
    "Interval, in minutes, between queue refresh requests (0 disables the task).",
  "ARR.ArrErrorCodesToBlocklist":
    "List of Servarr error messages that should trigger blocklisting and cleanup.",

  "EntrySearch.SearchMissing": "Search for missing media items.",
  "EntrySearch.AlsoSearchSpecials": "Include season 0 specials in missing searches.",
  "EntrySearch.Unmonitored": "Include unmonitored series or episodes in searches.",
  "EntrySearch.SearchLimit":
    "Maximum number of concurrent search tasks (Servarr enforces its own limits).",
  "EntrySearch.SearchByYear":
    "Order searches by the year the episode or movie first aired.",
  "EntrySearch.SearchInReverse":
    "Reverse search order (search oldest to newest instead of newest to oldest).",
  "EntrySearch.SearchRequestsEvery":
    "Delay, in seconds, between checking for new Overseerr/Ombi requests. After processing all pending requests, qBitrr waits this long before checking again. Default: 300 seconds (5 minutes).",
  "EntrySearch.DoUpgradeSearch":
    "Search for improved releases even if a file already exists.",
  "EntrySearch.QualityUnmetSearch":
    "Search again when the quality requirements were not met.",
  "EntrySearch.CustomFormatUnmetSearch":
    "Search again when the minimum custom format score was not met.",
  "EntrySearch.ForceMinimumCustomFormat":
    "Automatically remove torrents that do not meet the minimum custom format score.",
  "EntrySearch.SearchAgainOnSearchCompletion":
    "Restart the search loop when the configured year range is exhausted.",
  "EntrySearch.UseTempForMissing":
    "Switch to temporary profiles when searching for missing media.",
  "EntrySearch.KeepTempProfile": "Do not revert to the main profile after using the temp profile.",
  "EntrySearch.MainQualityProfile":
    "[DEPRECATED - Use QualityProfileMappings instead] Primary quality profile names, in the same order as the temporary profiles.",
  "EntrySearch.TempQualityProfile":
    "[DEPRECATED - Use QualityProfileMappings instead] Temporary quality profile names, paired with the primary profiles.",
  "EntrySearch.SearchBySeries":
    "Search by entire series instead of individual episodes when applicable.",
  "EntrySearch.PrioritizeTodaysReleases":
    "Prioritise items released today (similar to RSS prioritisation).",

  "EntrySearch.Ombi.SearchOmbiRequests":
    "Pull pending Ombi requests when SearchMissing is enabled.",
  "EntrySearch.Ombi.OmbiURI": "Ombi server URL.",
  "EntrySearch.Ombi.OmbiAPIKey": "Ombi API key.",
  "EntrySearch.Ombi.ApprovedOnly": "Only process Ombi requests that are approved.",

  "EntrySearch.Overseerr.SearchOverseerrRequests":
    "Pull Overseerr requests when SearchMissing is enabled.",
  "EntrySearch.Overseerr.OverseerrURI": "Overseerr server URL.",
  "EntrySearch.Overseerr.OverseerrAPIKey": "Overseerr API key.",
  "EntrySearch.Overseerr.ApprovedOnly": "Only process Overseerr requests that are approved.",
  "EntrySearch.Overseerr.Is4K": "Treat this Overseerr configuration as 4K specific.",

  "Torrent.CaseSensitiveMatches":
    "When enabled, regex matches will respect case; otherwise they are case-insensitive.",
  "Torrent.FolderExclusionRegex":
    "Regex patterns that exclude folders outright (full-name match).",
  "Torrent.FileNameExclusionRegex":
    "Regex patterns that exclude individual files based on the file name.",
  "Torrent.FileExtensionAllowlist":
    "Allowed file extensions (or regex) for downloads; leave empty to allow all.",
  "Torrent.AutoDelete": "Automatically delete files that are not recognised as media.",
  "Torrent.IgnoreTorrentsYoungerThan":
    "Ignore torrents younger than this many seconds for failure handling.",
  "Torrent.MaximumETA":
    "Maximum allowed remaining ETA (-1 = no limit from this source). A positive tracker value overrides; tracker -1 does not clear this limit.",
  "Torrent.MaximumDeletablePercentage":
    "Upper bound for completion percentage when deciding to delete a torrent.",
  "Torrent.DoNotRemoveSlow": "Ignore slow torrents when pruning.",
  "Torrent.StalledDelay":
    "Minutes of stalled grace before cleanup (-1 is infinite, 0 is immediate).",
  "Torrent.StallCheckAvailability":
    "Consider availability below 1 when the download speed is at or below the stall threshold.",
  "Torrent.StallMinimumDownloadSpeed":
    "Speed threshold in bytes per second for availability-based stalls. At 0, any positive download speed keeps a transfer out of this check.",
  "Torrent.ReSearchStalled":
    "Blocklist during stalled grace and search again if ReSearch is enabled. The original stays in qBittorrent and may need manual import if it completes.",
  "Torrent.RemoveDeadTrackers": "Remove trackers flagged as dead.",
  "Torrent.RemoveTrackerWithMessage":
    "Tracker status messages that should trigger tracker removal when RemoveDeadTrackers is enabled.",

  "Torrent.SeedingMode.DownloadRateLimitPerTorrent":
    "Per-torrent download rate limit in bytes per second (-1 disables the limit).",
  "Torrent.SeedingMode.UploadRateLimitPerTorrent":
    "Per-torrent upload rate limit in bytes per second (-1 disables the limit).",
  "Torrent.SeedingMode.MaxUploadRatio":
    "Maximum allowed upload ratio (-1 = no limit from this source). A positive tracker value overrides; tracker -1 does not clear this limit.",
  "Torrent.SeedingMode.MaxSeedingTime":
    "Maximum seeding duration (-1 = no limit from this source; accepts values like \"2w\"). A positive tracker value overrides; tracker -1 does not clear this limit.",
  "Torrent.SeedingMode.RemoveTorrent":
    "Removal policy: -1 do not remove, 1 remove on ratio, 2 remove on time, 3 remove on ratio or time, 4 remove on ratio and time.",
  "CategorySeeding.HitAndRunMode":
    "Hit and Run mode: and = require both ratio and time to clear; or = either clears; disabled supplies no clearance requirements; private torrents still need verified clearance.",
  "CategorySeeding.MinSeedRatio":
    "Minimum seed ratio before removal allowed for managed categories (HnR protection).",
  "CategorySeeding.MinSeedingTimeDays":
    "Minimum seeding time in days for managed categories (HnR protection). 0 = ratio only.",
  "CategorySeeding.HitAndRunMinimumDownloadPercent":
    "Minimum download percentage (0-100) before a torrent is considered for HnR. Below this threshold, the torrent can be safely removed. Default: 10.",
  "CategorySeeding.HitAndRunPartialSeedRatio":
    "Minimum ratio for partial downloads in managed categories (HnR protection).",
  "CategorySeeding.TrackerUpdateBuffer":
    "Extra seconds buffer for tracker stats lag in managed categories.",
  "CategorySeeding.StalledDelay":
    "Minutes of stalled grace for qBittorrent-managed categories. -1 is infinite. At 0, cleanup can proceed once the minimum age and removal protections are met.",
  "CategorySeeding.IgnoreTorrentsYoungerThan":
    "Ignore torrents younger than this many seconds for stalled removal; last_activity must also be older than this.",
  HitAndRunMode:
    "Hit and Run mode: and = require both ratio and time; or = either clears; disabled supplies no clearance requirements; private torrents still need verified clearance.",
  MinSeedRatio:
    "Minimum seed ratio before HnR obligation is cleared (e.g. 1.0 for 1:1 ratio).",
  MinSeedingTimeDays:
    "Minimum seeding time in days before HnR obligation is cleared. 0 = ratio only.",
  HitAndRunMinimumDownloadPercent:
    "Minimum download percentage (0-100) before a torrent is considered for HnR. Below this threshold, the torrent can be safely removed. Default: 10.",
  HitAndRunPartialSeedRatio:
    "Minimum ratio for partial downloads (>=threshold but <100% complete). Time does not apply to partials.",
  TrackerUpdateBuffer:
    "Extra seconds to wait after meeting HnR criteria. Accounts for tracker stats lag (~30 min behind client).",
  SortTorrents:
    "When enabled (on any tracker), qBitrr reorders torrents in the qBittorrent queue by tracker priority (highest first). Requires qBittorrent Torrent Queuing to be enabled.",
};

export function getTooltip(path: string[]): string | undefined {
  const joined = path.join(".");
  if (FIELD_TOOLTIPS[joined]) return FIELD_TOOLTIPS[joined];
  if (path.length > 1) {
    // Check for qBit-specific tooltips
    const isQbitInstance = path[0] && /^qBit(-.*)?$/i.test(path[0]);
    if (isQbitInstance) {
      const qbitPrefix = ["qBit", ...path.slice(1)].join(".");
      if (FIELD_TOOLTIPS[qbitPrefix]) return FIELD_TOOLTIPS[qbitPrefix];
    }

    const withArrPrefix = ["ARR", ...path.slice(1)].join(".");
    if (FIELD_TOOLTIPS[withArrPrefix]) return FIELD_TOOLTIPS[withArrPrefix];
    const entrySearchPrefix = ["EntrySearch", ...path.slice(2)].join(".");
    if (path[1] === "EntrySearch" && FIELD_TOOLTIPS[entrySearchPrefix]) {
      return FIELD_TOOLTIPS[entrySearchPrefix];
    }
    const torrentPrefix = ["Torrent", ...path.slice(2)].join(".");
    if (path[1] === "Torrent" && FIELD_TOOLTIPS[torrentPrefix]) {
      return FIELD_TOOLTIPS[torrentPrefix];
    }
  }
  const leaf = path[path.length - 1];
  return FIELD_TOOLTIPS[leaf];
}
