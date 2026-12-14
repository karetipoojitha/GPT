// Small inline SVG icons: no icon library needed. They use currentColor,
// so they take the colour of the text around them in light and dark mode.
const base = {
  width: 18,
  height: 18,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 2,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
}

export const PlusIcon = () => (
  <svg {...base}><path d="M12 5v14M5 12h14" /></svg>
)
export const PencilIcon = () => (
  <svg {...base}><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z" /></svg>
)
export const RegenerateIcon = () => (
  <svg {...base}><path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" /></svg>
)
export const PaperclipIcon = () => (
  <svg {...base}><path d="M21 11.5 12.5 20a5 5 0 0 1-7-7L14 4.5a3.5 3.5 0 0 1 5 5L10.5 18a2 2 0 0 1-3-3L15 7.5" /></svg>
)
export const TrashIcon = () => (
  <svg {...base}><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></svg>
)
export const MenuIcon = () => (
  <svg {...base}><path d="M4 6h16M4 12h16M4 18h16" /></svg>
)
export const SendIcon = () => (
  <svg {...base}><path d="M12 19V5M5 12l7-7 7 7" /></svg>
)
export const CopyIcon = () => (
  <svg {...base}><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a2 2 0 0 1 2-2h8" /></svg>
)
export const CheckIcon = () => (
  <svg {...base}><path d="M5 12l5 5 9-10" /></svg>
)
export const ChartIcon = () => (
  <svg {...base}><path d="M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6" /></svg>
)
export const ThumbUpIcon = () => (
  <svg {...base}><path d="M7 11v9H4v-9zM7 11l4-8a2.5 2.5 0 0 1 2.5 2.5V9h5a2 2 0 0 1 2 2.3l-1.2 7A2 2 0 0 1 17.3 20H7" /></svg>
)
export const ThumbDownIcon = () => (
  <svg {...base}><path d="M7 13V4H4v9zM7 13l4 8a2.5 2.5 0 0 0 2.5-2.5V15h5a2 2 0 0 0 2-2.3l-1.2-7A2 2 0 0 0 17.3 4H7" /></svg>
)
export const PulseIcon = () => (
  <svg {...base}><path d="M3 12h4l3-7 4 14 3-7h4" /></svg>
)
export const UsersIcon = () => (
  <svg {...base}><path d="M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM20 20v-1.5a3.5 3.5 0 0 0-2.5-3.35M15.5 4.15a3.5 3.5 0 0 1 0 6.7" /></svg>
)
export const UserIcon = () => (
  <svg {...base}><path d="M19 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-7A3.5 3.5 0 0 0 5 18.5V20M12 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z" /></svg>
)
export const MicIcon = () => (
  <svg {...base}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg>
)
export const StopIcon = () => (
  <svg {...base}><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" /></svg>
)
// filled: a marked (important) message shows a solid star.
export const StarIcon = ({ filled = false }) => (
  <svg {...base} fill={filled ? 'currentColor' : 'none'}>
    <path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z" />
  </svg>
)
export const LogoutIcon = () => (
  <svg {...base}><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10" /></svg>
)
// The MoodGPT logo: a speech bubble with a smile, on the brand colour (styled in styles/layout.css).
export const BrandMark = ({ size = 28 }) => (
  <svg className="brand-mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
    <rect className="bm-bg" width="32" height="32" rx="9" />
    <path className="bm-bubble" d="M8.5 11.5a3.5 3.5 0 0 1 3.5-3.5h8a3.5 3.5 0 0 1 3.5 3.5v5.5a3.5 3.5 0 0 1-3.5 3.5h-4.2L11.5 24v-3.6a3.5 3.5 0 0 1-3-3.4z" />
    <path className="bm-smile" d="M12.8 14.6q3.2 2.6 6.4 0" />
  </svg>
)
