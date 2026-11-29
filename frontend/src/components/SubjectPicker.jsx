import { useEffect, useMemo, useRef, useState } from "react";
import { ALL_SUBJECTS, categoryHue } from "../lib/subjects.js";
import Icon from "./Icon.jsx";
import { SubjectCode } from "./SubjectBadge.jsx";

export default function SubjectPicker({ categories, current, onPick, onClose }) {
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const listRef = useRef(null);
  const total = useMemo(() => categories.reduce((n, c) => n + c.subjects.length, 0), [categories]);

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const match = (s) => !q || s.title.toLowerCase().includes(q) || s.key.toLowerCase().includes(q);
    const out = [];
    if (match(ALL_SUBJECTS) || "everything".includes(q)) out.push({ id: "all", label: "Everything", hue: ALL_SUBJECTS.hue, subjects: [ALL_SUBJECTS] });
    for (const cat of categories) {
      const subjects = cat.subjects.filter(match).map((s) => ({ ...s, hue: categoryHue(cat.id) }));
      if (subjects.length) out.push({ id: cat.id, label: cat.label, hue: categoryHue(cat.id), subjects });
    }
    return out;
  }, [categories, query]);

  const flat = useMemo(() => groups.flatMap((g) => g.subjects), [groups]);

  useEffect(() => setIndex(0), [query]);
  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${index}"]`)?.scrollIntoView({ block: "nearest" });
  }, [index]);

  const onKeyDown = (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setIndex((i) => Math.min(i + 1, flat.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter" && flat[index]) {
      e.preventDefault();
      onPick(flat[index].key);
    } else if (e.key === "Escape") {
      onClose();
    }
  };

  let counter = -1;
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog picker" role="dialog" aria-modal="true" aria-label="Choose a subject" onKeyDown={onKeyDown}>
        <div className="picker-search">
          <Icon name="search" size={18} />
          <input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`Search ${total} subjects`} aria-label="Search subjects" />
          <kbd>Esc</kbd>
        </div>
        <div className="picker-list" ref={listRef} role="listbox" aria-label="Subjects">
          {groups.length === 0 && <p className="empty-note">No subject matches &ldquo;{query}&rdquo;.</p>}
          {groups.map((g) => (
            <div key={g.id} className="picker-group" style={{ "--hue": g.hue }}>
              <h3 className="picker-group-title">
                <span className="dot" />
                {g.label}
              </h3>
              {g.subjects.map((s) => {
                counter += 1;
                const i = counter;
                return (
                  <button
                    key={s.key}
                    type="button"
                    role="option"
                    aria-selected={s.key === current}
                    data-index={i}
                    className={`picker-item${i === index ? " focus" : ""}${s.key === current ? " current" : ""}`}
                    onMouseMove={() => setIndex(i)}
                    onClick={() => onPick(s.key)}
                  >
                    <SubjectCode subjectKey={s.key} hue={g.hue} />
                    <span className="picker-item-title">{s.title}</span>
                    {s.type === "Lab" && <span className="tag">Lab</span>}
                    {s.key === current && <Icon name="check" size={16} />}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
