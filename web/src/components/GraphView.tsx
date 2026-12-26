import { useEffect, useMemo, useRef, useState } from 'react'
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape'
import type { Architecture, Component, DependencyGroup, State } from '../types'
import { componentMatchesFilters, dependencyGroupLabel, dependencyGroupVisible, graphLayoutProfile } from '../lib/graph-utils'

const ACCESSIBLE_PAGE_SIZE = 100

interface Props {
  architecture: Architecture
  states?: Record<string, State>
  selected?: string | null
  selectedGroup?: string | null
  onSelect?: (component: Component) => void
  onSelectGroup?: (group: DependencyGroup) => void
  search?: string
  kindFilter?: string
  stateFilter?: string
}

const stateColor: Record<State, string> = {
  HEALTHY: '#2dd4bf',
  DEGRADED: '#fbbf24',
  UNAVAILABLE: '#fb7185',
}

const graphStyle = [
  {
    selector: 'node[nodeType = "component"]',
    style: {
      'background-color': (element: any) => stateColor[element.data('state') as State],
      'shape': (element: any) => ({
        gateway: 'round-rectangle', database: 'barrel', cache: 'hexagon', queue: 'diamond',
        external: 'ellipse', capability: 'star', load_balancer: 'round-rectangle',
        region: 'round-rectangle', availability_zone: 'round-rectangle',
      } as Record<string, string>)[element.data('kind')] || 'ellipse',
      'border-width': 1,
      'border-color': '#3a4963',
      'label': 'data(label)',
      'color': '#e5edf8',
      'font-size': 11,
      'font-weight': 600,
      'text-wrap': 'wrap',
      'text-max-width': 110,
      'text-valign': 'bottom',
      'text-margin-y': 9,
      'width': 34,
      'height': 34,
      'overlay-opacity': 0,
    },
  },
  {
    selector: 'node[nodeType = "dependency-group"]',
    style: {
      'background-color': '#1d3554',
      'border-width': 2,
      'border-color': '#7dd3fc',
      'shape': 'hexagon',
      'width': 54,
      'height': 34,
      'label': 'data(label)',
      'color': '#eaf5ff',
      'font-size': 8,
      'font-weight': 700,
      'text-wrap': 'wrap',
      'text-max-width': 48,
      'text-valign': 'center',
      'overlay-opacity': 0,
    },
  },
  { selector: 'node:selected', style: { 'border-width': 4, 'border-color': '#7dd3fc', 'width': 42, 'height': 42 } },
  { selector: 'edge', style: {
    'width': 1.5,
    'line-color': '#53627d',
    'target-arrow-color': '#7c8ba5',
    'target-arrow-shape': 'triangle',
    'curve-style': 'bezier',
    'arrow-scale': 0.8,
    'label': 'data(label)',
    'font-size': 8,
    'color': '#a7b5ca',
    'text-background-color': '#101827',
    'text-background-opacity': 0.9,
    'text-background-padding': 2,
  } },
  { selector: '.filtered-out', style: { display: 'none' } },
]

function toElements(architecture: Architecture, states?: Record<string, State>): ElementDefinition[] {
  const components: ElementDefinition[] = architecture.components.map((component) => ({
    group: 'nodes',
    data: {
      id: component.id,
      nodeType: 'component',
      label: component.name || component.id,
      kind: component.kind,
      state: states?.[component.id] || component.initial_state,
      component,
    },
  }))
  const groups: ElementDefinition[] = architecture.dependency_groups.map((group) => ({
    group: 'nodes',
    data: {
      id: `dependency-group:${group.id}`,
      nodeType: 'dependency-group',
      label: dependencyGroupLabel(group),
      group,
    },
  }))
  const edges: ElementDefinition[] = architecture.dependency_groups.flatMap((group) => {
    const groupNode = `dependency-group:${group.id}`
    return [
      {
        group: 'edges' as const,
        data: { id: `consumer:${group.id}`, source: group.consumer, target: groupNode, edgeType: 'consumer-group' },
      },
      ...group.providers.map((provider) => ({
        group: 'edges' as const,
        data: { id: `provider:${group.id}:${provider}`, source: groupNode, target: provider, edgeType: 'group-provider' },
      })),
    ]
  })
  return [...components, ...groups, ...edges]
}

