import type { ReactNode, SelectHTMLAttributes, InputHTMLAttributes, TextareaHTMLAttributes } from 'react'
import { useId } from 'react'

/** Wraps a control with its label, hint and error message, wired up for screen readers. */
export function FormField({
  label,
  hint,
  error,
  required,
  children,
  htmlFor,
}: {
  label: string
  hint?: string
  error?: string | null
  required?: boolean
  children: ReactNode
  htmlFor?: string
}) {
  return (
    <div className="min-w-0">
      <label htmlFor={htmlFor} className="mb-1 block text-meta font-semibold text-stone-700">
        {label}
        {required && (
          <span className="ml-0.5 text-brand-600" aria-hidden="true">
            *
          </span>
        )}
      </label>
      {children}
      {error ? (
        <p className="mt-1 text-meta text-red-600" role="alert">
          {error}
        </p>
      ) : (
        hint && <p className="mt-1 text-meta text-stone-500">{hint}</p>
      )}
    </div>
  )
}

export function TextInput({
  label,
  hint,
  error,
  required,
  ...props
}: {
  label: string
  hint?: string
  error?: string | null
} & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId()
  return (
    <FormField label={label} hint={hint} error={error} required={required} htmlFor={id}>
      <input
        id={id}
        required={required}
        aria-invalid={error ? true : undefined}
        className={`input ${error ? 'border-red-400 focus:border-red-500 focus:ring-red-500/25' : ''}`}
        {...props}
      />
    </FormField>
  )
}

export function TextArea({
  label,
  hint,
  error,
  required,
  ...props
}: {
  label: string
  hint?: string
  error?: string | null
} & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId()
  return (
    <FormField label={label} hint={hint} error={error} required={required} htmlFor={id}>
      <textarea
        id={id}
        required={required}
        rows={3}
        aria-invalid={error ? true : undefined}
        className={`input resize-y ${error ? 'border-red-400' : ''}`}
        {...props}
      />
    </FormField>
  )
}

export function Select({
  label,
  hint,
  error,
  required,
  options,
  placeholder,
  ...props
}: {
  label: string
  hint?: string
  error?: string | null
  options: { value: string | number; label: string }[]
  placeholder?: string
} & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId()
  return (
    <FormField label={label} hint={hint} error={error} required={required} htmlFor={id}>
      <select
        id={id}
        required={required}
        aria-invalid={error ? true : undefined}
        className={`input ${error ? 'border-red-400' : ''}`}
        {...props}
      >
        {placeholder && <option value="">{placeholder}</option>}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </FormField>
  )
}

/**
 * A money input that presents dollars to the user but emits integer CENTS.
 *
 * This is the only place a user-entered amount becomes cents, mirroring format.ts as the
 * only place cents become a display string.
 */
export function MoneyInput({
  label,
  hint,
  error,
  required,
  valueCents,
  onChangeCents,
  disabled,
}: {
  label: string
  hint?: string
  error?: string | null
  required?: boolean
  valueCents: number
  onChangeCents: (cents: number) => void
  disabled?: boolean
}) {
  const id = useId()
  return (
    <FormField label={label} hint={hint} error={error} required={required} htmlFor={id}>
      <div className="relative">
        <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-meta text-stone-500">
          S$
        </span>
        <input
          id={id}
          type="number"
          min={0}
          step="0.01"
          required={required}
          disabled={disabled}
          value={valueCents === 0 ? '' : (valueCents / 100).toFixed(2)}
          onChange={(event) => {
            const parsed = Number.parseFloat(event.target.value)
            onChangeCents(Number.isNaN(parsed) ? 0 : Math.round(parsed * 100))
          }}
          aria-invalid={error ? true : undefined}
          className={`input tabular pl-9 ${error ? 'border-red-400' : ''}`}
          placeholder="0.00"
        />
      </div>
    </FormField>
  )
}

export function Checkbox({
  label,
  description,
  checked,
  onChange,
  disabled,
}: {
  label: string
  description?: string
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
}) {
  const id = useId()
  return (
    <div className="flex items-start gap-2.5">
      <input
        id={id}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 h-4 w-4 rounded border-stone-300 text-brand-500 focus:ring-brand-500/40"
      />
      <label htmlFor={id} className="min-w-0">
        <span className="block text-meta font-medium text-stone-800">{label}</span>
        {description && <span className="block text-meta text-stone-500">{description}</span>}
      </label>
    </div>
  )
}

/** A file drop zone. Registers metadata with the API; the demo does not store bytes. */
export function FileDropzone({
  label,
  onFile,
  accept,
}: {
  label: string
  onFile: (file: File) => void
  accept?: string
}) {
  const id = useId()
  return (
    <div>
      <label
        htmlFor={id}
        className="flex cursor-pointer flex-col items-center justify-center gap-1.5 rounded-card border-2 border-dashed border-stone-300 bg-stone-50/60 px-4 py-8 text-center transition-colors hover:border-brand-300 hover:bg-brand-50/40"
      >
        <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5 text-stone-400" aria-hidden="true">
          <path
            d="M12 16V4m0 0L8 8m4-4 4 4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <span className="text-meta font-medium text-stone-700">{label}</span>
        <span className="text-meta text-stone-500">Click to choose a file</span>
      </label>
      <input
        id={id}
        type="file"
        accept={accept}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0]
          if (file) onFile(file)
          event.target.value = ''
        }}
      />
    </div>
  )
}
