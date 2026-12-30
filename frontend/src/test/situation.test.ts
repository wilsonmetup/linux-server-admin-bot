import { describe, expect, test } from "vitest";
import { bytes, duration, percentWith, since, stateOf } from "../format";
import { headline, issuesOf, levelOf } from "../situation";
import { alert, alerts, container, list, overview, stopped } from "./data";

const titles = (...args: Parameters<typeof issuesOf>) => issuesOf(...args).map((i) => i.title);

describe("what needs attention", () => {
  test("nothing wrong is said in one line", () => {
    expect(headline(overview(), list(container("api")), alerts())).toBe("Tutto a posto");
    expect(issuesOf(overview(), list(container("api")), alerts())).toEqual([]);
  });

  test("stopped, unhealthy and restarting containers are told, the ones that ended well are not", () => {
    const all = list(
      stopped("worker", 137),
      stopped("migration", 0),
      container("wp", { health: "unhealthy" }),
      container("loop", { state: "restarting" }),
    );
    expect(headline(overview(), all, alerts())).toBe("3 container da sistemare, il server sta bene");
    expect(titles(overview(), all, alerts())).toEqual(["worker è fermo", "wp non supera i controlli", "loop continua a riavviarsi"]);
  });

  test("only the closest to its limit is told, and not twice with its alert", () => {
    const all = list(container("a", { memory_percent: 75 }), container("b", { memory_percent: 96 }));
    expect(titles(overview(), all, alerts())).toEqual(["b è il più vicino al limite"]);
    expect(titles(overview(), all, alerts(alert("container_memory", "shop-b-1")))).toEqual([
      "Memoria alta in shop-b-1",
      "a è il più vicino al limite",
    ]);
  });

  test("a container without a limit of its own is never close to it", () => {
    expect(levelOf(container("a", { memory_percent: 90, memory_limited: false }))).toBe("neutral");
  });

  test("a full disk is told before its alert opens, and once after", () => {
    const full = overview();
    full.system.disk.percent = 99;
    const all = list(container("a"));
    expect(headline(full, all, alerts())).toBe("Container a posto, il server è sotto sforzo");
    expect(titles(full, all, alerts())).toEqual(["Disco quasi pieno"]);
    expect(titles(full, all, alerts(alert("disk")))).toEqual(["Disco quasi pieno"]);
  });

  test("missing data is never told as everything fine", () => {
    expect(headline(overview(false), null, alerts())).toBe("Docker non risponde, il server sta bene");
    expect(headline(overview(), null, alerts())).toBe("Container non disponibili, il server sta bene");
    expect(headline(overview(), list(container("a")), null)).toBe("Container a posto, avvisi non disponibili");
    expect(headline(overview(), list(container("a")), alerts(alert("cpu")))).toBe("Container a posto, il server è sotto sforzo");
  });
});

test.each([
  ["Up 2 hours (healthy)", "2 ore"],
  ["Up About an hour", "1 ora"],
  ["Up About a minute", "1 minuto"],
  ["Exited (1) 3 days ago", "3 giorni"],
  ["Up Less than a second", "meno di 1 secondo"],
  ["Created", null],
])("%s is read as %s", (text, wanted) => expect(since(text)).toBe(wanted));

test("the article follows the number", () => {
  expect([1, 8, 11, 12, 80, 95, 100].map((n) => percentWith("al", n))).toEqual([
    "all'1%", "all'8%", "all'11%", "al 12%", "all'80%", "al 95%", "al 100%",
  ]);
});

test("sizes and times", () => {
  expect([bytes(null), bytes(512), bytes(1536 * 1024 ** 2), bytes(75 * 1024 ** 3)]).toEqual(["non misurato", "512 B", "1,5 GB", "75,0 GB"]);
  expect([duration(90000), duration(3660), duration(30)]).toEqual(["1 giorno e 1 ora", "1 ora e 1 minuto", "0 minuti"]);
  expect([stateOf(stopped("a", 0)), stateOf(stopped("a", 1))]).toEqual(["Terminato", "Fermo"]);
});
