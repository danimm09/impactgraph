import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowUpRight, Boxes, CheckCircle2,
  ChevronRight, CircleDot, Clock3, FileWarning, GitBranch, GitCompare, Layers3, Network,
  Play, RefreshCw, Shield, ShieldCheck, Siren, TerminalSquare, XCircle,
} from 'lucide-react'
import { StatePill } from './components/StatePill'
import { TimelineLab } from './components/TimelineLab'
import { FailureDomainEditor } from './components/FailureDomainEditor'
import { api } from './lib/api'
import type { Analysis, Architecture, ArchitectureDiff, Component, DependencyGroup, Finding, SimulationResult } from './types'

function componentFailureDomainLabels(architecture: Architecture, component: Component): string {
  const hierarchy = new Map((architecture.failure_domains || []).map((domain) => [domain.id, domain]))
  const labels = new Set([...(component.failure_domains || []), ...(component.failure_domain ? [component.failure_domain] : [])])
  for (const membership of [...labels]) {
    let current = hierarchy.get(membership)
    while (current?.parent_id) {
      labels.add(current.parent_id)
      current = hierarchy.get(current.parent_id)
    }
  }
  return [...labels].sort().map((id) => {
    const domain = hierarchy.get(id)
    return domain ? `${id} (${domain.kind})` : id
  }).join(' · ') || 'Not specified'
}

const navItems = [
  { id: 'overview', label: 'Overview', icon: Boxes },
  { id: 'architecture', label: 'Architecture', icon: Network },
  { id: 'domains', label: 'Failure domains', icon: Shield },
  { id: 'simulation', label: 'Simulation lab', icon: Activity },
  { id: 'timeline', label: 'Timeline lab', icon: Clock3 },
  { id: 'cutsets', label: 'Minimal cut sets', icon: Layers3 },
  { id: 'findings', label: 'Resilience findings', icon: ShieldCheck },
  { id: 'diff', label: 'Architecture diff', icon: GitCompare },
] as const

type Page = typeof navItems[number]['id']

const GraphView = lazy(() => import('./components/GraphView').then(({ GraphView }) => ({ default: GraphView })))

