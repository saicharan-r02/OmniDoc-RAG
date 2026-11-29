const PATHS = {
  plus: <path d="M12 5v14M5 12h14" />,
  send: <path d="M12 19V5M5 12l7-7 7 7" />,
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor" stroke="none" />,
  search: (<><circle cx="11" cy="11" r="6.5" /><path d="M20 20l-4.2-4.2" /></>),
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  copy: (<><rect x="9" y="9" width="11" height="11" rx="2.5" /><path d="M5 15V6.5A2.5 2.5 0 0 1 7.5 4H16" /></>),
  check: <path d="M5 12.5l4.5 4.5L19 7" />,
  trash: <path d="M4 7h16M9.5 11v6M14.5 11v6M6 7l.9 12a2 2 0 0 0 2 1.8h6.2a2 2 0 0 0 2-1.8L18 7M9 7V4.5h6V7" />,
  sun: (<><circle cx="12" cy="12" r="4" /><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4" /></>),
  moon: <path d="M20 14.2A8 8 0 0 1 9.8 4a8 8 0 1 0 10.2 10.2z" />,
  tune: (<><path d="M4 7h9M19 7h1M4 17h1M11 17h9" /><circle cx="16" cy="7" r="2.2" /><circle cx="8" cy="17" r="2.2" /></>),
  chevron: <path d="M6 9.5l6 6 6-6" />,
  chevronRight: <path d="M9.5 6l6 6-6 6" />,
  refresh: <path d="M20 11a8 8 0 0 0-14.4-4M4 4v4h4M4 13a8 8 0 0 0 14.4 4M20 20v-4h-4" />,
  download: <path d="M12 4v11M7.5 11l4.5 4.5 4.5-4.5M5 20h14" />,
  file: (<><path d="M7 3.5h7l4.5 4.5V20a.5.5 0 0 1-.5.5H7a.5.5 0 0 1-.5-.5V4a.5.5 0 0 1 .5-.5z" /><path d="M14 3.5V8h4.5M9.5 13h5M9.5 16.5h5" /></>),
  key: (<><circle cx="8" cy="15" r="3.8" /><path d="M10.8 12.2L19 4M15.5 7.5l2.5 2.5M13 10l2 2" /></>),
  arrowDown: <path d="M12 5v14M6 13l6 6 6-6" />,
  bulb: (<><path d="M9 18h6M10 21h4" /><path d="M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0 0 12 3z" /></>),
  swap: <path d="M7 4L3.5 7.5 7 11M3.5 7.5H18M17 13l3.5 3.5L17 20M20.5 16.5H6" />,
  warn: (<><path d="M12 4l9 15.5H3L12 4z" /><path d="M12 10v4.5M12 17.2v.1" /></>),
  book: (<><path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H19v15H7.5A2.5 2.5 0 0 0 5 20.5v-15z" /><path d="M5 20.5A2.5 2.5 0 0 0 7.5 23H19" /></>),
};

export default function Icon({ name, size = 18, stroke = 1.7, className = "", ...rest }) {
  return (
    <svg
      className={`icon ${className}`}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={stroke}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...rest}
    >
      {PATHS[name]}
    </svg>
  );
}

export function Logo({ size = 28 }) {
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect x="7.5" y="4.5" width="17" height="23" rx="3.5" fill="none" stroke="currentColor" strokeWidth="2" />
      <path d="M12 10.5h8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      <rect x="10.5" y="15" width="11" height="5.5" rx="1.5" fill="var(--accent)" />
    </svg>
  );
}
