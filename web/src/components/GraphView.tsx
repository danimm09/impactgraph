import { useEffect, useMemo, useRef, useState } from 'react'
import type { MouseEvent as ReactMouseEvent } from 'react'
import { LocateFixed, Minus, Plus, Scan } from 'lucide-react'
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape'
import type { Architecture, Component, DependencyGroup, State } from '../types'
import {
  componentMatchesFilters,
  dependencyGroupLabel,
  dependencyGroupVisible,
  graphLayoutProfile,
  shortestDeclaredDependencyPath,
} from '../lib/graph-utils'

const ACCESSIBLE_PAGE_SIZE = 100
const MINI_WIDTH = 168
const MINI_HEIGHT = 106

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
  pathTarget?: string | null
  clusterByKind?: boolean
}

interface MiniMapNode { id: string; x: number; y: number; color: string }
interface MiniMapViewport { x: number; y: number; width: number; height: number }

const stateColor: Record<State, string> = {
  HEALTHY: '#2dd4bf',
  DEGRADED: '#fbbf24',
  UNAVAILABLE: '#fb7185',
}

const graphStyle = [
  {
    selector: 'node[nodeType = "cluster"]',
    style: {
      'background-color': '#1a2a3e',
      'background-opacity': 0.38,
      'border-color': '#3b506b',
      'border-width': 1,
      'border-style': 'dashed',
      'shape': 'round-rectangle',
      'label': 'data(label)',
      'color': '#a7bad1',
      'font-size': 10,
      'font-weight': 700,
      'text-valign': 'top',
      'text-halign': 'left',
      'text-margin-x': 10,
      'text-margin-y': 8,
      'padding': 24,
      'compound-sizing-wrt-labels': 'include',
      'overlay-opacity': 0,
    },
  },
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
      'color': '#a7b5ca',
      'text-background-color': '#101827',
      'text-background-opacity': 0.9,
      'text-background-padding': 2,
    },
  },
  { selector: '.filtered-out', style: { display: 'none' } },
  { selector: '.path-dimmed', style: { opacity: 0.12 } },
  {
    selector: '.path-highlight',
    style: {
      'opacity': 1,
      'line-color': '#59d7c8',
      'target-arrow-color': '#59d7c8',
      'width': 3.4,
      'border-color': '#9af0e5',
      'border-width': 3,
      'z-index': 999,
    },
  },
]

