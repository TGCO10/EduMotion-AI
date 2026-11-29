interface StatusChipProps { status: string }

const STATUS_CONFIG: Record<string, { label: string; cls: string }> = {
  pending:      { label: 'PENDING',      cls: 'chip' },
  validating:   { label: 'VALIDATING',   cls: 'chip chip-warning' },
  transcribing: { label: 'TRANSCRIBING', cls: 'chip chip-warning' },
  analysing:    { label: 'ANALYSING',    cls: 'chip chip-warning' },
  storyboarding:{ label: 'STORYBOARD',   cls: 'chip chip-warning' },
  animating:    { label: 'ANIMATING',    cls: 'chip chip-warning' },
  rendering:    { label: 'RENDERING',    cls: 'chip chip-warning' },
  completed:    { label: 'COMPLETED',    cls: 'chip chip-success' },
  failed:       { label: 'FAILED',       cls: 'chip chip-error' },
  cancelled:    { label: 'CANCELLED',    cls: 'chip' },
}

export default function StatusChip({ status }: StatusChipProps) {
  const cfg = STATUS_CONFIG[status] ?? { label: status.toUpperCase(), cls: 'chip' }
  return <span className={cfg.cls}>{cfg.label}</span>
}
