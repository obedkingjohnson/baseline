/**
 * Dark mode switch. Leave this false so the app always renders light.
 * The OS prefers-color-scheme and any saved theme preference are ignored.
 * Dark CSS stays in index.css and applies only on html[data-theme="dark"].
 * Set this to true to follow the system dark scheme again.
 */
export const ENABLE_DARK_MODE = false

/** Light unless the flag is on and the system scheme is dark. */
export function documentColorScheme(enableDark: boolean, systemDark: boolean): 'light' | 'dark' {
  return enableDark && systemDark ? 'dark' : 'light'
}
