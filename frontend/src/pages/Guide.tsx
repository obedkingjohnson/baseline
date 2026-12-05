import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import PageHeader from '@/components/PageHeader'
import StatusBadge from '@/components/StatusBadge'
import { AIX_HEALTH_CATEGORIES } from '@/config/healthCatalog'

type Section = {
  id: string
  number: string
  label: string
  intro: string
  body: ReactNode
}

const GRADES = [
  {
    name: 'Critical',
    severity: 'critical',
    text: 'Critical is the worst grade. A numeric score below the critical gate is Critical. The starter gate is 40. On a rulebook capture, the severity is the worst enabled grade among the checks that were collected, so one Critical check makes the result Critical.',
  },
  {
    name: 'Moderate',
    severity: 'moderate',
    text: 'Moderate is a score below the moderate gate and at or above the critical gate. The starter moderate gate is 70. Older records that stored the word warning are shown as Moderate.',
  },
  {
    name: 'Low',
    severity: 'low',
    text: 'Low is a score below the low gate and at or above the moderate gate. The starter low gate is 85. On a rulebook capture, Low still counts as passing when the health percentage is calculated.',
  },
  {
    name: 'Pass',
    severity: 'pass',
    text: 'Pass is a score at or above the low gate. On a rulebook capture, Pass counts as passing. The percentage is the share of collected, enabled checks that pass, and both Low and Pass are included in that share.',
  },
] as const

