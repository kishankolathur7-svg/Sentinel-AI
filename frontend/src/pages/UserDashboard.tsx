import { useEffect } from 'react'
import { Link } from 'react-router'
import { Card, DayBars, Donut, Numbers, Row, ToDo, type Mark, type ToDoItem } from '../components/Cards'
import { ShortDateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { MockLabel } from '../components/MockLabel'
import { Page } from '../components/Page'
import { STATUS_LABELS } from '../components/StatusLine'
import { useLoad } from '../hooks/useLoad'
import { countBusy } from '../hooks/useMyCounts'
import { api } from '../services/api'
import { weekStart } from '../services/days'
import { fileParts, sum } from '../services/numbers'
import { failure } from '../services/problems'
import type { Document, MyCounts, Task, TaskStatus } from '../types/api'

const NEXT_LOOK = 5_000
/** How many waiting tasks and how many bad files the card "To do" shows. */
const SHOWN = 3

async function load() {
  const [counts, week, latest, waiting, failed] = await Promise.all([
    api.getMyCounts(),
    api.getMyWeek(weekStart()),
    api.listTasks({ limit: 5 }),
    api.listTasks({ status: 'WAITING_APPROVAL', limit: SHOWN }),
    api.listDocuments({ status: 'FAILED', limit: SHOWN }),
  ])
  return {
    counts,
    days: week.tasks_per_day,
    latest: latest.items,
    waiting: waiting.items,
    failed: failed.items,
  }
}

export function UserDashboard() {
  const { state, reload } = useLoad(load)
  const counts = state.status === 'ready' ? state.data.counts : null

  // While the AI is busy, the numbers change by themselves.
  useEffect(() => {
    if (!counts || countBusy(counts) + (counts.documents.UNREAD ?? 0) === 0) return
    const timer = setTimeout(reload, NEXT_LOOK)
    return () => clearTimeout(timer)
    // `reload` is a new function on every render, but always does the same.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [counts])

  const toDo = counts ? countToDo(counts) : 0
  return (
    <Page
      title="Your dashboard"
      intro="What needs you, and what the AI did for you."
      action={
        <Link to="/tasks/new" className="button">
          Ask a question
        </Link>
      }
    >
      {state.status === 'loading' && <Loading what="the dashboard" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && (
        <div className="cards">
          <MyNumbers counts={state.data.counts} days={state.data.days} />
          <div className="cards wide-first">
            <ToDo
              items={[...state.data.waiting.map(toDecide), ...state.data.failed.map(toCheck)]}
              total={toDo}
              done="Nothing needs you right now."
            />
            <Card title="Your files">
              <Donut
                label="Your files by status"
                parts={fileParts(state.data.counts.documents)}
                empty="You have no files yet. You add one when you ask a question."
              />
            </Card>
          </div>
          <LatestTasks tasks={state.data.latest} />
          <Card title="Your tasks each day">
            <DayBars counts={state.data.days} />
          </Card>
        </div>
      )}
    </Page>
  )
}

const countToDo = ({ tasks, documents }: MyCounts) =>
  (tasks.WAITING_APPROVAL ?? 0) + (documents.FAILED ?? 0)

function MyNumbers({ counts, days }: { counts: MyCounts; days: number[] }) {
  const { documents } = counts
  const toDo = countToDo(counts)
  const running = countBusy(counts)
  return (
    <Numbers
      items={[
        {
          icon: toDo > 0 ? 'attention' : 'yes',
          count: toDo,
          name: 'To do',
          text: toDo > 0 ? 'Look at these first' : 'Nothing needs you',
          act: toDo > 0,
        },
        {
          icon: 'running',
          count: running,
          name: 'Running',
          text: running > 0 ? 'The AI is working' : 'The AI has nothing to do',
        },
        {
          icon: 'tasks',
          count: sum(days),
          name: 'Tasks in 7 days',
          text: `${days[days.length - 1]} of them today`,
        },
        {
          icon: 'files',
          count: sum(Object.values(documents)),
          name: 'Files',
          text: `${documents.READY ?? 0} the AI can use`,
        },
      ]}
    />
  )
}

const toDecide = (task: Task): ToDoItem => ({
  id: task.id,
  title: task.request,
  text: 'The AI needs your yes or no.',
  action: (
    <Link to={`/tasks/${task.id}`} className="button" aria-label={`Decide: ${task.request}`}>
      Decide
    </Link>
  ),
})

const toCheck = (file: Document): ToDoItem => ({
  id: file.id,
  title: `The AI cannot use ${file.filename}`,
  text: `${failure(file.error?.code ?? null)}.`,
  action: (
    <Link to="/files" className="button-quiet" aria-label={`See the file ${file.filename}`}>
      See the file
    </Link>
  ),
})

const ROWS: Record<TaskStatus, { mark: Mark; link: string }> = {
  QUEUED: { mark: 'busy', link: 'Open' },
  RUNNING: { mark: 'busy', link: 'Open' },
  WAITING_APPROVAL: { mark: 'act', link: 'Decide' },
  CANCEL_REQUESTED: { mark: 'busy', link: 'Open' },
  SUCCEEDED: { mark: 'done', link: 'Read the answer' },
  FAILED: { mark: 'stopped', link: 'See why' },
  CANCELLED: { mark: 'stopped', link: 'Open' },
}

function LatestTasks({ tasks }: { tasks: Task[] }) {
  if (tasks.length === 0) {
    return (
      <Empty title="No tasks yet">
        Ask a question, and add a file if it helps.{' '}
        <Link to="/tasks/new">Create your first task</Link>
      </Empty>
    )
  }
  return (
    <Card title="Latest tasks" action={<Link to="/tasks">See all tasks</Link>}>
      <ul className="mt-4.5">
        {tasks.map((task) => {
          const { mark, link } = ROWS[task.status]
          return (
            <Row
              key={task.id}
              mark={mark}
              when={<ShortDateTime value={task.created_at} />}
              title={task.request}
              link={
                <Link to={`/tasks/${task.id}`} aria-label={`${link}: ${task.request}`}>
                  {link}
                </Link>
              }
            >
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-muted">
                {describe(task)}
                {task.is_mock && <MockLabel />}
              </span>
            </Row>
          )
        })}
      </ul>
    </Card>
  )
}

const BLOCKED = ['OUTPUT_BLOCKED', 'FILE_BLOCKED']

function describe({ status, result, error }: Task) {
  if (error && BLOCKED.includes(error.code)) return 'Stopped by a safety check'
  const sources = result?.sources
  if (status === 'SUCCEEDED' && Array.isArray(sources) && sources.length > 0) {
    return `Finished, ${sources.length} ${sources.length === 1 ? 'file' : 'files'} used`
  }
  return STATUS_LABELS[status]
}
