import { formatCurrency, formatInteger, formatSignedPercent } from '../../lib/format'
import type {
  ApprovalInfo,
  ChartSpec,
  ResultColumn,
  ResultRow,
  RunStatus,
  ScenarioId,
  ScenarioInfo,
  SqlAttempt,
  TrailDetail,
  TrailStep,
} from '../types'

export interface ScenarioOutcome {
  status: RunStatus
  finding?: string
  attempts: SqlAttempt[]
  columns?: ResultColumn[]
  rows?: ResultRow[]
  chart?: ChartSpec
  /** Why there is no chart, shown under the table. */
  noChartReason?: string
  blocked?: { rule: string; explanation: string }
  error?: { title: string; message: string }
  approval?: ApprovalInfo
  executionMs?: number
  trail: TrailStep[]
}

export interface ScenarioSpec extends ScenarioInfo {
  needsApproval: boolean
  /** How long the "executing" stage lasts. Long values make the run cancellable for review. */
  executeMs?: number
  build(): ScenarioOutcome
  afterApproval?(decider: string): ScenarioOutcome
}

const Q2 = 'Q2: Apr–Jun 2026'
const Q3 = 'Q3: Jul–Sep 2026'
// In sentences the quarter reads better with its dates in brackets.
const Q2_TEXT = 'Q2 (Apr–Jun 2026)'
const Q3_TEXT = 'Q3 (Jul–Sep 2026)'

// ---- Trail helpers --------------------------------------------------------------------

const pass = (text: string): TrailDetail => ({ text, outcome: 'pass' })
const fail = (text: string): TrailDetail => ({ text, outcome: 'fail' })
const warn = (text: string): TrailDetail => ({ text, outcome: 'warn' })
const info = (text: string): TrailDetail => ({ text, outcome: 'info' })

const step = (
  id: TrailStep['id'],
  state: TrailStep['state'],
  summary: string,
  details: TrailDetail[] = [],
): TrailStep => ({ id, state, summary, details })

const generated = (tables: string[], attempt = 1): TrailStep =>
  step('generated', 'done', attempt > 1 ? `SQL drafted (attempt ${attempt})` : 'SQL drafted', [
    info('Drafted from your question and the schema'),
    info(`Tables used: ${tables.join(', ')}`),
    info(`Attempts: ${attempt}`),
  ])

interface CheckOverrides {
  readOnly?: TrailDetail
  sensitive?: TrailDetail
  cost?: TrailDetail
}

function checks({ readOnly, sensitive, cost }: CheckOverrides = {}): TrailDetail[] {
  return [
    pass('Single statement'),
    readOnly ?? pass('Read-only: SELECT statements only'),
    pass('Tables are on the allow-list'),
    sensitive ?? pass('No sensitive columns selected'),
    pass('Row limit applied (LIMIT 100)'),
    cost ?? pass('Estimated cost is within the limit'),
  ]
}

function validated(details: TrailDetail[], extra = ''): TrailStep {
  const passed = details.filter((d) => d.outcome === 'pass').length
  const needsReview = details.filter((d) => d.outcome === 'warn').length
  const failed = details.filter((d) => d.outcome === 'fail').length
  if (failed > 0) {
    return step('validated', 'blocked', 'Failed validation, statement not run', details)
  }
  const summary = needsReview
    ? `${passed} of ${details.length} checks passed, ${needsReview} need review`
    : `All ${details.length} checks passed`
  return step('validated', 'done', summary + extra, details)
}

const executed = (ms: number, rows: number, extra: TrailDetail[] = []): TrailStep =>
  step('executed', 'done', `Ran read-only in ${ms} ms · ${rows} ${rows === 1 ? 'row' : 'rows'}`, [
    info('Read-only database role'),
    info('Statement timeout: 30 s'),
    info('Row limit: 100'),
    ...extra,
  ])

const round1 = (value: number) => Math.round(value * 10) / 10

// ---- Success: revenue growth ----------------------------------------------------------

