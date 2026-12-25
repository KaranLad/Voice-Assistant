import { useState } from "react";
import AppShell from "./components/AppShell";
import Calendar from "./pages/Calendar";
import Dashboard from "./pages/Dashboard";
import VoiceAssistant from "./pages/VoiceAssistant";
import type { Screen } from "./types";

export default function App() {
  const [active, setActive] = useState<Screen>("home");

  return (
    <AppShell active={active} onChange={setActive}>
      {active === "home" && <Dashboard />}
      {active === "voice" && <VoiceAssistant />}
      {active === "calendar" && <Calendar />}
    </AppShell>
  );
}
