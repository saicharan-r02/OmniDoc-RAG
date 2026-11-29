import { useCallback, useEffect, useState } from "react";
import { loadSettings, saveSettings } from "../lib/storage.js";

export function useSettings() {
  const [settings, setSettings] = useState(loadSettings);

  useEffect(() => {
    saveSettings(settings);
  }, [settings]);

  // Resolve "system" to dark/light and keep it in sync with the OS.
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const theme = settings.theme === "system" ? (media.matches ? "dark" : "light") : settings.theme;
      document.documentElement.dataset.theme = theme;
      document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0b1424" : "#f3f6fb");
    };
    apply();
    if (settings.theme !== "system") return undefined;
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [settings.theme]);

  const update = useCallback((patch) => setSettings((s) => ({ ...s, ...patch })), []);

  const rememberSubject = useCallback(
    (key) =>
      setSettings((s) => ({
        ...s,
        lastSubject: key,
        recentSubjects: [key, ...s.recentSubjects.filter((k) => k !== key)].slice(0, 6),
      })),
    [],
  );

  return { settings, update, rememberSubject };
}
