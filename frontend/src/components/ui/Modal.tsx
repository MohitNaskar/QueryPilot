import { useEffect, useId, useRef, type ReactNode, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import { useDismiss } from '../../hooks/useDismiss'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { cn } from '../../lib/cn'

interface ModalProps {
  open: boolean
  onClose: () => void
  title: string
  placement: 'left' | 'right' | 'center'
  returnFocusRef?: RefObject<HTMLElement | null>
  /** Extra classes for the scrolling body, e.g. a background tint. */
  bodyClassName?: string
  children: ReactNode
}

const PANEL: Record<ModalProps['placement'], string> = {
  left: 'fixed inset-y-0 left-0 w-80 max-w-full border-r-2 h-dvh',
  right: 'fixed inset-y-0 right-0 w-[26rem] max-w-full border-l-2 h-dvh',
  center: 'relative w-full max-w-lg rounded-md border-2 max-h-[calc(100dvh-2rem)]',
}

/** Drawer or dialog. Modal: traps focus, closes on Escape or outside tap, restores focus. */
export function Modal({
  open,
  onClose,
  title,
  placement,
  returnFocusRef,
  bodyClassName,
  children,
}: ModalProps) {
  const panelRef = useRef<HTMLDivElement>(null)
  const titleId = useId()

  useFocusTrap(panelRef, open, returnFocusRef)
  useDismiss(open, onClose, [panelRef])

  useEffect(() => {
    if (!open) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previous
    }
  }, [open])

  if (!open) return null

  return createPortal(
    <div
      className={cn(
        'fixed inset-0 z-50 bg-ink/50',
        placement === 'center' && 'flex items-center justify-center p-4',
      )}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={cn('flex flex-col overflow-hidden border-ink bg-raised', PANEL[placement])}
      >
        <div className="flex shrink-0 items-center justify-between border-b border-sage px-4 py-2">
          <h2 id={titleId} className="text-lg font-semibold">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex size-11 items-center justify-center rounded-md hover:bg-sage-tint"
          >
            <X aria-hidden="true" className="size-6" />
            <span className="sr-only">Close {title}</span>
          </button>
        </div>
        <div className={cn('min-h-0 flex-1 overflow-y-auto', bodyClassName)}>{children}</div>
      </div>
    </div>,
    document.body,
  )
}
