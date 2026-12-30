import { Link, Route, Routes } from 'react-router'
import { AuthLayout, GuestsOnly } from './components/AuthLayout'
import { Layout } from './components/Layout'
import { Page } from './components/Page'
import { AuditLogPage } from './pages/AuditLogPage'
import { DashboardPage } from './pages/DashboardPage'
import { FilesPage } from './pages/FilesPage'
import { ForgotPasswordPage } from './pages/ForgotPasswordPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { NewPasswordPage } from './pages/NewPasswordPage'
import { NewTaskPage } from './pages/NewTaskPage'
import { AnalyticsPage } from './pages/PlaceholderPages'
import { ProfilePage } from './pages/ProfilePage'
import { SignUpPage } from './pages/SignUpPage'
import { TaskDetailPage } from './pages/TaskDetailPage'
import { TasksPage } from './pages/TasksPage'

export function App() {
  return (
    <Routes>
      <Route index element={<HomePage />} />
      <Route element={<AuthLayout />}>
        <Route element={<GuestsOnly />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignUpPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        </Route>
        <Route path="/new-password" element={<NewPasswordPage />} />
      </Route>
      <Route element={<Layout />}>
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/tasks/new" element={<NewTaskPage />} />
        <Route path="/tasks/:taskId" element={<TaskDetailPage />} />
        <Route path="/files" element={<FilesPage />} />
        <Route path="/audit" element={<AuditLogPage />} />
        <Route path="/profile" element={<ProfilePage />} />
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