const CATEGORY_REVENUE = [
  { category: 'Electronics', q2: 1_204_500, q3: 1_386_900 },
  { category: 'Home & Garden', q2: 412_300, q3: 541_800 },
  { category: 'Apparel', q2: 689_200, q3: 742_100 },
  { category: 'Sports & Outdoors', q2: 298_400, q3: 351_700 },
  { category: 'Beauty', q2: 355_100, q3: 349_800 },
]

export const REVENUE_QUESTION =
  'Which product category had the highest revenue growth over the last quarter?'

const REVENUE_SQL = `WITH quarterly AS (
  SELECT
    c.name AS category,
    SUM(oi.quantity * oi.unit_price) FILTER (
      WHERE o.ordered_at >= DATE '2026-04-01' AND o.ordered_at < DATE '2026-07-01'
    ) AS q2_revenue,
    SUM(oi.quantity * oi.unit_price) FILTER (
      WHERE o.ordered_at >= DATE '2026-07-01' AND o.ordered_at < DATE '2026-10-01'
    ) AS q3_revenue
  FROM order_items oi
  JOIN orders o ON o.id = oi.order_id
  JOIN products p ON p.id = oi.product_id
  JOIN categories c ON c.id = p.category_id
  WHERE o.status = 'completed'
    AND o.ordered_at >= DATE '2026-04-01'
    AND o.ordered_at < DATE '2026-10-01'
  GROUP BY c.name
)
SELECT
  category,
  q2_revenue,
  q3_revenue,
  ROUND((q3_revenue - q2_revenue) / q2_revenue * 100, 1) AS growth_pct
FROM quarterly
ORDER BY growth_pct DESC
LIMIT 100;`

function successOutcome(): ScenarioOutcome {
  // Growth is derived from the raw revenue so the finding, chart and table always agree.
  const rows = CATEGORY_REVENUE.map((r) => ({
    category: r.category,
    q2_revenue: r.q2,
    q3_revenue: r.q3,
    growth_pct: round1(((r.q3 - r.q2) / r.q2) * 100),
  })).sort((a, b) => b.growth_pct - a.growth_pct)

  const [top, second, third] = rows
  const decliner = rows.find((r) => r.growth_pct < 0)
  const finding =
    `${top.category} had the highest revenue growth: ${formatSignedPercent(top.growth_pct)} ` +
    `from ${Q2_TEXT} to ${Q3_TEXT} (${formatCurrency(top.q2_revenue)} → ${formatCurrency(top.q3_revenue)}). ` +
    `${second.category} (${formatSignedPercent(second.growth_pct)}) and ` +
    `${third.category} (${formatSignedPercent(third.growth_pct)}) followed.` +
    (decliner
      ? ` ${decliner.category} was the only category that declined (${formatSignedPercent(decliner.growth_pct)}).`
      : '')

  return {
    status: 'success',
    finding,
    attempts: [{ sql: REVENUE_SQL }],
    columns: [
      { key: 'category', label: 'Category', kind: 'text' },
      { key: 'q2_revenue', label: 'Q2 revenue (Apr–Jun 2026)', kind: 'currency' },
      { key: 'q3_revenue', label: 'Q3 revenue (Jul–Sep 2026)', kind: 'currency' },
      { key: 'growth_pct', label: 'Growth', kind: 'percent' },
    ],
    rows,
    chart: {
      kind: 'bar',
      title: `Revenue growth by category, ${Q3} vs ${Q2}`,
      categoryKey: 'category',
      categoryLabel: 'Product category',
      valueKey: 'growth_pct',
      valueLabel: 'Revenue growth',
      unit: 'percent',
      highlight: top.category,
    },
    executionMs: 412,
    trail: [
      generated(['orders', 'order_items', 'products', 'categories']),
      validated(checks()),
      executed(412, rows.length),
    ],
  }
}

// ---- Trend (line) and single value (number) -------------------------------------------

const TREND_QUESTION = 'How has monthly revenue trended from April to September 2026?'
const TOTAL_QUESTION = 'What was total completed revenue in Q3 2026?'

