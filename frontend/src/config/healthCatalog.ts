export type HealthSeverity = 'healthy' | 'warning' | 'critical' | 'not_assessed'

export interface HealthMetricDefinition {
  key: string
  label: string
  unit?: string
  warning: number
  critical: number
}

export interface HealthCategoryDefinition {
  key: string
  label: string
  shortLabel: string
  description: string
  defaultMetrics: HealthMetricDefinition[]
}

export const AIX_HEALTH_CATEGORIES: HealthCategoryDefinition[] = [
  { key: 'cpu_processor', label: 'CPU / Processor', shortLabel: 'CPU', description: 'Processor utilisation, load, run queues and scheduling.', defaultMetrics: [
    { key: 'utilization_percent', label: 'CPU utilisation', unit: '%', warning: 80, critical: 90 },
    { key: 'wait_percent', label: 'I/O wait', unit: '%', warning: 10, critical: 20 },
    { key: 'load_average_1m', label: '1-minute load average', unit: '', warning: 80, critical: 100 },
  ]},
  { key: 'memory', label: 'Memory', shortLabel: 'Memory', description: 'Physical and virtual memory pressure and availability.', defaultMetrics: [
    { key: 'memory_used_percent', label: 'Memory used', unit: '%', warning: 85, critical: 95 },
  ]},
  { key: 'paging_swap', label: 'Paging / Swap', shortLabel: 'Paging', description: 'Paging-space consumption and paging activity.', defaultMetrics: [
    { key: 'paging_space_used_percent', label: 'Paging space used', unit: '%', warning: 80, critical: 90 },
    { key: 'page_outs', label: 'Page outs', unit: 'pages/s', warning: 50, critical: 100 },
  ]},
  { key: 'filesystem', label: 'Filesystem', shortLabel: 'FS', description: 'Filesystem capacity, mount state and utilisation.', defaultMetrics: [
    { key: 'capacity_percent', label: 'Filesystem capacity used', unit: '%', warning: 80, critical: 90 },
  ]},
  { key: 'disk_storage_performance', label: 'Disk / Storage Performance', shortLabel: 'Disk', description: 'IOPS, latency, throughput, utilisation and queues.', defaultMetrics: [
    { key: 'max_disk_utilization_percent', label: 'Max disk utilisation', unit: '%', warning: 80, critical: 95 },
    { key: 'read_latency_ms', label: 'Read latency', unit: 'ms', warning: 15, critical: 30 },
    { key: 'write_latency_ms', label: 'Write latency', unit: 'ms', warning: 15, critical: 30 },
  ]},
  { key: 'lvm_storage_configuration', label: 'LVM / Storage Configuration', shortLabel: 'LVM', description: 'Physical volumes, volume groups and logical volumes.', defaultMetrics: [
    { key: 'missing_physical_volumes', label: 'Missing physical volumes', unit: 'count', warning: 1, critical: 2 },
  ]},
  { key: 'mpio_multipathing', label: 'MPIO / Multipathing', shortLabel: 'MPIO', description: 'Path availability, failures and multipath resilience.', defaultMetrics: [
    { key: 'failed_paths', label: 'Failed paths', unit: 'count', warning: 1, critical: 2 },
    { key: 'missing_paths', label: 'Missing paths', unit: 'count', warning: 1, critical: 2 },
  ]},
  { key: 'fibre_channel_san', label: 'Fibre Channel / SAN', shortLabel: 'FC/SAN', description: 'FC adapter state, link state and SAN connectivity.', defaultMetrics: [
    { key: 'fc_errors', label: 'FC errors', unit: 'count', warning: 1, critical: 10 },
  ]},
  { key: 'network', label: 'Network', shortLabel: 'Network', description: 'Interface state, traffic, errors, drops and connectivity.', defaultMetrics: [
    { key: 'error_percent', label: 'Network error rate', unit: '%', warning: 1, critical: 5 },
    { key: 'drop_percent', label: 'Packet drop rate', unit: '%', warning: 1, critical: 5 },
  ]},
  { key: 'processes_services', label: 'Processes / Services', shortLabel: 'Services', description: 'Process state, service availability and workload.', defaultMetrics: [
    { key: 'failed_services', label: 'Failed services', unit: 'count', warning: 1, critical: 2 },
  ]},
  { key: 'cluster_powerha', label: 'Cluster / PowerHA', shortLabel: 'PowerHA', description: 'Cluster state, nodes, resources and failover readiness.', defaultMetrics: [
    { key: 'failed_nodes', label: 'Failed cluster nodes', unit: 'count', warning: 1, critical: 1 },
  ]},
  { key: 'virtualization_vios_lpar', label: 'Virtualization / VIOS / LPAR', shortLabel: 'VIOS/LPAR', description: 'LPAR entitlement, virtual resources and VIOS mappings.', defaultMetrics: [
    { key: 'entitlement_consumption_percent', label: 'Entitlement consumption', unit: '%', warning: 85, critical: 95 },
  ]},
  { key: 'os_system_boot', label: 'OS / System / Boot', shortLabel: 'OS/Boot', description: 'Operating system, uptime, boot and system identity.', defaultMetrics: [
    { key: 'boot_age_days', label: 'Boot age', unit: 'days', warning: 180, critical: 365 },
  ]},
  { key: 'hardware_devices', label: 'Hardware / Devices', shortLabel: 'Hardware', description: 'Physical devices, adapters, slots and hardware state.', defaultMetrics: [
    { key: 'failed_devices', label: 'Failed devices', unit: 'count', warning: 1, critical: 2 },
  ]},
  { key: 'configuration_tuning_compliance', label: 'Configuration / Tuning / Compliance', shortLabel: 'Config', description: 'Tunables, configuration drift and compliance checks.', defaultMetrics: [
    { key: 'failed_compliance_checks', label: 'Failed compliance checks', unit: 'count', warning: 1, critical: 3 },
  ]},
  { key: 'licensing_security', label: 'Licensing / Security', shortLabel: 'Security', description: 'Licensing state and security-related configuration.', defaultMetrics: [
    { key: 'security_findings', label: 'Security findings', unit: 'count', warning: 1, critical: 3 },
  ]},
]

