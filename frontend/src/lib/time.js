const DAY = 86400000;

export function startOfDay(ts) {
  const d = new Date(ts);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}

export function groupLabel(ts, now = Date.now()) {
  const diff = startOfDay(now) - startOfDay(ts);
  if (diff <= 0) return "Today";
  if (diff <= DAY) return "Yesterday";
  if (diff <= 7 * DAY) return "Previous 7 days";
  return "Older";
}

export const GROUP_ORDER = ["Today", "Yesterday", "Previous 7 days", "Older"];

export function formatDuration(ms) {
  if (!ms || ms < 0) return "";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;
}