const sumOf = (values: number[]) => values.reduce((total, value) => total + value, 0)
const Q2_TOTAL = sumOf(CATEGORY_REVENUE.map((r) => r.q2))
const Q3_TOTAL = sumOf(CATEGORY_REVENUE.map((r) => r.q3))

// The last month of each quarter is the remainder, so the months always add up to the same
// category totals used by the growth answer.
const MONTHLY = [
  { month: 'Apr 2026', revenue: 942_100 },
  { month: 'May 2026', revenue: 988_400 },
  { month: 'Jun 2026', revenue: Q2_TOTAL - 942_100 - 988_400 },
  { month: 'Jul 2026', revenue: 1_071_600 },
  { month: 'Aug 2026', revenue: 1_118_200 },
  { month: 'Sep 2026', revenue: Q3_TOTAL - 1_071_600 - 1_118_200 },
]

function trendOutcome(): ScenarioOutcome {
  const rows = MONTHLY.map((entry, index) => ({
    month: entry.month,
    revenue: entry.revenue,
    change_pct:
      index === 0
        ? null
        : round1(((entry.revenue - MONTHLY[index - 1].revenue) / MONTHLY[index - 1].revenue) * 100),
  }))
  const first = rows[0]
  const last = rows[rows.length - 1]
  const changes = rows.slice(1).map((row) => row.change_pct as number)
  const best = rows
    .slice(1)
    .reduce((a, b) => ((b.change_pct as number) > (a.change_pct as number) ? b : a))
  const totalChange = round1(((last.revenue - first.revenue) / first.revenue) * 100)
  const quarterChange = round1(((Q3_TOTAL - Q2_TOTAL) / Q2_TOTAL) * 100)

  return {
    status: 'success',
    finding:
      `Monthly revenue ${changes.every((c) => c > 0) ? 'rose every month' : 'changed month to month'}, ` +
      `from ${formatCurrency(first.revenue as number)} in ${first.month} to ${formatCurrency(last.revenue as number)} in ${last.month} ` +
      `(${formatSignedPercent(totalChange)}). The biggest monthly gain was ${best.month} (${formatSignedPercent(best.change_pct as number)}). ` +
      `That puts ${Q3_TEXT} at ${formatCurrency(Q3_TOTAL)}, ${formatSignedPercent(quarterChange)} on ${Q2_TEXT} (${formatCurrency(Q2_TOTAL)}).`,
    attempts: [
      {
        sql: `SELECT
  date_trunc('month', o.ordered_at)::date AS month,
  SUM(oi.quantity * oi.unit_price) AS revenue
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE o.status = 'completed'
  AND o.ordered_at >= DATE '2026-04-01'
  AND o.ordered_at < DATE '2026-10-01'
GROUP BY 1
ORDER BY 1
LIMIT 100;`,
      },
    ],
    columns: [
      { key: 'month', label: 'Month', kind: 'text' },
      { key: 'revenue', label: 'Revenue', kind: 'currency' },
      { key: 'change_pct', label: 'Change vs previous month', kind: 'percent' },
    ],
    rows,
    chart: {
      kind: 'line',
      title: 'Monthly completed revenue, April to September 2026',
      xKey: 'month',
      xLabel: 'Month',
      yKey: 'revenue',
      yLabel: 'Revenue',
      unit: 'currency',
    },
    executionMs: 318,
    trail: [generated(['orders', 'order_items']), validated(checks()), executed(318, rows.length)],
  }
}

function singleValueOutcome(): ScenarioOutcome {
  const change = round1(((Q3_TOTAL - Q2_TOTAL) / Q2_TOTAL) * 100)
  return {
    status: 'success',
    finding:
      `Total completed revenue in ${Q3_TEXT} was ${formatCurrency(Q3_TOTAL)}, ` +
      `${formatSignedPercent(change)} compared with ${Q2_TEXT} (${formatCurrency(Q2_TOTAL)}).`,
    attempts: [
      {
        sql: `SELECT SUM(oi.quantity * oi.unit_price) AS revenue
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE o.status = 'completed'
  AND o.ordered_at >= DATE '2026-07-01'
  AND o.ordered_at < DATE '2026-10-01'
LIMIT 1;`,
      },
    ],
    columns: [
      { key: 'period', label: 'Period', kind: 'text' },
      { key: 'revenue', label: 'Completed revenue', kind: 'currency' },
    ],
    rows: [{ period: Q3, revenue: Q3_TOTAL }],
    chart: {
      kind: 'number',
      title: `Completed revenue, ${Q3}`,
      valueKey: 'revenue',
      valueLabel: 'Completed revenue',
      unit: 'currency',
      caption: `${formatSignedPercent(change)} vs ${Q2} (${formatCurrency(Q2_TOTAL)})`,
    },
    executionMs: 226,
    trail: [generated(['orders', 'order_items']), validated(checks()), executed(226, 1)],
  }
}

