// First what is wrong, then the server, then the way to the rest.
import { useEffect, type RefObject } from "react";
import type { View } from "../App";
import { MetricList } from "../components/MetricList";
import { Meter } from "../components/Meter";
import { Failure, Skeleton, Stale } from "../components/Status";
import { clock, duration, moment } from "../format";
import { headline, issuesOf, levelOf } from "../situation";
import type { Alerts, Containers, Overview } from "../types";
import type { Polled } from "../usePolled";

interface Props {
  overview: Polled<Overview>;
  containers: Polled<Containers>;
  alerts: Polled<Alerts>;
  refresh: () => void;
  go: (view: View, container?: string | null) => void;
  /** Id of the button used to leave this view, null the first time. */
  left: RefObject<string | null>;
}

export function HomeView({ overview, containers, alerts, refresh, go, left }: Props) {
  useEffect(() => {
    if (left.current !== null) document.getElementById(left.current || "title")?.focus();
  }, [left]);

  const now = overview.data;
  if (!now) return overview.error ? <Offline error={overview.error} retry={refresh} /> : <Loading />;

  // With an error the last answer is old: better no claim than a wrong one
  const list = containers.error ? null : containers.data;
  const waiting = (!containers.data && !containers.error) || (!alerts.data && !alerts.error);
  if (waiting) return <Loading />;
  const all = list?.containers ?? [];
  const fine = all.filter((c) => levelOf(c) === "neutral").length;
  const bell = alerts.error ? null : alerts.data;
  return (
    <>
      <div className="top">
        <h1 id="title" tabIndex={-1}>{headline(now, list, bell)}</h1>
        <button type="button" className="link" onClick={refresh}>
          Aggiorna
        </button>
      </div>
      <p className="hint small gap">Aggiornato alle {clock(now.collected_at)}</p>
      <Stale error={overview.error} at={now.collected_at} />
      {bell?.silenced_until && <p className="notice">Avvisi in silenzio fino a {moment(bell.silenced_until)}.</p>}
      {!now.history.working && <p className="notice">Il bot non riesce a salvare lo storico: i grafici sono fermi.</p>}

      <section aria-label="Da guardare">
        {issuesOf(now, list, bell).map(({ key, level, title, text, meter, container }) => (
          <article key={key} className="issue line">
            <h2 className={level}>{title}</h2>
            {meter && <Meter percent={meter.percent} limit={meter.limit} level={level} />}
            <p className="hint">{text}</p>
            {container && (
              <button type="button" id={`open-${key}`} className="link" onClick={() => go("containers", container.id)}>
                Apri {container.name}
              </button>
            )}
          </article>
        ))}
      </section>

      <h2 className="section">Server, con la soglia di avviso segnata</h2>
      <MetricList system={now.system} alerts={bell} />

      <h2 className="section">Il resto</h2>
      <nav aria-label="Sezioni">
        <button type="button" id="go-containers" className="line link wide" onClick={() => go("containers")}>
          {list ? `${all.length} container, ${fine} senza problemi` : "Container"}
          <span aria-hidden="true"> ›</span>
        </button>
        <button type="button" id="go-system" className="line link wide" onClick={() => go("system")}>
          Sistema: acceso da {duration(now.system.uptime_seconds)}
          <span aria-hidden="true"> ›</span>
        </button>
        <button type="button" id="go-alerts" className="line link wide" onClick={() => go("alerts")}>
          {bell ? `Avvisi: ${bell.active.length || "nessuno"} ${bell.active.length > 1 ? "aperti" : "aperto"}` : "Avvisi"}
          <span aria-hidden="true"> ›</span>
        </button>
      </nav>
    </>
  );
}

function Loading() {
  return (
    <>
      <h1>Controllo il server…</h1>
      <Skeleton lines={6} label="Carico la situazione" />
    </>
  );
}

function Offline({ error, retry }: { error: NonNullable<Polled<Overview>["error"]>; retry: () => void }) {
  return (
    <>
      <h1>Situazione non disponibile</h1>
      <Failure error={error} retry={retry} />
    </>
  );
}