function App() {
  const [page, setPage] = useState<Page>('overview')
  const [architecture, setArchitecture] = useState<Architecture | null>(null)
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [apiOnline, setApiOnline] = useState(false)
  const [apiVersion, setApiVersion] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<Component | null>(null)
  const [selectedGroup, setSelectedGroup] = useState<DependencyGroup | null>(null)
  const [target, setTarget] = useState('')
  const [targetType, setTargetType] = useState<'component' | 'failure_domain'>('component')
  const [faultState, setFaultState] = useState<'DEGRADED' | 'UNAVAILABLE'>('UNAVAILABLE')
  const [reason, setReason] = useState('Manual simulation from the workbench.')
  const [result, setResult] = useState<SimulationResult | null>(null)
  const [running, setRunning] = useState(false)
  const [baselineJson, setBaselineJson] = useState('')
  const [diffResult, setDiffResult] = useState<ArchitectureDiff | null>(null)
  const [diffRunning, setDiffRunning] = useState(false)
  const [graphSearch, setGraphSearch] = useState('')
  const [graphKindFilter, setGraphKindFilter] = useState('all')
  const [graphStateFilter, setGraphStateFilter] = useState('all')
  const [graphPathTarget, setGraphPathTarget] = useState('')
  const [graphClusterByKind, setGraphClusterByKind] = useState(false)
  const [additionalFaultsJson, setAdditionalFaultsJson] = useState('[]')
  const [cutSetReport, setCutSetReport] = useState<Awaited<ReturnType<typeof api.cutSets>> | null>(null)
  const [cutSetsRunning, setCutSetsRunning] = useState(false)
  const [cutSetOrder, setCutSetOrder] = useState(3)
  const [cutSetBudget, setCutSetBudget] = useState(2000)
  const [cutSetCombinationBudget, setCutSetCombinationBudget] = useState(20_000)
  const refreshController = useRef<AbortController | null>(null)
  const refreshSequence = useRef(0)

  const refresh = async () => {
    refreshController.current?.abort()
    const controller = new AbortController()
    refreshController.current = controller
    const sequence = ++refreshSequence.current
    setLoading(true)
    setError(null)
    try {
      const [health, model, report] = await Promise.all([
        api.health(controller.signal),
        api.architecture(controller.signal),
        api.analysis(controller.signal),
      ])
      if (sequence !== refreshSequence.current) return
      setApiOnline(health.status === 'ok')
      setApiVersion(health.version)
      setArchitecture(model)
      setAnalysis(report)
      setBaselineJson((current) => current || JSON.stringify(model, null, 2))
      setTarget((current) => current || model.components.find((item) => item.criticality === 'critical')?.id || model.components[0]?.id || '')
    } catch (err) {
      if (controller.signal.aborted || sequence !== refreshSequence.current) return
      setApiOnline(false)
      setApiVersion('')
      setError(err instanceof Error ? err.message : 'Could not connect to the local API.')
    } finally {
      if (sequence === refreshSequence.current) setLoading(false)
    }
  }

  useEffect(() => {
    void refresh()
    return () => {
      refreshSequence.current += 1
      refreshController.current?.abort()
    }
  }, [])

  const domains = useMemo(() => [...new Set([
    ...(architecture?.failure_domains?.map((item) => item.id) || []),
    ...(architecture?.components.flatMap((item) => [...(item.failure_domains || []), ...(item.failure_domain ? [item.failure_domain] : [])]) || []),
  ])].sort(), [architecture])
  const targetOptions = useMemo(() => targetType === 'component'
    ? architecture?.components.map((item) => ({ value: item.id, label: `${item.name || item.id} · ${item.kind}` })) || []
    : domains.map((domain) => ({ value: domain, label: domain })), [targetType, architecture, domains])

  useEffect(() => {
    if (!targetOptions.some((option) => option.value === target)) {
      setTarget(targetOptions[0]?.value || '')
    }
  }, [targetOptions, target])

  const runDiff = async () => {
    if (!architecture) return
    setDiffRunning(true)
    setError(null)
    try {
      const baseline = JSON.parse(baselineJson) as Architecture
      setDiffResult(await api.diff(baseline, architecture))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Architecture comparison failed. Check that the baseline is valid JSON.')
    } finally { setDiffRunning(false) }
  }

  const runCutSets = async () => {
    setCutSetsRunning(true)
    setError(null)
    try {
      const report = await api.cutSets(cutSetOrder, cutSetBudget, cutSetCombinationBudget)
      setCutSetReport(report)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Minimal cut-set analysis failed.')
    } finally { setCutSetsRunning(false) }
  }

  const runSimulation = async () => {
    if (!target) return
    setRunning(true)
    setError(null)
    try {
      const extraFaults = JSON.parse(additionalFaultsJson) as Array<{ target: string; target_type?: 'component' | 'failure_domain'; state?: 'DEGRADED' | 'UNAVAILABLE'; reason?: string }>
      if (!Array.isArray(extraFaults)) throw new Error('Additional faults must be a JSON array.')
      const simulation = await api.simulate({
        version: 1,
        scenario: { id: `workbench-${Date.now()}`, name: `Manual fault scenario: ${target}` },
        faults: [{ target, target_type: targetType, state: faultState, reason }, ...extraFaults],
      })
      setResult(simulation)
      setPage('simulation')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Simulation failed.')
    } finally { setRunning(false) }
  }

  if (loading) return <div className="boot-screen"><div className="brand-mark"><Network size={24} /></div><div className="boot-title">ImpactGraph</div><div className="muted">Connecting to local engine…</div></div>

  if (!architecture || !analysis) {
    return <div className="connection-screen">
      <div className="brand-lockup"><div className="brand-mark"><Network size={23} /></div><div><strong>ImpactGraph</strong><small>RESILIENCE ENGINE</small></div></div>
      <div className="connection-card">
        <div className="connection-icon"><TerminalSquare size={24} /></div>
        <h1>Connect your local engine</h1>
        <p>The web workbench talks to the ImpactGraph API running on your machine. Start it with an architecture model, then refresh this page.</p>
        <pre>impactgraph serve --model examples/ecommerce/impactgraph.yaml</pre>
        {error && <div className="error-banner"><AlertTriangle size={16} />{error}</div>}
        <button className="primary-button" onClick={() => void refresh()}><RefreshCw size={16} /> Retry connection</button>
        <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">Open local API docs <ArrowUpRight size={13} /></a>
      </div>
      <span className="connection-footnote">Local-first · No cloud account · No production access</span>
    </div>
  }

  const systemName = architecture.system.name || architecture.system.id || 'Architecture model'
  const findings = analysis.findings

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand-lockup"><div className="brand-mark"><Network size={22} /></div><div><strong>ImpactGraph</strong><small>RESILIENCE ENGINE</small></div></div>
      <div className="workspace-label">WORKSPACE</div>
      <div className="system-select"><div className="system-avatar">{systemName.slice(0, 1).toUpperCase()}</div><div className="system-name"><strong>{systemName}</strong><span>Architecture model</span></div><ChevronRight size={15} /></div>
      <div className="nav-label">ANALYZE</div>
      <nav className="side-nav">
        {navItems.map((item) => {
          const Icon = item.icon
          return <button key={item.id} className={page === item.id ? 'nav-item active' : 'nav-item'} onClick={() => setPage(item.id)}><Icon size={17} /><span>{item.label}</span>{item.id === 'findings' && findings.length > 0 && <em>{findings.length}</em>}</button>
        })}
      </nav>
      <div className="sidebar-bottom">
        <div className="engine-status"><span className="status-dot" /><div><strong>Local engine online</strong><small>API · 127.0.0.1:8000</small></div></div>
        <div className="version-label">IMPACTGRAPH {apiVersion ? `v${apiVersion}` : 'VERSION UNKNOWN'} · PRE-RELEASE</div>
      </div>
    </aside>

    <main className="main-area">
      <header className="topbar">
        <div className="breadcrumbs"><span>Workspace</span><ChevronRight size={14} /><strong>{navItems.find((item) => item.id === page)?.label}</strong></div>
        <div className="top-actions"><span className="connected-label"><span className={apiOnline ? 'status-dot' : 'status-dot offline'} /> {apiOnline ? 'Engine connected' : 'Engine offline'}</span><button className="icon-button" aria-label="Refresh data" onClick={() => void refresh()}><RefreshCw size={16} /></button><div className="avatar">IG</div></div>
      </header>

      {error && <div className="global-error"><AlertTriangle size={15} />{error}<button onClick={() => setError(null)}><XCircle size={15} /></button></div>}

      {page === 'overview' && <section className="page-content">
        <div className="page-heading"><div><div className="eyebrow">SYSTEM OVERVIEW</div><h1>{systemName}</h1><p>Architecture health, modeled dependencies, and resilience signals.</p></div><button className="secondary-button" onClick={() => setPage('architecture')}><Network size={15} /> Explore architecture</button></div>
        <div className="metric-grid">
          <Metric icon={<Boxes size={17} />} label="Components" value={analysis.summary.components} detail={`${Object.keys(analysis.component_counts_by_kind).length} component types`} />
          <Metric icon={<GitBranch size={17} />} label="Dependency groups" value={analysis.summary.dependency_groups} detail="Declared relationships" />
          <Metric icon={<ShieldCheck size={17} />} label="Critical capabilities" value={analysis.summary.critical_capabilities} detail="Business outcomes" />
          <Metric icon={<Siren size={17} />} label="Single points of failure" value={analysis.summary.single_points_of_failure} detail={analysis.analysis_complete ? `${analysis.summary.single_component_faults_analyzed} component faults checked` : `Analysis incomplete · limit ${analysis.analysis_limit.max_scenarios}`} tone={!analysis.analysis_complete || analysis.summary.single_points_of_failure ? 'warning' : 'good'} />
        </div>
        <div className="overview-grid">
          <div className="panel graph-panel"><div className="panel-heading"><div><h2>Architecture topology</h2><p>Dependency relationships across modeled components</p></div><button className="text-button" onClick={() => setPage('architecture')}>Open explorer <ArrowUpRight size={14} /></button></div><Suspense fallback={<div className="graph-loading" role="status" aria-live="polite">Loading interactive graph…</div>}><GraphView architecture={architecture} onSelect={(component) => { setSelected(component); setSelectedGroup(null); setPage('architecture') }} onSelectGroup={(group) => { setSelected(null); setSelectedGroup(group); setPage('architecture') }} /></Suspense><div className="legend"><span><i className="legend-dot healthy" /> Healthy baseline</span><span><i className="legend-line" /> Dependency</span></div></div>
          <div className="panel findings-panel"><div className="panel-heading"><div><h2>Resilience findings</h2><p>Signals from static model analysis</p></div><button className="text-button" onClick={() => setPage('findings')}>View all <ArrowUpRight size={14} /></button></div>
            {findings.length === 0 ? <EmptyState title="No findings" text="No issues were produced by the configured checks." /> : <div className="finding-list">{findings.slice(0, 4).map((finding) => <FindingRow key={finding.id} finding={finding} />)}</div>}
          </div>
        </div>
        <div className="notice-strip"><ShieldCheck size={17} /><div><strong>{analysis.analysis_complete ? 'Model-based analysis complete' : 'Model-based analysis is incomplete'}</strong><span>{analysis.analysis_complete ? 'Results describe the YAML architecture you supplied. ImpactGraph does not observe production or infer failure probabilities.' : `The analysis requires ${analysis.analysis_limit.estimated_scenarios} scenarios but is limited to ${analysis.analysis_limit.max_scenarios}. Raise --max-scenarios after reviewing the expected runtime.`}</span></div></div>
      </section>}

      {page === 'architecture' && <section className="page-content full-height-page">
        <div className="page-heading"><div><div className="eyebrow">MODEL EXPLORER</div><h1>Architecture explorer</h1><p>Inspect components and follow declared dependency edges.</p></div><div className="heading-meta"><span className="small-chip"><CircleDot size={13} /> {architecture.components.length} nodes</span><span className="small-chip"><GitBranch size={13} /> {architecture.dependency_groups.length} groups</span></div></div>
        <div className="explorer-layout"><div className="panel explorer-graph"><div className="panel-heading"><div><h2>System topology</h2><p>Arrows point from consumer to provider</p></div><span className="live-indicator">MODEL VIEW</span></div>
            <div className="graph-filters"><input aria-label="Search components" placeholder="Search components…" value={graphSearch} onChange={(event) => setGraphSearch(event.target.value)} /><select aria-label="Filter component kind" value={graphKindFilter} onChange={(event) => setGraphKindFilter(event.target.value)}><option value="all">All component types</option>{[...new Set(architecture.components.map((item) => item.kind))].sort().map((kind) => <option key={kind} value={kind}>{kind}</option>)}</select><select aria-label="Filter component state" value={graphStateFilter} onChange={(event) => setGraphStateFilter(event.target.value)}><option value="all">All states</option><option value="HEALTHY">Healthy</option><option value="DEGRADED">Degraded</option><option value="UNAVAILABLE">Unavailable</option></select><select aria-label="Declared path destination" value={graphPathTarget} onChange={(event) => setGraphPathTarget(event.target.value)}><option value="">No path highlight</option>{architecture.components.filter((component) => component.id !== selected?.id).map((component) => <option value={component.id} key={component.id}>Path to: {component.name || component.id}</option>)}</select><label className="graph-cluster-toggle"><input type="checkbox" checked={graphClusterByKind} onChange={(event) => setGraphClusterByKind(event.target.checked)} /> Group by kind</label></div>
            <Suspense fallback={<div className="graph-loading" role="status" aria-live="polite">Loading interactive graph…</div>}><GraphView architecture={architecture} selected={selected?.id} selectedGroup={selectedGroup?.id} onSelect={(component) => { setSelected(component); setSelectedGroup(null) }} onSelectGroup={(group) => { setSelectedGroup(group); setSelected(null) }} search={graphSearch} kindFilter={graphKindFilter} stateFilter={graphStateFilter} pathTarget={graphPathTarget} clusterByKind={graphClusterByKind} /></Suspense><div className="legend"><span><i className="legend-dot healthy" /> Healthy</span><span><i className="legend-dot degraded" /> Degraded</span><span><i className="legend-dot unavailable" /> Unavailable</span></div></div>
          <div className="panel inspector-panel"><div className="panel-heading"><div><h2>Component inspector</h2><p>{selected ? selected.id : 'Select a node in the graph'}</p></div></div>
            {selected ? <><div className="inspector-title"><div className="component-icon"><Layers3 size={19} /></div><div><h3>{selected.name || selected.id}</h3><span>{selected.kind} · {selected.criticality} criticality</span></div></div><div className="detail-table"><Detail label="Component ID" value={selected.id} /><Detail label="Kind" value={selected.kind} /><Detail label="Criticality" value={selected.criticality} /><Detail label="Failure domains (including ancestors)" value={componentFailureDomainLabels(architecture, selected)} /><Detail label="Baseline state" value={selected.initial_state} /></div>{selected.description && <div className="component-description">{selected.description}</div>}<div className="inspector-section"><h4>Depends on</h4>{architecture.dependency_groups.filter((group) => group.consumer === selected.id).length === 0 ? <span className="muted">No provider groups declared.</span> : architecture.dependency_groups.filter((group) => group.consumer === selected.id).map((group) => <div className="dependency-card" key={group.id}><div><strong>{group.id}</strong><small>{group.mode === 'quorum' ? `QUORUM · ${group.min_available} of ${group.providers.length}` : group.mode.toUpperCase()} · {group.on_below_threshold} · {group.provenance || 'declared'}</small>{group.evidence && <small title={group.evidence}>Evidence: {group.evidence}</small>}</div><div className="provider-tags">{group.providers.map((provider) => <span key={provider}>{provider}</span>)}</div></div>)}</div><div className="inspector-section"><h4>Used by</h4>{architecture.dependency_groups.filter((group) => group.providers.includes(selected.id)).length === 0 ? <span className="muted">No modeled consumers.</span> : <div className="provider-tags">{[...new Set(architecture.dependency_groups.filter((group) => group.providers.includes(selected.id)).map((group) => group.consumer))].sort().map((consumer) => <span key={consumer}>{consumer}</span>)}</div>}</div><button className="secondary-button wide" onClick={() => { setTarget(selected.id); setTargetType('component'); setPage('simulation') }}>Simulate failure <Play size={14} /></button></> : selectedGroup ? <><div className="inspector-title"><div className="component-icon"><GitBranch size={19} /></div><div><h3>{selectedGroup.id}</h3><span>Dependency group semantics</span></div></div><div className="detail-table"><Detail label="Consumer" value={selectedGroup.consumer} /><Detail label="Mode" value={selectedGroup.mode.toUpperCase()} /><Detail label="Failure policy" value={selectedGroup.on_below_threshold || 'fail_closed'} /><Detail label="Provenance" value={selectedGroup.provenance || 'declared'} />{selectedGroup.mode === 'quorum' && <Detail label="Minimum available" value={`${selectedGroup.min_available} of ${selectedGroup.providers.length}`} />}</div>{selectedGroup.description && <div className="component-description">{selectedGroup.description}</div>}<div className="inspector-section"><h4>Providers</h4><div className="provider-tags">{selectedGroup.providers.map((provider) => <span key={provider}>{provider}</span>)}</div></div>{selectedGroup.evidence && <div className="component-description"><strong>Evidence:</strong> {selectedGroup.evidence}</div>}<div className="notice-strip"><ShieldCheck size={16} /><div><strong>How this group is evaluated</strong><span>{selectedGroup.mode === 'all' ? 'Every provider must remain available.' : selectedGroup.mode === 'any' ? 'At least one provider must remain available.' : selectedGroup.mode === 'quorum' ? `At least ${selectedGroup.min_available} providers must remain available.` : 'Provider health is advisory and does not block the consumer.'} Below-threshold behavior: {selectedGroup.on_below_threshold || 'fail_closed'}.</span></div></div></> : <EmptyState title="Nothing selected" text="Choose a component or dependency-group node in the graph to inspect its semantics." />}
          </div></div>
      </section>}

      {page === 'simulation' && <section className="page-content">
        <div className="page-heading"><div><div className="eyebrow">FAULT INJECTION</div><h1>Simulation lab</h1><p>Inject a modeled fault and inspect deterministic state propagation.</p></div><span className="small-chip"><Activity size={13} /> STATIC SIMULATION</span></div>
        <div className="simulation-layout">
          <div className="panel simulation-form"><div className="panel-heading"><div><h2>Configure scenario</h2><p>Choose the target and failure state.</p></div></div>
            <label>Target type<select value={targetType} onChange={(event) => { setTargetType(event.target.value as 'component' | 'failure_domain'); setTarget('') }}><option value="component">Component</option><option value="failure_domain">Failure domain</option></select></label>
            <label>Target<select value={target} onChange={(event) => setTarget(event.target.value)}>{targetOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
            <label>Injected state<select value={faultState} onChange={(event) => setFaultState(event.target.value as 'DEGRADED' | 'UNAVAILABLE')}><option value="UNAVAILABLE">UNAVAILABLE</option><option value="DEGRADED">DEGRADED</option></select></label>
            <label>Reason<textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={3} /></label>
            <label>Additional faults (JSON array)<textarea value={additionalFaultsJson} onChange={(event) => setAdditionalFaultsJson(event.target.value)} rows={4} spellCheck={false} /></label>
            <div className="form-hint">Add multiple simultaneous faults using entries such as <code>{"[{\"target\":\"redis-cache\",\"state\":\"UNAVAILABLE\"}]"}</code>.</div>
            <div className="form-hint"><AlertTriangle size={15} /><span>This is an offline model simulation. It will not connect to or alter real services.</span></div>
            <button className="primary-button wide" disabled={!target || targetOptions.length === 0 || running} onClick={() => void runSimulation()}>{running ? <RefreshCw className="spin" size={16} /> : <Play size={16} />}{running ? 'Running simulation…' : 'Run simulation'}</button>
          </div>
          <div className="panel result-panel"><div className="panel-heading"><div><h2>Simulation result</h2><p>{result ? result.scenario.name : 'Results will appear after a run.'}</p></div>{result && <span className="small-chip">{result.summary.iterations} passes</span>}</div>
            {!result ? <div className="empty-result"><div className="empty-icon"><Activity size={23} /></div><h3>Ready to simulate</h3><p>Configure a component or failure-domain fault, then run the scenario to see the blast radius and propagation trace.</p></div> : <><div className="result-metrics"><div><span>Impacted</span><strong>{result.summary.affected_count}</strong></div><div><span>Degraded</span><strong className="warning-text">{result.summary.degraded_count}</strong></div><div><span>Unavailable</span><strong className="danger-text">{result.summary.unavailable_count}</strong></div></div><div className="result-graph"><Suspense fallback={<div className="graph-loading" role="status" aria-live="polite">Loading interactive graph…</div>}><GraphView architecture={architecture} states={result.states} /></Suspense></div><div className="result-section"><h3>Component states</h3><div className="state-table">{Object.entries(result.states).sort(([a], [b]) => a.localeCompare(b)).map(([id, state]) => <div className="state-row" key={id}><span>{id}</span><StatePill state={state} /></div>)}</div></div><div className="result-section"><h3>Propagation trace</h3>{result.trace.length === 0 ? <p className="muted">No state transitions were required.</p> : <div className="trace-list">{result.trace.map((event, index) => <div className="trace-item" key={`${event.component}-${index}`}><div className="trace-index">{index + 1}</div><div className="trace-content"><strong>{event.component}</strong><div><StatePill state={event.previous_state} /><ArrowDownRight size={13} /><StatePill state={event.new_state} /></div><p>{event.explanation}</p>{event.dependency_group && <small>Dependency group: {event.dependency_group}</small>}{event.root_fault_ids.length > 0 && <small>Root cause: {event.root_fault_ids.join(', ')}</small>}{event.cause_event_ids.length > 0 && <small>Caused by: {event.cause_event_ids.join(', ')}</small>}</div></div>)}</div>}</div><div className="result-footnote">Scenario assumptions are supplied by the model. No real infrastructure was contacted.</div></>}
          </div>
        </div>
      </section>}

      {page === 'domains' && <section className="page-content">
        <div className="page-heading"><div><div className="eyebrow">FAULT BOUNDARY MODELING</div><h1>Failure domains</h1><p>Build hierarchical fault boundaries, assign components, and validate outage consequences against a local draft.</p></div><span className="small-chip"><Shield size={13} /> DRAFT WORKSPACE</span></div>
        <FailureDomainEditor architecture={architecture} />
      </section>}

      {page === 'timeline' && <section className="page-content">
        <div className="page-heading"><div><div className="eyebrow">DISCRETE EVENT SIMULATION</div><h1>Timeline lab</h1><p>Schedule modeled failures and recoveries, preserve scenarios locally, and compare the time spent in each state.</p></div><span className="small-chip"><Clock3 size={13} /> DETERMINISTIC · LOCAL</span></div>
        <TimelineLab architecture={architecture} />
      </section>}

      {page === 'cutsets' && <section className="page-content">
        <div className="page-heading"><div><div className="eyebrow">COMBINED FAILURE ANALYSIS</div><h1>Minimal component cut sets</h1><p>Find the smallest combinations of modeled component outages that make a critical capability unavailable.</p></div><span className="small-chip"><Layers3 size={13} /> DETERMINISTIC ENUMERATION</span></div>
        <div className="panel cutset-controls">
          <div className="panel-heading"><div><h2>Analysis budget</h2><p>Higher orders grow combinatorially. Both simulation and candidate enumeration have independent hard limits.</p></div></div>
          <div className="cutset-control-grid">
            <label>Maximum cut-set order<select value={cutSetOrder} onChange={(event) => setCutSetOrder(Number(event.target.value))}><option value={1}>1 component</option><option value={2}>Up to 2 components</option><option value={3}>Up to 3 components</option><option value={4}>Up to 4 components</option></select></label>
            <label>Simulation budget<select value={cutSetBudget} onChange={(event) => setCutSetBudget(Number(event.target.value))}><option value={250}>250 scenarios</option><option value={1000}>1,000 scenarios</option><option value={2000}>2,000 scenarios</option><option value={5000}>5,000 scenarios</option></select></label>
            <label>Combination budget<select value={cutSetCombinationBudget} onChange={(event) => setCutSetCombinationBudget(Number(event.target.value))}><option value={5000}>5,000 combinations</option><option value={20000}>20,000 combinations</option><option value={50000}>50,000 combinations</option></select></label>
            <button className="primary-button" disabled={cutSetsRunning} onClick={() => void runCutSets()}>{cutSetsRunning ? <RefreshCw className="spin" size={15} /> : <Play size={15} />}{cutSetsRunning ? 'Enumerating…' : 'Find minimal cut sets'}</button>
          </div>
        </div>
        {!cutSetReport ? <div className="panel empty-result"><div className="empty-icon"><Layers3 size={22} /></div><h3>No cut-set analysis yet</h3><p>This analysis runs bounded multi-component simulations. It does not infer failure probabilities or real-world availability.</p></div> : <>
          <div className="notice-strip"><ShieldCheck size={17} /><div><strong>{!cutSetReport.supported ? 'Enumeration unsupported for this model' : cutSetReport.complete ? 'Enumeration complete within configured scope' : 'Enumeration incomplete — budget exhausted'}</strong><span>{cutSetReport.reason || `${cutSetReport.scenarios_evaluated} simulations and ${cutSetReport.combinations_considered} candidate combinations evaluated. Sets are inclusion-minimal under the declared model.`}</span></div></div>
          <div className="metric-grid"><Metric icon={<Boxes size={17} />} label="Minimal cut sets" value={cutSetReport.cut_sets.length} detail="Across critical capabilities" /><Metric icon={<Siren size={17} />} label="Critical capabilities" value={cutSetReport.critical_capabilities.length} detail="Declared in model" /><Metric icon={<Activity size={17} />} label="Scenarios evaluated" value={cutSetReport.scenarios_evaluated} detail={`Budget ${cutSetReport.max_scenarios}`} /><Metric icon={<GitBranch size={17} />} label="Combinations searched" value={cutSetReport.combinations_considered} detail={`Budget ${cutSetReport.max_combinations}`} /><Metric icon={<Layers3 size={17} />} label="Candidate components" value={cutSetReport.candidate_components || 0} detail={`Maximum order ${cutSetReport.max_order}`} /></div>
          <div className="panel all-findings"><div className="panel-heading"><div><h2>Minimal cut sets</h2><p>Each row is a smallest component set that removes the capability under the current model.</p></div></div>{cutSetReport.cut_sets.length ? <div className="cutset-results">{cutSetReport.cut_sets.map((item) => <div className="cutset-card" key={`${item.capability}:${item.components.join('|')}`}><div><strong>{item.capability}</strong><span className="severity-label critical">ORDER {item.order}</span></div><div className="provider-tags">{item.components.map((component) => <code key={component}>{component}</code>)}</div></div>)}</div> : <EmptyState title="No cut sets found" text="No tested component-failure combination made an evaluable critical capability unavailable within the configured order and scenario budget." />}{(cutSetReport.baseline_unavailable_capabilities || []).length > 0 && <div className="notice-strip"><AlertTriangle size={16} /><div><strong>Baseline already unavailable</strong><span>These critical capabilities were excluded from additional-failure cut-set analysis: {cutSetReport.baseline_unavailable_capabilities?.join(', ')}.</span></div></div>}</div>
          <div className="panel all-findings"><div className="panel-heading"><div><h2>Failure importance signals</h2><p>Structural ranking by participation in minimal cut sets; not a probability or likelihood score.</p></div></div>{cutSetReport.failure_importance.length ? <div className="state-table">{cutSetReport.failure_importance.map((item) => <div className="state-row" key={item.component}><span><strong>{item.component}</strong><small>{item.capability_count} capabilities · {item.minimal_cut_sets} cut sets</small></span><span className="small-chip">Order ≤ {item.highest_observed_order}</span></div>)}</div> : <span className="muted">No structural importance ranking is available yet.</span>}</div>
          <div className="panel assumptions-panel"><h2>Scope and assumptions</h2>{(cutSetReport.assumptions || []).map((assumption) => <div className="assumption" key={assumption}><CheckCircle2 size={15} />{assumption}</div>)}</div>
        </>}
      </section>}

      {page === 'findings' && <section className="page-content">
        <div className="page-heading"><div><div className="eyebrow">RESILIENCE ANALYSIS</div><h1>Resilience findings</h1><p>Architecture risks and structural observations derived from the current model.</p></div><div className="small-chip"><FileWarning size={13} /> {findings.length} findings</div></div>
        <div className="finding-summary-grid"><div className="finding-summary critical"><span>Critical</span><strong>{findings.filter((item) => item.severity === 'critical').length}</strong></div><div className="finding-summary warning"><span>Warnings</span><strong>{findings.filter((item) => item.severity === 'warning').length}</strong></div><div className="finding-summary info"><span>Informational</span><strong>{findings.filter((item) => item.severity === 'info').length}</strong></div></div>
        <div className="panel all-findings"><div className="panel-heading"><div><h2>All findings</h2><p>Each finding includes a reason and suggested next step.</p></div></div>{findings.length === 0 ? <EmptyState title="No findings" text="The configured analysis did not identify any issues." /> : <div className="finding-list">{findings.map((finding) => <FindingRow key={finding.id} finding={finding} expanded />)}</div>}</div>
        <div className="panel assumptions-panel"><h2>Analysis assumptions</h2>{analysis.assumptions.map((assumption) => <div className="assumption" key={assumption}><CheckCircle2 size={15} />{assumption}</div>)}</div>
      </section>}

      {page === 'diff' && <section className="page-content">
        <div className="page-heading"><div><div className="eyebrow">ARCHITECTURE CHANGE ANALYSIS</div><h1>Architecture diff</h1><p>Compare a previous architecture model with the currently loaded model and surface resilience regressions.</p></div><span className="small-chip"><GitCompare size={13} /> MODEL COMPARISON</span></div>
        <div className="panel diff-input-panel">
          <div className="panel-heading"><div><h2>Baseline architecture JSON</h2><p>Paste a previously exported architecture JSON. The current API model is used as the proposed version.</p></div></div>
          <textarea className="diff-editor" value={baselineJson} onChange={(event) => setBaselineJson(event.target.value)} spellCheck={false} aria-label="Baseline architecture JSON" />
          <div className="diff-actions"><span className="muted">The comparison is local and model-based. No production infrastructure is contacted.</span><button className="primary-button" disabled={diffRunning || !baselineJson.trim()} onClick={() => void runDiff()}>{diffRunning ? <RefreshCw className="spin" size={15} /> : <GitCompare size={15} />}{diffRunning ? 'Comparing…' : 'Compare architectures'}</button></div>
        </div>
        {diffResult && <>
          <div className="metric-grid diff-metrics">
            <Metric icon={<Boxes size={17} />} label="Added components" value={diffResult.summary.added_components} detail="In proposed model" />
            <Metric icon={<Layers3 size={17} />} label="Removed components" value={diffResult.summary.removed_components} detail="From baseline" />
            <Metric icon={<AlertTriangle size={17} />} label="Resilience regressions" value={diffResult.summary.resilience_regressions} detail="Worse single-fault outcomes" tone={diffResult.summary.resilience_regressions ? 'warning' : 'good'} />
            <Metric icon={<ShieldCheck size={17} />} label="Resilience improvements" value={diffResult.summary.resilience_improvements} detail="Better single-fault outcomes" tone="good" />
          </div>
          <div className="panel diff-results-panel"><div className="panel-heading"><div><h2>Baseline state changes</h2><p>Critical capability states before any hypothetical failure is injected.</p></div></div>
            {diffResult.resilience.baseline_regressions.length === 0 && diffResult.resilience.baseline_improvements.length === 0 ? <EmptyState title="No baseline state changes" text="Shared critical capabilities retain the same state before failure scenarios are evaluated." /> : <div className="finding-list">{diffResult.resilience.baseline_regressions.map((item) => <div className="finding-row severity-critical" key={item.capability}><div className="finding-icon"><AlertTriangle size={17} /></div><div className="finding-body"><div className="finding-title-row"><strong>{item.capability}</strong><span className="severity-label critical">baseline regression</span></div><p>{item.before_state} → {item.after_state}</p></div></div>)}{diffResult.resilience.baseline_improvements.map((item) => <div className="finding-row" key={item.capability}><div className="finding-icon"><ShieldCheck size={17} /></div><div className="finding-body"><div className="finding-title-row"><strong>{item.capability}</strong><span className="severity-label">baseline improvement</span></div><p>{item.before_state} → {item.after_state}</p></div></div>)}</div>}
          </div>
          <div className="panel diff-results-panel"><div className="panel-heading"><div><h2>Resilience regressions</h2><p>Common single-component failures that produce worse critical capability states.</p></div></div>
            {!diffResult.resilience.simulation_comparison_supported && <div className="error-banner"><AlertTriangle size={15} />{diffResult.resilience.simulation_error || 'Simulation comparison is unavailable for cyclic models.'}</div>}
            {(diffResult.resilience.uncompared_failure_domains.added_in_after.length > 0 || diffResult.resilience.uncompared_failure_domains.removed_from_after.length > 0) && <div className="notice-strip"><AlertTriangle size={16} /><div><strong>Some failure-domain comparisons were skipped</strong><span>Outage outcomes are compared only for shared domain IDs. Added but not compared: {diffResult.resilience.uncompared_failure_domains.added_in_after.join(', ') || 'none'}. Removed but not compared: {diffResult.resilience.uncompared_failure_domains.removed_from_after.join(', ') || 'none'}.</span></div></div>}
            {diffResult.resilience.regressions.length === 0 && diffResult.resilience.failure_domain_regressions.length === 0 ? <EmptyState title="No regressions detected" text="No shared component or failure-domain outage made a shared critical capability worse in this comparison." /> : <div className="finding-list">{diffResult.resilience.regressions.map((item) => <div className="finding-row severity-critical" key={`${item.fault_target}-${item.capability}`}><div className="finding-icon"><AlertTriangle size={17} /></div><div className="finding-body"><div className="finding-title-row"><strong>{item.fault_target} → {item.capability}</strong><span className="severity-label critical">component regression</span></div><p>{item.before_state} → {item.after_state}</p></div></div>)}{diffResult.resilience.failure_domain_regressions.map((item) => <div className="finding-row severity-critical" key={`${item.failure_domain}-${item.capability}`}><div className="finding-icon"><AlertTriangle size={17} /></div><div className="finding-body"><div className="finding-title-row"><strong>{item.failure_domain} → {item.capability}</strong><span className="severity-label critical">domain regression</span></div><p>{item.before_state} → {item.after_state}</p></div></div>)}</div>}
          </div>
          <div className="panel diff-results-panel"><div className="panel-heading"><div><h2>Structural changes</h2><p>Changes in components and dependency groups.</p></div></div>
            <div className="diff-columns"><div><h3>Added components</h3>{diffResult.structural_changes.components.added.length ? diffResult.structural_changes.components.added.map((id) => <code key={id}>{id}</code>) : <span className="muted">None</span>}</div><div><h3>Removed components</h3>{diffResult.structural_changes.components.removed.length ? diffResult.structural_changes.components.removed.map((id) => <code key={id}>{id}</code>) : <span className="muted">None</span>}</div><div><h3>Failure-domain hierarchy</h3>{[...diffResult.structural_changes.failure_domains.added.map((id) => `+ ${id}`), ...diffResult.structural_changes.failure_domains.removed.map((id) => `− ${id}`), ...diffResult.structural_changes.failure_domains.changed.map((item) => `${item.id}: ${item.before.parent_id || 'root'} → ${item.after.parent_id || 'root'}`)].length ? [...diffResult.structural_changes.failure_domains.added.map((id) => `+ ${id}`), ...diffResult.structural_changes.failure_domains.removed.map((id) => `− ${id}`), ...diffResult.structural_changes.failure_domains.changed.map((item) => `${item.id}: ${item.before.parent_id || 'root'} → ${item.after.parent_id || 'root'}`)].map((label) => <code key={label}>{label}</code>) : <span className="muted">No hierarchy changes</span>}</div><div><h3>New single points of failure</h3>{diffResult.resilience.new_single_points_of_failure.length ? diffResult.resilience.new_single_points_of_failure.map((id) => <code key={id}>{id}</code>) : <span className="muted">None</span>}</div><div><h3>Resolved single points of failure</h3>{diffResult.resilience.resolved_single_points_of_failure.length ? diffResult.resilience.resolved_single_points_of_failure.map((id) => <code key={id}>{id}</code>) : <span className="muted">None</span>}</div></div>
          </div>
        </>}
      </section>}
    </main>
  </div>
}

function Metric({ icon, label, value, detail, tone }: { icon: ReactNode; label: string; value: number; detail: string; tone?: 'warning' | 'good' }) {
  return <div className="metric-card"><div className="metric-top"><span className="metric-icon">{icon}</span>{tone === 'warning' ? <span className="metric-trend warning-text"><AlertTriangle size={13} /> Review</span> : tone === 'good' ? <span className="metric-trend good-text"><CheckCircle2 size={13} /> Clear</span> : null}</div><div className="metric-value">{value}</div><div className="metric-label">{label}</div><div className="metric-detail">{detail}</div></div>
}

function FindingRow({ finding, expanded = false }: { finding: Finding; expanded?: boolean }) {
  const Icon = finding.severity === 'critical' ? XCircle : finding.severity === 'warning' ? AlertTriangle : CheckCircle2
  return <div className={`finding-row severity-${finding.severity}`}><div className="finding-icon"><Icon size={17} /></div><div className="finding-body"><div className="finding-title-row"><strong>{finding.title}</strong><span className={`severity-label ${finding.severity}`}>{finding.severity}</span></div><p>{finding.description}</p><div className="finding-tags">{finding.affected_components.map((component) => <code key={component}>{component}</code>)}</div>{expanded && <div className="recommendation"><strong>Recommendation</strong><span>{finding.recommendation}</span></div>}</div></div>
}

function Detail({ label, value }: { label: string; value: string }) {
  return <div className="detail-row"><span>{label}</span><strong>{value}</strong></div>
}

function EmptyState({ title, text }: { title: string; text: string }) {
  return <div className="empty-state"><div className="empty-icon"><ShieldCheck size={20} /></div><strong>{title}</strong><span>{text}</span></div>
}

export default App