// ---- Retried and corrected ------------------------------------------------------------

const ORDERS_BY_COUNTRY_QUESTION =
  'How many completed orders did each customer country place in Q3 2026?'

const COUNTRY_SQL_BAD = `SELECT c.region, COUNT(*) AS orders
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status = 'completed'
  AND o.ordered_at >= DATE '2026-07-01' AND o.ordered_at < DATE '2026-10-01'
GROUP BY c.region
ORDER BY orders DESC
LIMIT 5;`

const COUNTRY_SQL_GOOD = COUNTRY_SQL_BAD.replaceAll('c.region', 'c.country')

function retriedOutcome(): ScenarioOutcome {
  const rows = [
    { country: 'United States', orders: 18_420 },
    { country: 'United Kingdom', orders: 4_215 },
    { country: 'Germany', orders: 3_380 },
    { country: 'Canada', orders: 2_964 },
    { country: 'India', orders: 2_157 },
  ]
  const rest = rows.slice(1).reduce((sum, r) => sum + r.orders, 0)
  return {
    status: 'retried',
    finding:
      `Customers in the United States placed the most completed orders in ${Q3_TEXT}: ` +
      `${formatInteger(rows[0].orders)}, more than the next four countries combined (${formatInteger(rest)}).`,
    attempts: [
      {
        sql: COUNTRY_SQL_BAD,
        error:
          'column c.region does not exist (position 12). Hint: Perhaps you meant to reference the column "c.country".',
      },
      { sql: COUNTRY_SQL_GOOD },
    ],
    columns: [
      { key: 'country', label: 'Customer country', kind: 'text' },
      { key: 'orders', label: 'Completed orders', kind: 'integer' },
    ],
    rows,
    chart: {
      kind: 'bar',
      title: `Completed orders by customer country, ${Q3}`,
      categoryKey: 'country',
      categoryLabel: 'Customer country',
      valueKey: 'orders',
      valueLabel: 'Completed orders',
      unit: 'integer',
      highlight: 'United States',
    },
    executionMs: 295,
    trail: [
      generated(['orders', 'customers'], 2),
      validated(checks(), ' (both attempts)'),
      step('executed', 'done', 'Attempt 1 failed, attempt 2 ran in 295 ms · 5 rows', [
        fail('Attempt 1 failed in 38 ms: column c.region does not exist'),
        pass('Corrected: used customers.country (retry 1 of 2)'),
        pass('Attempt 2 returned 5 rows in 295 ms'),
        info('Read-only database role · statement timeout 30 s · row limit 100'),
      ]),
    ],
  }
}

// ---- Approval -------------------------------------------------------------------------

const TOP_CUSTOMERS_QUESTION =
  'Who are our top 5 customers by lifetime spend, with their email addresses?'

const TOP_CUSTOMERS_SQL = `SELECT
  c.full_name,
  c.email,
  ROUND(SUM(oi.quantity * oi.unit_price), 2) AS lifetime_spend
FROM customers c
JOIN orders o ON o.customer_id = c.id
JOIN order_items oi ON oi.order_id = o.id
WHERE o.status = 'completed'
GROUP BY c.id, c.full_name, c.email
ORDER BY lifetime_spend DESC
LIMIT 5;`

