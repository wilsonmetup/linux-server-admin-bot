import { useEffect, useRef, useState } from "react";
import { Choice } from "../components/Choice";
import { ContainerRow } from "../components/ContainerRow";
import { Header } from "../components/Header";
import { Failure, Skeleton, Stale } from "../components/Status";
import { levelOf } from "../situation";
import type { Alerts, Container, Containers } from "../types";
import type { Polled } from "../usePolled";

type Filter = "all" | "on" | "off" | "watch";

const FILTERS = [
  ["all", "Tutti"],
  ["on", "Accesi"],
  ["off", "Fermi"],
  ["watch", "Da guardare"],
] as const;

const TESTS: Record<Filter, (c: Container) => boolean> = {
  all: () => true,
  on: (c) => c.state === "running",
  off: (c) => c.state !== "running",
  watch: (c) => levelOf(c) !== "neutral",
};

interface Group {
  name: string;
  containers: Container[];
}

/** Projects in alphabetical order, the containers without one last; inside, the closest to the limit first. */
function groupsOf(containers: Container[]): Group[] {
  const groups = new Map<string, Container[]>();
  for (const c of containers) groups.set(c.project ?? "", [...(groups.get(c.project ?? "") ?? []), c]);
  const rank = (c: Container) => (levelOf(c) === "bad" ? 1000 : 0) + (c.memory_percent ?? -1);
  return [...groups]
    .sort(([a], [b]) => Number(!a) - Number(!b) || a.localeCompare(b))
    .map(([name, list]) => ({ name: name || "Senza progetto", containers: list.sort((a, b) => rank(b) - rank(a)) }));
}

interface Props {
  containers: Polled<Containers>;
  alerts: Alerts | null;
  opened: string | null;
  setOpened: (id: string | null) => void;
  back: () => void;
}

export function ContainersView({ containers: { data, error, at, refresh }, alerts, opened, setOpened, back }: Props) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  // Opened from another view: go to that row, which can be far down
  const first = useRef(opened);
  useEffect(() => {
    const row = first.current ? document.getElementById(`row-${first.current}`) : null;
    row?.focus({ preventScroll: true });
    row?.scrollIntoView();
  }, []);
  const wanted = search.trim().toLowerCase();
  const found = data?.containers.filter((c) => TESTS[filter](c) && c.full_name.toLowerCase().includes(wanted)) ?? [];
  return (
    <>
      <Header title="Container" back={back} />
      {!data && (error ? <Failure error={error} retry={refresh} /> : <Skeleton lines={8} label="Carico i container" />)}
      {data && <Stale error={error} at={at} />}
      {data?.containers.length === 0 && <p className="hint empty">Su questo server non ci sono container.</p>}
      {data && data.containers.length > 0 && (
        <>
          <input
            type="search"
            placeholder="Cerca un container"
            aria-label="Cerca un container"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Choice label="Stato" options={FILTERS} value={filter} onChange={setFilter} />
          <p className="hint small gap">Memoria usata sul limite di ogni container. Tocca una riga per il dettaglio.</p>
          {found.length === 0 && <p className="hint empty">Nessun container con questo nome o stato.</p>}
          {groupsOf(found).map((group) => (
            <section key={group.name}>
              <h2 className="section">{group.name}</h2>
              <ul>
                {group.containers.map((c) => (
                  <ContainerRow
                    key={c.id}
                    container={c}
                    alerts={alerts}
                    open={opened === c.id}
                    toggle={() => setOpened(opened === c.id ? null : c.id)}
                  />
                ))}
              </ul>
            </section>
          ))}
        </>
      )}
    </>
  );
}
