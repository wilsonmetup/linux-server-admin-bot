// Loads the situation once for all the views, and moves from one view to the other.
import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiError } from "./api";
import { Blocked } from "./components/Blocked";
import { telegram } from "./telegram";
import type { Alerts, Containers, Overview } from "./types";
import { usePolled } from "./usePolled";
import { AlertsView } from "./views/AlertsView";
import { ContainersView } from "./views/ContainersView";
import { HomeView } from "./views/HomeView";
import { SystemView } from "./views/SystemView";

export type View = "home" | "containers" | "system" | "alerts";

const REFRESH_SECONDS = 15;

export function App() {
  return telegram()?.initData ? <Monitor /> : <Blocked reason="outside" />;
}

function Monitor() {
  const overview = usePolled<Overview>("/api/overview", REFRESH_SECONDS);
  const containers = usePolled<Containers>("/api/containers", REFRESH_SECONDS);
  const alerts = usePolled<Alerts>("/api/alerts", REFRESH_SECONDS);
  const [view, setView] = useState<View>("home");
  const [opened, setOpened] = useState<string | null>(null);

  const left = useRef<string | null>(null);

  const go = useCallback((next: View, container: string | null = null) => {
    if (next !== "home") left.current = document.activeElement?.id ?? "";
    setView(next);
    setOpened(container);
    window.scrollTo(0, 0);
  }, []);

  useEffect(() => {
    const button = telegram()?.BackButton;
    if (!button || view === "home") return;
    const back = () => go("home");
    button.onClick(back);
    button.show();
    return () => {
      button.offClick(back);
      button.hide();
    };
  }, [view, go]);

  const errors = [overview.error, containers.error, alerts.error];
  const has = (status: number) => errors.some((e: ApiError | null) => e?.status === status);
  if (has(403)) return <Blocked reason="forbidden" />;
  if (has(401)) return <Blocked reason="expired" />;

  const refresh = () => [overview, containers, alerts].forEach((part) => part.refresh());
  const back = () => go("home");
  return (
    <main className="app">
      {view === "home" && (
        <HomeView overview={overview} containers={containers} alerts={alerts} refresh={refresh} go={go} left={left} />
      )}
      {view === "containers" && (
        <ContainersView containers={containers} alerts={alerts.data} opened={opened} setOpened={setOpened} back={back} />
      )}
      {view === "system" && <SystemView overview={overview} alerts={alerts.data} back={back} />}
      {view === "alerts" && <AlertsView alerts={alerts} back={back} />}
    </main>
  );
}