function awaitingOutcome(): ScenarioOutcome {
  const reason =
    'Selects sensitive columns (customers.full_name, customers.email) and scans about 2.1 million rows.'
  return {
    status: 'awaiting_approval',
    attempts: [{ sql: TOP_CUSTOMERS_SQL }],
    approval: {
      reason,
      estimate: { rowsScanned: 2_140_000, planCost: 48_210, estimatedSeconds: 18 },
    },
    trail: [
      generated(['customers', 'orders', 'order_items']),
      validated(
        checks({
          sensitive: warn('Sensitive columns selected: customers.full_name, customers.email'),
          cost: warn('Estimated cost 48,210 is above the automatic limit of 25,000'),
        }),
      ),
      step('approved', 'waiting', 'Waiting for a reviewer', [
        info(reason),
        info('The query does not run until a reviewer approves it'),
      ]),
      step('executed', 'pending', 'Runs after approval'),
    ],
  }
}

function approvedOutcome(decider: string): ScenarioOutcome {
  const rows = [
    { full_name: 'Avery Chen', email: 'avery.chen@example.test', lifetime_spend: 48_230 },
    { full_name: 'Jordan Patel', email: 'jordan.patel@example.test', lifetime_spend: 44_915 },
    { full_name: 'Maria Gonzales', email: 'maria.gonzales@example.test', lifetime_spend: 41_870 },
    { full_name: "Liam O'Connor", email: 'liam.oconnor@example.test', lifetime_spend: 39_402 },
    { full_name: 'Sofia Rossi', email: 'sofia.rossi@example.test', lifetime_spend: 37_118 },
  ]
  const total = rows.reduce((sum, r) => sum + r.lifetime_spend, 0)
  const waiting = awaitingOutcome()
  return {
    ...waiting,
    status: 'success',
    finding:
      `${rows[0].full_name} is the top customer by lifetime spend at ${formatCurrency(rows[0].lifetime_spend)}. ` +
      `The top five together spent ${formatCurrency(total)}.`,
    columns: [
      { key: 'full_name', label: 'Customer', kind: 'text' },
      { key: 'email', label: 'Email', kind: 'text' },
      { key: 'lifetime_spend', label: 'Lifetime spend', kind: 'currency' },
    ],
    rows,
    noChartReason: 'This is a list of individual customers, so a table is clearer than a chart.',
    executionMs: 6_840,
    trail: [
      waiting.trail[0],
      waiting.trail[1],
      step('approved', 'done', `Approved by ${decider}`, [
        info(waiting.approval?.reason ?? ''),
        info('Decision recorded in the audit log'),
      ]),
      executed(6_840, rows.length),
    ],
  }
}

/** Turns an awaiting outcome into a rejected one. */
export function rejectOutcome(
  outcome: ScenarioOutcome,
  decidedBy: string,
  reason: string,
): ScenarioOutcome {
  return {
    ...outcome,
    status: 'rejected',
    trail: outcome.trail.map((s) => {
      if (s.id === 'approved') {
        return step('approved', 'rejected', `Rejected by ${decidedBy}`, [fail(`Reason: ${reason}`)])
      }
      if (s.id === 'executed') return step('executed', 'skipped', 'Not run')
      return s
    }),
  }
}

function rejectedOutcome(): ScenarioOutcome {
  const reason =
    'Bulk lists of personal data are not available through Ask. Request an approved export from the data team.'
  const waiting = awaitingOutcome()
  const outcome = rejectOutcome(
    {
      ...waiting,
      attempts: [
        {
          sql: `SELECT full_name, email, phone
FROM customers
ORDER BY id
LIMIT 100;`,
        },
      ],
      approval: {
        reason:
          'Selects sensitive columns (customers.full_name, customers.email, customers.phone).',
        estimate: { rowsScanned: 184_320, planCost: 9_640, estimatedSeconds: 3 },
      },
    },
    'Riley Reviewer',
    reason,
  )
  return {
    ...outcome,
    approval: {
      ...outcome.approval!,
      decision: 'rejected',
      decidedBy: 'Riley Reviewer',
      decidedAt: new Date().toISOString(),
      rejectionReason: reason,
    },
  }
}

// ---- Blocked --------------------------------------------------------------------------

