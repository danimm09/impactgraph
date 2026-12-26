import type { Component, DependencyGroup, State } from '../types'

export function dependencyGroupLabel(group: DependencyGroup): string {
  if (group.mode === 'quorum') return `QUORUM ${group.min_available ?? 1}/${group.providers.length}`
  return group.mode.toUpperCase()
}

export function componentMatchesFilters(
  component: Component,
  state: State,
  search: string,
  kindFilter: string,
  stateFilter: string,
): boolean {
  const normalizedSearch = search.trim().toLocaleLowerCase()
  const searchable = `${component.id} ${component.name || ''}`.toLocaleLowerCase()
  return (!normalizedSearch || searchable.includes(normalizedSearch))
    && (kindFilter === 'all' || component.kind === kindFilter)
    && (stateFilter === 'all' || state === stateFilter)
}

export function dependencyGroupVisible(group: DependencyGroup, visibleComponents: ReadonlySet<string>): boolean {
  return visibleComponents.has(group.consumer)
    && group.providers.some((provider) => visibleComponents.has(provider))
}

export function groupSemantics(group: DependencyGroup): string {
  const requirement = (() => {
    switch (group.mode) {
      case 'all': return 'Every provider must remain available.'
      case 'any': return 'At least one provider must remain available.'
      case 'quorum': return `At least ${group.min_available ?? 1} of ${group.providers.length} providers must remain available.`
      case 'optional': return 'Optional providers have no hard availability threshold; a non-healthy provider invokes the configured policy.'
    }
  })()
  const policy = group.on_below_threshold ?? (group.mode === 'optional' ? 'degrade' : 'fail_closed')
  const policyDescription: Record<string, string> = {
    fail_closed: 'the consumer is marked unavailable',
    fail_open: 'the consumer remains available despite the unmet dependency',
    degrade: 'the consumer is degraded',
  }
  const trigger = group.mode === 'optional' ? 'When that policy is invoked' : 'If the required threshold is not met'
  return `${requirement} ${trigger}, ${policyDescription[policy] || `the configured policy (${policy}) is applied`}.`
}

export type GraphLayoutProfile = 'cose' | 'breadthfirst' | 'grid'

/** Choose a bounded layout strategy instead of running force-directed layout on huge graphs. */
export function graphLayoutProfile(nodeCount: number): GraphLayoutProfile {
  if (nodeCount >= 1_500) return 'grid'
  if (nodeCount >= 300) return 'breadthfirst'
  return 'cose'
}
