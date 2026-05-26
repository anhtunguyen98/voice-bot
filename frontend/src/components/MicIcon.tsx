import { useEffect, useRef, useState } from "react";

type Props = {
  active: boolean;          // session is open (mic is being captured)
  level: number;            // raw RMS (0..~0.5 in normal speech)
  botSpeaking: boolean;     // bot is producing audio right now
};

// Map raw RMS (≈0..0.3) to a 0..1 intensity with a noise floor.
function levelToIntensity(rms: number): number {
  const NOISE_FLOOR = 0.015;
  const PEAK = 0.18;
  const v = (rms - NOISE_FLOOR) / (PEAK - NOISE_FLOOR);
  return Math.max(0, Math.min(1, v));
}

export function MicIcon({ active, level, botSpeaking }: Props) {
  // Smooth the level so the animation isn't jittery.
  const [smoothed, setSmoothed] = useState(0);
  const raf = useRef<number | null>(null);
  const targetRef = useRef(0);

  useEffect(() => {
    targetRef.current = active ? levelToIntensity(level) : 0;
  }, [level, active]);

  useEffect(() => {
    const tick = () => {
      setSmoothed((prev) => {
        const t = targetRef.current;
        // Attack fast, release slow — feels like a VU meter.
        const k = t > prev ? 0.4 : 0.12;
        return prev + (t - prev) * k;
      });
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => {
      if (raf.current !== null) cancelAnimationFrame(raf.current);
    };
  }, []);

  const intensity = smoothed;
  const scale = 1 + intensity * 0.18;
  const ring1 = 1 + intensity * 0.6;
  const ring2 = 1 + intensity * 1.1;

  // State-driven palette.
  const idle = "#888";
  const speak = "#0a7f3f";
  const bot = "#1a5fb4";
  const color = !active ? idle : botSpeaking ? bot : speak;

  return (
    <div
      style={{
        position: "relative",
        width: 120,
        height: 120,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
      aria-label={
        !active ? "mic idle" : botSpeaking ? "bot speaking" : "you speaking"
      }
    >
      {/* Outer pulse rings — visible only while active */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          borderRadius: "50%",
          border: `2px solid ${color}`,
          opacity: active ? 0.18 + intensity * 0.4 : 0,
          transform: `scale(${ring2})`,
          transition: "opacity 80ms linear",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          borderRadius: "50%",
          border: `2px solid ${color}`,
          opacity: active ? 0.28 + intensity * 0.5 : 0,
          transform: `scale(${ring1})`,
          transition: "opacity 80ms linear",
        }}
      />

      {/* Mic disc */}
      <div
        style={{
          width: 88,
          height: 88,
          borderRadius: "50%",
          background: color,
          color: "white",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transform: `scale(${scale})`,
          transition: "background 200ms linear",
          boxShadow: active
            ? `0 0 ${12 + intensity * 36}px ${color}55`
            : "none",
        }}
      >
        <svg
          viewBox="0 0 24 24"
          width="42"
          height="42"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0" />
          <line x1="12" y1="18" x2="12" y2="22" />
          <line x1="8" y1="22" x2="16" y2="22" />
        </svg>
      </div>
    </div>
  );
}
