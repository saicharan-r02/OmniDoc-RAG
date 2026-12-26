import Icon from "./Icon.jsx";
import { SubjectCode } from "./SubjectBadge.jsx";

export default function Welcome({ subject, samples, recent, onAsk, onPickSubject, onChooseSubject, unavailable, serverDown }) {
  return (
    <div className="welcome">
      <div className="welcome-inner">
        <h1>{"What are you studying today?".split(" ").map((t, i) => <span key={t} style={{ "--i": i }}>{t} </span>)}</h1>
        <p className="lede">OmniDoc has been built from your course material. Ask about any topic and get a clear, exam-ready explanation, together with the notes it came from.</p>

        {(serverDown || unavailable) && (
          <div className="alert" role="alert">
            <Icon name="warn" size={18} />
            <div>
              <p>
                {serverDown
                  ? "OmniDoc can't be reached right now. Please try again in a moment."
                  : "The study assistant is not available right now. Please check back soon."}
              </p>
              {import.meta.env?.DEV && serverDown && (
                <p className="dev-hint">
                  Development: start the API with <code>python api.py</code>.
                </p>
              )}
            </div>
          </div>
        )}

        <div className="welcome-subjects">
          <span className="field-label">Subject</span>
          <div className="subject-row">
            <button type="button" className="subject-current" onClick={onPickSubject} style={{ "--hue": subject.hue }}>
              <SubjectCode subjectKey={subject.key} hue={subject.hue} />
              {subject.title}
              <Icon name="chevron" size={15} />
            </button>
            {recent
              .filter((s) => s.key !== subject.key)
              .slice(0, 4)
              .map((s) => (
                <button key={s.key} type="button" className="chip" onClick={() => onChooseSubject(s.key)} style={{ "--hue": s.hue }}>
                  <SubjectCode subjectKey={s.key} hue={s.hue} size="sm" />
                  {s.title}
                </button>
              ))}
          </div>
        </div>

        {samples.length > 0 && (
          <>
          <span className="field-label try">Try asking</span>
          <ul className="ruled" aria-label="Example questions">
            {samples.map((q) => (
              <li key={q}>
                <button type="button" onClick={() => onAsk(q)}>
                  <span>{q}</span>
                  <Icon name="send" size={16} className="ruled-icon" />
                </button>
              </li>
            ))}
          </ul>
          </>
        )}
      </div>
    </div>
  );
}
