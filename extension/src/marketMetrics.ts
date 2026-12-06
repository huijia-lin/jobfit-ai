import type { SavedJob } from "./types";

export function recordsForMarket(records: SavedJob[], market: string) {
  return records.filter((record) => !market || record.market_id === market);
}

export function marketMetrics(records: SavedJob[], now = new Date()) {
  const day = now.toISOString().slice(0, 10);
  const monday = new Date(day + "T00:00:00Z");
  monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
  const week = monday.toISOString().slice(0, 10);
  const applied = records.filter((record) => record.applied_at);
  const responseTimes = applied.flatMap((record) => {
    if (!record.first_response_at || !record.applied_at) return [];
    const days = (new Date(record.first_response_at).getTime() - new Date(record.applied_at).getTime()) / 86_400_000;
    return days >= 0 ? [days] : [];
  });
  const rate = (numerator: number) => applied.length ? Math.round(100 * numerator / applied.length) : null;
  return {
    today: applied.filter((record) => record.applied_at?.slice(0, 10) === day).length,
    withInterviews: records.filter((record) => record.interviewed).length,
    week: applied.filter((record) => (record.applied_at?.slice(0, 10) ?? "") >= week).length,
    interviewRate: rate(applied.filter((record) => record.interviewed).length),
    offerRate: rate(applied.filter((record) => record.offered_at && record.applied_at
      && new Date(record.offered_at) >= new Date(record.applied_at)).length),
    responseDays: responseTimes.length ? responseTimes.reduce((sum, value) => sum + value, 0) / responseTimes.length : null,
    scoreBuckets: [
      ["0–39", records.filter(({ score }) => score != null && score < 40).length],
      ["40–69", records.filter(({ score }) => score != null && score >= 40 && score < 70).length],
      ["70–89", records.filter(({ score }) => score != null && score >= 70 && score < 90).length],
      ["90–100", records.filter(({ score }) => score != null && score >= 90).length],
      ["Unknown", records.filter(({ score }) => score == null).length],
    ] as const,
  };
}
