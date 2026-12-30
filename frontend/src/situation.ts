// What needs attention, worst first: it decides the title and the first lines of the page.
import { moment, percent, percentWith, since } from "./format";
import type { Alert, Alerts, Container, Containers, Overview } from "./types";

export const WATCH_PERCENT = 70;

export type Level = "bad" | "warn" | "neutral";

export interface Issue {
  key: string;
  level: Level;
  title: string;
  text: string;
  container?: Container;
  /** Present when the issue is about how close the memory is to its threshold. */
  meter?: { percent: number; limit: number };
}

export const METRIC_NAMES: Record<string, string> = {
  cpu: "CPU del server",
  memory: "Memoria del server",
  disk: "Disco",
  container_cpu: "CPU di un container",
  container_memory: "Memoria di un container",
};

const ALERT_TITLES: Record<string, string> = {
  cpu: "CPU del server alta",
  memory: "Memoria del server alta",
  disk: "Disco quasi pieno",
  container_cpu: "CPU alta",
  container_memory: "Memoria alta",
};

export const alertTitle = (alert: Alert) =>
  (ALERT_TITLES[alert.type] ?? alert.type) + (alert.subject ? ` in ${alert.subject}` : "");

export const thresholdOf = (alerts: Alerts | null, type: string) =>
  alerts?.thresholds.find((t) => t.type === type)?.percent;

/** A container that ended without errors did its job. */
export function levelOf(container: Container): Level {
  const { state, health, exit_code: exit } = container;
  if (health === "unhealthy" || state === "dead" || state === "restarting") return "bad";
  if (state === "exited" && exit !== 0) return "bad";
  if (container.memory_limited && (container.memory_percent ?? 0) >= WATCH_PERCENT) return "warn";
  return "neutral";
}

function containerIssue(container: Container): Issue {
  const time = since(container.status_text);
  const project = container.project ? ` Progetto ${container.project}.` : "";
  const base = { key: container.id, level: "bad" as const, container };
  if (container.health === "unhealthy")
    return { ...base, title: `${container.name} non supera i controlli`, text: `Acceso, ma il suo controllo di salute fallisce.${project}` };
  if (container.state === "restarting")
    return { ...base, title: `${container.name} continua a riavviarsi`, text: `Si ferma appena parte.${project}` };
  const code = container.exit_code === null ? "" : ` Codice di uscita ${container.exit_code}.`;
  return { ...base, title: `${container.name} è fermo`, text: `${time ? `Da ${time}.` : "Fermo."}${code}${project}` };
}

/** Values already over the threshold whose alert is not open: it opens only if they last. */
function hostOver(overview: Overview | null, alerts: Alerts | null) {
  return (["cpu", "memory", "disk"] as const).flatMap((type) => {
    const limit = thresholdOf(alerts, type);
    const value = overview?.system[type].percent ?? 0;
    const told = alerts?.active.some((a) => a.type === type && !a.subject);
    return limit !== undefined && value > limit && !told ? [{ type, value, limit }] : [];
  });
}

export function issuesOf(overview: Overview | null, list: Containers | null, alerts: Alerts | null): Issue[] {
  const containers = list?.containers ?? [];
  const open = alerts?.active ?? [];
  const issues: Issue[] = open.map((alert) => ({
    key: `${alert.type}-${alert.subject ?? ""}`,
    level: "bad",
    title: alertTitle(alert),
    text: `${percent(alert.percent)}, soglia ${percent(alert.threshold_percent)}, dal ${moment(alert.started_at)}.`,
    container: containers.find((c) => c.full_name === alert.subject),
  }));
  for (const { type, value, limit } of hostOver(overview, alerts))
    issues.push({
      key: `${type}-over`,
      level: "bad",
      title: ALERT_TITLES[type] ?? type,
      text: `${percent(value)}, sopra la soglia ${percentWith("del", limit)}. Se dura, il bot ti avvisa in chat.`,
    });
  if (overview && !overview.docker.available)
    issues.push({
      key: "docker",
      level: "bad",
      title: "Docker non risponde",
      text: "Non vuol dire che i container siano fermi: sotto carico può essere solo lento.",
    });
  issues.push(...containers.filter((c) => levelOf(c) === "bad").map(containerIssue));

  const told = new Set(open.filter((a) => a.type === "container_memory").map((a) => a.subject));
  const [closest] = containers
    .filter((c) => levelOf(c) === "warn" && !told.has(c.full_name))
    .sort((a, b) => (b.memory_percent ?? 0) - (a.memory_percent ?? 0));
  if (closest) {
    const limit = thresholdOf(alerts, "container_memory") ?? 100;
    issues.push({
      key: `${closest.id}-near`,
      level: "warn",
      title: `${closest.name} è il più vicino al limite`,
      text: `${percent(closest.memory_percent)} della memoria dedicata, avviso ${percentWith("al", limit)}.`,
      container: closest,
      meter: { percent: closest.memory_percent ?? 0, limit },
    });
  }
  return issues;
}

export function headline(overview: Overview, list: Containers | null, alerts: Alerts | null): string {
  const hostAlerts = (alerts?.active.filter((a) => !a.subject).length ?? 0) + hostOver(overview, alerts).length;
  const names = new Set(list?.containers.filter((c) => levelOf(c) === "bad").map((c) => c.full_name));
  for (const alert of alerts?.active ?? []) if (alert.subject) names.add(alert.subject);
  const server = hostAlerts ? "il server è sotto sforzo" : alerts ? "il server sta bene" : "avvisi non disponibili";
  if (!overview.docker.available) return `Docker non risponde, ${server}`;
  if (!list) return `Container non disponibili, ${server}`;
  if (names.size) return `${names.size === 1 ? "Un container" : `${names.size} container`} da sistemare, ${server}`;
  return hostAlerts || !alerts ? `Container a posto, ${server}` : "Tutto a posto";
}
