import type { ReactNode } from "react";
import BottomNav from "./BottomNav";
import type { Screen } from "../types";

interface AppShellProps {
  active: Screen;
  onChange: (screen: Screen) => void;
  children: ReactNode;
}

export default function AppShell({ active, onChange, children }: AppShellProps) {
  return (
    <div className="app-backdrop min-h-screen bg-ink">
      <main className="mx-auto w-full max-w-2xl px-4 pb-36 pt-6 sm:px-6 sm:pt-10">
        {children}
      </main>
      <BottomNav active={active} onChange={onChange} />
    </div>
  );
}
