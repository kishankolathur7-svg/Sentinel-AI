import { useCallback, useState } from 'react'
import { Link } from 'react-router'
import { Bars } from '../components/Bars'
import { Card, Donut, Numbers, Row } from '../components/Cards'
import { ShortDateTime } from '../components/DateTime'
import { ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { api } from '../services/api'
import { weekStart } from '../services/days'
import { sum } from '../services/numbers'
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
        <div className="cards">
          <Overview overview={state.data} />
          <LatestProblems />
        </div>
      )}
    </Page>
  )
}

function Overview({ overview }: { overview: AuditOverview }) {
  const { tasks, failures } = overview
  const requestsStopped = sum(overview.blocked_requests.map((group) => group.count))
  const answersStopped = failures.OUTPUT_BLOCKED ?? 0
  const stopped = requestsStopped + answersStopped
  const failed = (tasks.FAILED ?? 0) - answersStopped
  const shown = tasks.SUCCEEDED ?? 0
  const sent = requestsStopped + sum(Object.values(tasks))
  const lost = stopped + failed
  return (
    <>
      <Numbers
        items={[
          { icon: 'tasks', count: sent, name: 'Requests in 7 days', text: 'From everyone' },
          { icon: 'yes', count: shown, name: 'Answers shown', text: 'They passed every check' },
          {
            icon: 'attention',
            count: stopped,
            name: 'Stopped',
            text: `${count(requestsStopped, 'request')}, ${count(answersStopped, 'answer')}`,
          },
          { icon: 'no', count: failed, name: 'Failed', text: 'The AI could not finish' },
        ]}
      />
      <div className="cards wide-first">
        <Card
          title={lost === 0 ? 'Everything got through' : `Why ${lost.toLocaleString()} did not get through`}
        >
          {lost === 0 ? (
            <p className="mt-4">Nothing was stopped or failed in the last 7 days.</p>
          ) : (
            <Bars label="Reasons, by how often they happened" rows={countReasons(overview)} />
          )}
        </Card>
        <Card title="How requests ended">
          <Donut
            label="Requests by how they ended"
            parts={[
              { name: 'Shown', count: shown, color: 'var(--color-ink)' },
              { name: 'Stopped', count: stopped, color: 'var(--color-grey)' },
              { name: 'Failed', count: failed, color: 'var(--color-soft)' },
              // Running, waiting or cancelled.
              { name: 'No answer yet', count: sent - shown - lost, color: '#a2a3a6' },
            ]}
            empty="Nobody asked anything in the last 7 days."
          />
        </Card>
      </div>
    </>
  )
}

const count = (number: number, word: string) =>
  `${number.toLocaleString()} ${word}${number === 1 ? '' : 's'}`

const KINDS: Record<ProblemKind, string> = {
  request: 'Stopped requests',
  answer: 'Stopped answers',
  task: 'Failed tasks',
}

function LatestProblems() {
  const [kind, setKind] = useState<ProblemKind | ''>('')
  return (
    <Card
      title="Latest problems"
      action={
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
      }
    >
      {/* The key starts a fresh list whenever the choice changes. */}
      <ProblemList key={kind} kind={kind || undefined} />
    </Card>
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
    return <p className="mt-4">Nothing like this happened in the last 7 days.</p>
  }
  return (
    <ul className="mt-4.5">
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
    <Row
      mark={problem.kind === 'task' ? 'done' : 'stopped'}
      when={<ShortDateTime value={problem.created_at} />}
      title={TITLES[problem.kind]}
      link={
        <Link
          // A stopped request never became a task, so its trace id is all there is.
          to={`/audit?search=${encodeURIComponent(problem.task_id ?? problem.trace_id)}`}
          aria-describedby={id}
        >
          See what happened
        </Link>
      }
    >
      <span id={id}>{explain(problem)}</span>
    </Row>
  )
}
