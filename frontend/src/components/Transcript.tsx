type Line = { text: string; final: boolean; fromUser: boolean };

type Props = { lines: Line[]; partial: { text: string; fromUser: boolean } | null };

export function Transcript({ lines, partial }: Props) {
  return (
    <div
      style={{
        marginTop: 24,
        padding: 16,
        background: "#fafafa",
        border: "1px solid #eee",
        borderRadius: 8,
        minHeight: 200,
        whiteSpace: "pre-wrap",
        lineHeight: 1.6,
      }}
    >
      {lines.length === 0 && !partial ? (
        <span style={{ color: "#888" }}>
          Transcript appears here once a call starts.
        </span>
      ) : (
        <>
          {lines.map((l, i) => (
            <div key={i} style={{ color: l.fromUser ? "#0a7f3f" : "#1a5fb4" }}>
              <strong style={{ marginRight: 6 }}>{l.fromUser ? "you:" : "bot:"}</strong>
              {l.text}
            </div>
          ))}
          {partial && (
            <div
              style={{
                color: partial.fromUser ? "#0a7f3f88" : "#1a5fb488",
                fontStyle: "italic",
              }}
            >
              <strong style={{ marginRight: 6 }}>
                {partial.fromUser ? "you:" : "bot:"}
              </strong>
              {partial.text}
            </div>
          )}
        </>
      )}
    </div>
  );
}