function blockedOutcome(): ScenarioOutcome {
  return {
    status: 'blocked',
    attempts: [{ sql: `DELETE FROM orders\nWHERE ordered_at < DATE '2025-01-01';` }],
    blocked: {
      rule: 'READ_ONLY',
      explanation:
        'Only SELECT statements are allowed. This statement would delete rows from "orders", so it was blocked. Nothing was run and no data was changed.',
    },
    trail: [
      generated(['orders']),
      validated([
        pass('Single statement'),
        fail('Read-only: DELETE statements are not allowed'),
        pass('Tables are on the allow-list'),
      ]),
      step('executed', 'skipped', 'Not run'),
    ],
  }
}

// ---- Failed, timed out, no rows -------------------------------------------------------

const AOV_QUESTION = 'What was the average order value by week last quarter?'

function failedOutcome(): ScenarioOutcome {
  const base = (where: string) => `SELECT date_trunc('week', ordered_at) AS week,
       AVG(total_amount) AS avg_order_value
FROM orders
WHERE ${where}
GROUP BY 1
ORDER BY 1
LIMIT 100;`
  const errors = [
    'invalid input syntax for type timestamp with time zone: "last quarter"',
    'invalid input syntax for type interval: "quarter"',
    'connection to the read replica was lost (SQLSTATE 08006)',
  ]
  return {
    status: 'failed',
    attempts: [
      { sql: base(`ordered_at >= 'last quarter'`), error: errors[0] },
      { sql: base(`ordered_at >= now() - interval 'quarter'`), error: errors[1] },
      {
        sql: base(
          `ordered_at >= date_trunc('quarter', now()) - interval '3 months'\n  AND ordered_at < date_trunc('quarter', now())`,
        ),
        error: errors[2],
      },
    ],
    error: {
      title: 'The database could not run this query',
      message:
        'It still failed after 2 automatic corrections. Nothing was changed. Try again, or name exact dates, for example "from 1 July to 30 September 2026".',
    },
    trail: [
      generated(['orders'], 3),
      validated(checks(), ' (every attempt)'),
      step('executed', 'failed', 'Failed after 2 corrections', [
        ...errors.map((e, i) => fail(`Attempt ${i + 1}: ${e}`)),
        info('No partial results were returned'),
      ]),
    ],
  }
}

function timedOutOutcome(): ScenarioOutcome {
  return {
    status: 'timed_out',
    attempts: [
      {
        sql: `SELECT c.id AS customer_id, p.id AS product_id, o.ordered_at::date AS day,
       SUM(oi.quantity * oi.unit_price) AS revenue
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
JOIN customers c ON c.id = o.customer_id
JOIN products p ON p.id = oi.product_id
GROUP BY c.id, p.id, o.ordered_at::date
ORDER BY day
LIMIT 100;`,
      },
    ],
    error: {
      title: 'The query took too long',
      message:
        'It ran past the 30 second limit and was cancelled by the database. No partial results are shown. Try a narrower date range or fewer breakdowns.',
    },
    executionMs: 30_000,
    trail: [
      generated(['order_items', 'orders', 'customers', 'products']),
      validated(checks()),
      step('executed', 'failed', 'Timed out after 30 s', [
        fail('Statement timeout reached (30 s) and the query was cancelled'),
        info('No partial results were returned'),
      ]),
    ],
  }
}

function noRowsOutcome(): ScenarioOutcome {
  return {
    status: 'no_rows',
    finding:
      "The query ran successfully and returned 0 rows: no orders matched customers with country = 'Antarctica'.",
    attempts: [
      {
        sql: `SELECT o.id, o.ordered_at, o.total_amount
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE c.country = 'Antarctica'
ORDER BY o.ordered_at DESC
LIMIT 100;`,
      },
    ],
    columns: [
      { key: 'id', label: 'Order', kind: 'integer' },
      { key: 'ordered_at', label: 'Ordered at', kind: 'text' },
      { key: 'total_amount', label: 'Total', kind: 'currency' },
    ],
    rows: [],
    executionMs: 87,
    trail: [generated(['orders', 'customers']), validated(checks()), executed(87, 0)],
  }
}

