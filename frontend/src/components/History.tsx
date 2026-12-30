// History of a metric with the choice of the time. The chart library is loaded only when a chart is opened.
import { lazy, Suspense, useState } from "react";
import type { History as Series, Metric, Range } from "../types";
import { usePolled } from "../usePolled";
import { Boundary } from "./Boundary";
import { Choice } from "./Choice";
import { Failure, Skeleton, Stale } from "./Status";

const Chart = lazy(() => import("./Chart"));

const RANGES = [
  ["1h", "1 ora"],
  ["6h", "6 ore"],
  ["24h", "24 ore"],
  ["7d", "7 giorni"],
  ["30d", "30 giorni"],
] as const;

interface Props {
  metric: Metric;
  name: string;
  container?: string;
  limit?: number;
  /** False for a stopped container: no new samples will come. */
  live?: boolean;
}

export function History({ metric, name, container, limit, live = true }: Props) {
  const [range, setRange] = useState<Range>("24h");
  const query = new URLSearchParams({ metric, range, ...(container ? { container } : {}) });
  const { data, error, at, refresh } = usePolled<Series>(`/api/history?${query}`, 60);
  return (
    <section className="history" aria-label={`Storico: ${name}`}>
      <Choice label="Periodo" options={RANGES} value={range} onChange={setRange} />
      {!data && error && <Failure error={error} retry={refresh} />}
      {!data && !error && <Skeleton lines={3} label="Carico lo storico" />}
      {data && <Stale error={error} at={at} />}
      {data && data.points.length === 0 && (
        <p className="hint empty">
          Nessun dato in questo periodo.{" "}
          {live ? "Il bot misura da quando è acceso: il grafico si riempie da solo." : "Il container è fermo e non viene misurato."}
        </p>
      )}
      {data && data.points.length > 0 && (
        <Boundary>
          <Suspense fallback={<Skeleton lines={3} label="Carico il grafico" />}>
            <Chart series={data} name={name} limit={limit} range={range} />
          </Suspense>
        </Boundary>
      )}
    </section>
  );
}
