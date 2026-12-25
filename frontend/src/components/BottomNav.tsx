import { CalendarDays, Home, Mic } from "lucide-react";
import type { Screen } from "../types";

interface BottomNavProps {
  active: Screen;
  onChange: (screen: Screen) => void;
}

const ITEMS: { id: Screen; label: string; Icon: typeof Home }[] = [
  { id: "home", label: "Home", Icon: Home },
  { id: "voice", label: "Voice", Icon: Mic },
  { id: "calendar", label: "Calendar", Icon: CalendarDays },
];

export default function BottomNav({ active, onChange }: BottomNavProps) {
  return (
    <nav
      aria-label="Main navigation"
      className="fixed inset-x-0 bottom-0 z-50 px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-2"
    >
      <div className="mx-auto flex max-w-md items-center justify-around rounded-2xl border border-white/10 bg-surface/90 p-2 shadow-card backdrop-blur-xl">
        {ITEMS.map(({ id, label, Icon }) => {
          const isActive = active === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => onChange(id)}
              aria-current={isActive ? "page" : undefined}
              className={`flex min-w-[84px] flex-col items-center gap-1 rounded-xl px-4 py-2 text-xs font-medium transition-all duration-200 ${
                isActive
                  ? "bg-gradient-to-br from-violet-glow/30 to-violet-deep/20 text-white shadow-glow"
                  : "text-zinc-400 hover:bg-white/5 hover:text-zinc-100"
              }`}
            >
              <Icon className={`h-5 w-5 ${isActive ? "text-violet-glow" : ""}`} strokeWidth={2} />
              <span>{label}</span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
