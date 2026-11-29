import { useEffect, useRef, useState } from "react";
import Icon from "./Icon.jsx";

const THEMES = [
  { id: "system", label: "System" },
  { id: "dark", label: "Dark" },
  { id: "light", label: "Light" },
];

export default function SettingsModal({ theme, onTheme, onClearHistory, savedCount, onClose }) {
  const [confirmClear, setConfirmClear] = useState(false);
  const dialogRef = useRef(null);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    dialogRef.current?.querySelector("button[role='radio']")?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog settings" role="dialog" aria-modal="true" aria-labelledby="prefs-title" ref={dialogRef}>
        <header className="dialog-head">
          <h2 id="prefs-title">Preferences</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close preferences">
            <Icon name="x" />
          </button>
        </header>

        <div className="dialog-body">
          <section>
            <h3>Appearance</h3>
            <div className="segmented" role="radiogroup" aria-label="Theme">
              {THEMES.map((t) => (
                <button key={t.id} type="button" role="radio" aria-checked={theme === t.id} className={theme === t.id ? "on" : ""} onClick={() => onTheme(t.id)}>
                  {t.label}
                </button>
              ))}
            </div>
          </section>

          <section>
            <h3>Saved questions</h3>
            <p className="help">{savedCount === 0 ? "Nothing saved yet." : `${savedCount} study ${savedCount === 1 ? "session is" : "sessions are"} saved in this browser only.`}</p>
            <button
              type="button"
              className={`btn danger${confirmClear ? " confirm" : ""}`}
              disabled={savedCount === 0}
              onClick={() => {
                if (confirmClear) {
                  onClearHistory();
                  setConfirmClear(false);
                } else setConfirmClear(true);
              }}
              onBlur={() => setConfirmClear(false)}
            >
              <Icon name="trash" size={15} />
              {confirmClear ? "Click again to delete everything" : "Delete saved questions"}
            </button>
          </section>
        </div>
      </div>
    </div>
  );
}
