// LiveKit Room session for the voicebot.
//
// Flow:
//  1. GET /token  → { token, url, room, identity }
//  2. Room.connect(url, token), enable mic.
//  3. Drive UI from local mic level + remote agent participant.
//  4. Surface transcript events (sent by the agent over the data channel).

import {
  ConnectionState,
  LocalAudioTrack,
  Participant,
  RemoteParticipant,
  RemoteTrack,
  Room,
  RoomEvent,
  Track,
  TrackPublication,
  TranscriptionSegment,
} from "livekit-client";

export type SessionEvents = {
  onTranscript?: (text: string, final: boolean, fromUser: boolean) => void;
  onBotSpeakingChange?: (speaking: boolean) => void;
  onLevel?: (rms: number) => void;
  onError?: (message: string) => void;
  onConnected?: () => void;
  onDisconnected?: () => void;
};

export type ActiveSession = {
  room: Room;
  stop: () => Promise<void>;
};

async function fetchToken(): Promise<{ token: string; url: string; room: string }> {
  const r = await fetch("/token");
  if (!r.ok) {
    let detail = r.statusText;
    try {
      const j = await r.json();
      if (j.detail) detail = String(j.detail);
    } catch {}
    throw new Error(`/token failed (${r.status}): ${detail}`);
  }
  return await r.json();
}

export async function startSession(events: SessionEvents = {}): Promise<ActiveSession> {
  const { token, url } = await fetchToken();

  const room = new Room({
    adaptiveStream: true,
    dynacast: true,
  });

  // ── transcripts via data messages from the agent ────────────────────────
  room.on(RoomEvent.TranscriptionReceived, (segments: TranscriptionSegment[], p?: Participant) => {
    for (const seg of segments) {
      const fromUser = !!p && p.identity === room.localParticipant.identity;
      events.onTranscript?.(seg.text, seg.final, fromUser);
    }
  });

  // ── lifecycle ───────────────────────────────────────────────────────────
  room
    .on(RoomEvent.Connected, () => events.onConnected?.())
    .on(RoomEvent.Disconnected, () => events.onDisconnected?.())
    .on(RoomEvent.ConnectionStateChanged, (s: ConnectionState) => {
      if (s === ConnectionState.Disconnected) events.onDisconnected?.();
    });

  // ── bot speaking indicator: any remote participant audio playing ────────
  let botSpeakingTimer: number | null = null;
  const markBotSpeaking = (speaking: boolean) => {
    if (botSpeakingTimer !== null) window.clearTimeout(botSpeakingTimer);
    if (speaking) {
      events.onBotSpeakingChange?.(true);
      // auto-clear if no further activity in 400 ms
      botSpeakingTimer = window.setTimeout(() => events.onBotSpeakingChange?.(false), 400);
    } else {
      events.onBotSpeakingChange?.(false);
    }
  };
  room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
    const botSpeaking = speakers.some(
      (s) => s.identity !== room.localParticipant.identity,
    );
    markBotSpeaking(botSpeaking);
  });

  // Some agent setups don't fill ActiveSpeakers; also play the audio element so
  // the user actually hears the bot.
  room.on(
    RoomEvent.TrackSubscribed,
    (track: RemoteTrack, _pub: TrackPublication, _p: RemoteParticipant) => {
      if (track.kind === Track.Kind.Audio) {
        const el = track.attach() as HTMLAudioElement;
        el.style.display = "none";
        document.body.appendChild(el);
        (track as any).__el = el;
      }
    },
  );
  room.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => {
    const el = (track as any).__el as HTMLAudioElement | undefined;
    if (el) {
      track.detach(el);
      el.remove();
    }
  });

  // ── connect + mic ───────────────────────────────────────────────────────
  try {
    await room.connect(url, token);
    await room.localParticipant.setMicrophoneEnabled(true);
  } catch (e) {
    events.onError?.(e instanceof Error ? e.message : String(e));
    await room.disconnect();
    throw e;
  }

  // ── analyse local mic for the volume meter ──────────────────────────────
  let analyserCleanup: (() => void) | null = null;
  const micPub = Array.from(room.localParticipant.audioTrackPublications.values()).find(
    (p) => p.track,
  );
  if (micPub?.track) {
    analyserCleanup = attachLevelMeter(
      micPub.track as LocalAudioTrack,
      (rms) => events.onLevel?.(rms),
    );
  }

  const stop = async () => {
    if (analyserCleanup) analyserCleanup();
    if (botSpeakingTimer !== null) window.clearTimeout(botSpeakingTimer);
    await room.disconnect();
  };

  return { room, stop };
}

function attachLevelMeter(track: LocalAudioTrack, onLevel: (rms: number) => void) {
  const ms = new MediaStream([track.mediaStreamTrack]);
  const ctx = new AudioContext();
  const src = ctx.createMediaStreamSource(ms);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  analyser.smoothingTimeConstant = 0.1;
  src.connect(analyser);

  const buf = new Float32Array(analyser.fftSize);
  let raf = 0;
  const tick = () => {
    analyser.getFloatTimeDomainData(buf);
    let sum = 0;
    for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
    const rms = Math.sqrt(sum / buf.length);
    onLevel(rms);
    raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);

  return () => {
    cancelAnimationFrame(raf);
    try {
      src.disconnect();
    } catch {}
    ctx.close().catch(() => {});
  };
}
