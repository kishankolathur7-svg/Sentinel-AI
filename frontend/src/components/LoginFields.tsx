import { useId, useState } from 'react'
import { PASSWORD_LENGTH } from '../services/auth'

interface Props {
  value: string
  onChange: (value: string) => void
}

export function EmailField({ value, onChange }: Props) {
  const id = useId()
  return (
    <div>
      <label htmlFor={id} className="label">
        Email
      </label>
      <input
        id={id}
        type="email"
        autoComplete="username"
        required
        className="field"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  )
}

/** `isNew` is for choosing a password: it shows the rule, and the browser can suggest one. */
export function PasswordField({ value, onChange, isNew = false }: Props & { isNew?: boolean }) {
  const id = useId()
  const [shown, setShown] = useState(false)
  return (
    <div>
      <label htmlFor={id} className="label">
        {isNew ? 'New password' : 'Password'}
      </label>
      <div className="relative">
        <input
          id={id}
          type={shown ? 'text' : 'password'}
          autoComplete={isNew ? 'new-password' : 'current-password'}
          required
          minLength={isNew ? PASSWORD_LENGTH : undefined}
          maxLength={72}
          aria-describedby={isNew ? `${id}-rule` : undefined}
          className="field pr-20"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          type="button"
          className="absolute inset-y-0 right-0 cursor-pointer px-4 font-semibold underline underline-offset-4"
          aria-label={shown ? 'Hide password' : 'Show password'}
          onClick={() => setShown(!shown)}
        >
          {shown ? 'Hide' : 'Show'}
        </button>
      </div>
      {isNew && (
        <p id={`${id}-rule`} className="mt-1.5 text-muted">
          At least {PASSWORD_LENGTH} characters.
        </p>
      )}
    </div>
  )
}
