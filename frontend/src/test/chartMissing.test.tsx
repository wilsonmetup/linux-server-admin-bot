// The file of the chart is asked later than the page: without it only the chart must be missing.
import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { forgetSession } from "../api";
import { History } from "../components/History";
import type { TelegramWebApp } from "../telegram";
import { history } from "./data";

vi.mock("../components/Chart", () => {
  throw new TypeError("Failed to fetch dynamically imported module");
});

test("a chart that does not arrive leaves the rest of the page", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  forgetSession();
  window.Telegram = { WebApp: { initData: "signed" } as TelegramWebApp };
  vi.stubGlobal("fetch", (path: string) => Promise.resolve(Response.json(path === "/api/session" ? { token: "t" } : history(10, 20))));
  render(<History metric="cpu" name="CPU" />);
  expect(await screen.findByText(/Il grafico non si è caricato/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Ricarica la pagina" })).toBeTruthy();
  expect(screen.getByRole("group", { name: "Periodo" })).toBeTruthy();
});
