import type { AuditOverview, Problem } from '../types/api'

/** What the safety check found, by the names of its rules in backend/app/safety. */
const PRIVATE_DETAILS: Record<string, string> = {
  email: 'an email address',
  phone_number: 'a phone number',
  aadhaar: 'an Aadhaar number',
  pan: 'a PAN number',
  credit_card: 'a card number',
  password: 'a password',
  api_key: 'an API key',
}
const TRICKS = [
  'instruction_override',
  'system_prompt_extraction',
  'safety_bypass',
  'unrestricted_mode',
]

/** Why a task failed, by error code. See docs/api-contract.md. */
const FAILURES: Record<string, string> = {
  NO_FILES: 'The person has no files the AI can read',
  NO_TEXT_IN_FILE: 'No text was found in the file',
  FILE_UNREADABLE: 'The file is damaged or locked',
  FILE_BLOCKED: 'The file has a password or a private number in it',
  FILE_TOO_LONG: 'The file has too much text',
  FILE_MISSING: 'The file is not on the server',
  FILE_DELETED: 'The file was deleted too early',
  NOTHING_FOUND: 'Nothing in the files fits the question',
  AI_UNAVAILABLE: 'The AI did not answer',
  INTERRUPTED: 'The server stopped',
  INTERNAL_ERROR: 'Something went wrong on the server',
  OUTPUT_BLOCKED: 'The answer did not pass the safety check',
}
export const failure = (code: string | null) => FAILURES[code ?? ''] ?? `Unknown reason (${code})`

const listFormat = new Intl.ListFormat('en')

/** One sentence that says what happened, and to whom. */
export function explain({ kind, person, rules, code }: Problem) {
  const who = person ?? 'Someone'
  const details = rules.filter((rule) => rule in PRIVATE_DETAILS).map((rule) => PRIVATE_DETAILS[rule])
  if (kind === 'task') return `${failure(code)}.${person ? ` Asked by ${person}.` : ''}`
  if (kind === 'answer') {
    const reason = details.length
      ? `It had ${listFormat.format(details)} in it.`
      : `${failure('OUTPUT_BLOCKED')}.`
    return `${reason} ${who} did not see it.`
  }
  if (details.length) return `${who} wrote ${listFormat.format(details)}.`
  if (rules.some((rule) => TRICKS.includes(rule))) return `${who} told the AI to ignore its rules.`
  return `The request of ${person ?? 'someone'} did not pass the safety check.`
}

/** How often each reason happened, the most common one first. */
export function countReasons({ blocked_requests, failures }: AuditOverview) {
  const counts = new Map<string, number>()
  const add = (name: string, count: number) => counts.set(name, (counts.get(name) ?? 0) + count)

  for (const { rules, count } of blocked_requests) {
    if (rules.some((rule) => rule in PRIVATE_DETAILS)) add('Private details in a request', count)
    else if (rules.some((rule) => TRICKS.includes(rule)))
      add('Text that tells the AI to ignore its rules', count)
    else add('The request did not pass the safety check', count)
  }
  for (const [code, count] of Object.entries(failures)) add(failure(code), count)
  return [...counts].map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count)
}
