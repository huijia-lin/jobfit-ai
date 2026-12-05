import { expect, test } from "@playwright/test";
import { marketMetrics, recordsForMarket } from "../src/marketMetrics";
import { isSupportedPosting } from "../src/jobBoards";
import type { SavedJob } from "../src/types";

test("market filtering separates conversion rates and score distributions", () => {
  const date = "2026-12-02T12:00:00Z";
  const records = [
    { id: "us-1", market_id: "us", applied_at: date, first_response_at: "2026-12-03T12:00:00Z",
      interviewed: true, offered_at: "2026-12-04T12:00:00Z", score: 92 },
    { id: "us-2", market_id: "us", applied_at: date, interviewed: false, score: 72 },
    { id: "hk-1", market_id: "hk", applied_at: date, interviewed: false, score: 61 },
    { id: "sg-1", market_id: "sg", applied_at: null, score: null },
  ] as SavedJob[];
  const now = new Date(date);
  expect(marketMetrics(recordsForMarket(records, "us"), now)).toMatchObject({
    today: 2, week: 2, interviewRate: 50, offerRate: 50, responseDays: 1,
    scoreBuckets: [["0–39", 0], ["40–69", 0], ["70–89", 1], ["90–100", 1], ["Unknown", 0]],
  });
  expect(marketMetrics(recordsForMarket(records, "hk"), now)).toMatchObject({
    today: 1, interviewRate: 0, offerRate: 0, responseDays: null,
  });
  expect(marketMetrics(recordsForMarket(records, "sg"), now).interviewRate).toBeNull();
  expect(recordsForMarket(records, "")).toHaveLength(4);
});

test("automatic capture recognizes job pages and excludes unrelated or application URLs", () => {
  expect(isSupportedPosting("https://job-boards.greenhouse.io/demo/jobs/123?utm_source=test")).toBeTruthy();
  expect(isSupportedPosting("https://jobs.lever.co/demo/11111111-1111-1111-1111-111111111111")).toBeTruthy();
  expect(isSupportedPosting("https://jobs.lever.co/demo/11111111-1111-1111-1111-111111111111/apply")).toBeFalsy();
  expect(isSupportedPosting("https://demo.wd1.myworkdayjobs.com/en-US/Openings/job/Seattle/Analyst_R123")).toBeTruthy();
  expect(isSupportedPosting("https://job-boards.greenhouse.io.example.org/demo/jobs/123")).toBeFalsy();
  expect(isSupportedPosting("https://jobs.ashbyhq.com/demo")).toBeFalsy();
});
