// A container with its memory against its limit; a tap opens the detail.
import { useState } from "react";
import { bytes, percent, since, spaceOf, stateOf } from "../format";
import { levelOf, thresholdOf } from "../situation";
import type { Alerts, Container, ContainerDetail } from "../types";
import { usePolled } from "../usePolled";
import { Choice } from "./Choice";
import { History } from "./History";
import { Meter } from "./Meter";
import { Failure, Skeleton, Stale } from "./Status";

interface Props {
  container: Container;
  alerts: Alerts | null;
  open: boolean;
  toggle: () => void;
}

export function ContainerRow({ container, alerts, open, toggle }: Props) {
  const level = levelOf(container);
  const state = stateOf(container);
  const running = container.state === "running";
  return (
    <li className="line">
      <button type="button" id={`row-${container.id}`} className="row" aria-expanded={open} onClick={toggle}>
        <span className="name">
          {container.name}
          {running && level === "bad" && <span className="bad small"> {state}</span>}
        </span>
        {container.memory_percent === null ? (
          <span className={`small ${level === "neutral" ? "hint" : level}`}>{state}</span>
        ) : (
          <Meter percent={container.memory_percent} limit={thresholdOf(alerts, "container_memory")} level={level} />
        )}
        <span className="value">{percent(container.memory_percent)}</span>
      </button>
      {open && <Detail container={container} alerts={alerts} />}
    </li>
  );
}

const CHARTS = [
  ["container_memory", "Memoria"],
  ["container_cpu", "CPU"],
] as const;

function Detail({ container, alerts }: { container: Container; alerts: Alerts | null }) {
  const { data, error, at, refresh } = usePolled<ContainerDetail>(`/api/containers/${container.id}`, 30);
  const [metric, setMetric] = useState<"container_memory" | "container_cpu">("container_memory");
  if (!data) return error ? <Failure error={error} retry={refresh} /> : <Skeleton lines={4} label="Carico il dettaglio" />;

  const time = since(data.status_text);
  const cores = data.cpu_limit_cores;
  const facts: [string, string][] = [["Stato", stateOf(data) + (time ? ` da ${time}` : "")]];
  if (data.exit_code) facts.push(["Codice di uscita", String(data.exit_code)]);
  if (data.state === "running") {
    facts.push(
      ["CPU", data.cpu_percent === null ? "non ancora misurata" : `${percent(data.cpu_percent)} di ${cores?.toLocaleString("it-IT")} core`],
      [
        "Memoria",
        data.memory_used_bytes === null || data.memory_limit_bytes === null
          ? "non ancora misurata"
          : spaceOf(data.memory_used_bytes, data.memory_limit_bytes) + (data.memory_limited ? "" : ", tutta quella del server"),
      ],
      ["Rete ricevuta", bytes(data.network_received_bytes)],
      ["Rete inviata", bytes(data.network_sent_bytes)],
      ["Processi", data.processes === null ? "non misurato" : String(data.processes)],
    );
  }
  if (data.project) facts.push(["Progetto", data.project]);
  facts.push(["Immagine", data.image]);
  if (data.ports) facts.push(["Porte", data.ports]);

  return (
    <div className="detail">
      <Stale error={error} at={at} />
      <dl>
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <Choice label="Grafico" options={CHARTS} value={metric} onChange={setMetric} />
      <History
        key={metric}
        metric={metric}
        name={`${metric === "container_cpu" ? "CPU" : "Memoria"} di ${data.name}`}
        container={data.full_name}
        limit={thresholdOf(alerts, metric)}
        live={data.state === "running"}
      />
    </div>
  );
}
