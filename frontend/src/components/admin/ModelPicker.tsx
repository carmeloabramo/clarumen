import { useMemo, useState } from 'react'
import { Check, ChevronsUpDown } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from '@/components/ui/command'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'
import type { ModelInfo } from '@/pages/admin/modelLabShared'

export type { ModelInfo }

function vendorOf(m: ModelInfo): string {
  const prefix = m.id.split('/')[0] || 'other'
  const fromName = m.name.includes(':') ? m.name.split(':')[0].trim() : ''
  return fromName || prefix
}

function price(m: ModelInfo): string | null {
  if (m.input_usd_per_mtok == null || m.output_usd_per_mtok == null) return null
  return `$${m.input_usd_per_mtok} / $${m.output_usd_per_mtok} per 1M`
}

/** Searchable model combobox: all catalogue models grouped by vendor, with
 * free entry for ids the catalogue does not list. */
export function ModelPicker({
  id,
  value,
  onChange,
  catalog,
  placeholder = 'provider/model',
  clearLabel,
  className,
}: {
  id?: string
  value: string
  onChange: (v: string) => void
  catalog: ModelInfo[]
  placeholder?: string
  /** When set, shows a clear item (calls onChange('')) while a value is set. */
  clearLabel?: string
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')

  const groups = useMemo(() => {
    const map = new Map<string, ModelInfo[]>()
    for (const m of catalog) {
      const key = vendorOf(m)
      map.set(key, [...(map.get(key) ?? []), m])
    }
    return [...map.entries()].sort(([a], [b]) => a.localeCompare(b))
  }, [catalog])

  const typed = search.trim()
  // Only offer free entry for something shaped like an id (`vendor/model`),
  // and list it after the matches: otherwise Enter on a plain search such as
  // "mistral large" would set that text as the model.
  const showCustom = typed.includes('/') && !catalog.some((m) => m.id === typed)

  const pick = (v: string) => {
    onChange(v)
    setOpen(false)
  }

  return (
    <Popover
      open={open}
      onOpenChange={(o) => {
        setOpen(o)
        if (!o) setSearch('')
      }}
    >
      <PopoverTrigger asChild>
        <Button
          id={id}
          type="button"
          variant="outline"
          role="combobox"
          aria-expanded={open}
          className={cn('w-full justify-between px-3 font-mono text-xs font-normal', className)}
        >
          <span className={cn('truncate', !value && 'text-muted-foreground')}>{value || placeholder}</span>
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[var(--radix-popover-trigger-width)] min-w-[22rem] p-0">
        <Command>
          <CommandInput placeholder="Search models" value={search} onValueChange={setSearch} />
          <CommandList className="max-h-72">
            <CommandEmpty>No models found.</CommandEmpty>
            {clearLabel && value && (
              <>
                <CommandGroup>
                  <CommandItem value="__clear__ clear default" onSelect={() => pick('')}>
                    {clearLabel}
                  </CommandItem>
                </CommandGroup>
                <CommandSeparator />
              </>
            )}
            {groups.map(([vendor, items]) => (
              <CommandGroup key={vendor} heading={vendor}>
                {items.map((m) => (
                  <CommandItem key={m.id} value={`${m.id} ${m.name}`} onSelect={() => pick(m.id)}>
                    <Check className={cn('mr-2 h-4 w-4 shrink-0', value === m.id ? 'opacity-100' : 'opacity-0')} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm">{m.name}</div>
                      <div className="truncate font-mono text-xs text-muted-foreground">{m.id}</div>
                    </div>
                    {price(m) && (
                      <span className="ml-2 shrink-0 text-xs text-muted-foreground">{price(m)}</span>
                    )}
                  </CommandItem>
                ))}
              </CommandGroup>
            ))}
            {showCustom && (
              <CommandGroup forceMount>
                <CommandItem forceMount value={`__custom__ ${typed}`} onSelect={() => pick(typed)}>
                  <span className="font-mono text-xs">Use “{typed}”</span>
                </CommandItem>
              </CommandGroup>
            )}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  )
}
