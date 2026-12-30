// Answers of the API, see bot/webapp/schemas.py. Times are UTC, sizes are bytes, null means not measured.
export interface Space {
  total_bytes: number;
  used_bytes: number;
  percent: number;
}

export interface System {
  collected_at: string;
  cpu: { percent: number; cores: number; per_core_percent: number[]; load_average: number[] | null };
  memory: Space & { available_bytes: number };
  swap: Space;
  disk: Space & { free_bytes: number; mount_point: string };
  uptime_seconds: number;
  boot_time: string;
}

export interface Overview {
  collected_at: string;
  system: System;
  docker: {
    available: boolean;
    counts: { running: number; stopped: number; restarting: number; unhealthy: number; total: number } | null;
  };
  history: { working: boolean; last_sample_at: string | null };
}

export interface Container {
  id: string;
  name: string;
  full_name: string;
  image: string;
  project: string | null;
  service: string | null;
  state: string;
  health: string | null;
  exit_code: number | null;
  status_text: string;
  ports: string | null;
  cpu_percent: number | null;
  cpu_limit_cores: number | null;
  memory_used_bytes: number | null;
  memory_limit_bytes: number | null;
  memory_percent: number | null;
  memory_limited: boolean | null;
}

export interface ContainerDetail extends Container {
  collected_at: string;
  processes: number | null;
  network_received_bytes: number | null;
  network_sent_bytes: number | null;
  disk_read_bytes: number | null;
  disk_written_bytes: number | null;
}

export interface Containers {
  usage_at: string | null;
  containers: Container[];
}

export interface Alert {
  type: string;
  subject: string | null;
  percent: number;
  threshold_percent: number;
  detail: string;
  started_at: string;
  ended_at: string | null;
}

export interface Alerts {
  active: Alert[];
  ended: Alert[];
  ended_known_since: string;
  thresholds: { type: string; percent: number }[];
  check_interval_seconds: number;
  silenced_until: string | null;
}

export type Range = "1h" | "6h" | "24h" | "7d" | "30d";
export type HostMetric = "cpu" | "memory" | "swap" | "disk";
export type Metric = HostMetric | "container_cpu" | "container_memory";

export interface History {
  start: string;
  end: string;
  step_seconds: number;
  points: { at: string; avg: number | null; min: number | null; max: number | null }[];
}
