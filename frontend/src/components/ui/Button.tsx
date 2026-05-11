import { ButtonHTMLAttributes } from 'react'

type Variant = 'primary' | 'secondary' | 'ghost'

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
}

const styles: Record<Variant, string> = {
  primary:   'bg-brand-700 text-white hover:bg-brand-800 disabled:opacity-40',
  secondary: 'border border-neutral-300 text-neutral-700 hover:bg-neutral-50 disabled:opacity-40',
  ghost:     'text-neutral-500 hover:text-neutral-900 disabled:opacity-40',
}

export function Button({ variant = 'primary', className = '', ...props }: Props) {
  return (
    <button
      className={`rounded px-4 py-2 text-sm font-medium transition-colors ${styles[variant]} ${className}`}
      {...props}
    />
  )
}
