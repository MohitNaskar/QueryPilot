import { useEffect, useRef, type RefObject } from 'react'

export type DismissReason = 'escape' | 'outside'

/** Calls `onDismiss` on Escape or a pointer press outside every element in `refs`. */
export function useDismiss(
  open: boolean,
  onDismiss: (reason: DismissReason) => void,
  refs: Array<RefObject<HTMLElement | null>>,
) {
  const latest = useRef({ onDismiss, refs })
  useEffect(() => {
    latest.current = { onDismiss, refs }
  })

  useEffect(() => {
    if (!open) return

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') latest.current.onDismiss('escape')
    }
    function onPointerDown(event: PointerEvent) {
      const target = event.target as Node
      const inside = latest.current.refs.some((ref) => ref.current?.contains(target))
      if (!inside) latest.current.onDismiss('outside')
    }

    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('pointerdown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('pointerdown', onPointerDown)
    }
  }, [open])
}
