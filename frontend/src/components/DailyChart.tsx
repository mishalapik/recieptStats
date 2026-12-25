import type { DailySpendingPoint } from "../types/api";

interface DailyChartProps {
  data: DailySpendingPoint[];
}

export function DailyChart({ data }: DailyChartProps) {
  if (data.length === 0) {
    return <div className="empty-state">За выбранный период трат нет.</div>;
  }

  const width = 680;
  const height = 190;
  const padLeft = 58;
  const padRight = 16;
  const padTop = 14;
  const padBottom = 30;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const maxVal = Math.max(...data.map((d) => d.total), 500);
  const niceMax = Math.ceil(maxVal / 500) * 500;
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  const step = plotW / data.length;
  const barW = Math.min(38, Math.max(8, step * 0.52));
  const labelStep = data.length > 10 ? Math.ceil(data.length / 10) : 1;

  return (
    <div className="svg-chart-wrap">
      <svg className="chart-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Траты по дням">
        {ticks.map((t) => {
          const y = padTop + plotH - t * plotH;
          const val = Math.round(niceMax * t);
          return (
            <g key={t}>
              <line
                x1={padLeft}
                y1={y}
                x2={width - padRight}
                y2={y}
                stroke="#E5E1D8"
                strokeWidth={1}
              />
              <text
                x={padLeft - 8}
                y={y + 4}
                textAnchor="end"
                fontFamily="IBM Plex Mono, monospace"
                fontSize={10}
                fill="#6E6A63"
              >
                {val} ₽
              </text>
            </g>
          );
        })}

        {data.map((d, idx) => {
          const barH = Math.max(2, (d.total / niceMax) * plotH);
          const x = padLeft + idx * step + (step - barW) / 2;
          const y = padTop + plotH - barH;
          const shortDate = `${d.date.slice(8, 10)}.${d.date.slice(5, 7)}`;
          const showLabel = idx % labelStep === 0;

          return (
            <g key={d.date}>
              <title>{`${d.date}: ${Math.round(d.total)} ₽ (${d.items_count} поз.)`}</title>
              <rect x={x} y={y} width={barW} height={barH} fill="#141413" />
              {showLabel && (
                <text
                  x={x + barW / 2}
                  y={height - 10}
                  textAnchor="middle"
                  fontFamily="IBM Plex Mono, monospace"
                  fontSize={10}
                  fill="#6E6A63"
                >
                  {shortDate}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
