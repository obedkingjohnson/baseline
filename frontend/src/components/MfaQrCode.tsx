import { useEffect, useState } from 'react';
import QRCode from 'qrcode';

/**
 * Renders the otpauth:// URI as a QR code entirely in the browser.
 * The MFA secret never leaves the page, and the image is a data: URL,
 * which the CSP (img-src 'self' data: blob:) already allows.
 */
export default function MfaQrCode({ uri, size = 200 }: { uri: string; size?: number }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    QRCode.toDataURL(uri, { width: size, margin: 1, errorCorrectionLevel: 'M' })
      .then((url) => { if (!cancelled) setSrc(url); })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [uri, size]);

  if (failed) {
    return <p className="text-sm text-[#57534E]">QR code unavailable. Enter the setup key manually.</p>;
  }
  if (!src) {
    return <div style={{ width: size, height: size }} className="rounded-lg border border-[#E7E3DC] bg-[#F7F5F2]" aria-busy="true" />;
  }
  return (
    <img src={src} alt="Scan this QR code with your authenticator app" width={size} height={size}
         className="rounded-lg border border-[#E7E3DC]" />
  );
}
