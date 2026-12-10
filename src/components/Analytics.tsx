import type { ReactNode } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Point } from "../types";
import { caveats, number } from "../data/analytics";
export function StatCard({
  label,
  value,
  note,
}: {
  label: string;
  value: string;
  note: string;
}) {
  return (
    <article className="stat-card">
      <div className="stat-top">{label}</div>
      <div className="stat-value">{value}</div>
      <p className="stat-note">{note}</p>
    </article>
  );
}
export function Panel({
  title,
  kicker,
  note,
  children,
}: {
  title: string;
  kicker?: string;
  note?: string;
  children: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          {kicker && <div className="eyebrow">{kicker}</div>}
          <h2>{title}</h2>
          {note && <p className="panel-subtitle">{note}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}
export function Chart({
  data,
  kind = "bar",
  label,
}: {
  data: Point[];
  kind?: "bar" | "area";
  label: string;
}) {
  const tip = (
    <Tooltip
      cursor={{ fill: "#345b4510" }}
      contentStyle={{
        background: "#ffffff",
        border: "1px solid #d8dfd6",
        color: "#24352c",
        borderRadius: 4,
      }}
      formatter={(v) => [number(Number(v)), "Records"]}
    />
  );
  return (
    <>
      <div
        className={`chart ${kind}`}
        style={
          kind === "bar"
            ? { height: Math.max(300, data.length * 42 + 40) }
            : undefined
        }
        role="img"
        aria-label={label}
      >
        <ResponsiveContainer width="100%" height="100%">
          {kind === "area" ? (
            <AreaChart
              data={data}
              margin={{ left: 0, right: 12, top: 20, bottom: 0 }}
              accessibilityLayer
            >
              <CartesianGrid stroke="#e3e8e1" vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fill: "#657267", fontSize: 12 }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                width={45}
                tick={{ fill: "#657267", fontSize: 11 }}
                tickFormatter={(v) => `${v / 1000}k`}
                axisLine={false}
                tickLine={false}
              />
              {tip}
              <Area
                isAnimationActive={false}
                type="monotone"
                dataKey="count"
                stroke="#347256"
                fill="#347256"
                fillOpacity={0.08}
                strokeWidth={2.5}
                dot={{ r: 3, fill: "#347256" }}
              />
            </AreaChart>
          ) : (
            <BarChart
              data={data}
              layout="vertical"
              margin={{ left: 0, right: 24, top: 10, bottom: 0 }}
              accessibilityLayer
            >
              <CartesianGrid stroke="#e3e8e1" horizontal={false} />
              <XAxis
                type="number"
                tick={{ fill: "#657267", fontSize: 11 }}
                tickFormatter={(v) => (v >= 1000 ? `${v / 1000}k` : String(v))}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                type="category"
                dataKey="name"
                width={140}
                tickFormatter={(value) =>
                  String(value).length > 26
                    ? `${String(value).slice(0, 24)}…`
                    : String(value)
                }
                tick={{ fill: "#46594a", fontSize: 11 }}
                axisLine={false}
                tickLine={false}
              />
              {tip}
              <Bar
                isAnimationActive={false}
                dataKey="count"
                fill="#6e967d"
                barSize={14}
                radius={[0, 2, 2, 0]}
              />
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
      <details className="data-table">
        <summary>View chart data</summary>
        <table>
          <caption>{label}</caption>
          <thead>
            <tr>
              <th scope="col">Category</th>
              <th scope="col">Records</th>
            </tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.name}>
                <th scope="row">{d.name}</th>
                <td>{number(d.count)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  );
}
export function Methodology({
  items = caveats,
}: {
  items?: [string, string][];
}) {
  return (
    <section id="methodology" className="methodology">
      <div className="section-heading">
        <span className="eyebrow">READ THE FINE PRINT</span>
        <h2>Methodology and limitations.</h2>
      </div>
      <div className="method-grid">
        {items.map(([title, text], i) => (
          <article key={title}>
            <span className="index">0{i + 1}</span>
            <h3>{title}</h3>
            <p>{text}</p>
          </article>
        ))}
      </div>
    </section>
  );
}
