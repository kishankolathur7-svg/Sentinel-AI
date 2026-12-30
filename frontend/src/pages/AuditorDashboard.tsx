import { useCallback, useState } from 'react'
import { Link } from 'react-router'
import { Bars } from '../components/Bars'
import { ShortDateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { api } from '../services/api'
import { weekStart } from '../services/days'
import { countReasons, explain } from '../services/problems'
import type { AuditOverview, Problem, ProblemKind } from '../types/api'

const load = () => api.getAuditOverview(weekStart())

export function AuditorDashboard() {
  const { state, reload } = useLoad(load)
  return (
    <Page
      title="Auditor dashboard"
      intro="What was stopped, what failed, and why. Questions and answers stay private."
      action={
        <Link to="/audit" className="button">
          Open the audit log
        </Link>
      }
    >
      {state.status === 'loading' && <Loading what="the dashboard" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && (
        <div className="space-y-14">
          <Flow overview={state.data} />
          <div className="grid grid-cols-1 items-start gap-x-14 gap-y-12 min-[69rem]:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            <LatestProblems />
            <Reasons overview={state.data} />
          </div>
        </div>
      )}
    </Page>
  )
}

const sum = (numbers: number[]) => numbers.reduce((total, number) => total + number, 0)

/** From all requests to the answers that people saw. */
function Flow({ overview }: { overview: AuditOverview }) {
  const { tasks, failures } = overview
  const blocked = sum(overview.blocked_requests.map((group) => group.count))
  const passed = sum(Object.values(tasks))
  const answersStopped = failures.OUTPUT_BLOCKED ?? 0
  const failed = (tasks.FAILED ?? 0) - answersStopped
  const shown = tasks.SUCCEEDED ?? 0
  const answered = shown + answersStopped
  const unfinished = passed - failed - answered
  const lost = blocked + failed + answersStopped
  const sent = blocked + passed

  const stops: { name: string; count: number; lost: [number, string][] }[] = [
    { name: 'Requests sent', count: sent, lost: [] },
    {
      name: 'Passed the first check',
      count: passed,
      lost: [[blocked, 'stopped before the AI saw them']],
    },
    {
      name: 'Answered by the AI',
      count: answered,
      lost: [
        [failed, 'failed'],
        [unfinished, 'not finished yet'],
      ],
    },
    {
      name: 'Shown to the person',
      count: shown,
      lost: [[answersStopped, answersStopped === 1 ? 'answer stopped' : 'answers stopped']],
    },
  ]

  return (
    <section aria-labelledby="flow" className="bg-ink p-[clamp(1.5rem,3vw,2.5rem)] text-white">
      <h2 id="flow">
        The last 7 days: {sent.toLocaleString()} {sent === 1 ? 'request' : 'requests'},{' '}
        {lost.toLocaleString()} did not get through
      </h2>
      <ol className="flow mt-8.5">
        {stops.map((stop) => {
          const branches = stop.lost.filter(([count]) => count > 0)
          return (
            <li key={stop.name}>
              <strong className="number font-sign font-extrabold">
                {stop.count.toLocaleString()}
              </strong>
              <span aria-hidden="true" className="stop" />
              <span className="name text-[1.1875rem] font-bold">{stop.name}</span>
              {branches.length > 0 && (
                <span className="lost">
                  <span>
                    {branches.map(([count, text], index) => (
                      <span key={text}>
                        {index > 0 && ', '}
                        <strong>{count.toLocaleString()}</strong> {text}
                      </span>
                    ))}
                  </span>
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

const KINDS: Record<ProblemKind, string> = {
  request: 'Stopped requests',
  answer: 'Stopped answers',
  task: 'Failed tasks',
}

function LatestProblems() {
  const [kind, setKind] = useState<ProblemKind | ''>('')
  return (
    <section aria-labelledby="latest">
      <div className="mb-4.5 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <h2 id="latest">Latest problems</h2>
        <div className="flex items-center gap-3">
          <label htmlFor="kind" className="font-semibold">
            Show
          </label>
          <select
            id="kind"
            className="field min-h-12 w-auto px-3 py-0"
            value={kind}
            onChange={(event) => setKind(event.target.value as ProblemKind | '')}
          >
            <option value="">All</option>
            {Object.entries(KINDS).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </div>
      </div>
      {/* The key starts a fresh list whenever the choice changes. */}
      <ProblemList key={kind} kind={kind || undefined} />
    </section>
  )
}

function ProblemList({ kind }: { kind?: ProblemKind }) {
  const loadProblems = useCallback(
    () => api.listProblems({ from: weekStart(), kind, limit: 6 }),
    [kind],
  )
  const { state, reload } = useLoad(loadProblems)
  if (state.status === 'loading') return <Loading what="the problems" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  if (state.data.length === 0) {
    return <Empty title="No problems">Nothing like this happened in the last 7 days.</Empty>
  }
  return (
    <ul>
      {state.data.map((problem) => (
        <ProblemRow key={problem.id} problem={problem} />
      ))}
    </ul>
  )
}

const TITLES: Record<ProblemKind, string> = {
  request: 'Request stopped',
  answer: 'Answer stopped',
  task: 'Task failed',
}

function ProblemRow({ problem }: { problem: Problem }) {
  const id = `problem-${problem.id}`
  return (
    <li className="grid items-center gap-x-5 gap-y-0.5 border-t-2 border-ink py-3 sm:grid-cols-[7rem_minmax(0,1fr)_auto]">
      <span className="text-muted">
        <ShortDateTime value={problem.created_at} />
      </span>
      <div className="min-w-0">
        <strong className="block text-[1.1875rem] leading-tight">{TITLES[problem.kind]}</strong>
        <span id={id} className="wrap-anywhere">
          {explain(problem)}
        </span>
      </div>
      <Link
        // A stopped request never became a task, so its trace id is all there is.
        to={`/audit?search=${encodeURIComponent(problem.task_id ?? problem.trace_id)}`}
        aria-describedby={id}
        className="inline-flex min-h-11 items-center justify-self-start font-bold"
      >
        See what happened
      </Link>
    </li>
  )
}

function Reasons({ overview }: { overview: AuditOverview }) {
  const reasons = countReasons(overview)
  return (
    <section aria-labelledby="why" className="bg-white p-[clamp(1.25rem,2.4vw,1.875rem)]">
      <h2 id="why">Why</h2>
      {reasons.length > 0 ? (
        <Bars label="Reasons, by how often they happened" rows={reasons} />
      ) : (
        <p className="mt-4">Nothing was stopped or failed in the last 7 days.</p>
      )}
    </section>
  )
}