export function GraphView({
  architecture,
  states,
  selected,
  selectedGroup,
  onSelect,
  onSelectGroup,
  search = '',
  kindFilter = 'all',
  stateFilter = 'all',
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const graphRef = useRef<Core | null>(null)
  const callbacksRef = useRef({ onSelect, onSelectGroup })
  const [debouncedSearch, setDebouncedSearch] = useState(search)
  const [componentPage, setComponentPage] = useState(0)
  const [groupPage, setGroupPage] = useState(0)
  callbacksRef.current = { onSelect, onSelectGroup }

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedSearch(search), 120)
    return () => window.clearTimeout(timeout)
  }, [search])

  // Create Cytoscape once. Data/filter updates below preserve pan, zoom and layout.
  useEffect(() => {
    if (!containerRef.current) return
    const cy = cytoscape({
      container: containerRef.current,
      elements: [],
      layout: { name: 'preset' },
      minZoom: 0.2,
      maxZoom: 3,
      style: graphStyle as any,
      hideEdgesOnViewport: true,
      textureOnViewport: true,
      pixelRatio: 1,
    })
    cy.on('tap', 'node[nodeType = "component"]', (event) => {
      callbacksRef.current.onSelect?.(event.target.data('component') as Component)
    })
    cy.on('tap', 'node[nodeType = "dependency-group"]', (event) => {
      callbacksRef.current.onSelectGroup?.(event.target.data('group') as DependencyGroup)
    })
    graphRef.current = cy
    return () => {
      cy.destroy()
      graphRef.current = null
    }
  }, [])

  // Reconcile elements by stable IDs instead of destroying the canvas.
  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    const next = toElements(architecture, states)
    const nextIds = new Set(next.map((element) => String(element.data?.id)))
    let topologyChanged = false

    cy.batch(() => {
      const stale = cy.elements().filter((element) => !nextIds.has(element.id()))
      if (stale.length) {
        stale.remove()
        topologyChanged = true
      }
      for (const definition of next) {
        const id = String(definition.data?.id)
        const existing = cy.getElementById(id)
        if (existing.length) {
          const oldData = existing.data()
          const newData = definition.data || {}
          for (const [key, value] of Object.entries(newData)) {
            if (oldData[key] !== value) existing.data(key, value)
          }
        } else {
          cy.add(definition)
          topologyChanged = true
        }
      }
    })

    if (topologyChanged && cy.nodes().length > 0) {
      const nodeCount = cy.nodes().length
      const profile = graphLayoutProfile(nodeCount)
      const layoutOptions = profile === 'cose'
        ? {
            name: 'cose' as const, animate: false, fit: true,
            padding: 46, nodeRepulsion: () => 8500, idealEdgeLength: () => 120,
            randomize: false, componentSpacing: 90,
          }
        : profile === 'breadthfirst'
          ? { name: 'breadthfirst' as const, directed: true, animate: false, fit: true, padding: 32, spacingFactor: 1.15 }
          : { name: 'grid' as const, animate: false, fit: true, padding: 24, avoidOverlap: true, condense: true }
      cy.layout(layoutOptions).run()
    }
  }, [architecture, states])

  // Filters are style updates; they never recreate Cytoscape or trigger a layout.
  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    const visibleComponents = new Set<string>()
    cy.nodes('[nodeType = "component"]').forEach((node) => {
      const component = node.data('component') as Component
      const state = node.data('state') as State
      const matches = componentMatchesFilters(component, state, debouncedSearch, kindFilter, stateFilter)
      node.toggleClass('filtered-out', !matches)
      if (matches) visibleComponents.add(component.id)
    })
    cy.nodes('[nodeType = "dependency-group"]').forEach((node) => {
      const group = node.data('group') as DependencyGroup
      const visible = dependencyGroupVisible(group, visibleComponents)
      node.toggleClass('filtered-out', !visible)
    })
    cy.edges().forEach((edge) => {
      const visible = !edge.source().hasClass('filtered-out') && !edge.target().hasClass('filtered-out')
      edge.toggleClass('filtered-out', !visible)
    })
  }, [debouncedSearch, kindFilter, stateFilter, architecture, states])

  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    cy.nodes().unselect()
    if (selected) cy.getElementById(selected).select()
    if (selectedGroup) cy.getElementById(`dependency-group:${selectedGroup}`).select()
  }, [selected, selectedGroup])

  const keyboardItems = useMemo(() => architecture.components, [architecture.components])
  const groupItems = useMemo(() => architecture.dependency_groups, [architecture.dependency_groups])
  const componentPageCount = Math.max(1, Math.ceil(keyboardItems.length / ACCESSIBLE_PAGE_SIZE))
  const groupPageCount = Math.max(1, Math.ceil(groupItems.length / ACCESSIBLE_PAGE_SIZE))
  const visibleKeyboardItems = keyboardItems.slice(componentPage * ACCESSIBLE_PAGE_SIZE, (componentPage + 1) * ACCESSIBLE_PAGE_SIZE)
  const visibleGroupItems = groupItems.slice(groupPage * ACCESSIBLE_PAGE_SIZE, (groupPage + 1) * ACCESSIBLE_PAGE_SIZE)

  useEffect(() => {
    setComponentPage((page) => Math.min(page, componentPageCount - 1))
    setGroupPage((page) => Math.min(page, groupPageCount - 1))
  }, [componentPageCount, groupPageCount])

  useEffect(() => {
    if (!selected) return
    const index = keyboardItems.findIndex((component) => component.id === selected)
    if (index >= 0) setComponentPage(Math.floor(index / ACCESSIBLE_PAGE_SIZE))
  }, [selected, keyboardItems])

  useEffect(() => {
    if (!selectedGroup) return
    const index = groupItems.findIndex((group) => group.id === selectedGroup)
    if (index >= 0) setGroupPage(Math.floor(index / ACCESSIBLE_PAGE_SIZE))
  }, [selectedGroup, groupItems])

  return (
    <>
      <div className="graph-canvas" ref={containerRef} role="img" aria-label="Interactive architecture graph. Use the accessible lists below to select components and dependency groups." />
      <details className="graph-accessibility">
        <summary>Accessible graph navigator ({keyboardItems.length} components, {groupItems.length} dependency groups)</summary>
        <div className="graph-accessibility-grid">
          <div>
            <h4>Components</h4>
            <div className="graph-accessibility-pagination">
              <span>{keyboardItems.length === 0 ? '0 items' : `${componentPage * ACCESSIBLE_PAGE_SIZE + 1}–${Math.min((componentPage + 1) * ACCESSIBLE_PAGE_SIZE, keyboardItems.length)} of ${keyboardItems.length}`}</span>
              <button type="button" onClick={() => setComponentPage((page) => Math.max(0, page - 1))} disabled={componentPage === 0} aria-label="Previous component page">Previous</button>
              <button type="button" onClick={() => setComponentPage((page) => Math.min(componentPageCount - 1, page + 1))} disabled={componentPage >= componentPageCount - 1} aria-label="Next component page">Next</button>
            </div>
            {visibleKeyboardItems.map((component) => (
              <button type="button" key={component.id} onClick={() => onSelect?.(component)} aria-pressed={selected === component.id}>
                <span className={`legend-dot ${((states?.[component.id] || component.initial_state).toLowerCase())}`} />
                {component.name || component.id} <small>{component.kind}</small>
              </button>
            ))}
          </div>
          <div>
            <h4>Dependency groups</h4>
            <div className="graph-accessibility-pagination">
              <span>{groupItems.length === 0 ? '0 items' : `${groupPage * ACCESSIBLE_PAGE_SIZE + 1}–${Math.min((groupPage + 1) * ACCESSIBLE_PAGE_SIZE, groupItems.length)} of ${groupItems.length}`}</span>
              <button type="button" onClick={() => setGroupPage((page) => Math.max(0, page - 1))} disabled={groupPage === 0} aria-label="Previous dependency group page">Previous</button>
              <button type="button" onClick={() => setGroupPage((page) => Math.min(groupPageCount - 1, page + 1))} disabled={groupPage >= groupPageCount - 1} aria-label="Next dependency group page">Next</button>
            </div>
            {visibleGroupItems.map((group) => (
              <button type="button" key={group.id} onClick={() => onSelectGroup?.(group)} aria-pressed={selectedGroup === group.id}>
                {group.id} <small>{group.mode === 'quorum' ? `quorum ${group.min_available}/${group.providers.length}` : group.mode}</small>
              </button>
            ))}
          </div>
        </div>
      </details>
    </>
  )
}
