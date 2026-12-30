// Loading, errors and old data, said the same way in every view.
import type { ApiError } from "../api";
import { clock } from "../format";

const TEXTS: Record<string, string> = {
  offline: "Il server non risponde. Controlla la connessione.",
  docker_unavailable: "Docker non risponde. Non vuol dire che i container siano fermi.",
  history_unavailable: "Lo storico non è leggibile in questo momento.",
  timeout: "Il server ci mette troppo a rispondere.",
  too_many_requests: "Troppe richieste. Aspetta un minuto.",
  not_found: "Questo container non c'è più: forse è stato ricreato.",
};

export const errorText = (error: ApiError) => TEXTS[error.code] ?? "Qualcosa è andato storto. I dettagli sono nel log del bot.";

export function Failure({ error, retry }: { error: ApiError; retry: () => void }) {
  return (
    <div role="alert" className="notice">
      <p>{errorText(error)}</p>
      <button type="button" className="link" onClick={retry}>
        Riprova
      </button>
    </div>
  );
}

export function Stale({ error, at }: { error: ApiError | null; at: string | null }) {
  if (!error || !at) return null;
  return (
    <p role="alert" className="notice bad">
      {errorText(error)} Questi dati sono delle {clock(at)}.
    </p>
  );
}

export function Skeleton({ lines, label }: { lines: number; label: string }) {
  return (
    <div role="status" aria-label={label}>
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="skeleton" />
      ))}
    </div>
  );
}
