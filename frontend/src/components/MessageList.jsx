import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import Icon from "./Icon.jsx";
import Message from "./Message.jsx";

export default function MessageList({ session, subjectsByKey, fallbackSubject, onRetry, onAsk, onSearchAll }) {
  const scrollRef = useRef(null);
  const stick = useRef(true);
  const [away, setAway] = useState(false);

  const messages = session.messages;
  const lastMessage = messages[messages.length - 1];

  const onScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 90;
    stick.current = nearBottom;
    setAway(!nearBottom);
  }, []);

  // New conversation or a freshly sent question: jump to the end and keep following.
  useLayoutEffect(() => {
    stick.current = true;
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [session.id, messages.length]);

  // While tokens stream in, follow them unless the reader scrolled up.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [lastMessage?.content, lastMessage?.thinking, lastMessage?.state, lastMessage?.sources?.length]);

  useEffect(() => setAway(false), [session.id]);

  const jump = () => {
    const el = scrollRef.current;
    if (!el) return;
    stick.current = true;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  };

  let lastQuestion = "";
  return (
    <div className="scroll-wrap">
      <div className="scroll" ref={scrollRef} onScroll={onScroll}>
        <div className="thread" role="log" aria-label="Questions and explanations">
        {messages.map((m, i) => {
          if (m.role === "user") lastQuestion = m.content;
          const subject = subjectsByKey[m.subject] || fallbackSubject;
          return (
            <Message
              key={m.id}
              message={m}
              question={lastQuestion}
              subject={subject}
              isLast={i === messages.length - 1}
              onRetry={onRetry}
              onAsk={onAsk}
              onSearchAll={onSearchAll}
            />
          );
        })}
        </div>
      </div>
      {away && (
        <button type="button" className="jump" onClick={jump} aria-label="Jump to the latest message">
          <Icon name="arrowDown" size={16} />
          Latest
        </button>
      )}
    </div>
  );
}
