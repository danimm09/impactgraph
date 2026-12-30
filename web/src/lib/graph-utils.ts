import type { Architecture, Component, DependencyGroup, State } from '../types'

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


export interface DeclaredDependencyPath {
  componentIds: string[]
  groupIds: string[]
  nodeIds: string[]
  edgeIds: string[]
}

/**
 * Find the shortest directed path using declared consumer -> dependency-group
 * -> provider edges. This is a topology path, not proof of runtime traffic or
 * availability semantics.
 */
export function shortestDeclaredDependencyPath(
  architecture: Pick<Architecture, 'components' | 'dependency_groups'>,
  sourceId: string,
  targetId: string,
): DeclaredDependencyPath | null {
  const componentIds = new Set(architecture.components.map((component) => component.id))
  if (!componentIds.has(sourceId) || !componentIds.has(targetId)) return null
  if (sourceId === targetId) {
    return { componentIds: [sourceId], groupIds: [], nodeIds: [sourceId], edgeIds: [] }
  }

  const outgoing = new Map<string, Array<{ provider: string; groupId: string }>>()
  for (const group of architecture.dependency_groups) {
    if (!componentIds.has(group.consumer)) continue
    const entries = outgoing.get(group.consumer) || []
    for (const provider of group.providers) {
      if (componentIds.has(provider)) entries.push({ provider, groupId: group.id })
    }
    outgoing.set(group.consumer, entries)
  }

  interface Previous {
    component: string
    group: string
  }
  const queue = [sourceId]
  const visited = new Set([sourceId])
  const previous = new Map<string, Previous>()
  let found = false

  for (let cursor = 0; cursor < queue.length && !found; cursor += 1) {
    const current = queue[cursor]
    const next = [...(outgoing.get(current) || [])].sort((a, b) =>
      a.provider.localeCompare(b.provider) || a.groupId.localeCompare(b.groupId),
    )
    for (const edge of next) {
      if (visited.has(edge.provider)) continue
      visited.add(edge.provider)
      previous.set(edge.provider, { component: current, group: edge.groupId })
      if (edge.provider === targetId) {
        found = true
        break
      }
      queue.push(edge.provider)
    }
  }
  if (!found) return null

  const reversedComponents = [targetId]
  const reversedGroups: string[] = []
  let current = targetId
  while (current !== sourceId) {
    const step = previous.get(current)
    if (!step) return null
    reversedGroups.push(step.group)
    current = step.component
    reversedComponents.push(current)
  }
  const components = reversedComponents.reverse()
  const groups = reversedGroups.reverse()
  const nodeIds: string[] = [components[0]]
  const edgeIds: string[] = []
  for (let index = 0; index < groups.length; index += 1) {
    nodeIds.push(\`dependency-group:\${groups[index]}\`, components[index + 1])
    edgeIds.push(
      \`consumer:\${groups[index]}\`,
      \`provider:\${groups[index]}:\${components[index + 1]}\`,
    )
  }
  return { componentIds: components, groupIds: groups, nodeIds, edgeIds }
}