function Steps({ items }: { items: Array<{ title: string; text: string }> }) {
  return (
    <ol className="mt-5 list-none p-0">
      {items.map((item, index) => (
        <li key={item.title} className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-3 border-t border-[#E6E1D6] py-4 first:border-t-0 first:pt-0">
          <span className="pt-0.5 text-body tabular-nums text-[#171717]">{index + 1}</span>
          <div className="min-w-0">
            <p className="text-h3 text-[#1C1917] text-balance">{item.title}</p>
            <p className="mt-1 text-body text-[#1C1917] text-pretty">{item.text}</p>
          </div>
        </li>
      ))}
    </ol>
  )
}

const sections: Section[] = [
  {
    id: 'overview',
    number: '01',
    label: 'Overview',
    intro: 'Overview is the home page. It shows the estate for the client and system you have selected.',
    body: (
      <>
        <p>The subtitle names the system with the worst score in that scope. The client and system filters apply to every score, chart, event and table on the page. Systems that need a person are listed with their score, and each row opens that asset. The health trend is the worst score per client for the current selection.</p>
        <Steps items={[
          { title: 'Keep a script', text: 'Store the diagnostic script for the system type, then run it on the host.' },
          { title: 'Upload the output', text: 'Bring the diagnostic output file into Baseline so it can be matched to an asset and analysed.' },
          { title: 'Read the grade', text: 'The result appears on the asset, on Overview, and in alerts and reports when the grade calls for them.' },
        ]} />
      </>
    ),
  },
  {
    id: 'clients',
    number: '02',
    label: 'Clients',
    intro: 'A client is an organisation whose systems Baseline assesses.',
    body: (
      <p>Client Management lists each organisation with its asset count and its average health. A client that has at least one asset is treated as active. Only a platform administrator can add a client. Opening a client shows the assets that belong to it, together with any business units and system groups used to organise those assets.</p>
    ),
  },
  {
    id: 'assets',
    number: '03',
    label: 'Assets',
    intro: 'An asset is one system, usually a host, that you score from a diagnostic capture.',
    body: (
      <>
        <p>On Trends, the Health Analytics page, assets are grouped by client. Each asset shows one compact status tile for each of the {AIX_HEALTH_CATEGORIES.length} canonical metric categories, together with an overall score. A category that was not collected stays neutral, and it does not reduce health. Thresholds for a single asset are edited on that asset page. Defaults for a system type live in Settings.</p>
        <p>The Assets register lists every host, as a grid or as a table. You can search it and filter it. Opening an asset shows the latest evaluation and a score trend. The trend is one point for each analysed output file, ordered by the time written in the file.</p>
        <p>When the capture is not using a rulebook, the score is the worst included metric on the latest generated file. Pass, Low, Moderate and Critical compare that number with the health score gates, so changing a gate re-grades the same number. Categories you untick are left out of that asset score.</p>
        <p>When the capture uses a rulebook, health is the share of collected, enabled checks that pass. Low and Pass both count as passing. A check that was not collected is left out of the share. A result that is recorded only for information is left out as well. The severity beside the score is the worst enabled grade among the checks that were collected.</p>
        <ul className="list-none columns-1 gap-x-10 p-0 sm:columns-2">
          {AIX_HEALTH_CATEGORIES.map((category) => (
            <li key={category.key} className="break-inside-avoid py-1 text-body text-[#1C1917]">{category.label}</li>
          ))}
        </ul>
      </>
    ),
  },
  {
    id: 'systems',
    number: '04',
    label: 'Systems',
    intro: 'Systems is the catalogue of system types. The sidebar shows it to platform administrators.',
    body: (
      <p>Each type has a code, a label, a category, and the version names that belong to it. The categories are Linux / Unix, Network Device, and Other / Storage. An asset is matched to a type when its operating system version contains one of those version names. Scripts and the default thresholds are organised by the same system types. A type can be marked inactive, and a platform administrator can add versions or remove a type.</p>
    ),
  },
  {
    id: 'scripts',
    number: '05',
    label: 'Scripts',
    intro: 'Scripts are the diagnostic programs kept for each system type and client.',
    body: (
      <p>The repository lists the current script for each group. You can upload a new version, open the version history, download a version, and deprecate a script that operators should no longer use. The sidebar shows Scripts to platform administrators, client administrators and operators.</p>
    ),
  },
  {
    id: 'uploads',
    number: '06',
    label: 'Uploads',
    intro: 'An upload is how a diagnostic output file becomes a health result.',
    body: (
      <>
        <p>File Upload keeps the history of every file. A file can be pending, processing, completed or failed. From that list you can open the file, download it, or delete it. The sidebar shows Upload to platform administrators, client administrators and operators.</p>
        <Steps items={[
          { title: 'Upload', text: 'Choose the diagnostic output file. Baseline reads the machine identity from that file.' },
          { title: 'Match the asset', text: 'Confirm the asset Baseline detected, or register the asset if it does not exist yet.' },
          { title: 'Analyse', text: 'Processing runs on its own. When the status is Completed, View opens the analysis result.' },
        ]} />
      </>
    ),
  },
  {
    id: 'reports',
    number: '07',
    label: 'Reports',
    intro: 'Reports turn the health of a client into a document you can keep.',
    body: (
      <p>Reporting lists templates and the reports that have already been generated. Create Report runs a template for a client. Schedule stores a named run so the same report can be produced again. The report builder is a separate page where you drag blocks onto a page, arrange them, preview them with live data, and generate a PDF. Read-only viewers can open reports that already exist. Creating a report, scheduling one, and opening the builder are hidden for that role.</p>
    ),
  },
  {
    id: 'alerts',
    number: '08',
    label: 'Alerts',
    intro: 'Alerts are the events raised when a result needs a person.',
    body: (
      <p>The page keeps severity separate from lifecycle. Severity is how serious the event is. Lifecycle is whether the alert is still open, acknowledged, resolved, escalated or superseded. Active alerts, alert history and escalation policies are tabs on the same page. People who are not read-only viewers also see notification settings, and a button that opens alert settings. Export is available to every role that can open Alerts, including read-only viewers. The summary counts unacknowledged Critical and Moderate alerts, informational notices, acknowledged alerts, and resolved alerts. An informational notice is not a health grade.</p>
    ),
  },
  {
    id: 'on-call',
    number: '09',
    label: 'On-call',
    intro: 'On-call records who should be contacted when an alert needs a person.',
    body: (
      <p>It lives on Operations, on the On-call rotations tab. A rotation belongs to one client. You set the shift length in hours, from 1 to 744, the moment the first shift starts, and the people in order. Each person is one line, with a name, an email and a phone number. While the rotation is active, the page names who is on call now, the backup, and when the shift ends. You can pause a rotation. Platform administrators, client administrators and operators can add, pause and delete rotations. Read-only viewers can open Operations and read them.</p>
    ),
  },
  {
    id: 'maintenance',
    number: '10',
    label: 'Maintenance',
    intro: 'A maintenance window is a planned period when alerts in a scope stay quiet.',
    body: (
      <p>It lives on Operations, on the Maintenance windows tab. A window has a name, a reason, a start and an end. The scope is one client, and either one asset or every asset for that client. The end has to be after the start. While the window is active, alerts in that scope do not notify and do not escalate. Deleting the window lets those alerts notify and escalate in the normal way again. A window is shown as Active, Scheduled or Ended, and you can include windows that have already ended.</p>
    ),
  },
  {
    id: 'members',
    number: '11',
    label: 'Members',
    intro: 'Members are the people who can sign in, and the roles that limit what they can change.',
    body: (
      <>
        <p>Platform administrators manage every user. Client administrators manage the users in their own organisation. Add User can email a link so the person sets their own password, or it can create the account with a temporary password. That password has to meet the password policy in Settings. From a user you can edit the account, reset the password, reset multi-factor authentication, deactivate or reactivate the account, and erase personal data. A custom role can narrow the permissions of a predefined role.</p>
        <ul className="list-none space-y-3 p-0">
          <li><span className="font-medium text-[#171717]">Platform administrator.</span> Full access to features and settings.</li>
          <li><span className="font-medium text-[#171717]">Client administrator.</span> Manages assigned clients, users and systems.</li>
          <li><span className="font-medium text-[#171717]">Operator.</span> Runs health checks and works with scripts and alerts.</li>
          <li><span className="font-medium text-[#171717]">Read-only viewer.</span> Views Overview, reports and analytics.</li>
          <li><span className="font-medium text-[#171717]">Auditor.</span> Reads and exports audit logs and reports, and otherwise sees read-only data.</li>
        </ul>
      </>
    ),
  },
  {
    id: 'settings',
    number: '12',
    label: 'Settings',
    intro: 'Settings opens from the account menu at the bottom of the sidebar. The tabs you see depend on your role.',
    body: (
      <p>Profile holds your name, your password and multi-factor authentication. General holds the organisation name, contacts and address, for platform and client administrators. Branding, for a platform administrator, sets the product name and the mark used in the sidebar. Rulebooks and report templates are for platform and client administrators. Notifications turns email on or off, can set how often email is sent, and can set a webhook. Platform administrators can also edit notification templates. Thresholds hold the fallback policy for a system type. An individual asset can override any metric on its own page without changing those defaults for the rest of the estate. Assessment, for a platform administrator, turns checks on or off, chooses which grades count as failing, chooses which grades open an alert, and can rescore stored captures. Integrations shows which connections are configured, without their secrets, and can run a CRM sync. Security covers the password policy, the session timeout, API keys, recent sign-ins, and data retention. Privacy is where you set consent choices and download a copy of your own data.</p>
    ),
  },
  {
    id: 'grades',
    number: '13',
    label: 'Grades',
    intro: 'A scored result uses one of four grades: Critical, Moderate, Low or Pass.',
    body: (
      <>
        <ul aria-label="Grades" className="grid list-none gap-8 p-0 sm:grid-cols-2">
          {GRADES.map((grade) => (
            <li key={grade.name}>
              <StatusBadge severity={grade.severity} />
              <p className="mt-3 text-body text-[#1C1917] text-pretty">{grade.text}</p>
            </li>
          ))}
        </ul>
        <p>A category or an asset that has not been assessed is not one of these grades. It stays neutral and does not reduce health. Settings requires the critical gate to sit below the moderate gate, and the moderate gate to sit below the low gate. Changing a gate re-grades the same stored number.</p>
      </>
    ),
  },
]

function sectionId(hash: string): string {
  const id = hash.replace(/^#/, '')
  return sections.some((section) => section.id === id) ? id : ''
}

function scrollParent(start: HTMLElement | null): HTMLElement | Window {
  let node = start?.parentElement ?? null
  while (node && node !== document.body) {
    const overflow = getComputedStyle(node).overflowY
    if ((overflow === 'auto' || overflow === 'scroll') && node.scrollHeight > node.clientHeight + 1) return node
    node = node.parentElement
  }
  return window
}

function activeFromScroll(root: HTMLElement | null): string | null {
  const tops = sections.map((section) => document.getElementById(section.id)?.getBoundingClientRect().top)
  if (tops.some((top) => top === undefined)) return null
  if (tops.every((top) => top === 0)) return null
  const scroller = scrollParent(root)
  const scrollTop = scroller instanceof HTMLElement ? scroller.scrollTop : window.scrollY
  const view = scroller instanceof HTMLElement ? scroller.clientHeight : window.innerHeight
  const height = scroller instanceof HTMLElement ? scroller.scrollHeight : document.documentElement.scrollHeight
  if (height > view + 8 && scrollTop + view >= height - 32) return sections[sections.length - 1].id
  const line = 140
  let current = sections[0].id
  sections.forEach((section, index) => {
    const top = tops[index]
    if (top !== undefined && top <= line) current = section.id
  })
  return current
}

export default function Guide() {
  const { hash } = useLocation()
  const rootRef = useRef<HTMLDivElement>(null)
  const navRef = useRef<HTMLElement>(null)
  const [trackedHash, setTrackedHash] = useState(hash)
  const [scrollId, setScrollId] = useState<string | null>(null)
  if (hash !== trackedHash) {
    setTrackedHash(hash)
    setScrollId(null)
  }
  const active = scrollId || sectionId(hash) || sections[0].id

  useEffect(() => {
    const id = sectionId(hash)
    if (!id) return
    const el = document.getElementById(id)
    if (!el) return
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    try {
      el.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' })
    } catch {
      /* jsdom */
    }
  }, [hash])

  useEffect(() => {
    let frame = 0
    const onScroll = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const id = activeFromScroll(rootRef.current)
        if (id) setScrollId((current) => (current === id ? current : id))
        const nav = navRef.current
        const parent = nav?.parentElement
        if (!nav || !parent) return
        const wide = window.matchMedia('(min-width: 768px)').matches
        if (!wide) {
          nav.style.transform = ''
          return
        }
        const shift = Math.max(0, 24 - parent.getBoundingClientRect().top)
        const max = Math.max(0, parent.offsetHeight - nav.offsetHeight)
        nav.style.transform = shift > 0 ? `translateY(${Math.min(shift, max)}px)` : ''
      })
    }
    document.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onScroll)
    return () => {
      cancelAnimationFrame(frame)
      document.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', onScroll)
    }
  }, [])

  return (
    <div ref={rootRef}>
      <PageHeader
        title="Guide"
        subtitle="How Baseline follows an estate, from the systems you register through to the grade on the latest capture."
      />
      <div className="md:flex md:items-start md:gap-10">
        <nav ref={navRef} aria-label="Guide contents" className="mb-8 flex gap-1 overflow-x-auto md:mb-0 md:block md:w-[180px] md:shrink-0 md:self-start">
          {sections.map((section) => {
            const on = active === section.id
            return (
              <Link
                key={section.id}
                to={`/guide#${section.id}`}
                aria-current={on ? 'location' : undefined}
                className={`flex shrink-0 items-baseline gap-2 rounded-lg px-2 py-1.5 text-[13px] leading-5 outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#171717] md:w-full ${on ? 'bg-[#F4F4F5] font-medium text-[#171717]' : 'text-[#44403C] hover:text-[#171717]'}`}
              >
                <span aria-hidden="true" className={`w-6 shrink-0 tabular-nums ${on ? 'text-[#171717]' : 'text-[#A8A29E]'}`}>{section.number}</span>
                <span>{section.label}</span>
              </Link>
            )
          })}
        </nav>
        <div className="min-w-0 max-w-[40rem] flex-1 md:border-l md:border-[#E6E1D6] md:pl-10">
          {sections.map((section, index) => (
            <section key={section.id} className={index === 0 ? '' : 'mt-12 border-t border-[#E6E1D6] pt-10'}>
              <h2 id={section.id} className="scroll-mt-24 text-h2 text-[#1C1917] text-balance">
                <span aria-hidden="true" className="mr-3 text-[13px] font-normal tabular-nums text-[#A8A29E]">{section.number}</span>
                {section.label}
              </h2>
              <p className="mt-3 text-body text-[#1C1917] text-pretty">{section.intro}</p>
              <div className="mt-4 space-y-4 text-body text-[#1C1917] [&_p]:text-pretty">
                {section.body}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  )
}
