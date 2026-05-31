/**
 * Camera-based barcode/QR decoder. Lazy-loads the zxing-wasm module
 * on demand so the WASM blob is never in the initial JS bundle.
 *
 * Design notes
 *   * One module load per page-load (`_reader`). All subsequent
 *     decode calls reuse it.
 *   * The decoder runs over `ImageData` taken from a hidden canvas
 *     that the camera frame is painted into. Native `BarcodeDetector`
 *     is faster where available; this code prefers it and falls
 *     back to zxing-wasm.
 *   * We don't bundle the WASM — `zxing-wasm` defaults to a CDN
 *     URL, which is fine for v2.1. v2.5 (offline PWA) will switch
 *     to a bundled copy in /public.
 */

// Format whitelist — supported by both BarcodeDetector and zxing-wasm.
const FORMATS = [
  "qr_code",
  "code_128",
  "code_39",
  "ean_13",
  "ean_8",
] as const;

type Detected = { text: string; format: string };

// --- Native BarcodeDetector path (fast) -----------------------------------

declare global {
  interface Window {
    BarcodeDetector?: new (init?: { formats?: string[] }) => {
      detect(source: CanvasImageSource): Promise<
        Array<{ rawValue: string; format: string }>
      >;
    };
  }
}

let _nativeDetector: ReturnType<NonNullable<Window["BarcodeDetector"]>["prototype"]["detect"]> extends never
  ? never
  : InstanceType<NonNullable<Window["BarcodeDetector"]>> | null = null;
let _nativeProbed = false;

function getNativeDetector() {
  if (_nativeProbed) return _nativeDetector;
  _nativeProbed = true;
  if (typeof window === "undefined") return null;
  if (!window.BarcodeDetector) return null;
  try {
    _nativeDetector = new window.BarcodeDetector({ formats: FORMATS as unknown as string[] });
  } catch {
    _nativeDetector = null;
  }
  return _nativeDetector;
}

// --- zxing-wasm fallback ---------------------------------------------------

type ZxingModule = {
  readBarcodesFromImageData: (
    imageData: ImageData,
    options?: { formats?: string[]; tryHarder?: boolean },
  ) => Promise<Array<{ text: string; format: string }>>;
};

let _readerPromise: Promise<ZxingModule> | null = null;

function getReader(): Promise<ZxingModule> {
  if (!_readerPromise) {
    // Lazy import keeps the WASM glue off the initial bundle.
    _readerPromise = import("zxing-wasm/reader").then((mod) => ({
      readBarcodesFromImageData: mod.readBarcodes as ZxingModule["readBarcodesFromImageData"],
    }));
  }
  return _readerPromise;
}

// --- Public API ------------------------------------------------------------

/**
 * Decode a single frame. Returns the first match or null. Tries the
 * native BarcodeDetector first; falls back to zxing-wasm only if the
 * browser doesn't ship one (Firefox, older Safari).
 */
export async function decodeFrame(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
): Promise<Detected | null> {
  if (video.videoWidth === 0 || video.videoHeight === 0) return null;

  // Paint current video frame onto the offscreen canvas.
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

  // Native path.
  const native = getNativeDetector();
  if (native) {
    try {
      const hits = await native.detect(canvas);
      if (hits.length > 0) {
        return { text: hits[0].rawValue, format: hits[0].format };
      }
      return null;
    } catch {
      // Some browsers throw on detect() for transient frames; fall
      // through to the wasm path silently.
    }
  }

  // Fallback path.
  const reader = await getReader();
  const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const hits = await reader.readBarcodesFromImageData(imageData, {
    formats: [
      "QRCode",
      "Code128",
      "Code39",
      "EAN-13",
      "EAN-8",
    ],
    tryHarder: false,
  });
  if (hits.length === 0) return null;
  return { text: hits[0].text, format: hits[0].format };
}

/** True iff at least one camera input device is reachable. */
export async function hasCamera(): Promise<boolean> {
  if (typeof navigator === "undefined" || !navigator.mediaDevices) {
    return false;
  }
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.some((d) => d.kind === "videoinput");
  } catch {
    return false;
  }
}

/** Open the rear camera (mobile) or any camera (desktop). */
export async function openCamera(): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({
    audio: false,
    video: {
      facingMode: { ideal: "environment" },
      width: { ideal: 1280 },
      height: { ideal: 720 },
    },
  });
}

/**
 * Soft confirmation chime — synthesized via Web Audio so we don't
 * have to ship an asset. ~80 ms beep at A5. Honors no-op if Web
 * Audio is unavailable (older Safari iframes, etc.).
 */
export function playBlip() {
  if (typeof window === "undefined") return;
  const Ctor = window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return;
  try {
    const ctx = new Ctor();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = 880;
    osc.type = "sine";
    gain.gain.setValueAtTime(0.15, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.08);
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.1);
    // Release the context after the sound completes so we don't
    // accumulate handles across many scans.
    setTimeout(() => void ctx.close(), 200);
  } catch {
    /* no-op */
  }
}
