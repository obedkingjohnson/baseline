import { useEffect, useState } from 'react'
import { apiFetch } from '@/utils/api'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import DataTable, { type Column } from '@/components/DataTable'
import EmptyState from '@/components/EmptyState'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Client { id: string; name: string }
interface Host { id: string; address: string; hostname?: string | null; source: string; status: string; services: { port: number; name: string }[] }
interface Check { id: string; name: string; kind: string; target: string }
interface LogRow { time: string; source: string; severity: string; message: string }

const KINDS = ['http', 'https', 'tcp', 'ping', 'ssl', 'postgres', 'mysql', 'oracle', 'mssql', 'db2', 'nginx', 'apache', 'iis', 'vmware', 'snmp', 'aws', 'azure']

export default function Integrations() {
  const [clients, setClients] = useState<Client[]>([])
  const [clientId, setClientId] = useState('')
  const [hosts, setHosts] = useState<Host[]>([])
  const [checks, setChecks] = useState<Check[]>([])
  const [logs, setLogs] = useState<LogRow[]>([])
  const [cidr, setCidr] = useState('10.0.0.0/28')
  const [address, setAddress] = useState('')
  const [checkName, setCheckName] = useState('Web')
  const [kind, setKind] = useState('https')
  const [target, setTarget] = useState('')
  const [query, setQuery] = useState('')
  const [message, setMessage] = useState('')

  const load = () => {
    apiFetch('/api/v1/clients/').then((data) => {
      const rows = data.items || data || []
      setClients(rows)
      if (!clientId && rows[0]) setClientId(rows[0].id)
    }).catch(() => {})
    apiFetch('/api/v1/live/discovery').then((data) => setHosts(data.hosts || [])).catch(() => setHosts([]))
    apiFetch('/api/v1/live/checks').then((data) => setChecks(data.checks || [])).catch(() => setChecks([]))
    apiFetch(`/api/v1/live/logs?q=${encodeURIComponent(query)}`).then((data) => setLogs(data.logs || [])).catch(() => setLogs([]))
  }
  useEffect(() => { load() }, [])

  const scan = async () => {
    const result = await apiFetch('/api/v1/live/discovery', { method: 'POST', body: JSON.stringify({ client_id: clientId, cidr }) })
    setMessage(`Scanned ${result.scanned}, found ${result.found}.`)
    load()
  }
  const report = async () => {
    await apiFetch('/api/v1/live/discovery/agent', { method: 'POST', body: JSON.stringify({ client_id: clientId, address, services: [{ port: 22, name: 'ssh' }] }) })
    setMessage('Agent report stored.')
    load()
  }
  const approve = async (id: string) => {
    await apiFetch(`/api/v1/live/discovery/${id}/approve`, { method: 'POST', body: JSON.stringify({ hostname: address || 'discovered-host' }) })
    load()
  }
  const addCheck = async () => {
    await apiFetch('/api/v1/live/checks', { method: 'POST', body: JSON.stringify({ client_id: clientId, name: checkName, kind, target }) })
    load()
  }
  const run = async (id: string) => {
    const result = await apiFetch(`/api/v1/live/checks/${id}/run`, { method: 'POST' })
    setMessage(result.message || (result.ok ? 'Check passed.' : 'Check failed.'))
  }

  const hostColumns: Column<Host>[] = [
    { key: 'address', header: 'Address', render: (row) => row.address },
    { key: 'source', header: 'Source', render: (row) => row.source },
    { key: 'services', header: 'Services', render: (row) => row.services.map((item) => `${item.name}:${item.port}`).join(', ') || '-' },
    { key: 'status', header: 'Status', render: (row) => row.status },
    { key: 'add', header: '', render: (row) => row.status === 'pending'
      ? <button type="button" className="border-0 bg-transparent p-0 text-[13px]" onClick={() => { void approve(row.id) }}>Approve</button>
      : null },
  ]
  const checkColumns: Column<Check>[] = [
    { key: 'name', header: 'Name', render: (row) => row.name },
    { key: 'kind', header: 'Kind', render: (row) => row.kind },
    { key: 'target', header: 'Target', render: (row) => row.target },
    { key: 'run', header: '', render: (row) => <button type="button" className="border-0 bg-transparent p-0 text-[13px]" onClick={() => { void run(row.id) }}>Run</button> },
  ]

  return (
    <div className="space-y-6">
      <PageHeader title="Integrations" subtitle="Discover hosts, run built-in checks, and search the logs the agent and checks record." />
      {message && <p className="text-sm text-[#44403C]">{message}</p>}
      <div className="w-64">
        <AppSelect aria-label="Client" value={clientId || 'none'} onValueChange={setClientId} options={[{ value: 'none', label: 'Choose a client' }, ...clients.map((row) => ({ value: row.id, label: row.name }))]} />
      </div>
      <Tabs defaultValue="discovery">
        <TabsList className="mb-4 h-auto w-fit justify-start gap-1 rounded-none border-b border-[#E7E3DC] bg-transparent p-0">
          <TabsTrigger value="discovery" className="rounded-none border-b-2 border-transparent px-3 py-2 text-[13px] data-[state=active]:border-b-[#1C1917]">Discovery</TabsTrigger>
          <TabsTrigger value="checks" className="rounded-none border-b-2 border-transparent px-3 py-2 text-[13px] data-[state=active]:border-b-[#1C1917]">Checks</TabsTrigger>
          <TabsTrigger value="logs" className="rounded-none border-b-2 border-transparent px-3 py-2 text-[13px] data-[state=active]:border-b-[#1C1917]">Logs</TabsTrigger>
        </TabsList>
        <TabsContent value="discovery" className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label="Network" value={cidr} onChange={(event) => setCidr(event.target.value)} className="h-8 w-40 rounded-lg" />
            <Button type="button" onClick={() => { void scan() }}>Scan</Button>
            <Input aria-label="Agent address" placeholder="Agent address" value={address} onChange={(event) => setAddress(event.target.value)} className="h-8 w-40 rounded-lg" />
            <Button type="button" variant="outline" onClick={() => { void report() }}>Record agent</Button>
          </div>
          {hosts.length === 0 ? <EmptyState title="No discovered hosts" message="Scan a small network or record what an agent can see. Approve a host to add it as an asset." /> : (
            <DataTable columns={hostColumns} data={hosts} keyExtractor={(row) => row.id} fit emptyTitle="No discovered hosts" />
          )}
        </TabsContent>
        <TabsContent value="checks" className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label="Check name" value={checkName} onChange={(event) => setCheckName(event.target.value)} className="h-8 w-32 rounded-lg" />
            <div className="w-36"><AppSelect aria-label="Check kind" size="sm" value={kind} onValueChange={setKind} options={KINDS.map((value) => ({ value, label: value }))} /></div>
            <Input aria-label="Check target" placeholder="Target" value={target} onChange={(event) => setTarget(event.target.value)} className="h-8 w-56 rounded-lg" />
            <Button type="button" onClick={() => { void addCheck() }}>Add check</Button>
          </div>
          {checks.length === 0 ? <EmptyState title="No checks yet" message="Add an HTTP, database, SNMP, vCenter, or cloud check. Cloud and vCenter credentials stay in the server environment." /> : (
            <DataTable columns={checkColumns} data={checks} keyExtractor={(row) => row.id} fit emptyTitle="No checks yet" />
          )}
        </TabsContent>
        <TabsContent value="logs" className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label="Search logs" placeholder="Search" value={query} onChange={(event) => setQuery(event.target.value)} className="h-8 w-56 rounded-lg" />
            <Button type="button" variant="outline" onClick={load}>Search</Button>
          </div>
          {logs.length === 0 ? <EmptyState title="No log lines" message="Lines from the agent and from checks show up here." /> : (
            <table className="sh-table">
              <thead><tr><th>Time</th><th>Source</th><th>Severity</th><th>Message</th></tr></thead>
              <tbody>{logs.map((row) => <tr key={row.time + row.message}><td>{row.time}</td><td>{row.source}</td><td>{row.severity}</td><td>{row.message}</td></tr>)}</tbody>
            </table>
          )}
        </TabsContent>
      </Tabs>
    </div>
  )
}
