import { render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import MfaQrCode from '@/components/MfaQrCode';

describe('MfaQrCode', () => {
  it('renders a local data: URL, never a third-party QR service', async () => {
    render(<MfaQrCode uri="otpauth://totp/Baseline:a@b.c?secret=JBSWY3DPEHPK3PXP&issuer=Baseline" />);
    const img = await waitFor(() => screen.getByRole('img'));
    const src = img.getAttribute('src') || '';
    expect(src.startsWith('data:image/png;base64,')).toBe(true);
    expect(src).not.toContain('qrserver');
  });
});
