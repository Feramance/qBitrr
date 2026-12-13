import { describe, expect, it } from "vitest";
import type { ConfigDocument } from "../../api/types";
import { getQbitTorrentHandlingSummary } from "../../config/torrentHandlingSummary";
import { QBIT_FIELD_OVERLAYS } from "./configFieldOverlays";

const ctx = { root: {} as ConfigDocument };

describe("CategorySeeding rate/ratio overlays", () => {
  it("accepts documented -1 disabled values", () => {
    const download = QBIT_FIELD_OVERLAYS["CategorySeeding.DownloadRateLimitPerTorrent"];
    const upload = QBIT_FIELD_OVERLAYS["CategorySeeding.UploadRateLimitPerTorrent"];
    const ratio = QBIT_FIELD_OVERLAYS["CategorySeeding.MaxUploadRatio"];

    expect(download.allowNegative).toBe(true);
    expect(upload.allowNegative).toBe(true);
    expect(ratio.allowNegative).toBe(true);
    expect(download.validate?.(-1, ctx)).toBeUndefined();
    expect(upload.validate?.(-1, ctx)).toBeUndefined();
    expect(ratio.validate?.(-1, ctx)).toBeUndefined();
    expect(download.placeholder).toContain("-1 (disabled)");
    expect(upload.placeholder).toContain("-1 (disabled)");
  });

  it("rejects values below -1", () => {
    const download = QBIT_FIELD_OVERLAYS["CategorySeeding.DownloadRateLimitPerTorrent"];
    expect(download.validate?.(-2, ctx)).toMatch(/-1 or greater/);
  });
});

describe("CategorySeeding stalled delay", () => {
  it("describes infinite grace, immediate eligibility, and a positive delay", () => {
    const summarize = (stalledDelay: number): string =>
      getQbitTorrentHandlingSummary({ CategorySeeding: { StalledDelay: stalledDelay } });

    expect(summarize(-1)).toContain("Stalled grace is infinite");
    expect(summarize(0)).toContain(
      "eligible for cleanup as soon as the minimum age and removal protections are met"
    );
    expect(summarize(0)).not.toContain("infinite");
    expect(summarize(15)).toContain("eligible for cleanup after 15 minutes of grace");
    expect(QBIT_FIELD_OVERLAYS["CategorySeeding.StalledDelay"].placeholder).toContain("0 (no grace)");
  });
});
