import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { forgetSession } from "../api";
import { App } from "../App";
import type { TelegramWebApp } from "../telegram";
import { alerts, container, history, list, overview, stopped } from "./data";

type Reply = object | number | "never" | "offline";
let replies: Record<string, Reply>;
let calls: { path: string; auth: string | null }[];

function serve(path: string, init?: RequestInit): Promise<Response> {
  calls.push({ path, auth: new Headers(init?.headers).get("Authorization") });
  const key = Object.keys(replies).filter((k) => path.startsWith(k)).sort((a, b) => b.length - a.length)[0];
  const reply = key === undefined ? 404 : replies[key]!;
  if (reply === "never") return new Promise(() => {});
  if (reply === "offline") return Promise.reject(new TypeError("Failed to fetch"));
  if (typeof reply === "number")
    return Promise.resolve(Response.json({ error: reply === 503 ? "docker_unavailable" : "x" }, { status: reply }));
  return Promise.resolve(Response.json(reply));
}

beforeEach(() => {
  forgetSession();
  calls = [];
  window.Telegram = {
    WebApp: { initData: "signed", colorScheme: "light", ready() {}, expand() {}, close: vi.fn(), onEvent() {} } as TelegramWebApp,
  };
  replies = {
    "/api/session": { token: "t1" },
    "/api/overview": overview(),
    "/api/containers": list(container("api"), stopped("worker", 137), container("wp", { health: "unhealthy" })),
    "/api/containers/": { ...container("api"), network_received_bytes: 2048, network_sent_bytes: 1, processes: 4 },
    "/api/alerts": alerts(),
    "/api/history": history(10, 20, null, 30),
  };
  vi.stubGlobal("fetch", serve);
});

const asked = (path: string) => calls.filter((c) => c.path.startsWith(path)).length;
const open = async (name: RegExp) => userEvent.click(await screen.findByRole("button", { name }));

test("shows the problems first, then the server", async () => {
  render(<App />);
  expect(await screen.findByRole("heading", { level: 1, name: "2 container da sistemare, il server sta bene" })).toBeTruthy();
  expect(screen.getByRole("button", { name: /^CPU\s*23%/ })).toBeTruthy();
  expect(asked("/api/session")).toBe(1);
  expect(calls.filter((c) => c.path !== "/api/session").every((c) => c.auth === "Bearer t1")).toBe(true);
});

test("says it is loading", () => {
  replies["/api/overview"] = "never";
  render(<App />);
  expect(screen.getByRole("status", { name: "Carico la situazione" })).toBeTruthy();
});

test("says the server does not answer, and tries again", async () => {
  replies["/api/overview"] = "offline";
  render(<App />);
  expect(await screen.findByText(/Il server non risponde/)).toBeTruthy();
  replies["/api/overview"] = overview();
  await open(/Riprova/);
  expect(await screen.findByText(/2 container da sistemare/)).toBeTruthy();
});

test("keeps the old data when an update fails, and says they are old", async () => {
  render(<App />);
  await screen.findByText(/2 container da sistemare/);
  replies["/api/overview"] = "offline";
  await open(/Aggiorna/);
  expect(await screen.findByText(/Questi dati sono delle/)).toBeTruthy();
});

test("alerts that stop answering are not told as fine", async () => {
  replies["/api/containers"] = list(container("api"));
  render(<App />);
  await screen.findByRole("heading", { level: 1, name: "Tutto a posto" });
  replies["/api/alerts"] = 429;
  await open(/Aggiorna/);
  expect(await screen.findByRole("heading", { level: 1, name: "Container a posto, avvisi non disponibili" })).toBeTruthy();
});

test("with Docker down it does not say that all is fine", async () => {
  replies["/api/overview"] = overview(false);
  replies["/api/containers"] = 503;
  render(<App />);
  expect(await screen.findByRole("heading", { level: 1, name: "Docker non risponde, il server sta bene" })).toBeTruthy();
  await open(/^Container/);
  expect(await screen.findByText(/Docker non risponde\. Non vuol dire/)).toBeTruthy();
});

