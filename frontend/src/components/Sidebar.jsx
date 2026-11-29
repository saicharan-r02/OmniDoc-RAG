import { useMemo, useState } from "react";
import { groupSessions } from "../lib/storage.js";
import Icon, { Logo } from "./Icon.jsx";
import { SubjectCode } from "./SubjectBadge.jsx";

function HistoryItem({ session, subject, active, onSelect, onDelete }) {
  const [confirm, setConfirm] = useState(false);
  return (
    <li className={`history-item${active ? " active" : ""}`} onMouseLeave={() => setConfirm(false)}>
      <button type="button" className="history-main" onClick={() => onSelect(session.id)} aria-current={active ? "page" : undefined}>
        <SubjectCode subjectKey={session.subject} hue={subject?.hue ?? 250} size="sm" />
        <span className="history-title">{session.title}</span>
      </button>
      <button
        type="button"
        className={`history-delete${confirm ? " confirm" : ""}`}
        onClick={() => (confirm ? onDelete(session.id) : setConfirm(true))}
        onBlur={() => setConfirm(false)}
        aria-label={confirm ? `Confirm delete ${session.title}` : `Delete ${session.title}`}
      >
        {confirm ? "Delete?" : <Icon name="trash" size={15} />}
      </button>
    </li>
  );
}

export default function Sidebar({ sessions, activeId, subjectsByKey, onSelect, onNew, onDelete, onOpenSettings, theme, onToggleTheme, open, onClose }) {
  const [query, setQuery] = useState("");
  const groups = useMemo(() => groupSessions(sessions, query), [sessions, query]);

  return (
    <>
      {open && <div className="scrim" onClick={onClose} />}
      <aside className={`sidebar${open ? " open" : ""}`} aria-label="Past questions">
        <div className="brand">
          <Logo />
          <span className="brand-text">
            <span className="brand-name">OmniDoc</span>
            <span className="brand-sub">Study assistant</span>
          </span>
          <button type="button" className="icon-btn mobile-only" onClick={onClose} aria-label="Close menu">
            <Icon name="x" />
          </button>
        </div>

        <button type="button" className="btn new-chat" onClick={onNew}>
          <Icon name="plus" size={17} />
          New topic
        </button>

        <div className="search">
          <Icon name="search" size={16} />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search past questions" aria-label="Search past questions" />
        </div>

        <nav className="history" aria-label="Past study sessions">
          {sessions.length === 0 && <p className="empty-note">Your questions are saved here, in this browser only.</p>}
          {sessions.length > 0 && groups.length === 0 && <p className="empty-note">Nothing matches &ldquo;{query}&rdquo;.</p>}
          {groups.map((g) => (
            <div key={g.label} className="history-group">
              <h3>{g.label}</h3>
              <ul>
                {g.items.map((s) => (
                  <HistoryItem key={s.id} session={s} subject={subjectsByKey[s.subject]} active={s.id === activeId} onSelect={onSelect} onDelete={onDelete} />
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <footer className="sidebar-foot">
          <span className="foot-note">Built from your course material</span>
          <div className="foot-actions">
            <button type="button" className="icon-btn" onClick={onToggleTheme} aria-label={`Theme: ${theme}. Click to change`} title={`Theme: ${theme}`}>
              <Icon name={theme === "light" ? "sun" : "moon"} />
            </button>
            <button type="button" className="icon-btn" onClick={onOpenSettings} aria-label="Preferences" title="Preferences">
              <Icon name="tune" />
            </button>
          </div>
        </footer>
      </aside>
    </>
  );
}
