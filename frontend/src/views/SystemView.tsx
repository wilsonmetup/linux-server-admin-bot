import { Header } from "../components/Header";
import { MetricList } from "../components/MetricList";
import { Failure, Skeleton, Stale } from "../components/Status";
import { bytes, clock, duration, moment, percent, spaceOf } from "../format";
import type { Alerts, Overview } from "../types";
import type { Polled } from "../usePolled";

const load = (value: number) => value.toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function SystemView({ overview, alerts, back }: { overview: Polled<Overview>; alerts: Alerts | null; back: () => void }) {
  const { data, error, refresh } = overview;
  if (!data)
    return (
      <>
        <Header title="Sistema" back={back} />
        {error ? <Failure error={error} retry={refresh} /> : <Skeleton lines={6} label="Carico il sistema" />}
      </>
    );
  const { cpu, memory, swap, disk, uptime_seconds, boot_time } = data.system;
  const facts: [string, string][] = [
    ["Acceso da", `${duration(uptime_seconds)}, dal ${moment(boot_time)}`],
    ["Carico a 1, 5 e 15 minuti", cpu.load_average ? `${cpu.load_average.map(load).join(" · ")} su ${cpu.cores} core` : "non disponibile"],
    ["Ogni core", cpu.per_core_percent.map(percent).join(" · ")],
    ["Memoria", `${bytes(memory.available_bytes)} disponibili su ${bytes(memory.total_bytes)}`],
    ["Swap", swap.total_bytes ? spaceOf(swap.used_bytes, swap.total_bytes) : "non presente"],
    ["Disco", `${bytes(disk.free_bytes)} liberi su ${bytes(disk.total_bytes)}`],
    ["Ultima misura salvata", data.history.last_sample_at ? moment(data.history.last_sample_at) : "ancora nessuna"],
  ];
  return (
    <>
      <Header title="Sistema" back={back} />
      <p className="hint small gap">Aggiornato alle {clock(data.collected_at)}. Tocca una riga per il grafico.</p>
      <Stale error={error} at={data.collected_at} />
      <MetricList system={data.system} alerts={alerts} all />
      <h2 className="section">Dettagli</h2>
      <dl>
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}
