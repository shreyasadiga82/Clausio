import * as DialogPrimitive from '@radix-ui/react-dialog'
import * as HoverCardPrimitive from '@radix-ui/react-hover-card'
import * as PopoverPrimitive from '@radix-ui/react-popover'
import * as TooltipPrimitive from '@radix-ui/react-tooltip'
import { AnimatePresence, motion } from 'framer-motion'
import { AlertTriangle, Inbox, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { useClausio } from '../../context/ClausioContext'
import { Button } from './Primitives'

export function Tooltip({ content, children }: { content: string; children: ReactNode }) {
  return (
    <TooltipPrimitive.Provider delayDuration={250}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            sideOffset={6}
            className="z-50 max-w-xs rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-2)] px-2.5 py-1.5 text-[12px] text-[var(--text-1)] shadow-[var(--shadow-popover)]"
          >
            {content}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  )
}

export function Popover({
  trigger,
  children,
}: {
  trigger: ReactNode
  children: ReactNode
}) {
  return (
    <PopoverPrimitive.Root>
      <PopoverPrimitive.Trigger asChild>{trigger}</PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content
          sideOffset={8}
          className="z-50 w-80 rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface-2)] p-3 shadow-[var(--shadow-popover)]"
        >
          {children}
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  )
}

export function HoverCard({
  trigger,
  children,
}: {
  trigger: ReactNode
  children: ReactNode
}) {
  return (
    <HoverCardPrimitive.Root openDelay={180} closeDelay={120}>
      <HoverCardPrimitive.Trigger asChild>{trigger}</HoverCardPrimitive.Trigger>
      <HoverCardPrimitive.Portal>
        <HoverCardPrimitive.Content
          sideOffset={6}
          className="z-50 w-80 rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface-2)] p-3.5 text-[13px] text-[var(--text-1)] shadow-[var(--shadow-popover)]"
        >
          {children}
        </HoverCardPrimitive.Content>
      </HoverCardPrimitive.Portal>
    </HoverCardPrimitive.Root>
  )
}

export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
  maxWidth = 'max-w-lg',
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  title: string
  description?: string
  children: ReactNode
  maxWidth?: string
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
        <DialogPrimitive.Content
          className={`fixed left-1/2 top-1/2 z-50 w-[94vw] ${maxWidth} -translate-x-1/2 -translate-y-1/2 rounded-[16px] border border-[var(--border-strong)] glass-surface p-6 shadow-[var(--shadow-popover)]`}
        >
          <div className="flex items-start justify-between gap-4">
            <div>
              <DialogPrimitive.Title className="text-[16px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
                {title}
              </DialogPrimitive.Title>
              {description && (
                <DialogPrimitive.Description className="mt-1 text-[13px] text-[var(--text-2)]">
                  {description}
                </DialogPrimitive.Description>
              )}
            </div>
            <DialogPrimitive.Close
              aria-label="Close modal"
              className="rounded-[8px] p-1 text-[var(--text-3)] hover:bg-[var(--surface-3)] hover:text-[var(--text-1)] cursor-pointer"
            >
              <X className="h-4 w-4" />
            </DialogPrimitive.Close>
          </div>
          <div className="mt-4">{children}</div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}

