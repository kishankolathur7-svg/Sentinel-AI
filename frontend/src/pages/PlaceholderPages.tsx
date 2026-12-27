import { Empty } from '../components/Feedback'
import { Page } from '../components/Page'

export function AuditLogPage() {
  return (
    <Page title="Audit log">
      <Empty title="Placeholder: this page is not built yet">
        It will list every action, who did it and when. Nothing here is real data yet.
      </Empty>
    </Page>
  )
}

export function AnalyticsPage() {
  return (
    <Page title="Analytics">
      <Empty title="Placeholder: this page is not built yet">
        It will show how many tasks ran, how long they took and how many failed. Nothing here is
        real data yet.
      </Empty>
    </Page>
  )
}
