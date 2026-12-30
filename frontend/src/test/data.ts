import type { Alert, Alerts, Container, Containers, History, Overview } from "../types";

const GB = 1024 ** 3;
const AT = "2026-12-30T12:00:00Z";

export const container = (name: string, more: Partial<Container> = {}): Container => ({
  id: name.padEnd(12, "0"),
  name,
  full_name: `shop-${name}-1`,
  image: "shop",
  project: "shop",
  service: name,
  state: "running",
  health: null,
  exit_code: null,
  status_text: "Up 2 hours",
  ports: null,
  cpu_percent: 5,
  cpu_limit_cores: 2,
  memory_used_bytes: GB / 4,
  memory_limit_bytes: GB,
  memory_percent: 25,
  memory_limited: true,
  ...more,
});

export const stopped = (name: string, exit: number) =>
  container(name, {
    state: "exited", exit_code: exit, status_text: `Exited (${exit}) 3 hours ago`,
    cpu_percent: null, memory_percent: null, memory_used_bytes: null, memory_limit_bytes: null, memory_limited: null,
  });

export const overview = (docker = true): Overview => ({
  collected_at: AT,
  system: {
    collected_at: AT,
    cpu: { percent: 23, cores: 2, per_core_percent: [20, 26], load_average: [1.84, 1.6, 1.4] },
    memory: { total_bytes: 32 * GB, used_bytes: 13 * GB, percent: 42, available_bytes: 18 * GB },
    swap: { total_bytes: 2 * GB, used_bytes: GB, percent: 50 },
    disk: { total_bytes: 75 * GB, used_bytes: 35 * GB, percent: 48, free_bytes: 38 * GB, mount_point: "/" },
    uptime_seconds: 90000,
    boot_time: "2026-12-29T11:00:00Z",
  },
  docker: { available: docker, counts: null },
  history: { working: true, last_sample_at: AT },
});

export const alert = (type: string, subject: string | null = null): Alert => ({
  type, subject, percent: 97, threshold_percent: 95, detail: "", started_at: AT, ended_at: null,
});

export const alerts = (...active: Alert[]): Alerts => ({
  active,
  ended: [],
  ended_known_since: AT,
  thresholds: [
    { type: "cpu", percent: 80 }, { type: "memory", percent: 80 }, { type: "disk", percent: 90 },
    { type: "container_memory", percent: 95 }, { type: "container_cpu", percent: 95 },
  ],
  check_interval_seconds: 300,
  silenced_until: null,
});

export const list = (...containers: Container[]): Containers => ({ usage_at: AT, containers });

export const history = (...values: (number | null)[]): History => ({
  start: AT,
  end: new Date(Date.parse(AT) + values.length * 60_000).toISOString(),
  step_seconds: 60,
  points: values.map((v, i) => ({ at: new Date(Date.parse(AT) + i * 60_000).toISOString(), avg: v, min: v, max: v })),
});
