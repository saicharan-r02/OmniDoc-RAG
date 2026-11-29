import { useEffect, useRef } from "react";
import Icon from "./Icon.jsx";
import { SubjectCode } from "./SubjectBadge.jsx";

export default function Composer({ value, onChange, onSend, onStop, streaming, subject, onPickSubject, inputRef }) {
  const localRef = useRef(null);
  const ref = inputRef || localRef;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value, ref]);

  const submit = () => {
    if (!streaming && value.trim()) onSend(value);
  };

  const onKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  const placeholder = subject.key === "All Subjects" ? "Ask about any topic from your courses" : `Ask a question from ${subject.title}`;

  return (
    <div className="composer-wrap">
      <div className="composer">
        <label htmlFor="question" className="sr-only">
          Your question
        </label>
        <textarea
          id="question"
          ref={ref}
          rows={1}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          maxLength={4000}
          autoComplete="off"
        />
        <div className="composer-bar">
          <button type="button" className="chip subject-chip" onClick={onPickSubject} title="Change subject (Ctrl+K)" style={{ "--hue": subject.hue }}>
            <SubjectCode subjectKey={subject.key} hue={subject.hue} size="sm" />
            <span className="chip-text">{subject.title}</span>
            <Icon name="chevron" size={14} />
          </button>

          {streaming ? (
            <button type="button" className="send stop" onClick={onStop} aria-label="Stop">
              <Icon name="stop" size={18} />
            </button>
          ) : (
            <button type="button" className="send" onClick={submit} disabled={!value.trim()} aria-label="Ask">
              <Icon name="send" size={18} stroke={2.2} />
            </button>
          )}
        </div>
      </div>
      <p className="composer-hint">Enter to ask, Shift+Enter for a new line.</p>
    </div>
  );
}
