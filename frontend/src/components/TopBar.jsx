import Icon from "./Icon.jsx";
import { SubjectCode } from "./SubjectBadge.jsx";

export default function TopBar({ subject, onPickSubject, onOpenMenu, onExport, canExport, title, onStory }) {
  return (
    <header className="topbar">
      <button type="button" className="icon-btn mobile-only" onClick={onOpenMenu} aria-label="Open menu">
        <Icon name="menu" />
      </button>
      <button type="button" className="subject-switch" onClick={onPickSubject} style={{ "--hue": subject.hue }} title="Change subject (Ctrl+K)">
        <SubjectCode subjectKey={subject.key} hue={subject.hue} />
        <span className="subject-switch-text">
          <span className="subject-switch-title">{subject.title}</span>
          {title && <span className="subject-switch-sub">{title}</span>}
        </span>
        <Icon name="chevron" size={16} />
      </button>
      <span className="spacer" />
      <button type="button" className="ghost-btn" onClick={onStory}>How it works</button>
      {canExport && (
        <button type="button" className="ghost-btn" onClick={onExport} title="Download this explanation as a Markdown file">
          <Icon name="download" size={16} />
          <span className="hide-narrow">Save notes</span>
        </button>
      )}
    </header>
  );
}
