# Health Monitoring

qBitrr continuously monitors the health of your torrents, detecting and handling issues automatically to ensure smooth media downloads.

---

## Overview

Health monitoring is one of qBitrr's core features. It watches all torrents managed by your Arr instances and takes automatic action when problems are detected.

### What Gets Monitored

- **Download speed** - Detects slow or stalled torrents
- **Completion progress** - Tracks download percentage
- **ETA (Estimated Time of Arrival)** - Predicts when downloads will finish
- **Tracker status** - Monitors tracker announces and errors
- **File validation** - Uses FFprobe to verify media files
- **Import status** - Tracks Arr instance import progress

### Torrent Health States

```mermaid
stateDiagram-v2
    [*] --> Detected: Torrent added to qBittorrent

    Detected --> Downloading: Peers found, downloading
    Detected --> Stalled: No peers, speed = 0

    Downloading --> Healthy: Speed good, ETA acceptable
    Downloading --> Slow: Speed low, ETA > MaximumETA
    Downloading --> Stalled: Lost all peers

    Healthy --> Completed: 100% downloaded
    Slow --> Completed: Eventually finishes

    Stalled --> Downloading: Peers reconnect
    Stalled --> Failed: StalledDelay exceeded

    Slow --> Failed: DoNotRemoveSlow=false && ETA too high

    Completed --> Validating: FFprobe check

    Validating --> Importing: File valid
    Validating --> Failed: Corruption detected

    Importing --> Imported: Arr import successful
    Importing --> Failed: Import failed

    Imported --> Seeding: SeedingMode enabled
    Imported --> Cleanup: SeedingMode disabled

    Seeding --> Cleanup: Seed requirements met

    Failed --> Blacklisted: Add to Arr blacklist
    Blacklisted --> ReSearch: ReSearch enabled
    Blacklisted --> Removed: ReSearch disabled

    Cleanup --> Removed: Delete from qBittorrent
    ReSearch --> Removed: Trigger new search

    Removed --> [*]: Torrent lifecycle complete

    note right of Healthy
        Green status
        Normal operation
    end note

    note right of Slow
        Yellow status
        Monitored closely
    end note

    note right of Stalled
        Orange status
        Grace period active
    end note

    note right of Failed
        Red status
        Blacklist triggered
    end note
```

**State Descriptions:**

- **Detected** - qBitrr discovers torrent in qBittorrent
- **Downloading** - Active download in progress
- **Healthy** - Meeting all health thresholds
- **Slow** - Download speed below expectations
- **Stalled** - No progress, waiting for StalledDelay
- **Completed** - 100% downloaded, awaiting validation
- **Validating** - FFprobe checking media files
- **Importing** - Arr instance importing files
- **Imported** - Successfully imported to media library
- **Seeding** - Meeting seeding requirements
- **Failed** - Health check failed, blacklisting
- **Blacklisted** - Added to Arr blacklist
- **ReSearch** - Triggering new search for alternative
- **Cleanup** - Deleting from qBittorrent
- **Removed** - Lifecycle complete

---

## Stalled Torrent Detection

### What is a Stalled Torrent?

qBitrr recognizes qBittorrent's stalled download and metadata download states (`metaDL` / `forcedMetaDL`). With `StallCheckAvailability` enabled, qBitrr also considers availability below `1` for inspected downloads whose reported speed is at or below `StallMinimumDownloadSpeed`. The default threshold is `0` bytes per second, so any positive speed keeps the download out of availability-based stalled handling.

Metadata-stuck torrents use the same `StalledDelay`, `ReSearchStalled`, and `IgnoreTorrentsYoungerThan` settings as stalled downloads. Timing is based on `added_on` for metadata states because qBittorrent can keep updating `last_activity` during metadata retries.

`RemoveTorrent = -1` prevents removal even after stalled grace expires. To enable cleanup,
choose removal mode 1–4 and keep the required HnR protections configured. Refused candidates
log their reason once and retry after five minutes, or sooner when torrent activity changes.
The deletion summary separates candidates, blocked requests, uncertain pending responses,
and successful client removals.

