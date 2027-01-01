import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { pageTurn } from "./lib/turn.ts";
import Composer from "./components/Composer.jsx";
import MessageList from "./components/MessageList.jsx";
import SettingsModal from "./components/SettingsModal.jsx";
import Sidebar from "./components/Sidebar.jsx";
import SubjectPicker from "./components/SubjectPicker.jsx";
import TopBar from "./components/TopBar.jsx";
import Welcome from "./components/Welcome.jsx";
import { useChat } from "./hooks/useChat.js";
import { useSettings } from "./hooks/useSettings.js";
import { getHealth, getSubjects } from "./lib/api.js";
import { conversationToMarkdown, downloadText, safeFilename } from "./lib/export.js";
import { ALL_SUBJECTS, indexSubjects } from "./lib/subjects.js";

const Story = lazy(() => import("./components/Story.jsx"));
const seenStory = () => { try { return Boolean(sessionStorage.getItem("story")); } catch { return true; } };

export default function App() {
  const [story, setStory] = useState(() => !seenStory());
  const closeStory = useCallback(() => pageTurn(() => {
    try { sessionStorage.setItem("story", "1"); } catch { /* Storage is unavailable. */ }
    setStory(false);
  }, "OmniDoc"), []);
  const { settings, update, rememberSubject } = useSettings();
  const chat = useChat();

  const [categories, setCategories] = useState([]);
  const [allSamples, setAllSamples] = useState([]);
  const [health, setHealth] = useState(null);
  const [serverDown, setServerDown] = useState(false);

  const [draft, setDraft] = useState("");
  const [picker, setPicker] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    let alive = true;
    Promise.allSettled([getHealth(), getSubjects()]).then(([h, s]) => {
      if (!alive) return;
      if (h.status === "fulfilled") {
        setHealth(h.value);
        setServerDown(false);
      } else setServerDown(true);
      if (s.status === "fulfilled") {
        setCategories(s.value.categories);
        setAllSamples(s.value.all_subjects_samples || []);
      }
    });
    return () => {
      alive = false;
    };
  }, []);

  const subjectsByKey = useMemo(() => ({ "All Subjects": ALL_SUBJECTS, ...indexSubjects(categories) }), [categories]);
  const subjectKey = chat.activeSession?.subject ?? settings.lastSubject;
  const subject = subjectsByKey[subjectKey] ?? { ...ALL_SUBJECTS, key: subjectKey, title: subjectKey };
  const samples = subject.key === "All Subjects" ? allSamples : subject.sample_questions || [];
  const recent = settings.recentSubjects.map((k) => subjectsByKey[k]).filter(Boolean);
  const unavailable = Boolean(health) && health.ready === false;

  const ask = useCallback(
    (text, forcedSubject) => {
      const key = forcedSubject ?? subjectKey;
      if (chat.send(text, key)) {
        rememberSubject(key);
        setDraft("");
      }
    },
    [chat, rememberSubject, subjectKey],
  );

  const chooseSubject = useCallback(
    (key) => {
      rememberSubject(key);
      chat.setSubject(key);
      setPicker(false);
      setTimeout(() => inputRef.current?.focus(), 0);
    },
    [chat, rememberSubject],
  );

  const newChat = useCallback(() => {
    chat.newChat();
    setDraft("");
    setMenuOpen(false);
    setTimeout(() => inputRef.current?.focus(), 0);
  }, [chat]);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPicker((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const cycleTheme = () => update({ theme: document.documentElement.dataset.theme === "dark" ? "light" : "dark" });

  const exportChat = () => {
    const s = chat.activeSession;
    if (s) downloadText(`${safeFilename(s.title)}.md`, conversationToMarkdown(s, subject.title));
  };

  const hasMessages = Boolean(chat.activeSession?.messages.length);

  return (
    <div className="app">
      <Sidebar
        sessions={chat.sessions}
        activeId={chat.activeId}
        subjectsByKey={subjectsByKey}
        onSelect={(id) => {
          const open = () => { chat.select(id); setMenuOpen(false); };
          if (id === chat.activeId) open();
          else pageTurn(open, "OmniDoc");
        }}
        onNew={() => pageTurn(newChat, "New topic")}
        onDelete={chat.remove}
        onOpenSettings={() => setSettingsOpen(true)}
        theme={document.documentElement.dataset.theme}
        onToggleTheme={cycleTheme}
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
      />

      <main className="main">
        <TopBar
          subject={subject}
          title={hasMessages ? chat.activeSession.title : ""}
          onPickSubject={() => setPicker(true)}
          onOpenMenu={() => setMenuOpen(true)}
          onExport={exportChat}
          onStory={() => pageTurn(() => setStory(true), "How it works")}
          canExport={hasMessages}
        />

        {hasMessages ? (
          <MessageList
            session={chat.activeSession}
            subjectsByKey={subjectsByKey}
            fallbackSubject={subject}
            onRetry={chat.regenerate}
            onAsk={(q) => ask(q)}
            onSearchAll={(q) => ask(q, "All Subjects")}
          />
        ) : (
          <div className="scroll-wrap"><div className="scroll">
            <Welcome
              subject={subject}
              samples={samples}
              recent={recent}
              onAsk={(q) => ask(q)}
              onPickSubject={() => setPicker(true)}
              onChooseSubject={chooseSubject}
              unavailable={unavailable}
              serverDown={serverDown}
            />
          </div></div>
        )}

        <Composer
          value={draft}
          onChange={setDraft}
          onSend={(text) => ask(text)}
          onStop={chat.stop}
          streaming={chat.streaming}
          subject={subject}
          onPickSubject={() => setPicker(true)}
          inputRef={inputRef}
        />
      </main>

      {story && (
        <Suspense fallback={null}>
          <Story subjects={categories.reduce((n, c) => n + c.subjects.length, 0)} onDone={closeStory} />
        </Suspense>
      )}
      {picker && <SubjectPicker categories={categories} current={subject.key} onPick={chooseSubject} onClose={() => setPicker(false)} />}
      {settingsOpen && (
        <SettingsModal
          theme={settings.theme}
          onTheme={(theme) => update({ theme })}
          savedCount={chat.sessions.length}
          onClearHistory={chat.clearAll}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </div>
  );
}
