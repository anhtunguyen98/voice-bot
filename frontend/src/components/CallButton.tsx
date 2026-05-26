import { useRef, useState } from "react";
import { ActiveSession, SessionEvents, startSession } from "../lib/session";

type Props = {
  disabled?: boolean;
  onActiveChange?: (active: boolean) => void;
  events: SessionEvents;
};

export function CallButton({ disabled, onActiveChange, events }: Props) {
  const [active, setActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const sessionRef = useRef<ActiveSession | null>(null);

  const setActiveBoth = (a: boolean) => {
    setActive(a);
    onActiveChange?.(a);
  };

  const start = async () => {
    setBusy(true);
    try {
      const s = await startSession(events);
      sessionRef.current = s;
      setActiveBoth(true);
    } catch (e) {
      events.onError?.(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const stop = async () => {
    setBusy(true);
    try {
      await sessionRef.current?.stop();
    } finally {
      sessionRef.current = null;
      setActiveBoth(false);
      events.onBotSpeakingChange?.(false);
      events.onLevel?.(0);
      setBusy(false);
    }
  };

  const onClick = () => (active ? stop() : start());

  return (
    <button
      onClick={onClick}
      disabled={disabled || busy}
      style={{
        padding: "12px 28px",
        fontSize: 16,
        borderRadius: 999,
        border: "none",
        cursor: disabled || busy ? "not-allowed" : "pointer",
        background: active ? "#a82424" : "#0a7f3f",
        color: "white",
        opacity: disabled || busy ? 0.6 : 1,
      }}
    >
      {busy ? "…" : active ? "Hang up" : "Call"}
    </button>
  );
}
