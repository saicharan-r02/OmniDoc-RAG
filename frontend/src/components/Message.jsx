import { memo, useState } from "react";
import { citedIds } from "../lib/markdown.js";
import Icon, { Logo } from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import Sources from "./Sources.jsx";
import { SubjectBadge } from "./SubjectBadge.jsx";

function QuestionBlock({ message }) {
  return (
    <div className="msg question">
      <h2 className="question-text">{message.content}</h2>
    </div>
  );
}

function AnswerBlock({ message, question, subject, isLast, onRetry, onAsk, onSearchAll }) {
  const [copied, setCopied] = useState(false);
  const [activeSource, setActiveSource] = useState(null);

  const live = message.state === "streaming";
  const cited = citedIds(message.content);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard unavailable */
    }
  };

  const openSource = (id) => {
    setActiveSource(id);
    requestAnimationFrame(() => document.getElementById(`sources-${message.id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  };

  return (
    <div className="msg answer">
      <header className="msg-head">
        <span className="answer-mark">
          <Logo size={20} />
          OmniDoc
        </span>
        <SubjectBadge subject={subject} />
      </header>

      {live && message.status && !message.content && (
        <p className="status" role="status" aria-live="polite">
          <span className="pulse" />
          {message.status}
        </p>
      )}

      {message.content && <Markdown text={message.content} streaming={live} sources={message.sources} onCite={openSource} />}
      {live && message.content && <span className="caret" aria-hidden="true" />}

      {message.state === "stopped" && <p className="muted-note">Stopped.</p>}

      {message.error && (
        <div className="alert" role="alert">
          <Icon name="warn" size={18} />
          <div>
            <p>{message.error.message}</p>
            {isLast && (
              <div className="alert-actions">
                <button type="button" className="btn" onClick={onRetry}>
                  <Icon name="refresh" size={15} />
                  Try again
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {message.reason === "out_of_scope" && subject.key !== "All Subjects" && (
        <button type="button" className="btn" onClick={() => onSearchAll(question)}>
          <Icon name="search" size={15} />
          Search all subjects
        </button>
      )}

      {message.sources.length > 0 && !live && (
        <div id={`sources-${message.id}`}>
          <Sources sources={message.sources} cited={cited} activeId={activeSource} onToggle={setActiveSource} question={question} hue={subject.hue} />
        </div>
      )}

      {!live && message.content && message.reason !== "out_of_scope" && (
        <div className="msg-actions">
          <button type="button" className="ghost-btn" onClick={copy} aria-label="Copy explanation">
            <Icon name={copied ? "check" : "copy"} size={15} />
            {copied ? "Copied" : "Copy"}
          </button>
          {isLast && (
            <button type="button" className="ghost-btn" onClick={onRetry} aria-label="Explain again">
              <Icon name="refresh" size={15} />
              Explain again
            </button>
          )}
        </div>
      )}

      {isLast && !live && message.followups.length > 0 && (
        <div className="followups">
          <span className="followups-label">Keep studying</span>
          {message.followups.map((q) => (
            <button key={q} type="button" className="followup" onClick={() => onAsk(q)}>
              {q}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Message(props) {
  return props.message.role === "user" ? <QuestionBlock message={props.message} /> : <AnswerBlock {...props} />;
}

export default memo(Message);
