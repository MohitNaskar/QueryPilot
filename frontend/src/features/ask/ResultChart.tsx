import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from 'recharts'
import { axisTitle, formatExact, formatLabel, formatTick, niceScale } from '../../lib/chartFormat'
import type { ChartSpec, ResultRow } from '../../services/types'

type BarSpec = Extract<ChartSpec, { kind: 'bar' }>
type LineSpec = Extract<ChartSpec, { kind: 'line' }>

const ROW_HEIGHT = 48
const TEXT = { fill: 'var(--color-ink)', fontSize: 13, fontFamily: 'var(--font-sans)' }
const GRID = { stroke: 'var(--color-sage)', strokeOpacity: 0.6 }

function Figure({
  title,
  summary,
  height,
  note,
  children,
}: {
  title: string
  summary: string
  height: number
  note?: string
  children: React.ReactElement
}) {
  return (
    <figure>
      <figcaption className="mb-2 font-medium">{title}</figcaption>
      <div
        role="img"
        aria-label={`${summary} The same figures are in the results table.`}
        style={{ height }}
        className="rounded-md border border-ink-soft bg-raised p-2"
      >
        <ResponsiveContainer width="100%" height="100%">
          {children}
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-sm text-ink-soft">
        {note ? `${note} ` : ''}The exact figures are in the results table below.
      </p>
    </figure>
  )
}

/** Bars compare categories. Exact value labels and an ink outline keep meaning off colour. */
function BarView({ spec, rows }: { spec: BarSpec; rows: ResultRow[] }) {
  const data = rows.map((row) => {
    const value = Number(row[spec.valueKey])
    return { name: String(row[spec.categoryKey]), value, label: formatExact(spec.unit, value) }
  })
  // A tidy axis with room on the left for a negative bar and its label.
  const scale = niceScale(
    Math.min(...data.map((d) => d.value)),
    Math.max(...data.map((d) => d.value)),
  )
  const valueTitle = axisTitle(spec.valueLabel, spec.unit)

  return (
    <Figure
      title={spec.title}
      summary={`Bar chart of ${valueTitle} by ${spec.categoryLabel.toLowerCase()}: ${data
        .map((d) => `${d.name} ${d.label}`)
        .join('; ')}.`}
      height={72 + data.length * ROW_HEIGHT}
      note={
        spec.highlight
          ? `Darkest bar: ${spec.highlight}, the answer to your question. Every bar shows its value.`
          : undefined
      }
    >
      <BarChart
        data={data}
        layout="vertical"
        margin={{ top: 4, right: 76, bottom: 28, left: 8 }}
        barCategoryGap="22%"
      >
        <CartesianGrid horizontal={false} {...GRID} />
        <XAxis
          type="number"
          domain={[scale.min, scale.max]}
          ticks={scale.ticks}
          tickFormatter={(value: number) => formatTick(spec.unit, value)}
          tick={TEXT}
          label={{ value: valueTitle, position: 'insideBottom', offset: -16, style: TEXT }}
        />
        <YAxis
          type="category"
          dataKey="name"
          width={148}
          tickLine={false}
          axisLine={false}
          tick={TEXT}
          label={{
            value: spec.categoryLabel,
            angle: -90,
            position: 'insideLeft',
            offset: 8,
            style: { ...TEXT, textAnchor: 'middle' },
          }}
        />
        <ReferenceLine x={0} stroke="var(--color-ink)" />
        <Bar dataKey="value" isAnimationActive={false} strokeWidth={1.5}>
          {data.map((d) => (
            <Cell
              key={d.name}
              className={d.name === spec.highlight ? 'fill-ink stroke-ink' : 'fill-sage stroke-ink'}
            />
          ))}
          <LabelList dataKey="label" position="right" style={{ ...TEXT, fontSize: 14 }} />
        </Bar>
      </BarChart>
    </Figure>
  )
}

/** A line shows change over an ordered axis such as time. Every point is labelled. */
function LineView({ spec, rows }: { spec: LineSpec; rows: ResultRow[] }) {
  const data = rows.map((row) => {
    const value = Number(row[spec.yKey])
    return {
      name: String(row[spec.xKey]),
      value,
      label: formatLabel(spec.unit, value),
      exact: formatExact(spec.unit, value),
    }
  })
  const yTitle = axisTitle(spec.yLabel, spec.unit)

  return (
    <Figure
      title={spec.title}
      summary={`Line chart of ${yTitle} by ${spec.xLabel.toLowerCase()}: ${data
        .map((d) => `${d.name} ${d.exact}`)
        .join('; ')}.`}
      height={320}
    >
      <LineChart data={data} margin={{ top: 28, right: 40, bottom: 30, left: 8 }}>
        <CartesianGrid vertical={false} {...GRID} />
        <XAxis
          dataKey="name"
          tick={TEXT}
          tickMargin={6}
          interval={0}
          label={{ value: spec.xLabel, position: 'insideBottom', offset: -18, style: TEXT }}
        />
        <YAxis
          domain={[0, 'auto']}
          width={72}
          tick={TEXT}
          tickFormatter={(value: number) => formatTick(spec.unit, value)}
          label={{
            value: yTitle,
            angle: -90,
            position: 'insideLeft',
            offset: -2,
            style: { ...TEXT, textAnchor: 'middle' },
          }}
        />
        <Line
          type="monotone"
          dataKey="value"
          stroke="var(--color-ink)"
          strokeWidth={2.5}
          isAnimationActive={false}
          dot={{ r: 5, fill: 'var(--color-ink)', stroke: 'var(--color-raised)', strokeWidth: 2 }}
        >
          <LabelList dataKey="label" position="top" offset={10} style={TEXT} />
        </Line>
      </LineChart>
    </Figure>
  )
}

export function ResultChart({ spec, rows }: { spec: ChartSpec; rows: ResultRow[] }) {
  if (spec.kind === 'bar') return <BarView spec={spec} rows={rows} />
  if (spec.kind === 'line') return <LineView spec={spec} rows={rows} />
  return null
}
