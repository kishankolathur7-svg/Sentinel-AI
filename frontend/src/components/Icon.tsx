/** Lines on a 24 by 24 grid. */
const SHAPES = {
  dashboard: 'M4 20V11M12 20V4M20 20v-6',
  audit: 'M6 3h12v18H6zM9.5 8.5h5M9.5 12.5h5M9.5 16.5h2.5',
  tasks: 'M3.5 6.5l1.8 1.8L8.5 5M3.5 16.5l1.8 1.8 3.2-3.3M12.5 7H21M12.5 17H21',
  files: 'M3 19V5h6.5l2.5 3h9v11z',
  plus: 'M12 5v14M5 12h14',
  attention: 'M12 4v10M12 19.5v.01',
  running: 'M3 16.5l5.5-6 4.5 4L21 6M15.5 6H21v5.5',
  yes: 'M4 12.5l5 5L20 6.5',
  no: 'M5 5l14 14M19 5L5 19',
  people:
    'M9 11.5a3.75 3.75 0 1 0 0-7.5 3.75 3.75 0 0 0 0 7.5M2.5 20v-1.5a4 4 0 0 1 4-4h5a4 4 0 0 1 4 4V20M16 4.3a3.75 3.75 0 0 1 0 7M18.5 14.8a4 4 0 0 1 3 3.7V20',
}

export type IconName = keyof typeof SHAPES

/** Only decoration: always put words next to it. */
export function Icon({ name, size = 22 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={SHAPES[name]} />
    </svg>
  )
}
