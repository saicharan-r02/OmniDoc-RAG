import { subjectCode } from "../lib/subjects.js";

/** Index-tab style marker: the subject's short code on a tinted tab in its category colour. */
export function SubjectCode({ subjectKey, hue, size = "md" }) {
  return (
    <span className={`code code-${size}`} style={{ "--hue": hue }} aria-hidden="true">
      {subjectCode(subjectKey)}
    </span>
  );
}

export function SubjectBadge({ subject }) {
  return (
    <span className="subject-badge" style={{ "--hue": subject.hue }}>
      <SubjectCode subjectKey={subject.key} hue={subject.hue} size="sm" />
      <span className="subject-badge-title">{subject.title}</span>
    </span>
  );
}
