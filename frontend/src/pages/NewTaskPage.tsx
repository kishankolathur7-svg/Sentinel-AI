import { useNavigate } from 'react-router'
import { Page } from '../components/Page'
import { TaskForm } from '../components/TaskForm'

export function NewTaskPage() {
  const navigate = useNavigate()
  return (
    <Page title="New task">
      <TaskForm onCreated={(task) => navigate(`/tasks/${task.id}`)} />
    </Page>
  )
}