// ---- Registry -------------------------------------------------------------------------

export const SCENARIOS: Readonly<Record<ScenarioId, ScenarioSpec>> = {
  success: {
    id: 'success',
    label: 'Bar chart (category comparison)',
    question: REVENUE_QUESTION,
    needsApproval: false,
    build: successOutcome,
  },
  trend: {
    id: 'trend',
    label: 'Line chart (trend over time)',
    question: TREND_QUESTION,
    needsApproval: false,
    build: trendOutcome,
  },
  single_value: {
    id: 'single_value',
    label: 'Big number (single value)',
    question: TOTAL_QUESTION,
    needsApproval: false,
    build: singleValueOutcome,
  },
  in_progress: {
    id: 'in_progress',
    label: 'In progress (cancellable)',
    question: REVENUE_QUESTION,
    needsApproval: false,
    executeMs: 30_000,
    build: successOutcome,
  },
  retried: {
    id: 'retried',
    label: 'Retried and corrected',
    question: ORDERS_BY_COUNTRY_QUESTION,
    needsApproval: false,
    build: retriedOutcome,
  },
  approval: {
    id: 'approval',
    label: 'Waiting for approval',
    question: TOP_CUSTOMERS_QUESTION,
    needsApproval: true,
    build: awaitingOutcome,
    afterApproval: approvedOutcome,
  },
  rejected: {
    id: 'rejected',
    label: 'Rejected by reviewer',
    question: "Export every customer's name, email address and phone number",
    needsApproval: true,
    build: rejectedOutcome,
  },
  blocked: {
    id: 'blocked',
    label: 'Blocked by validation (DELETE)',
    question: 'Delete all orders placed before 2025',
    needsApproval: false,
    build: blockedOutcome,
  },
  failed: {
    id: 'failed',
    label: 'Execution failed',
    question: AOV_QUESTION,
    needsApproval: false,
    build: failedOutcome,
  },
  timed_out: {
    id: 'timed_out',
    label: 'Timed out',
    question: 'Show revenue by customer, product and day for all time',
    needsApproval: false,
    build: timedOutOutcome,
  },
  no_rows: {
    id: 'no_rows',
    label: 'No rows returned',
    question: 'List orders placed by customers in Antarctica',
    needsApproval: false,
    build: noRowsOutcome,
  },
}

export const DEMO_SCENARIOS: readonly ScenarioInfo[] = Object.values(SCENARIOS).map(
  ({ id, label, question }) => ({ id, label, question }),
)

/** The mock has no model, so it picks an example outcome from keywords in the question. */
export function scenarioForQuestion(question: string): { spec: ScenarioSpec; guessed: boolean } {
  const exact = Object.values(SCENARIOS).find(
    (s) => s.id !== 'in_progress' && s.question.toLowerCase() === question.trim().toLowerCase(),
  )
  if (exact) return { spec: exact, guessed: false }

  const q = question.toLowerCase()
  const pick = (id: ScenarioId) => ({ spec: SCENARIOS[id], guessed: true })
  if (/\b(delete|drop|truncate|update|insert|alter)\b/.test(q)) return pick('blocked')
  if (/\b(export|phone)\b/.test(q)) return pick('rejected')
  if (/\b(email|emails|lifetime)\b/.test(q)) return pick('approval')
  if (/\b(country|countries|region)\b/.test(q)) return pick('retried')
  if (/antarctica/.test(q)) return pick('no_rows')
  if (/\b(trend|trended|over time|month by month|monthly)\b/.test(q) && !/all time/.test(q)) {
    return pick('trend')
  }
  if (/\b(total|how much)\b.*\b(revenue|sales)\b/.test(q)) return pick('single_value')
  if (/\b(average order value|weekly|by week)\b/.test(q)) return pick('failed')
  if (/(all time|every product|per day|by day)/.test(q)) return pick('timed_out')
  return pick('success')
}

export const GUESS_NOTE =
  'Demo: the mock has no AI model, so it answered with the closest built-in example, which may not match your wording.'
