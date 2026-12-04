/** Same rules as services/shared/assessment/identity.py. Contents win; the filename fills gaps. */

export interface CaptureIdentity {
    date?: string
    uname?: string
    machine_id?: string
    hostname?: string
    source?: 'contents' | 'filename' | 'contents+filename'
}

const UNAME_LINE = /\bAIX\s+(\S+)\s+\d+\s+\d+\s+([0-9A-Fa-f]{8,16})\b/
const SYSTEM_ID = /\bsystemid\s+(?:IBM,)?([0-9A-Fa-f]{8,16})\b/i
const HOSTNAME_LINE = /^hostname\s*[:=]?\s+([A-Za-z0-9][A-Za-z0-9._-]{0,63})\s*$/im
const DATE_LINE = /\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2})\s+(\d{2}:\d{2}:\d{2})\s+\S+\s+(\d{4})/
const FILENAME_STAMP = /^(?<machine_id>.+)-(?<timestamp>\d{8}T\d{6}Z)(?:\..+)?$/
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function clockFromText(text: string): string | undefined {
    const dated = text.match(DATE_LINE)
    if (dated) {
        const month = String(MONTHS.indexOf(dated[1]) + 1).padStart(2, '0')
        const day = dated[2].padStart(2, '0')
        return `${dated[4]}-${month}-${day}T${dated[3]}Z`
    }
    const stamp = text.match(/\b(20\d{2})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z\b/)
    if (stamp) return `${stamp[1]}-${stamp[2]}-${stamp[3]}T${stamp[4]}:${stamp[5]}:${stamp[6]}Z`
    return undefined
}

function sectionsOf(text: string): { label: string; body: string }[] {
    const marks = [...text.matchAll(/^#####\s*\[[CV]\d+\]\s*(.*)$/gm)]
    return marks.map((mark, index) => ({
        label: (mark[1] || '').toLowerCase(),
        body: text.slice(
            (mark.index ?? 0) + mark[0].length,
            index + 1 < marks.length ? (marks[index + 1].index ?? text.length) : text.length,
        ),
    }))
}

export function identifyCapture(filename: string, text: string): CaptureIdentity {
    let hostname: string | undefined
    let machineId: string | undefined
    let collected: string | undefined
    let uname: string | undefined
    for (const section of sectionsOf(text)) {
        const unameFound = section.body.match(UNAME_LINE)
        if ((section.label.includes('uname') || unameFound) && unameFound) {
            hostname = hostname || unameFound[1]
            machineId = machineId || unameFound[2].toUpperCase()
            uname = uname || unameFound[0]
        }
        if (section.label.includes('hostname') && !section.label.includes('uname')) {
            const token = section.body.split('\n').map((line) => line.trim().split(/\s+/)[0] || '').find((part) => (
                /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(part) && !['hostname', 'uname'].includes(part.toLowerCase())
            ))
            hostname = hostname || token
        }
        if (!machineId && (section.label.includes('lsattr') || /systemid/i.test(section.body))) {
            const systemId = section.body.match(SYSTEM_ID)
            if (systemId) machineId = systemId[1].toUpperCase()
        }
        if (!collected && (section.label.includes('date') || DATE_LINE.test(section.body))) {
            collected = clockFromText(section.body)
        }
    }
    const wholeUname = text.match(UNAME_LINE)
    if (wholeUname) {
        hostname = hostname || wholeUname[1]
        machineId = machineId || wholeUname[2].toUpperCase()
        uname = uname || wholeUname[0]
    }
    if (!machineId) {
        const systemId = text.match(SYSTEM_ID)
        if (systemId) machineId = systemId[1].toUpperCase()
    }
    if (!hostname) {
        const namedHost = text.match(HOSTNAME_LINE)
        if (namedHost) hostname = namedHost[1]
    }
    collected = collected || clockFromText(text.slice(0, 4000))
    const base = filename.split(/[/\\]/).pop() || filename
    const named = base.match(FILENAME_STAMP)
    const fromContents = Boolean(hostname || machineId || collected)
    let fromFilename = false
    if (!machineId && named?.groups?.machine_id) {
        machineId = named.groups.machine_id
        fromFilename = true
    }
    if (!collected && named?.groups?.timestamp) {
        collected = clockFromText(named.groups.timestamp)
        fromFilename = Boolean(collected) || fromFilename
    }
    const source = fromContents && fromFilename
        ? 'contents+filename'
        : fromContents ? 'contents' : fromFilename ? 'filename' : undefined
    return { hostname, machine_id: machineId, date: collected, uname, source }
}
