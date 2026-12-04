import { describe, expect, it } from 'vitest'
import { identifyCapture } from '@/utils/captureIdentity'

const UNAME = `##### [C01] date
Tue Apr 22 17:16:44 GMT 2025

##### [C02] uname -a
AIX aix-lab-01 2 7 00AABBCCDDEE
`

const LSATTR = `##### [C03] hostname
aix-lab-01

##### [C10] lsattr -El sys0
systemid IBM,00AABBCCDDEE System ID True
`

describe('identifyCapture', () => {
    it('reads hostname, machine id and collection time from uname and date', () => {
        const found = identifyCapture('tuesday-notes.txt', UNAME)
        expect(found).toMatchObject({
            hostname: 'aix-lab-01',
            machine_id: '00AABBCCDDEE',
            date: '2025-04-22T17:16:44Z',
            source: 'contents',
        })
    })

    it('reads a hostname section and an lsattr system id', () => {
        const found = identifyCapture('capture', LSATTR)
        expect(found.hostname).toBe('aix-lab-01')
        expect(found.machine_id).toBe('00AABBCCDDEE')
        expect(found.source).toBe('contents')
    })

    it('lets the filename fill only the fields the output omits', () => {
        const found = identifyCapture('00AABBCCDDEE-20261120T120000Z', '##### [C03] hostname\naix-lab-01\n')
        expect(found).toMatchObject({
            hostname: 'aix-lab-01',
            machine_id: '00AABBCCDDEE',
            date: '2026-11-20T12:00:00Z',
            source: 'contents+filename',
        })
    })

    it('prefers the output over a different file name', () => {
        const found = identifyCapture('OTHERHOST-20260101T000000Z.tar.gz', UNAME)
        expect(found.machine_id).toBe('00AABBCCDDEE')
        expect(found.hostname).toBe('aix-lab-01')
        expect(found.source).toBe('contents')
    })

    it('falls back to the file name when the output has no identity', () => {
        const found = identifyCapture('00AABBCCDDEE-20261120T120000Z.tar.gz', 'not a capture')
        expect(found.machine_id).toBe('00AABBCCDDEE')
        expect(found.date).toBe('2026-11-20T12:00:00Z')
        expect(found.hostname).toBeUndefined()
        expect(found.source).toBe('filename')
    })

    it('leaves an arbitrary file with no identity for the user to choose', () => {
        const found = identifyCapture('tuesday-notes.txt', 'df output only\n/dev/hd4 2%\n')
        expect(found.hostname).toBeUndefined()
        expect(found.machine_id).toBeUndefined()
        expect(found.date).toBeUndefined()
        expect(found.source).toBeUndefined()
    })
})
