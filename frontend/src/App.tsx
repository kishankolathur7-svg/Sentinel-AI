import { Link, Route, Routes } from 'react-router'
import { Layout } from './components/Layout'
import { Page } from './components/Page'
import { AuditLogPage } from './pages/AuditLogPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { NewTaskPage } from './pages/NewTaskPage'
import { AnalyticsPage } from './pages/PlaceholderPages'
import { TaskDetailPage } from './pages/TaskDetailPage'
import { TasksPage } from './pages/TasksPage'

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<Layout />}>
        <Route index element={<HomePage />} />
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/tasks/new" element={<NewTaskPage />} />
        <Route path="/tasks/:taskId" element={<TaskDetailPage />} />
        <Route path="/audit" element={<AuditLogPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route
          path="*"
          element={
            <Page title="Page not found">
              <Link to="/tasks">Go to tasks</Link>
            </Page>
          }
        />
      </Route>
    </Routes>
  )
}