function toElements(
  architecture: Architecture,
  states?: Record<string, State>,
  clusterByKind = false,
): ElementDefinition[] {
  const componentIds = new Set(architecture.components.map((component) => component.id))
  const clusters: ElementDefinition[] = []
  const clusterIds = new Set<string>()
  const clusterIdByKind = new Map<string, string>()

  if (clusterByKind) {
    const kinds = [...new Set(architecture.components.map((component) => component.kind))].sort()
    for (const kind of kinds) {
      const count = architecture.components.filter((component) => component.kind === kind).length
      if (count < 2) continue
      let clusterId = '__impactgraph_cluster__' + encodeURIComponent(kind)
      while (componentIds.has(clusterId) || clusterIds.has(clusterId)) clusterId += '_'
      clusterIds.add(clusterId)
      clusterIdByKind.set(kind, clusterId)
      clusters.push({
        group: 'nodes',
        data: { id: clusterId, nodeType: 'cluster', label: kind + ' · ' + count, kind },
      })
    }
  }

  const components: ElementDefinition[] = architecture.components.map((component) => {
    const parent = clusterIdByKind.get(component.kind)
    return {
      group: 'nodes',
      data: {
        id: component.id,
        ...(parent ? { parent } : {}),
        nodeType: 'component',
        label: component.name || component.id,
        kind: component.kind,
        state: states?.[component.id] || component.initial_state,
        component,
      },
    }
  })
  const groups: ElementDefinition[] = architecture.dependency_groups.map((group) => ({
    group: 'nodes',
    data: {
      id: 'dependency-group:' + group.id,
      nodeType: 'dependency-group',
      label: dependencyGroupLabel(group),
      group,
    },
  }))
  const edges: ElementDefinition[] = architecture.dependency_groups.flatMap((group) => {
    const groupNode = 'dependency-group:' + group.id
    return [
      {
        group: 'edges' as const,
        data: { id: 'consumer:' + group.id, source: group.consumer, target: groupNode, edgeType: 'consumer-group' },
      },
      ...group.providers.map((provider) => ({
        group: 'edges' as const,
        data: { id: 'provider:' + group.id + ':' + provider, source: groupNode, target: provider, edgeType: 'group-provider' },
      })),
    ]
  })
  return [...clusters, ...components, ...groups, ...edges]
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
  pathTarget = '',
  clusterByKind = false,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const graphRef = useRef<Core | null>(null)
  const callbacksRef = useRef({ onSelect, onSelectGroup })
  const clusterModeRef = useRef(clusterByKind)
  const [debouncedSearch, setDebouncedSearch] = useState(search)
  const [componentPage, setComponentPage] = useState(0)
  const [groupPage, setGroupPage] = useState(0)
  const [miniMapNodes, setMiniMapNodes] = useState<MiniMapNode[]>([])
  const [miniMapViewport, setMiniMapViewport] = useState<MiniMapViewport | null>(null)
  const [pathFound, setPathFound] = useState<boolean | null>(null)
  callbacksRef.current = { onSelect, onSelectGroup }

  const declaredPath = useMemo(() => (
    selected && pathTarget ? shortestDeclaredDependencyPath(architecture, selected, pathTarget) : null
  ), [architecture, selected, pathTarget])

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedSearch(search), 120)
    return () => window.clearTimeout(timeout)
  }, [search])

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
    const next = toElements(architecture, states, clusterByKind)
    const nextIds = new Set(next.map((element) => String(element.data?.id)))
    let topologyChanged = false
    const parentModeChanged = clusterModeRef.current !== clusterByKind

    if (parentModeChanged) {
      cy.elements().remove()
      cy.add(next)
      topologyChanged = true
      clusterModeRef.current = clusterByKind
    } else {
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
            if (oldData.parent !== newData.parent) {
              existing.move({ parent: newData.parent || null })
              topologyChanged = true
            }
            for (const [key, value] of Object.entries(newData)) {
              if (key !== 'parent' && oldData[key] !== value) existing.data(key, value)
            }
          } else {
            cy.add(definition)
            topologyChanged = true
          }
        }
      })
    }

    if (topologyChanged && cy.nodes().length > 0) {
      const nodeCount = cy.nodes('[nodeType != "cluster"]').length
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
  }, [architecture, states, clusterByKind])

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
      node.toggleClass('filtered-out', !dependencyGroupVisible(group, visibleComponents))
    })
    cy.edges().forEach((edge) => {
      edge.toggleClass('filtered-out', edge.source().hasClass('filtered-out') || edge.target().hasClass('filtered-out'))
    })
    cy.nodes('[nodeType = "cluster"]').forEach((node) => {
      const visibleChildCount = node.children('[nodeType = "component"]').filter((child) => !child.hasClass('filtered-out')).length
      node.toggleClass('filtered-out', visibleChildCount === 0)
    })
  }, [debouncedSearch, kindFilter, stateFilter, architecture, states])

  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    cy.elements().removeClass('path-highlight path-dimmed')
    if (!selected || !pathTarget) {
      setPathFound(null)
      return
    }
    const path = declaredPath
    setPathFound(Boolean(path))
    if (!path) {
      cy.elements().forEach((element) => {
        if (element.id() !== selected && element.id() !== pathTarget) element.addClass('path-dimmed')
      })
      return
    }
    const pathElements = new Set([...path.nodeIds, ...path.edgeIds])
    cy.elements().forEach((element) => {
      element.addClass(pathElements.has(element.id()) ? 'path-highlight' : 'path-dimmed')
    })
  }, [declaredPath, selected, pathTarget])

  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    cy.nodes().unselect()
    if (selected) cy.getElementById(selected).select()
    if (selectedGroup) cy.getElementById('dependency-group:' + selectedGroup).select()
  }, [selected, selectedGroup])

  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    const updateMiniMap = () => {
      const visible = cy.nodes('[nodeType = "component"]').filter((node) => !node.hasClass('filtered-out'))
      if (visible.empty()) {
        setMiniMapNodes([])
        setMiniMapViewport(null)
        return
      }
      const bounds = visible.boundingBox()
      const width = Math.max(bounds.w, 1)
      const height = Math.max(bounds.h, 1)
      const pad = 7
      const scale = Math.min((MINI_WIDTH - pad * 2) / width, (MINI_HEIGHT - pad * 2) / height)
      const renderedWidth = width * scale
      const renderedHeight = height * scale
      const offsetX = (MINI_WIDTH - renderedWidth) / 2
      const offsetY = (MINI_HEIGHT - renderedHeight) / 2
      setMiniMapNodes(visible.nodes().map((node) => {
        const position = node.position()
        const state = node.data('state') as State
        return {
          id: node.id(),
          x: offsetX + (position.x - bounds.x1) * scale,
          y: offsetY + (position.y - bounds.y1) * scale,
          color: stateColor[state] || '#8190a8',
        }
      }))
      const extent = cy.extent()
      setMiniMapViewport({
        x: offsetX + (extent.x1 - bounds.x1) * scale,
        y: offsetY + (extent.y1 - bounds.y1) * scale,
        width: Math.max(2, (extent.x2 - extent.x1) * scale),
        height: Math.max(2, (extent.y2 - extent.y1) * scale),
      })
    }
    cy.on('position pan zoom layoutstop resize', updateMiniMap)
    const frame = window.requestAnimationFrame(updateMiniMap)
    return () => {
      window.cancelAnimationFrame(frame)
      cy.off('position pan zoom layoutstop resize', updateMiniMap)
    }
  }, [architecture, states, clusterByKind, debouncedSearch, kindFilter, stateFilter])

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

  const fitGraph = () => {
    const cy = graphRef.current
    if (cy) cy.fit(cy.elements().filter((element) => !element.hasClass('filtered-out')), 34)
  }

  const changeZoom = (direction: 1 | -1) => {
    const cy = graphRef.current
    if (!cy) return
    const next = Math.max(cy.minZoom(), Math.min(cy.maxZoom(), cy.zoom() * (direction > 0 ? 1.2 : 1 / 1.2)))
    cy.zoom({ level: next, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } })
  }

  const centerSelection = () => {
    const cy = graphRef.current
    if (!cy) return
    const target = selectedGroup
      ? cy.getElementById('dependency-group:' + selectedGroup)
      : selected
        ? cy.getElementById(selected)
        : cy.collection()
    if (target.length) cy.animate({ center: { eles: target }, duration: 180 })
    else fitGraph()
  }

  const moveToMiniMapPoint = (event: ReactMouseEvent<SVGSVGElement>) => {
    const cy = graphRef.current
    if (!cy || miniMapNodes.length === 0) return
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    const x = (event.clientX - rect.left) / rect.width * MINI_WIDTH
    const y = (event.clientY - rect.top) / rect.height * MINI_HEIGHT
    const nearest = miniMapNodes.reduce((best, point) => {
      const distance = (point.x - x) ** 2 + (point.y - y) ** 2
      return distance < best.distance ? { point, distance } : best
    }, { point: miniMapNodes[0], distance: Number.POSITIVE_INFINITY }).point
    const node = cy.getElementById(nearest.id)
    if (node.length) cy.animate({ center: { eles: node }, duration: 180 })
  }

  return (
    <>
      <div className="graph-canvas-shell">
        <div className="graph-canvas" ref={containerRef} role="img" aria-label="Interactive architecture graph. Use the accessible lists below to select components and dependency groups." />
        <div className="graph-canvas-controls" aria-label="Graph navigation controls">
          <button type="button" onClick={fitGraph} title="Fit graph" aria-label="Fit graph"><Scan size={14} /></button>
          <button type="button" onClick={() => changeZoom(1)} title="Zoom in" aria-label="Zoom in"><Plus size={14} /></button>
          <button type="button" onClick={() => changeZoom(-1)} title="Zoom out" aria-label="Zoom out"><Minus size={14} /></button>
          <button type="button" onClick={centerSelection} title="Center selected component or group" aria-label="Center selection"><LocateFixed size={14} /></button>
        </div>
        <div className="graph-minimap-wrap">
          <div className="graph-minimap-title"><span>MINIMAP</span><small>{miniMapNodes.length} nodes</small></div>
          <svg
            className="graph-minimap"
            viewBox={'0 0 ' + MINI_WIDTH + ' ' + MINI_HEIGHT}
            role="img"
            aria-label="Graph minimap. Click to center the nearest component."
            onClick={moveToMiniMapPoint}
          >
            <rect x="0" y="0" width={MINI_WIDTH} height={MINI_HEIGHT} rx="6" className="minimap-background" />
            {miniMapNodes.map((node) => <circle key={node.id} cx={node.x} cy={node.y} r="2.1" fill={node.color} />)}
            {miniMapViewport && <rect
              x={Math.max(0, Math.min(MINI_WIDTH, miniMapViewport.x))}
              y={Math.max(0, Math.min(MINI_HEIGHT, miniMapViewport.y))}
              width={Math.max(0, Math.min(MINI_WIDTH - miniMapViewport.x, miniMapViewport.width))}
              height={Math.max(0, Math.min(MINI_HEIGHT - miniMapViewport.y, miniMapViewport.height))}
              className="minimap-viewport"
            />}
          </svg>
        </div>
      </div>
      {pathTarget && selected && <div className={'graph-path-status ' + (pathFound ? 'is-found' : 'is-missing')}>
        {pathFound ? 'Shortest declared path: ' + (declaredPath?.componentIds.join(' → ') || '') : 'No declared dependency path from ' + selected + ' to ' + pathTarget + '.'}
      </div>}
      <details className="graph-accessibility">
        <summary>Accessible graph navigator ({keyboardItems.length} components, {groupItems.length} dependency groups)</summary>
        <div className="graph-accessibility-grid">
          <div>
            <h4>Components</h4>
            <div className="graph-accessibility-pagination">
              <span>{keyboardItems.length === 0 ? '0 items' : (componentPage * ACCESSIBLE_PAGE_SIZE + 1) + '–' + Math.min((componentPage + 1) * ACCESSIBLE_PAGE_SIZE, keyboardItems.length) + ' of ' + keyboardItems.length}</span>
              <button type="button" onClick={() => setComponentPage((page) => Math.max(0, page - 1))} disabled={componentPage === 0} aria-label="Previous component page">Previous</button>
              <button type="button" onClick={() => setComponentPage((page) => Math.min(componentPageCount - 1, page + 1))} disabled={componentPage >= componentPageCount - 1} aria-label="Next component page">Next</button>
            </div>
            {visibleKeyboardItems.map((component) => (
              <button type="button" key={component.id} onClick={() => onSelect?.(component)} aria-pressed={selected === component.id}>
                <span className={'legend-dot ' + ((states?.[component.id] || component.initial_state).toLowerCase())} />
                {component.name || component.id} <small>{component.kind}</small>
              </button>
            ))}
          </div>
          <div>
            <h4>Dependency groups</h4>
            <div className="graph-accessibility-pagination">
              <span>{groupItems.length === 0 ? '0 items' : (groupPage * ACCESSIBLE_PAGE_SIZE + 1) + '–' + Math.min((groupPage + 1) * ACCESSIBLE_PAGE_SIZE, groupItems.length) + ' of ' + groupItems.length}</span>
              <button type="button" onClick={() => setGroupPage((page) => Math.max(0, page - 1))} disabled={groupPage === 0} aria-label="Previous dependency group page">Previous</button>
              <button type="button" onClick={() => setGroupPage((page) => Math.min(groupPageCount - 1, page + 1))} disabled={groupPage >= groupPageCount - 1} aria-label="Next dependency group page">Next</button>
            </div>
            {visibleGroupItems.map((group) => (
              <button type="button" key={group.id} onClick={() => onSelectGroup?.(group)} aria-pressed={selectedGroup === group.id}>
                {group.id} <small>{group.mode === 'quorum' ? 'quorum ' + group.min_available + '/' + group.providers.length : group.mode}</small>
              </button>
            ))}
          </div>
        </div>
      </details>
    </>
  )
}