export function Drawer({
  open,
  onOpenChange,
  title,
  subtitle,
  children,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  title: string
  subtitle?: string
  children: ReactNode
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/55 backdrop-blur-xs" />
        <DialogPrimitive.Content className="fixed right-0 top-0 bottom-0 z-50 flex w-[92vw] max-w-xl flex-col border-l border-[var(--border-strong)] bg-[var(--surface-1)] shadow-[var(--shadow-popover)]">
          <div className="flex items-start justify-between gap-4 border-b border-[var(--border)] px-5 py-4">
            <div>
              <DialogPrimitive.Title className="text-[15px] font-semibold text-[var(--text-1)]">
                {title}
              </DialogPrimitive.Title>
              {subtitle && (
                <DialogPrimitive.Description className="mt-0.5 text-[12px] text-[var(--text-3)]">
                  {subtitle}
                </DialogPrimitive.Description>
              )}
            </div>
            <DialogPrimitive.Close
              aria-label="Close drawer"
              className="rounded-[8px] p-1.5 text-[var(--text-3)] hover:bg-[var(--surface-2)] hover:text-[var(--text-1)] cursor-pointer"
            >
              <X className="h-4 w-4" />
            </DialogPrimitive.Close>
          </div>
          <div className="flex-1 overflow-y-auto p-5">{children}</div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  message,
  confirmLabel = 'Confirm',
  onConfirm,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  title: string
  message: string
  confirmLabel?: string
  onConfirm: () => void | Promise<void>
}) {
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={title} description={message} maxWidth="max-w-md">
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="ghost" onClick={() => onOpenChange(false)}>
          Cancel
        </Button>
        <Button
          variant="danger"
          onClick={async () => {
            await onConfirm()
            onOpenChange(false)
          }}
        >
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  )
}

export function ToastViewport() {
  const { toasts, dismissToast } = useClausio()
  const borderByVariant: Record<string, string> = {
    info: 'border-[var(--info)]/40',
    success: 'border-[var(--success)]/40',
    warning: 'border-[var(--warning)]/40',
    danger: 'border-[var(--danger)]/40',
  }
  return (
    <div
      aria-live="polite"
      className="fixed bottom-4 right-4 z-[60] flex w-80 flex-col gap-2"
    >
      <AnimatePresence initial={false}>
        {toasts.map((t) => (
          <motion.div
            layout
            key={t.id}
            initial={{ opacity: 0, x: 24, scale: 0.96 }}
            animate={{ opacity: 1, x: 0, scale: 1 }}
            exit={{ opacity: 0, x: 24, scale: 0.96 }}
            transition={{ type: 'spring', stiffness: 360, damping: 28 }}
            className={`surface-card-3d flex items-start justify-between gap-3 rounded-[12px] border bg-[var(--surface-2)] p-3 shadow-[var(--shadow-popover)] ${
              borderByVariant[t.variant || 'info']
            }`}
          >
            <div>
              <div className="text-[13px] font-medium text-[var(--text-1)]">{t.title}</div>
              {t.description && (
                <div className="mt-0.5 text-[12px] text-[var(--text-2)]">{t.description}</div>
              )}
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismissToast(t.id)}
              className="text-[var(--text-3)] hover:text-[var(--text-1)] cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}

export function Skeleton({ className = 'h-4 w-full' }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-shimmer rounded-[8px] border border-[var(--border)] ${className}`}
    />
  )
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode
  title: string
  description: string
  action?: ReactNode
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
      className="surface-card-3d flex flex-col items-center justify-center px-6 py-14 text-center"
    >
      <div className="relative mb-4 flex h-14 w-14 items-center justify-center">
        <span className="absolute inset-0 rounded-[16px] border border-[var(--accent)]/25 bg-[var(--accent-soft)] animate-pulse-halo" />
        <div className="relative flex h-12 w-12 items-center justify-center rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface-2)] text-[var(--accent)] shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_10px_24px_rgba(0,0,0,0.5)]">
          {icon || <Inbox className="h-5 w-5" />}
        </div>
      </div>
      <h3 className="text-[15px] font-semibold text-[var(--text-1)]">{title}</h3>
      <p className="mt-1 max-w-md text-[13px] text-[var(--text-2)]">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </motion.div>
  )
}

export function ErrorState({
  title = 'Something went wrong',
  message,
  onRetry,
}: {
  title?: string
  message: string
  onRetry?: () => void
}) {
  return (
    <div
      role="alert"
      className="rounded-[16px] border border-[var(--danger)]/30 bg-[var(--danger-soft)] p-5"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-[var(--danger)]" />
        <div className="flex-1">
          <div className="text-[14px] font-semibold text-[var(--text-1)]">{title}</div>
          <div className="mt-1 text-[13px] text-[var(--text-2)]">{message}</div>
          {onRetry && (
            <div className="mt-3">
              <Button size="sm" variant="secondary" onClick={onRetry}>
                Retry
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
