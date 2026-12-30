// CPU, memory and disk of the server with their threshold; a tap opens the history.
import { useState } from "react";
import { percent } from "../format";
import { thresholdOf } from "../situation";
import type { Alerts, HostMetric, System } from "../types";
import { History } from "./History";
import { Meter } from "./Meter";

const METRICS: readonly (readonly [HostMetric, string])[] = [
  ["cpu", "CPU"],
  ["memory", "Memoria"],
  ["swap", "Swap"],
  ["disk", "Disco"],
];

export function MetricList({ system, alerts, all = false }: { system: System; alerts: Alerts | null; all?: boolean }) {
  const [open, setOpen] = useState<HostMetric | null>(null);
  return (
    <ul>
      {METRICS.filter(([metric]) => metric !== "swap" || (all && system.swap.total_bytes > 0)).map(([metric, name]) => {
        const value = system[metric].percent;
        const limit = thresholdOf(alerts, metric);
        return (
          <li key={metric} className="line">
            <button type="button" className="row" aria-expanded={open === metric} onClick={() => setOpen(open === metric ? null : metric)}>
              <span>{name}</span>
              <Meter percent={value} limit={limit} level={limit !== undefined && value > limit ? "bad" : "neutral"} />
              <span className="value">{percent(value)}</span>
            </button>
            {open === metric && <History metric={metric} name={name} limit={limit} />}
          </li>
        );
      })}
    </ul>
  );
}
