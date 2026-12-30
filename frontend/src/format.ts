// Numbers, sizes and times as they are read in Italian; the times are in the zone of the phone.
import type { Container } from "./types";

const number = (value: number, digits = 0) =>
  value.toLocaleString("it-IT", { maximumFractionDigits: digits, minimumFractionDigits: digits });

export const percent = (value: number | null) => (value === null ? "—" : `${number(value)}%`);

/** "al 95%" but "all'80%": 1, 8 and 11 start with a vowel. */
export function percentWith(word: "al" | "del", value: number | null): string {
  const text = percent(value);
  return /^(8|11?(?!\d))/.test(text) ? `${word}l'${text}` : `${word} ${text}`;
}

export function bytes(value: number | null): string {
  if (value === null) return "non misurato";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${number(value, unit > 2 && value < 100 ? 1 : 0)} ${units[unit]}`;
}

export const spaceOf = (used: number, total: number) => `${bytes(used)} su ${bytes(total)}`;

export const clock = (iso: string) => new Date(iso).toLocaleTimeString("it-IT");

export const moment = (at: string | number) =>
  new Date(at).toLocaleString("it-IT", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

const count = (value: number, one: string, many: string) => `${value} ${value === 1 ? one : many}`;

export function duration(seconds: number): string {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days) return `${count(days, "giorno", "giorni")} e ${count(hours, "ora", "ore")}`;
  if (hours) return `${count(hours, "ora", "ore")} e ${count(minutes, "minuto", "minuti")}`;
  return count(minutes, "minuto", "minuti");
}

const UNITS: Record<string, [string, string]> = {
  second: ["secondo", "secondi"],
  minute: ["minuto", "minuti"],
  hour: ["ora", "ore"],
  day: ["giorno", "giorni"],
  week: ["settimana", "settimane"],
  month: ["mese", "mesi"],
  year: ["anno", "anni"],
};

/** Docker says "Up 2 hours (healthy)" or "Exited (1) About an hour ago". */
export function since(text: string): string | null {
  const found = /(\d+|an?) (second|minute|hour|day|week|month|year)s?\b/i.exec(text);
  const unit = found && UNITS[found[2]!.toLowerCase()];
  if (!found || !unit) return null;
  const amount = Number(found[1]) || 1;
  return /less than/i.test(text) ? `meno di ${count(amount, ...unit)}` : count(amount, ...unit);
}

const STATES: Record<string, string> = {
  running: "Acceso",
  restarting: "In riavvio",
  paused: "In pausa",
  created: "Mai avviato",
  exited: "Fermo",
  dead: "Non recuperabile",
};

export function stateOf(container: Container): string {
  if (container.health === "unhealthy") return "Con problemi";
  if (container.state === "exited" && container.exit_code === 0) return "Terminato";
  return STATES[container.state] ?? container.state;
}
