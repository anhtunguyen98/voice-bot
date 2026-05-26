import { useEffect, useRef, useState } from "react";
import { CallButton } from "./components/CallButton";
import { MicIcon } from "./components/MicIcon";
import { Transcript } from "./components/Transcript";

type Health = "unknown" | "ok" | "down";

type Line = { text: string; final: boolean; fromUser: boolean };

export function App() {
  const [health, setHealth] = useState<Health>("unknown");
  const [livekitConfigured, setLivekitConfigured] = useState<boolean | null>(null);
  const [active, setActive] = useState(false);
  const [botSpeaking, setBotSpeaking] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [partial, setPartial] = useState<{ text: string; fromUser: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [level, setLevel] = useState(0);
  const levelThrottle = useRef(0);

  useEffect(() => {
    const poll = async () => {
      try {
        const r = await fetch("/healthz");
        if (!r.ok) throw new Error(r.statusText);
        const j = await r.json();
        setHealth("ok");
        setLivekitConfigured(!!j.livekit_configured);
      } catch {
        setHealth("down");
        setLivekitConfigured(false);
        setTimeout(poll, 2000);
      }
    };
    poll();
  }, []);

  const onTranscript = (text: string, final: boolean, fromUser: boolean) => {
    if (final) {
      setLines((ls) => [...ls, { text, final, fromUser }]);
      setPartial(null);
    } else {
      setPartial({ text, fromUser });
    }
  };

  const onLevel = (rms: number) => {
    const now = performance.now();
    if (now - levelThrottle.current < 30) return;
    levelThrottle.current = now;
    setLevel(rms);
  };

  const ready = health === "ok" && livekitConfigured === true;

  return (
    <main
      style={{
        fontFamily: "system-ui, sans-serif",
        maxWidth: 720,
        margin: "40px auto",
        padding: "0 16px",
      }}
    >
      <header
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
        }}
      >
        <div>
          <h1 style={{ margin: 0 }}>voicebot</h1>
          <div style={{ fontSize: 12, color: "#888", marginTop: 2 }}>
            English &amp; Tiếng Việt
          </div>
        </div>
        <div style={{ display: "flex", gap: 6 }}>
          <Chip
            label={`backend: ${health}`}
            tone={health === "ok" ? "ok" : health === "down" ? "bad" : "muted"}
          />
          <Chip
            label={`livekit: ${
              livekitConfigured === null
                ? "?"
                : livekitConfigured
                  ? "ready"
                  : "not configured"
            }`}
            tone={
              livekitConfigured === true
                ? "ok"
                : livekitConfigured === false
                  ? "warn"
                  : "muted"
            }
            hint={
              livekitConfigured === false
                ? "Set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET in .env"
                : undefined
            }
          />
        </div>
      </header>

      <section
        style={{
          marginTop: 24,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 16,
        }}
      >
        <MicIcon active={active} level={level} botSpeaking={botSpeaking} />

        <div style={{ fontSize: 13, color: "#666", height: 18 }}>
          {!ready
            ? livekitConfigured === false
              ? "LiveKit not configured — see header"
              : "backend offline…"
            : !active
              ? "press Call to start"
              : botSpeaking
                ? "bot is speaking…"
                : "listening…"}
        </div>

        <CallButton
          disabled={!ready}
          onActiveChange={setActive}
          events={{
            onTranscript,
            onBotSpeakingChange: setBotSpeaking,
            onLevel,
            onError: (m) => setError(m),
          }}
        />
      </section>

      {error && (
        <div
          style={{
            marginTop: 12,
            padding: 8,
            background: "#a8242411",
            color: "#a82424",
            borderRadius: 4,
            fontSize: 13,
          }}
        >
          {error}
        </div>
      )}

      <Transcript lines={lines} partial={partial} />
    </main>
  );
}

type Tone = "ok" | "bad" | "warn" | "muted";

function Chip({ label, tone, hint }: { label: string; tone: Tone; hint?: string }) {
  const bg = { ok: "#0a7f3f22", bad: "#a8242422", warn: "#c98a0022", muted: "#88888822" }[tone];
  const color = { ok: "#0a7f3f", bad: "#a82424", warn: "#c98a00", muted: "#666" }[tone];
  return (
    <span
      title={hint}
      style={{
        fontSize: 12,
        padding: "4px 10px",
        borderRadius: 999,
        background: bg,
        color,
      }}
    >
      {label}
    </span>
  );
}