When a metadata-stuck torrent has zero downloaded payload bytes, zero progress, and a verified empty file list, qBitrr removes only its client entry after the removal rules clear. Missing privacy or tracker metadata does not block this empty-magnet cleanup, and the magnet does not block cleanup of other torrents in its save folder. Arr queue removal and blocklisting follow successful client removal. Unknown downloaded bytes disable this shortcut; a failed file-list lookup during metadata-only verification blocks that clearance attempt. Ordinary HnR clearance does not require a downloaded-byte count or file-list lookup, though content deletion still requires verified file ownership.

### Configuration

```toml
[Radarr-Movies.Torrent]
StalledDelay = 15  # Grace before stalled cleanup, in minutes
StallCheckAvailability = true
StallMinimumDownloadSpeed = 0  # Bytes per second
ReSearchStalled = false  # Wait for client removal before blocklisting
```

### Stalled Delay Values

<div class="grid cards" markdown>

- :material-infinity:{ .lg .middle style="color: #868e96" } **`-1` Infinite grace**

    ---

    **Never remove stalled torrents through stalled handling**

    - ⚠️ Dead torrents remain forever
    - ⚠️ Wastes storage and bandwidth
    - ✅ Useful for debugging
    - **Use when:** Testing or troubleshooting

- :material-clock-fast:{ .lg .middle style="color: #ff6b6b" } **`0` Immediate**

    ---

    **Remove as soon as detected**

    - ❌ Very aggressive
    - ❌ May remove good torrents
    - ⚠️ Needs time to connect to peers
    - **Use when:** Never recommended

- :material-check-circle:{ .lg .middle style="color: #51cf66" } **`15` Default** ⭐

    ---

    **Wait 15 minutes**

    - ✅ Balanced approach
    - ✅ Gives peers time to connect
    - ✅ Quick failure detection
    - **Use for:** Movies, TV shows

- :material-clock-time-eight:{ .lg .middle style="color: #4dabf7" } **`30` Conservative**

    ---

    **Wait 30 minutes**

    - ✅ Patient with slow trackers
    - ✅ Reduces false positives
    - ⚠️ Slower failure response
    - **Use for:** Music, private trackers

- :material-clock-time-twelve:{ .lg .middle style="color: #ffa94d" } **`60` Very Patient**

    ---

    **Wait 1 hour**

    - ✅ Maximum patience
    - ✅ Best for rare content
    - ❌ Very slow failure detection
    - **Use for:** Niche/rare releases

</div>

**Recommended Settings:**

- **Movies/TV:** `15` minutes (default)
- **Music:** `30` minutes (slower trackers)
- **Private Trackers:** `30-45` minutes (conservative)
- **Rare Content:** `60` minutes (very patient)

---

### Stalled Torrent Workflow

```mermaid
graph TD
    A[Torrent qualifies as stalled] --> B{Early blocklisting enabled during grace?}
    B -->|Yes| C[Blocklist in Arr and search if ReSearch is enabled]
    B -->|No| D[Evaluate stalled cleanup when eligible]
    C --> D
    D --> E{Still eligible and client removal confirmed?}
    E -->|Yes| F[Handle any remaining Arr queue entry]
    E -->|No| G[Torrent remains in qBittorrent]
```