test("a server without containers has its own text", async () => {
  replies["/api/containers"] = list();
  render(<App />);
  await open(/0 container/);
  expect(await screen.findByText("Su questo server non ci sono container.")).toBeTruthy();
});

test("finds and filters the containers, and shows their state", async () => {
  render(<App />);
  await open(/3 container/);
  expect(screen.getByRole("button", { name: /worker\s*Fermo/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: /wp\s*Con problemi/ })).toBeTruthy();
  await open(/Da guardare/);
  expect(screen.queryByRole("button", { name: /^api/ })).toBeNull();
  await userEvent.type(screen.getByRole("searchbox"), "zzz");
  expect(screen.getByText("Nessun container con questo nome o stato.")).toBeTruthy();
});

test("opens the detail of a container with its own history", async () => {
  render(<App />);
  await open(/3 container/);
  await open(/^api/);
  expect(await screen.findByText("Rete ricevuta")).toBeTruthy();
  expect(screen.getByText("2 KB")).toBeTruthy();
  await waitFor(() => expect(asked("/api/history?metric=container_memory&range=24h&container=shop-api-1")).toBe(1));
});

test("the keyboard finds its place again, going and coming back", async () => {
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  render(<App />);
  await open(/Apri wp/);
  expect(document.activeElement?.getAttribute("aria-expanded")).toBe("true");
  expect(scroll).toHaveBeenCalledTimes(1);
  await open(/Situazione/);
  expect(document.activeElement?.textContent).toBe("Apri wp");
  await open(/Aggiorna/);
  expect(document.activeElement?.textContent).toBe("Aggiorna");
});

test("changes the time of the chart, and tells about the holes", async () => {
  render(<App />);
  await open(/^CPU/);
  expect(await screen.findByText(/Dove è vuoto non ci sono misure/)).toBeTruthy();
  expect(screen.getByRole("img", { name: "CPU in percentuale, da 10% a 30%" })).toBeTruthy();
  const line = await waitFor(() => document.querySelector(".recharts-line-curve")!.getAttribute("d")!);
  expect(line.match(/M/g)).toHaveLength(2);
  const times = within(screen.getByRole("group", { name: "Periodo" }));
  await userEvent.click(times.getByRole("button", { name: "7 giorni" }));
  expect(times.getByRole("button", { name: "7 giorni" }).getAttribute("aria-pressed")).toBe("true");
  await waitFor(() => expect(asked("/api/history?metric=cpu&range=7d")).toBe(1));
});

test("a new history says it is empty, without a chart", async () => {
  replies["/api/history"] = history();
  render(<App />);
  await open(/^Disco/);
  expect(await screen.findByText(/Nessun dato in questo periodo/)).toBeTruthy();
  expect(document.querySelector(".chart")).toBeNull();
});

test.each([
  [403, "Accesso non consentito"],
  [401, "Sessione scaduta"],
])("a login refused with %i explains why", async (status, title) => {
  replies["/api/session"] = status;
  render(<App />);
  expect(await screen.findByRole("heading", { name: title })).toBeTruthy();
});

test("an expired session is opened again once", async () => {
  render(<App />);
  await screen.findByText(/2 container/);
  replies["/api/overview"] = 401;
  replies["/api/session"] = 401;
  await open(/Aggiorna/);
  expect(await screen.findByRole("heading", { name: "Sessione scaduta" })).toBeTruthy();
  expect(asked("/api/session")).toBe(2);
  document.dispatchEvent(new Event("visibilitychange"));
  await new Promise((r) => setTimeout(r, 50));
  expect(asked("/api/session")).toBe(2);
});

test("outside Telegram it asks nothing to the server", () => {
  window.Telegram = undefined;
  render(<App />);
  expect(screen.getByRole("heading", { name: "Aprila da Telegram" })).toBeTruthy();
  expect(calls).toEqual([]);
});

test("the alerts say what is not saved", async () => {
  render(<App />);
  await open(/Avvisi: nessuno aperto/);
  expect(await screen.findByText("Nessun avviso aperto.")).toBeTruthy();
  expect(screen.getByText(/ricorda solo quelli da quando si è acceso/)).toBeTruthy();
});
