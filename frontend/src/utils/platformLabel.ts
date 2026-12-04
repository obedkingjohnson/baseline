/** Specific families before the generic LINUX token, so "AIX" wins over a coarse linux bucket. */
const PLATFORM_RULES: { label: string; needles: string[] }[] = [
  { label: 'VIOS', needles: ['VIOS'] },
  { label: 'AIX', needles: ['AIX'] },
  { label: 'RHEL', needles: ['RHEL', 'RED HAT', 'REDHAT'] },
  { label: 'UBUNTU', needles: ['UBUNTU'] },
  { label: 'CENTOS', needles: ['CENTOS'] },
  { label: 'DEBIAN', needles: ['DEBIAN'] },
  { label: 'SUSE', needles: ['SUSE', 'SLES'] },
  { label: 'WINDOWS', needles: ['WINDOWS'] },
  { label: 'LINUX', needles: ['LINUX'] },
]

/**
 * Platform label for thresholds and scoring lookups.
 * OS version, the system group name and the analysis OS are all evidence.
 * A version-only string such as "7.2" does not hide a system group of AIX.
 */
export function resolvePlatformLabel(...parts: Array<string | null | undefined>): string {
  const blob = parts
    .filter((part) => part && String(part).trim() && String(part).trim() !== '-')
    .join(' ')
    .toUpperCase()
  for (const rule of PLATFORM_RULES) {
    if (rule.needles.some((needle) => blob.includes(needle))) return rule.label
  }
  return 'AIX'
}
