import type { ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { Page } from '../components/Page'
import { TaskForm } from '../components/TaskForm'

export function NewTaskPage() {
  const navigate = useNavigate()
  return (
    <Page title="New task">
      <div className="grid items-start gap-x-14 gap-y-12 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <TaskForm onCreated={(task) => navigate(`/tasks/${task.id}`)} />
        <section aria-labelledby="next">
          <h2 id="next" className="mb-5">
            What happens next
          </h2>
          <ul className="space-y-6">
            <Sign title="It runs" text="Safe steps go ahead by themselves.">
              <path d="M0 30H120" stroke="currentColor" strokeWidth="9" />
              <circle cx="60" cy="30" r="15" className="fill-ground" stroke="currentColor" strokeWidth="8" />
            </Sign>
            <Sign title="It’s blocked" text="Forbidden steps never run.">
              <path d="M0 30H62M64 8V52" stroke="currentColor" strokeWidth="9" />
            </Sign>
            <Sign title="It waits for you" text="Risky steps stop until you decide.">
              <path d="M0 30H60" stroke="currentColor" strokeWidth="9" />
              <circle cx="60" cy="30" r="29" className="fill-signal" />
            </Sign>
          </ul>
        </section>
      </div>
    </Page>
  )
}

function Sign({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <li className="flex items-center gap-4.5">
      <svg aria-hidden="true" width="96" height="48" viewBox="0 0 120 60" className="flex-none">
        {children}
      </svg>
      <div>
        <p className="text-lg font-bold">{title}</p>
        <p className="text-base text-muted">{text}</p>
      </div>
    </li>
  )
}