With `ReSearchStalled` enabled, the original torrent can recover and finish after Arr has already blocklisted it. If Arr skips automatic import, import the download manually. With early blocklisting disabled, qBitrr waits for confirmed client removal before marking the Arr entry failed and requesting a search. See [torrent configuration](../configuration/torrents.md#researchstalled) for the timing of each `StalledDelay` value.

---

## Slow Torrent Handling

### What is a Slow Torrent?

A torrent is considered "slow" when:

- Download speed is very low (< 100 KB/s)
- Predicted ETA exceeds `MaximumETA`
- Progress is minimal over time

### Configuration

```toml
[Radarr-Movies.Torrent]
# Ignore slow torrents (don't remove them)
DoNotRemoveSlow = true

# Maximum allowed ETA before considering failed (seconds)
MaximumETA = 604800  # 7 days
```

### MaximumETA Calculation

qBitrr calculates ETA based on:

```
ETA = (Total Size - Downloaded Size) / Current Download Speed
```

**Example:**

- File size: 10 GB
- Downloaded: 2 GB
- Speed: 100 KB/s
- ETA: (8 GB) / (100 KB/s) = **23 hours**

If `MaximumETA = 18000` (5 hours), this torrent would be marked as failed.

---

### Recommended MaximumETA Values

<div class="grid cards" markdown>

- :material-movie-open:{ .lg .middle style="color: #4dabf7" } **Movies - `86400` (24h)**

    ---

    **Standard movies, decent availability**

    - ✅ Typical size: 2-8 GB
    - ✅ Good tracker coverage
    - ✅ Balanced timeout
    - **Example:** 1080p Blu-ray rips

- :material-television:{ .lg .middle style="color: #51cf66" } **TV Episodes - `43200` (12h)**

    ---

    **Smaller files, good availability**

    - ✅ Typical size: 500 MB - 2 GB
    - ✅ Fast release times
    - ✅ Many seeders
    - **Example:** 1080p TV episodes

- :material-ninja:{ .lg .middle style="color: #ffa94d" } **Anime - `86400` (24h)**

    ---

    **Slower trackers, niche content**

    - ⚠️ Fewer seeders
    - ⚠️ Specialized trackers
    - ✅ Fansubbed content
    - **Example:** Seasonal anime releases

- :material-music:{ .lg .middle style="color: #ae3ec9" } **Music - `172800` (48h)**

    ---

    **Rare albums, private trackers**

    - ⚠️ Often rare/niche
    - ⚠️ Slower propagation
    - ✅ High quality formats
    - **Example:** FLAC albums, vinyl rips

- :material-video-4k-box:{ .lg .middle style="color: #ff6b6b" } **4K Content - `172800` (48h)**

    ---

    **Very large files, limited seeders**

    - ⚠️ Size: 20-100 GB
    - ⚠️ Fewer sources
    - ✅ Longer download times
    - **Example:** 4K UHD remuxes

- :material-cancel:{ .lg .middle style="color: #868e96" } **Disabled - `-1`**

    ---

    **Never fail based on ETA**

    - ⚠️ Torrents may run indefinitely
    - ✅ Useful for rare content
    - ❌ May waste bandwidth
    - **Use when:** Willing to wait forever

</div>

**Formula:** `MaximumETA = Expected Download Time × 2` (safety margin)

**Quick Reference:**

| Content | Seconds | Hours | Days |
|:--------|--------:|------:|-----:|
| TV Episodes | `43200` | 12h | 0.5d |
| Movies/Anime | `86400` | 24h | 1d |
| Music/4K | `172800` | 48h | 2d |
| Very Rare | `604800` | 168h | 7d |

---

## Completion Percentage Protection

### Maximum Deletable Percentage

Protects near-complete downloads from accidental removal:

```toml
[Radarr-Movies.Torrent]
# Don't delete torrents above this percentage
MaximumDeletablePercentage = 0.99  # 99%
```

**How it works:**

- Torrent at **98% complete** → Can be removed if stalled
- Torrent at **99.5% complete** → Protected from removal
- Allows failed imports to be retried

**Values:**

- `0.99` - **(Default)** Protect torrents above 99%
- `0.95` - Protect torrents above 95%
- `1.0` - Protect 100% complete only
- `0.0` - No protection (not recommended)

---

## Torrent Age Filtering

### Ignore Young Torrents

Prevents processing torrents that were just added:

```toml
[Radarr-Movies.Torrent]
# Ignore torrents younger than this (seconds)
IgnoreTorrentsYoungerThan = 180  # 3 minutes
```

**Why?**

- Torrents need time to connect to peers
- Metadata may not be fully loaded
- Prevents false "stalled" detection
- Gives qBittorrent time to start downloading

**Recommended values:**

- `180` - **(Default)** 3 minutes
- `120` - 2 minutes (aggressive)
- `300` - 5 minutes (conservative)

---

## Tracker Health Monitoring

### Dead Tracker Detection

qBitrr monitors tracker announce status:

```toml
[Radarr-Movies.Torrent.SeedingMode]
# Automatically remove dead trackers
RemoveDeadTrackers = false

# Remove trackers with these error messages
RemoveTrackerWithMessage = [
  "skipping tracker announce (unreachable)",
  "No such host is known",
  "unsupported URL protocol",
  "info hash is not authorized with this tracker"
]
```

**When enabled:**

- ✅ Detects tracker errors
- ✅ Removes non-responsive trackers
- ✅ Keeps working trackers
- ✅ Improves peer discovery

!!! warning "Caution with Private Trackers"
    Be careful enabling `RemoveDeadTrackers` with private trackers. Some trackers have temporary outages and removing them may violate rules.

---

## File Validation (FFprobe)

### Automatic Media Verification

qBitrr uses FFprobe to validate downloaded media files:

```toml
[Settings]
# Auto-download and update FFprobe binary
FFprobeAutoUpdate = true
```

**What FFprobe checks:**

- ✅ File is playable
- ✅ Codec is valid
- ✅ Duration matches expected
- ✅ No corruption detected
- ✅ Audio tracks present

**Validation workflow:**

1. 📥 Torrent completes download
2. 🔍 qBitrr scans media files
3. 🎬 FFprobe validates each file
4. ✅ If valid → Trigger import
5. ❌ If invalid → Mark as failed, blacklist, re-search

---

### FFprobe Binary Management

**Automatic (recommended):**

```toml
FFprobeAutoUpdate = true
```

- qBitrr downloads FFprobe from https://ffbinaries.com/downloads
- Automatically updates to latest version
- Stored in `/config/qBitManager/ffprobe` (native) or `/config/qBitManager/ffprobe` (Docker)

**Manual:**

```toml
FFprobeAutoUpdate = false
```

- Place your own FFprobe binary at `/config/qBitManager/ffprobe.exe` (Windows) or `/config/qBitManager/ffprobe` (Linux/macOS)
- qBitrr will use your provided binary

**Disable validation:**

- Remove FFprobe binary from `/config/qBitManager/`
- qBitrr will skip validation (not recommended)

---

## Monitoring via WebUI

### Real-Time Status

The qBitrr WebUI provides real-time health monitoring:

**Processes Tab:**

- View active torrent processing
- See health check results
- Monitor ETA calculations
- Track stalled torrent detection

**Arr Tabs (Radarr/Sonarr/Lidarr/Readarr):**

- List all managed torrents
- Color-coded status indicators
- Progress bars
- ETA display
- Download speed

**Status Colors:**

- 🟢 **Green** - Downloading normally
- 🟡 **Yellow** - Slow download
- 🟠 **Orange** - Warning (approaching limits)
- 🔴 **Red** - Failed or stalled

---

## Health Monitoring Best Practices

### Tuning for Your Setup

**For fast internet connections:**

```toml
[Radarr-Movies.Torrent]
IgnoreTorrentsYoungerThan = 120  # 2 minutes
StalledDelay = 10  # 10 minutes
MaximumETA = 43200  # 12 hours
DoNotRemoveSlow = false  # Remove slow torrents
```

**For slow/shared connections:**

```toml
[Radarr-Movies.Torrent]
IgnoreTorrentsYoungerThan = 300  # 5 minutes
StalledDelay = 30  # 30 minutes
MaximumETA = 172800  # 48 hours
DoNotRemoveSlow = true  # Keep slow torrents
```

**For private trackers:**

```toml
[Radarr-Movies.Torrent]
IgnoreTorrentsYoungerThan = 300  # 5 minutes
StalledDelay = 45  # 45 minutes
MaximumETA = 259200  # 72 hours
DoNotRemoveSlow = true  # Very conservative
MaximumDeletablePercentage = 0.99  # Protect near-complete
```

---

### Balancing Aggressiveness

```mermaid
%%{init: {'theme':'base', 'themeVariables': { 'primaryColor':'#ff6b6b','primaryTextColor':'#000','primaryBorderColor':'#c92a2a','lineColor':'#868e96','secondaryColor':'#51cf66','tertiaryColor':'#4dabf7'}}}%%
graph LR
    subgraph Aggressive["⚡ Aggressive (Fast Replacement)"]
        direction TB
        A1["✅ Faster media availability"]
        A2["✅ Less time wasted on dead torrents"]
        A3["✅ Quick failure detection"]
        A4["❌ May remove salvageable downloads"]
        A5["❌ Higher indexer API usage"]
        A6["❌ More re-searches needed"]
    end

    subgraph Balanced["⚖️ Balanced (Default)"]
        direction TB
        B1["✅ Good availability speed"]
        B2["✅ Reasonable timeout periods"]
        B3["✅ Moderate API usage"]
        B4["✅ Works for most setups"]
        B5["⚠️ May need tuning"]
    end

    subgraph Conservative["🐢 Conservative (Patient Approach)"]
        direction TB
        C1["✅ Gives torrents more time"]
        C2["✅ Lower indexer API usage"]
        C3["✅ Fewer false positives"]
        C4["❌ Slower media availability"]
        C5["❌ May waste time on dead torrents"]
        C6["❌ Storage used longer"]
    end

    Aggressive -.->|tune based on results| Balanced
    Balanced -.->|tune based on results| Conservative

    style Aggressive fill:#ffe3e3,stroke:#c92a2a,stroke-width:2px
    style Balanced fill:#d3f9d8,stroke:#2f9e44,stroke-width:2px
    style Conservative fill:#e7f5ff,stroke:#1971c2,stroke-width:2px
```

**Configuration Comparison:**

<div class="grid cards" markdown>

- :material-flash:{ .lg .middle style="color: #ff6b6b" } **Aggressive**

    ---

    ```toml
    StalledDelay = 10
    MaximumETA = 21600  # 6 hours
    DoNotRemoveSlow = false
    MaximumDeletablePercentage = 0.95
    IgnoreTorrentsYoungerThan = 120
    ```

    **Best for:**

    - Fast internet connections
    - Public trackers with many alternatives
    - Users who prioritize speed over patience
    - High-availability content (new movies/TV)

- :material-scale-balance:{ .lg .middle style="color: #51cf66" } **Balanced** ⭐

    ---

    ```toml
    StalledDelay = 15
    MaximumETA = 86400  # 24 hours
    DoNotRemoveSlow = true
    MaximumDeletablePercentage = 0.99
    IgnoreTorrentsYoungerThan = 180
    ```

    **Best for:**

    - Most users (default)
    - Mixed public/private trackers
    - Standard internet speeds
    - General media libraries

- :material-tortoise:{ .lg .middle style="color: #4dabf7" } **Conservative**

    ---

    ```toml
    StalledDelay = 30
    MaximumETA = 172800  # 48 hours
    DoNotRemoveSlow = true
    MaximumDeletablePercentage = 0.99
    IgnoreTorrentsYoungerThan = 300
    ```

    **Best for:**

    - Slow/shared internet connections
    - Private trackers only
    - Rare/niche content
    - Limited indexer API quotas

</div>

**Decision Guide:**

1. **Start with Balanced** (default settings)
2. **Monitor for 1 week** - Check logs for premature removals
3. **Adjust based on results:**
   - Too many good torrents removed → **Move toward Conservative**
   - Too many dead torrents sitting → **Move toward Aggressive**
4. **Fine-tune individual settings** as needed

---

## Troubleshooting Health Monitoring

### Torrents Removed Too Quickly

**Symptoms:** Good torrents are being marked as failed

**Solutions:**

1. **Increase stalled delay:**
   ```toml
   StalledDelay = 30  # Up from 15
   ```

2. **Increase ETA tolerance:**
   ```toml
   MaximumETA = 172800  # Up from 86400
   ```

3. **Enable slow torrent protection:**
   ```toml
   DoNotRemoveSlow = true
   ```

4. **Increase young torrent threshold:**
   ```toml
   IgnoreTorrentsYoungerThan = 300  # Up from 180
   ```

---

### Torrents Never Removed

**Symptoms:** Dead torrents sit forever, never cleaned up

**Solutions:**

1. **Decrease stalled delay:**
   ```toml
   StalledDelay = 10  # Down from 15
   ```

2. **Set maximum ETA:**
   ```toml
   MaximumETA = 86400  # 24 hours (was -1 disabled)
   ```

3. **Disable slow torrent protection:**
   ```toml
   DoNotRemoveSlow = false
   ```

4. **Check logs for detection:**
   ```bash
   tail -f ~/logs/Radarr-Movies.log | grep -i stall
   ```

---

### FFprobe Validation Failures

**Symptoms:** Valid files marked as corrupted

**Solutions:**

1. **Check FFprobe binary:**
   ```bash
   # Native
   ls -l ~/config/qBitManager/ffprobe

   # Docker
   docker exec qbitrr ls -l /config/qBitManager/ffprobe
   ```

2. **Test FFprobe manually:**
   ```bash
   ffprobe /path/to/media/file.mkv
   ```

3. **Update FFprobe:**
   ```toml
   FFprobeAutoUpdate = true
   ```
   Restart qBitrr to download latest version

4. **Review validation logs:**
   ```bash
   grep -i ffprobe ~/logs/Main.log
   ```

---

## FFprobe Media Validation

FFprobe (part of the FFmpeg project) provides detailed media file analysis. qBitrr uses it to validate downloaded files before importing them to Arr instances, preventing corrupt or invalid files from entering your library.

### Configuration

#### Basic Setup

Enable FFprobe validation with an optional custom binary path:

```toml
[Settings]
FFprobeAutoUpdate = true
FFprobePath = "/usr/bin/ffprobe"  # Auto-detected if not specified
```

#### Auto-Download

When `FFprobeAutoUpdate = true` (default), qBitrr automatically downloads FFprobe from [FFBinaries](https://ffbinaries.com/) if not found.

**Supported platforms:** Linux (x86_64, ARM, ARM64), Windows (x86, x64), macOS (x64).

#### Manual Installation

If auto-download fails or you prefer manual installation:

```bash
# Debian/Ubuntu
sudo apt-get install ffmpeg

# RHEL/CentOS
sudo yum install ffmpeg

# macOS (Homebrew)
brew install ffmpeg
```

FFprobe is pre-installed in the official qBitrr Docker image.

---

### Validation Rules

!!! warning "Not implemented"
    The `[Settings.FFprobe]` section and options such as `CheckVideoCodec`, `AllowedVideoCodecs`, `CheckVideoResolution`, `MinWidth`, `MinHeight`, `CheckVideoBitrate`, `CheckAudioCodec`, `CheckDuration`, `Timeout`, etc. are **not currently implemented** in qBitrr. The only FFprobe-related setting is **`Settings.FFprobeAutoUpdate`**. The examples below are for **future reference** only and have no effect in current versions.

#### Video Validation (not implemented)

```toml
[Settings.FFprobe]
CheckVideoCodec = true
AllowedVideoCodecs = ["h264", "h265", "hevc", "av1", "mpeg4", "vp9"]

CheckVideoResolution = true
MinWidth = 720
MinHeight = 480

CheckVideoBitrate = true
MinVideoBitrate = 1000000  # 1 Mbps minimum
```

#### Audio Validation (not implemented)

```toml
[Settings.FFprobe]
CheckAudioCodec = true
AllowedAudioCodecs = ["aac", "ac3", "eac3", "dts", "truehd", "flac", "opus"]

CheckAudioChannels = true
MinAudioChannels = 2  # Require stereo or better

RequireAudioTrack = true  # Fail if no audio track
```

#### Duration Validation (not implemented)

```toml
[Settings.FFprobe]
CheckDuration = true
MinDuration = 60  # Reject files shorter than 1 minute
```

#### Container Format Validation (not implemented)

```toml
[Settings.FFprobe]
CheckContainer = true
AllowedContainers = ["matroska", "mp4", "avi", "mov"]
```

---

### How Validation Works

When a torrent completes, qBitrr runs:

```bash
ffprobe -v quiet -print_format json -show_format -show_streams -show_chapters "/path/to/file.mkv"
```

The JSON output includes stream details (codec, resolution, channels), format info (container, duration, size), and chapter data. qBitrr parses this and checks against the configured validation rules.

**File selection for multi-file torrents:**

1. Filter to video files only (`.mkv`, `.mp4`, `.avi`, etc.)
2. Sort by file size (largest first)
3. Validate the largest file by default

*(The config examples below are not implemented in current qBitrr.)*

```toml
[Settings.FFprobe]
ValidateAllFiles = false  # Only validate largest (default)
# ValidateAllFiles = true   # Validate every video file
```

**Per-Arr instance validation** (not implemented) would allow different rules per library:

```toml
[Radarr-4K]

[Radarr-4K.FFprobe]
MinWidth = 3840
MinHeight = 2160
```

---

### Timeout and Performance

*(Timeout and the options below are not implemented.)*

```toml
[Settings.FFprobe]
Timeout = 30  # Kill FFprobe after 30 seconds
```

**Typical validation times:**

| File Size | Format | Duration |
|-----------|--------|----------|
| 1 GB | MKV | ~0.5s |
| 5 GB | MKV | 1-2s |
| 20 GB | MKV | 3-5s |
| 50 GB | MKV | 10-15s |

FFprobe runs in a background thread, so validation does not block other torrents from being processed. *(The config below is not implemented.)*

```toml
[Settings.FFprobe]
CheckVideoCodec = true
CheckAudioCodec = true
CheckDuration = true
CheckVideoBitrate = false
CheckVideoResolution = false
ValidateAllFiles = false
```

---

### Troubleshooting FFprobe

#### FFprobe Not Found

```
FFprobe binary not found at /usr/bin/ffprobe
```

**Solutions:**

1. Enable auto-download: `Settings.FFprobeAutoUpdate = true`
2. Install manually: `apt-get install ffmpeg` (or place ffprobe in the qBitrr data folder)
3. *(A custom `FFprobePath` is not currently configurable in qBitrr.)*

#### Invalid or Corrupt File Detected

```
[WARNING] FFprobe validation failed for torrent abc123: Invalid data found when processing input
```

The torrent is blacklisted and a new search is triggered (if AutoReSearch is enabled).

#### Missing Streams

```
[WARNING] FFprobe validation failed for torrent abc123: No video stream found
```

Common causes: audio-only file, corrupt download, or unsupported container format.

#### FFprobe Hangs on Certain Files

*(A configurable `Timeout` for FFprobe is not currently implemented.)* If validation hangs, ensure the file is not corrupt and consider disabling FFprobe or updating the ffprobe binary.

#### Enable Debug Logging

```toml
[Settings]
LogLevel = "DEBUG"
```

Look for log lines starting with `[DEBUG] FFprobe command:`, `[DEBUG] FFprobe output:`, and `[DEBUG] Validation result:`.

#### Test FFprobe Manually

```bash
ffprobe -version
ffprobe -v quiet -print_format json -show_format -show_streams /path/to/file.mkv
```

#### Docker Volume Permissions

FFprobe needs read access to download files:

```yaml
services:
  qbitrr:
    volumes:
      - /path/to/downloads:/downloads:ro  # Read-only is sufficient
```

---

## Related Documentation

- [qBittorrent Configuration](../configuration/qbittorrent.md)
- [Torrent Settings](../configuration/torrents.md)
- [Seeding Configuration](../configuration/seeding.md)
- [Troubleshooting Common Issues](../troubleshooting/common-issues.md)
