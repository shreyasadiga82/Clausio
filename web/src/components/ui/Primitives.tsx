import * as SelectPrimitive from '@radix-ui/react-select'
import * as SliderPrimitive from '@radix-ui/react-slider'
import * as SwitchPrimitive from '@radix-ui/react-switch'
import * as TabsPrimitive from '@radix-ui/react-tabs'
import { useReducedMotion } from 'framer-motion'
import { Check, ChevronDown, Loader2 } from 'lucide-react'
import {
  forwardRef,
  useEffect,
  useId,
  useState,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
} from 'react'
import { motion } from 'framer-motion'
import { Tilt3DCard } from './Motion3D'

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'
export type ButtonSize = 'sm' | 'md' | 'lg'

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    'bg-[var(--accent)] text-[var(--accent-ink)] font-medium hover:brightness-110 border border-transparent btn-3d-primary',
  secondary:
    'bg-[var(--surface-2)] text-[var(--text-1)] border border-[var(--border)] hover:border-[var(--border-strong)] hover:bg-[var(--surface-3)] btn-3d-secondary',
  ghost:
    'bg-transparent text-[var(--text-2)] border border-transparent hover:text-[var(--text-1)] hover:bg-[var(--surface-2)]',
  danger:
    'bg-[var(--danger-soft)] text-[var(--danger)] border border-[var(--danger)]/30 hover:border-[var(--danger)] btn-3d-secondary',
}

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: 'h-8 px-3 text-[12px] rounded-[10px] gap-1.5',
  md: 'h-9 px-3.5 text-[13px] rounded-[12px] gap-2',
  lg: 'h-11 px-5 text-[14px] rounded-[12px] gap-2',
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ variant = 'secondary', size = 'md', loading, disabled, className = '', children, ...rest }, ref) => (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed hover:-translate-y-px active:translate-y-0 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...rest}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  ),
)
Button.displayName = 'Button'

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string
  active?: boolean
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(
  ({ label, active, className = '', children, ...rest }, ref) => (
    <button
      ref={ref}
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex h-9 w-9 items-center justify-center rounded-[10px] border transition-all duration-150 cursor-pointer hover:-translate-y-px ${
        active
          ? 'border-[var(--accent)]/40 bg-[var(--accent-soft)] text-[var(--accent)]'
          : 'border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-2)] hover:text-[var(--text-1)] hover:border-[var(--border-strong)]'
      } ${className}`}
      {...rest}
    >
      {children}
    </button>
  ),
)
IconButton.displayName = 'IconButton'

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  ({ className = '', ...rest }, ref) => (
    <input
      ref={ref}
      className={`h-9 w-full rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-3 text-[13px] text-[var(--text-1)] placeholder:text-[var(--text-3)] transition-colors hover:border-[var(--border-strong)] focus:border-[var(--accent)] focus:outline-none ${className}`}
      {...rest}
    />
  ),
)
Input.displayName = 'Input'

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className = '', ...rest }, ref) => (
    <textarea
      ref={ref}
      className={`w-full rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-[13px] text-[var(--text-1)] placeholder:text-[var(--text-3)] transition-colors hover:border-[var(--border-strong)] focus:border-[var(--accent)] focus:outline-none ${className}`}
      {...rest}
    />
  ),
)
Textarea.displayName = 'Textarea'

export interface SelectOption {
  value: string
  label: string
}

export function Select({
  value,
  onValueChange,
  options,
  placeholder = 'Select…',
  ariaLabel,
  className = '',
}: {
  value: string
  onValueChange: (val: string) => void
  options: SelectOption[]
  placeholder?: string
  ariaLabel?: string
  className?: string
}) {
  return (
    <SelectPrimitive.Root value={value} onValueChange={onValueChange}>
      <SelectPrimitive.Trigger
        aria-label={ariaLabel || placeholder}
        className={`inline-flex h-9 items-center justify-between gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-3 text-[13px] text-[var(--text-1)] hover:border-[var(--border-strong)] cursor-pointer ${className}`}
      >
        <SelectPrimitive.Value placeholder={placeholder} />
        <SelectPrimitive.Icon>
          <ChevronDown className="h-3.5 w-3.5 text-[var(--text-3)]" />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          position="popper"
          sideOffset={4}
          className="z-50 max-h-64 min-w-[160px] overflow-hidden rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface-2)] p-1 shadow-[var(--shadow-popover)]"
        >
          <SelectPrimitive.Viewport>
            {options.map((opt) => (
              <SelectPrimitive.Item
                key={opt.value}
                value={opt.value}
                className="relative flex cursor-pointer select-none items-center justify-between rounded-[8px] px-2.5 py-1.5 text-[13px] text-[var(--text-1)] outline-none data-[highlighted]:bg-[var(--surface-3)] data-[state=checked]:text-[var(--accent)]"
              >
                <SelectPrimitive.ItemText>{opt.label}</SelectPrimitive.ItemText>
                <SelectPrimitive.ItemIndicator>
                  <Check className="h-3.5 w-3.5 text-[var(--accent)]" />
                </SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  )
}

export function Slider({
  value,
  onValueChange,
  min = 0,
  max = 100,
  step = 1,
  ariaLabel,
}: {
  value: number
  onValueChange: (val: number) => void
  min?: number
  max?: number
  step?: number
  ariaLabel: string
}) {
  return (
    <SliderPrimitive.Root
      value={[value]}
      onValueChange={([v]) => {
        if (typeof v === 'number') onValueChange(v)
      }}
      min={min}
      max={max}
      step={step}
      aria-label={ariaLabel}
      className="relative flex h-5 w-full touch-none select-none items-center cursor-pointer"
    >
      <SliderPrimitive.Track className="relative h-1.5 w-full grow overflow-hidden rounded-full bg-[var(--surface-3)]">
        <SliderPrimitive.Range className="absolute h-full bg-[var(--accent)]" />
      </SliderPrimitive.Track>
      <SliderPrimitive.Thumb className="block h-4 w-4 rounded-full border-2 border-[var(--accent)] bg-[var(--surface-1)] shadow transition-transform hover:scale-110" />
    </SliderPrimitive.Root>
  )
}

export function Toggle({
  checked,
  onCheckedChange,
  ariaLabel,
  disabled,
}: {
  checked: boolean
  onCheckedChange: (val: boolean) => void
  ariaLabel: string
  disabled?: boolean
}) {
  return (
    <SwitchPrimitive.Root
      checked={checked}
      onCheckedChange={onCheckedChange}
      aria-label={ariaLabel}
      disabled={disabled}
      className="relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border border-[var(--border)] bg-[var(--surface-3)] transition-colors data-[state=checked]:bg-[var(--accent)] disabled:opacity-50"
    >
      <SwitchPrimitive.Thumb className="pointer-events-none block h-3.5 w-3.5 translate-x-0.5 rounded-full bg-[var(--text-1)] transition-transform data-[state=checked]:translate-x-4 data-[state=checked]:bg-[var(--accent-ink)]" />
    </SwitchPrimitive.Root>
  )
}

export const Tabs = TabsPrimitive.Root
export const TabsList = forwardRef<
  HTMLDivElement,
  TabsPrimitive.TabsListProps
>(({ className = '', ...rest }, ref) => (
  <TabsPrimitive.List
    ref={ref}
    className={`inline-flex items-center gap-1 rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] p-1 ${className}`}
    {...rest}
  />
))
TabsList.displayName = 'TabsList'

export const TabsTrigger = forwardRef<
  HTMLButtonElement,
  TabsPrimitive.TabsTriggerProps
>(({ className = '', ...rest }, ref) => (
  <TabsPrimitive.Trigger
    ref={ref}
    className={`inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 text-[12px] font-medium text-[var(--text-2)] transition-all cursor-pointer hover:text-[var(--text-1)] data-[state=active]:bg-[var(--surface-1)] data-[state=active]:text-[var(--text-1)] data-[state=active]:shadow-sm ${className}`}
    {...rest}
  />
))
TabsTrigger.displayName = 'TabsTrigger'

export const TabsContent = TabsPrimitive.Content

export function SegmentedControl<T extends string>({
  value,
  onChange,
  options,
  ariaLabel,
}: {
  value: T
  onChange: (val: T) => void
  options: { value: T; label: string }[]
  ariaLabel: string
}) {
  const pillId = useId()
  const reduced = useReducedMotion()
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className="inline-flex flex-wrap items-center gap-1 rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] p-1 shadow-[inset_0_1px_2px_rgba(0,0,0,0.45)]"
    >
      {options.map((o) => {
        const active = o.value === value
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(o.value)}
            className={`relative rounded-[8px] px-2.5 py-1 text-[12px] font-medium transition-colors cursor-pointer ${
              active
                ? 'text-[var(--accent)]'
                : 'text-[var(--text-2)] hover:text-[var(--text-1)]'
            }`}
          >
            {active && (
              <motion.span
                layoutId={`seg-${pillId}`}
                transition={
                  reduced
                    ? { duration: 0.01 }
                    : { type: 'spring', stiffness: 420, damping: 32 }
                }
                className="absolute inset-0 rounded-[8px] border border-[var(--accent)]/35 bg-[var(--accent-soft)] shadow-[inset_0_1px_0_rgba(94,234,212,0.16)]"
              />
            )}
            <span className="relative z-10">{o.label}</span>
          </button>
        )
      })}
    </div>
  )
}

export type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'info'

const BADGE_CLASSES: Record<BadgeTone, string> = {
  neutral: 'bg-[var(--surface-2)] text-[var(--text-2)] border-[var(--border)]',
  accent: 'bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--accent)]/30',
  success: 'bg-[var(--success-soft)] text-[var(--success)] border-[var(--success)]/30',
  warning: 'bg-[var(--warning-soft)] text-[var(--warning)] border-[var(--warning)]/30',
  danger: 'bg-[var(--danger-soft)] text-[var(--danger)] border-[var(--danger)]/30',
  info: 'bg-[var(--info-soft)] text-[var(--info)] border-[var(--info)]/30',
}

export function Badge({
  tone = 'neutral',
  mono = false,
  className = '',
  children,
}: {
  tone?: BadgeTone
  mono?: boolean
  className?: string
  children: ReactNode
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-[8px] border px-2 py-0.5 text-[12px] leading-tight ${
        mono ? 'font-mono tabular-nums' : 'font-medium'
      } ${BADGE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

export function Card({
  className = '',
  children,
  ...rest
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`surface-card-3d p-5 ${className}`} {...rest}>
      {children}
    </div>
  )
}

export function MetricCard({
  label,
  value,
  suffix = '',
  decimals = 0,
  icon,
  dotTone = 'success',
  sublabel,
  onClick,
}: {
  label: string
  value: number
  suffix?: string
  decimals?: number
  icon: ReactNode
  dotTone?: 'success' | 'accent' | 'info' | 'warning' | 'danger'
  sublabel?: string
  onClick?: () => void
}) {
  const reduced = useReducedMotion()
  const [display, setDisplay] = useState(reduced ? value : 0)

  useEffect(() => {
    if (reduced) {
      setDisplay(value)
      return
    }
    let raf = 0
    const start = performance.now()
    const dur = 480
    const step = (now: number) => {
      const p = Math.min(1, (now - start) / dur)
      const eased = 1 - Math.pow(1 - p, 3)
      setDisplay(value * eased)
      if (p < 1) raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [value, reduced])

  const dotColor: Record<string, string> = {
    success: 'var(--success)',
    accent: 'var(--accent)',
    info: 'var(--info)',
    warning: 'var(--warning)',
    danger: 'var(--danger)',
  }

  return (
    <Tilt3DCard
      maxTilt={4.5}
      onClick={onClick}
      className={`density-pad flex items-center justify-between gap-4 ${
        onClick ? 'cursor-pointer' : ''
      }`}
    >
      <div className="flex items-center gap-3.5" style={{ transform: 'translateZ(10px)' }}>
        <div className="flex h-10 w-10 items-center justify-center rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface-2)] text-[var(--accent)] shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_6px_14px_rgba(0,0,0,0.45)]">
          {icon}
        </div>
        <div>
          <div className="tabular-nums text-[28px] font-semibold leading-none tracking-[-0.02em] text-[var(--text-1)]">
            {decimals > 0 ? display.toFixed(decimals) : Math.round(display).toLocaleString()}
            {suffix}
          </div>
          <div className="mt-1.5 text-[13px] text-[var(--text-2)]">{label}</div>
          {sublabel && <div className="text-[12px] text-[var(--text-3)]">{sublabel}</div>}
        </div>
      </div>
      <span className="relative flex h-2.5 w-2.5 shrink-0 items-center justify-center" aria-hidden="true">
        <span
          className="absolute inset-0 rounded-full animate-pulse-halo"
          style={{ backgroundColor: dotColor[dotTone] }}
        />
        <span
          className="relative h-2 w-2 rounded-full"
          style={{ backgroundColor: dotColor[dotTone] }}
        />
      </span>
    </Tilt3DCard>
  )
}
