import { telegram } from "../telegram";

const REASONS = {
  outside: ["Aprila da Telegram", "Questa pagina funziona solo dentro Telegram: scrivi /app al bot e premi il pulsante."],
  forbidden: ["Accesso non consentito", "Il tuo utente Telegram non è fra quelli abilitati a questo bot."],
  expired: ["Sessione scaduta", "Per sicurezza l'accesso dura poco. Chiudi e riapri la Mini App dal bot."],
} as const;

export function Blocked({ reason }: { reason: keyof typeof REASONS }) {
  const [title, text] = REASONS[reason];
  return (
    <main className="app">
      <h1>{title}</h1>
      <p className="hint gap">{text}</p>
      {reason !== "outside" && (
        <button type="button" className="link" onClick={() => telegram()?.close()}>
          Chiudi
        </button>
      )}
    </main>
  );
}
