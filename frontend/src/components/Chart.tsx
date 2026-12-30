// Average line on its min-max band. A time without samples stays empty: the line is never joined across it.
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { moment, percent, percentWith } from "../format";
import type { History, Range } from "../types";

interface Row {
  t: number;
  avg: number | null;
  band: [number, number] | null;
}

const time = (t: number, range: Range) =>
  range === "7d" || range === "30d"
    ? new Date(t).toLocaleDateString("it-IT", { day: "numeric", month: "short" })
    : new Date(t).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });

function Tip({ active, payload }: { active?: boolean; payload?: readonly { payload?: Row }[] }) {
  const row = payload?.[0]?.payload;
  if (!active || !row || row.avg === null || !row.band) return null;
  return (
    <div className="tip">
      {moment(row.t)}
      <br />
      <strong>{percent(row.avg)}</strong> in media, da {percent(row.band[0])} a {percent(row.band[1])}
    </div>
  );
}

export default function Chart({ series, name, limit, range }: { series: History; name: string; limit?: number; range: Range }) {
  const rows: Row[] = series.points.map((p) => ({
    t: Date.parse(p.at),
    avg: p.avg,
    band: p.min === null || p.max === null ? null : [p.min, p.max],
  }));
  const measured = rows.flatMap((r) => (r.band ? [r.band] : []));
  const lowest = Math.min(...measured.map((b) => b[0]));
  const highest = Math.max(...measured.map((b) => b[1]));
  const holes = rows.some((r) => r.avg === null);
  // A value alone between two holes has no line: only a dot can show it
  const alone = (i: number) => rows[i]?.avg !== null && (rows[i - 1]?.avg ?? null) === null && (rows[i + 1]?.avg ?? null) === null;
  return (
    <figure>
      <div className="chart" role="img" aria-label={`${name} in percentuale, da ${percent(lowest)} a ${percent(highest)}`}>
        <ResponsiveContainer width="100%" height={190}>
          <ComposedChart data={rows} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--line)" />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={[Date.parse(series.start), Date.parse(series.end)]}
              tickFormatter={(t: number) => time(t, range)}
              tick={{ fill: "var(--hint)", fontSize: 12 }}
              stroke="var(--line)"
              minTickGap={32}
            />
            <YAxis
              domain={[0, 100]}
              ticks={[0, 50, 100]}
              width={42}
              unit="%"
              tick={{ fill: "var(--hint)", fontSize: 12 }}
              stroke="var(--line)"
            />
            <Tooltip content={<Tip />} isAnimationActive={false} />
            {limit !== undefined && <ReferenceLine y={limit} stroke="var(--bad)" strokeDasharray="5 4" />}
            <Area dataKey="band" stroke="none" fill="var(--data)" fillOpacity={0.2} isAnimationActive={false} activeDot={false} />
            <Line
              dataKey="avg"
              stroke="var(--data)"
              strokeWidth={2}
              isAnimationActive={false}
              dot={({ key, cx, cy, index }) => (alone(index) ? <circle key={key} cx={cx} cy={cy} r={2} fill="var(--data)" /> : <g key={key} />)}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="hint small">
        Linea: media. Fascia: minimo e massimo.
        {limit !== undefined && ` Tratteggio: avviso ${percentWith("al", limit)}.`}
        {holes && " Dove è vuoto non ci sono misure."}
      </figcaption>
    </figure>
  );
}
