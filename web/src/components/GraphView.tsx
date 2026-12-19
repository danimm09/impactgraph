import { useEffect, useRef } from 'react'
import cytoscape, { type Core } from 'cytoscape'
import type { Architecture, Component, State } from '../types'

interface Props {
  architecture: Architecture
  states?: Record<string, State>
  selected?: string | null
  onSelect?: (component: Component) => void
  search?: string
  kindFilter?: string
  stateFilter?: string
}

const stateColor: Record<State, string> = {
  HEALTHY: '#2dd4bf',
  DEGRADED: '#fbbf24',
  UNAVAILABLE: '#fb7185',
}

export function GraphView({
  architecture,
  states,
  selected,
  onSelect,
  search = '',
  kindFilter = 'all',
  stateFilter = 'all',
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const graphRef = useRef<Core | null>(null)
  const callbackRef = useRef(onSelect)
  callbackRef.current = onSelect

  useEffect(() => {
    if (!containerRef.current) return
    const normalizedSearch = search.trim().toLocaleLowerCase()
    const visibleComponents = architecture.components.filter((component) => {
      const state = states?.[component.id] || component.initial_state
      const matchesSearch = !normalizedSearch || `${component.id} ${component.name || ''}`.toLocaleLowerCase().includes(normalizedSearch)
      const matchesKind = kindFilter === 'all' || component.kind === kindFilter
      const matchesState = stateFilter === 'all' || state === stateFilter
      return matchesSearch && matchesKind && matchesState
    })
    const visibleIds = new Set(visibleComponents.map((component) => component.id))
    const nodes = visibleComponents.map((component) => ({
      data: {
        id: component.id,
        label: component.name || component.id,
        kind: component.kind,
        state: states?.[component.id] || component.initial_state,
        component,
      },
    }))
    const edges = architecture.dependency_groups.flatMap((group) => group.providers
      .filter((provider) => visibleIds.has(provider) && visibleIds.has(group.consumer))
      .map((provider, index) => ({
        data: {
          id: `${group.id}-${index}-${provider}`,
          source: group.consumer,
          target: provider,
          label: `${group.mode} · ${group.provenance || 'declared'}`,
        },
      })))

    const cy = cytoscape({
      container: containerRef.current,
      elements: [...nodes, ...edges],
      layout: { name: 'cose', animate: false, fit: true, padding: 46, nodeRepulsion: () => 8500, idealEdgeLength: () => 120 },
      minZoom: 0.25,
      maxZoom: 2.5,
      style: [
        {
          selector: 'node',
          style: {
            'background-color': (element) => stateColor[element.data('state') as State],
            'shape': (element) => ({
              gateway: 'round-rectangle',
              database: 'barrel',
              cache: 'hexagon',
              queue: 'diamond',
              external: 'ellipse',
              capability: 'star',
              load_balancer: 'round-rectangle',
              region: 'round-rectangle',
              availability_zone: 'round-rectangle',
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
        { selector: 'node:selected', style: { 'border-width': 4, 'border-color': '#7dd3fc', 'width': 40, 'height': 40 } },
        {
          selector: 'edge',
          style: {
            'width': 1.5,
            'line-color': '#53627d',
            'target-arrow-color': '#7c8ba5',
            'target-arrow-shape': 'triangle',
            'curve-style': 'bezier',
            'arrow-scale': 0.8,
            'label': 'data(label)',
            'font-size': 8,
            'color': '#8795ad',
            'text-background-color': '#101827',
            'text-background-opacity': 0.9,
            'text-background-padding': 2,
          },
        },
      ],
    })
    cy.on('tap', 'node', (event) => callbackRef.current?.(event.target.data('component') as Component))
    graphRef.current = cy
    return () => { cy.destroy(); graphRef.current = null }
  }, [architecture, states, search, kindFilter, stateFilter])

  useEffect(() => {
    if (!graphRef.current || !selected) return
    graphRef.current.nodes().unselect()
    graphRef.current.$id(selected).select()
  }, [selected])

  return <div className="graph-canvas" ref={containerRef} aria-label="Interactive architecture dependency graph" />
}
