import { Header } from "../components/Header";
import { Failure, Skeleton } from "../components/Status";
import { moment, percent, percentWith } from "../format";
import { alertTitle, METRIC_NAMES } from "../situation";
import type { Alert, Alerts } from "../types";
import type { Polled } from "../usePolled";

function Item({ alert }: { alert: Alert }) {
  const time = alert.ended_at ? `${moment(alert.started_at)} → ${moment(alert.ended_at)}` : `Dal ${moment(alert.started_at)}`;
  return (
    <li className="line issue">
      <h3 className={alert.ended_at ? undefined : "bad"}>{alertTitle(alert)}</h3>
      <p className="hint">
        {time}. {alert.ended_at ? "Rientrato" : "Adesso"} {percentWith("al", alert.percent)}, soglia {percent(alert.threshold_percent)}.
      </p>
    </li>
  );
}

export function AlertsView({ alerts: { data, error, refresh }, back }: { alerts: Polled<Alerts>; back: () => void }) {
  return (
    <>
      <Header title="Avvisi" back={back} />
      {error && <Failure error={error} retry={refresh} />}
      {!data && !error && <Skeleton lines={5} label="Carico gli avvisi" />}
      {data && (
        <>
          {data.silenced_until && <p className="notice">In silenzio fino a {moment(data.silenced_until)}.</p>}
          <h2 className="section">Aperti</h2>
          {data.active.length ? (
            <ul>{data.active.map((a) => <Item key={a.type + a.subject} alert={a} />)}</ul>
          ) : (
            <p>Nessun avviso aperto.</p>
          )}
          <h2 className="section">Rientrati</h2>
          {data.ended.length ? (
            <ul>{data.ended.map((a) => <Item key={a.type + a.subject + a.ended_at} alert={a} />)}</ul>
          ) : (
            <p>Nessuno.</p>
          )}
          <p className="hint small">Il bot ricorda solo quelli da quando si è acceso, il {moment(data.ended_known_since)}.</p>
          <h2 className="section">Soglie</h2>
          <dl>
            {data.thresholds.map(({ type, percent: value }) => (
              <div key={type}>
                <dt>{METRIC_NAMES[type] ?? type}</dt>
                <dd>{percent(value)}</dd>
              </div>
            ))}
          </dl>
          <p className="hint small">Controllo ogni {Math.round(data.check_interval_seconds / 60)} minuti.</p>
        </>
      )}
    </>
  );
}