export const HEALTH_CATEGORY_BY_KEY = Object.fromEntries(AIX_HEALTH_CATEGORIES.map((c) => [c.key, c]))

export const LEGACY_GROUP_ALIASES: Record<string, string> = {
  cpu: 'cpu_processor', processor: 'cpu_processor', memory: 'memory', paging: 'paging_swap', swap: 'paging_swap',
  filesystem: 'filesystem', filesystems: 'filesystem', disk: 'disk_storage_performance', storage: 'disk_storage_performance',
  lvm: 'lvm_storage_configuration', mpio: 'mpio_multipathing', fibre_channel: 'fibre_channel_san', san: 'fibre_channel_san',
  network: 'network', services: 'processes_services', processes: 'processes_services', cluster: 'cluster_powerha', powerha: 'cluster_powerha',
  vios: 'virtualization_vios_lpar', lpar: 'virtualization_vios_lpar', system: 'os_system_boot', boot: 'os_system_boot',
  hardware: 'hardware_devices', configuration: 'configuration_tuning_compliance', tuning: 'configuration_tuning_compliance',
  licensing: 'licensing_security', security: 'licensing_security',
}

export const INVENTORY_METRICS = new Set([
  'configured_memory_mb', 'total_memory_mb', 'total_memory', 'active_virtual_memory_pages',
  'free_memory_pages', 'logical_cpu_count', 'drive_count', 'path_count', 'reported_path_count',
  'aggregate_iops', 'aggregate_throughput_mb_s', 'process_count', 'thread_count', 'uptime_days', 'logged_in_users',
])

/** Suggested Low gate, one step before Moderate on the healthy side. */
export function catalogueLow(warning: number, critical: number, direction: 'above' | 'below' = 'above'): number {
  const span = Math.abs(critical - warning) || Math.max(Math.abs(warning) * 0.25, 1)
  const raw = direction === 'below' ? warning + span : warning - span
  return Math.round(raw * 10) / 10
}

export function normalizeCategoryKey(key: string): string {
  return HEALTH_CATEGORY_BY_KEY[key] ? key : (LEGACY_GROUP_ALIASES[key] || key)
}
