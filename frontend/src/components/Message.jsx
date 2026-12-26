import { memo, useEffect, useRef, useState } from "react";
import { claim, say, setVoice, voiceOn } from "../lib/speak.js";
import { citedIds } from "../lib/markdown.js";
import Icon, { Logo } from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import LifeLab from "./LifeLab.jsx";
import Scene from "./Scene.jsx";
import Visual from "./Visual.jsx";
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

  const [tour, setTour] = useState(null); // "text" reads the answer, then "visual" plays
  const wasLive = useRef(live);
  const top = useRef(null);
  const picture = useRef(null);
  const startTour = () => { claim(() => setTour(null)); setTour("text"); };
  useEffect(() => {
    const finished = wasLive.current && !live && message.state !== "stopped" && !message.error && message.reason !== "out_of_scope";
    wasLive.current = live;
    if (finished && voiceOn()) startTour();
  }, [live]);
  useEffect(() => {
    if (!tour) return;
    const target = tour === "text" ? top : picture;
    const scroll = setTimeout(() => target.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 400);
    const stop = tour === "text" ? say(message.content, () => setTour(message.visual ? "visual" : null), 1000) : null;
    return () => { clearTimeout(scroll); stop?.(); };
  }, [tour]);
  const visualProps = { spec: message.visual, tour: tour === "visual", onDone: () => setTour(null) };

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
    <div className="msg answer" ref={top}>
      <header className="msg-head">
        <span className="answer-mark">
          <Logo size={20} />
          OmniDoc
        </span>
        <SubjectBadge subject={subject} />
      </header>

      {tour && (
        <p className="voice-bar" role="status">
          <span className="pulse" />
          {tour === "text" ? "Explaining the answer" : "Now showing it visually"}
          <button type="button" onClick={() => setTour(null)}>Stop</button>
        </p>
      )}

      {live && message.status && !message.content && (
        <p className="status" role="status" aria-live="polite">
          <span className="pulse" />
          {message.status}
        </p>
      )}

      {message.content && <Markdown text={message.content} streaming={live} sources={message.sources} onCite={openSource} />}
      {live && message.content && <span className="caret" aria-hidden="true" />}

      {live && message.drawing && (
        <p className="status" role="status">
          <span className="pulse" />
          Building a real-life example
        </p>
      )}
      {message.visual && (
        <div ref={picture}>
          {message.visual.type === "life" ? <LifeLab {...visualProps} /> : message.visual.scene ? <Scene {...visualProps} /> : <Visual {...visualProps} />}
        </div>
      )}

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
          <button type="button" className="ghost-btn" onClick={() => { setVoice(!tour); if (tour) setTour(null); else startTour(); }}>
            {tour ? "Stop voice" : "Explain with voice"}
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
