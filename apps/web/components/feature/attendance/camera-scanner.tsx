"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, CameraOff, QrCode } from "lucide-react";
import { decodeFrame, hasCamera, openCamera, playBlip } from "@/lib/scanner";

/**
 * Live camera scanner.
 *
 * Lifecycle
 *   1. On mount → check if a camera exists at all.
 *   2. If yes → request permission via getUserMedia, attach stream,
 *      start a decode loop (200 ms ticks).
 *   3. On detect → de-dupe inside `quietWindowMs`, call onDetected,
 *      play soft chime, flash a green border.
 *   4. On permission denied → fall back to "manual mode" UI; the
 *      parent component should keep its keyboard input visible.
 *
 * The component is intentionally framework-light: no streams library,
 * no portals. The decode loop owns its own AbortController via a ref.
 */

export interface CameraScannerProps {
  onDetected: (value: string) => void;
  /**
   * Don't re-fire onDetected for the same value within this many ms.
   * Default 1.5 s — covers a typical scan dwell + the toast/animation
   * we play after a hit.
   */
  quietWindowMs?: number;
  /** Disable while a scan is in flight to avoid double-submit. */
  paused?: boolean;
}

type PermissionState =
  | "checking"
  | "no_camera"
  | "requesting"
  | "denied"
  | "error"
  | "live";

export function CameraScanner({
  onDetected,
  quietWindowMs = 1500,
  paused,
}: CameraScannerProps) {
  const [perm, setPerm] = useState<PermissionState>("checking");
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [flash, setFlash] = useState<boolean>(false);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const lastHitRef = useRef<{ text: string; at: number }>({ text: "", at: 0 });
  const tickingRef = useRef<boolean>(false);

  // --- Start / stop camera --------------------------------------------------

  const start = useCallback(async () => {
    setErrorMsg("");
    setPerm("checking");
    if (!(await hasCamera())) {
      setPerm("no_camera");
      return;
    }
    setPerm("requesting");
    try {
      const stream = await openCamera();
      streamRef.current = stream;
      const video = videoRef.current;
      if (!video) return;
      video.srcObject = stream;
      await video.play();
      setPerm("live");
    } catch (err) {
      const name = (err as { name?: string })?.name || "";
      if (name === "NotAllowedError" || name === "SecurityError") {
        setPerm("denied");
      } else {
        setPerm("error");
        setErrorMsg(
          err instanceof Error ? err.message : "Could not open camera.",
        );
      }
    }
  }, []);

  const stop = useCallback(() => {
    const s = streamRef.current;
    if (s) {
      for (const t of s.getTracks()) t.stop();
      streamRef.current = null;
    }
    const v = videoRef.current;
    if (v) v.srcObject = null;
  }, []);

  // Boot on mount, tear down on unmount.
  useEffect(() => {
    void start();
    return stop;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // --- Decode loop ----------------------------------------------------------

  useEffect(() => {
    if (perm !== "live" || paused) return;
    let cancelled = false;
    tickingRef.current = true;

    const tick = async () => {
      if (cancelled) return;
      const video = videoRef.current;
      const canvas = canvasRef.current;
      if (!video || !canvas) {
        scheduleNext();
        return;
      }
      try {
        const hit = await decodeFrame(video, canvas);
        if (hit && hit.text) {
          const now = performance.now();
          const isDuplicate =
            hit.text === lastHitRef.current.text &&
            now - lastHitRef.current.at < quietWindowMs;
          if (!isDuplicate) {
            lastHitRef.current = { text: hit.text, at: now };
            setFlash(true);
            window.setTimeout(() => setFlash(false), 220);
            playBlip();
            onDetected(hit.text);
          }
        }
      } catch {
        /* transient — keep going */
      }
      scheduleNext();
    };

    function scheduleNext() {
      if (cancelled) return;
      window.setTimeout(tick, 200);
    }

    void tick();

    return () => {
      cancelled = true;
      tickingRef.current = false;
    };
  }, [perm, paused, onDetected, quietWindowMs]);

  // --- Render --------------------------------------------------------------

  return (
    <div
      className={[
        "relative overflow-hidden",
        "aspect-[4/3] w-full",
        "rounded-md",
        "bg-[#0B0D11] text-white/40",
        "grid place-items-center",
        "transition-shadow duration-fast ease-out",
        flash ? "shadow-[0_0_0_4px_#1F8C50] motion-safe:scale-[1.005]" : "",
      ].join(" ")}
      role="region"
      aria-label="QR scanner"
    >
      {/* Hidden frame painter — never shown */}
      <canvas ref={canvasRef} className="hidden" aria-hidden />

      {/* Always-mounted video; visibility flips with perm state */}
      <video
        ref={videoRef}
        className={[
          "absolute inset-0 w-full h-full object-cover",
          perm === "live" ? "opacity-100" : "opacity-0",
        ].join(" ")}
        muted
        playsInline
        aria-hidden={perm !== "live"}
      />

      {/* Frame outline + sweep line are decorative; sit on top of video */}
      <div
        className="absolute inset-8 rounded-xl border-2 border-dashed border-white/[0.18]"
        aria-hidden
      />
      {perm === "live" && (
        <div
          className="
            absolute top-8 left-8 right-8 h-0.5
            bg-gradient-to-r from-transparent via-brand-300 to-transparent
            motion-safe:[animation:scan_2.4s_ease-in-out_infinite]
          "
          aria-hidden
        />
      )}

      {/* Non-live states overlay */}
      {perm !== "live" && (
        <div className="relative z-[1] text-center px-6">
          {perm === "checking" && (
            <>
              <QrCode className="h-12 w-12 mx-auto mb-3" />
              <div className="text-[13px]">Checking camera…</div>
            </>
          )}
          {perm === "requesting" && (
            <>
              <Camera className="h-12 w-12 mx-auto mb-3" />
              <div className="text-[13px]">Allow camera access in the prompt…</div>
            </>
          )}
          {perm === "no_camera" && (
            <>
              <CameraOff className="h-12 w-12 mx-auto mb-3" />
              <div className="text-[13px] mb-2">No camera detected.</div>
              <div className="text-[12px] text-white/30">
                Use the manual input below.
              </div>
            </>
          )}
          {perm === "denied" && (
            <>
              <CameraOff className="h-12 w-12 mx-auto mb-3" />
              <div className="text-[13px] mb-2">Camera access denied.</div>
              <button
                type="button"
                className="
                  inline-flex items-center gap-2
                  text-[12px] text-white/80
                  px-3 py-1.5 rounded-sm
                  bg-white/[0.08] hover:bg-white/[0.12]
                  transition-colors duration-fast ease-out
                "
                onClick={() => void start()}
              >
                Try again
              </button>
              <div className="text-[12px] text-white/30 mt-2">
                You can still scan via USB scanner or manual input below.
              </div>
            </>
          )}
          {perm === "error" && (
            <>
              <CameraOff className="h-12 w-12 mx-auto mb-3" />
              <div className="text-[13px] mb-2">Camera error.</div>
              <div className="text-[12px] text-white/30">{errorMsg}</div>
            </>
          )}
        </div>
      )}

      {/* Screen-reader live region for decoded values */}
      <div className="sr-only" aria-live="polite">
        {lastHitRef.current.text
          ? `Scanned ${lastHitRef.current.text}`
          : ""}
      </div>

      <style>{`
        @keyframes scan {
          0%   { transform: translateY(0);   opacity: 0.6; }
          50%  { transform: translateY(220px); opacity: 1; }
          100% { transform: translateY(0);   opacity: 0.6; }
        }
      `}</style>
    </div>
  );
}
