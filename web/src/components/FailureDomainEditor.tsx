import { useMemo, useState } from 'react'
import type { ChangeEvent } from 'react'
import { Download, FileUp, Network, Plus, RotateCcw, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import type { Analysis, Architecture, ComponentReliabilityProfile, FailureDomain, MonteCarloReport, PrometheusObservationReport, SimulationResult, State } from '../types'

const STORAGE_KEY = 'impactgraph-architecture-draft-v1'
const domainKinds: FailureDomain['kind'][] = ['provider', 'region', 'zone', 'cluster', 'host', 'storage', 'network', 'custom']
type DraftComponent = Architecture['components'][number]
type DraftGroup = Architecture['dependency_groups'][number]

function cloneArchitecture(value: Architecture): Architecture {
  return JSON.parse(JSON.stringify(value)) as Architecture
}

function isArchitecture(value: unknown): value is Architecture {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
  const candidate = value as Record<string, unknown>
  return candidate.version === 1 && Array.isArray(candidate.components) && candidate.components.length > 0
    && Array.isArray(candidate.dependency_groups)
    && (candidate.failure_domains === undefined || Array.isArray(candidate.failure_domains))
}

function readDraft(base: Architecture): Architecture {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return cloneArchitecture(base)
    const parsed: unknown = JSON.parse(raw)
    if (isArchitecture(parsed)) return parsed
  } catch {
    // Use the startup model when local storage is unavailable or malformed.
  }
  return cloneArchitecture(base)
}

function downloadArchitecture(value: Architecture): void {
  const blob = new Blob([JSON.stringify(value, null, 2) + '\n'], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = 'impactgraph-architecture-draft.json'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

function wouldCreateCycle(domains: FailureDomain[], domainId: string, parentId: string): boolean {
  let current: string | null | undefined = parentId
  const seen = new Set<string>()
  while (current) {
    if (current === domainId || seen.has(current)) return true
    seen.add(current)
    current = domains.find((domain) => domain.id === current)?.parent_id
  }
  return false
}

function memberships(component: Architecture['components'][number]): string[] {
  return [...new Set([...(component.failure_domain ? [component.failure_domain] : []), ...(component.failure_domains || [])])].sort()
}

export function FailureDomainEditor({ architecture }: { architecture: Architecture }) {
  const [draft, setDraft] = useState<Architecture>(() => readDraft(architecture))
  const [domainId, setDomainId] = useState('')
  const [domainKind, setDomainKind] = useState<FailureDomain['kind']>('custom')
  const [domainParent, setDomainParent] = useState('')
  const [domainDescription, setDomainDescription] = useState('')
  const [selectedDomainId, setSelectedDomainId] = useState(draft.failure_domains?.[0]?.id || '')
  const [selectedComponentId, setSelectedComponentId] = useState(draft.components[0]?.id || '')
  const [newComponentId, setNewComponentId] = useState('')
  const [newComponentName, setNewComponentName] = useState('')
  const [newComponentKind, setNewComponentKind] = useState('service')
  const [newComponentCriticality, setNewComponentCriticality] = useState('medium')
  const [newComponentInitialState, setNewComponentInitialState] = useState<State>('HEALTHY')
  const [selectedGroupId, setSelectedGroupId] = useState(draft.dependency_groups[0]?.id || '')
  const [newGroupId, setNewGroupId] = useState('')
  const [newGroupConsumer, setNewGroupConsumer] = useState(draft.components[0]?.id || '')
  const [newGroupProviders, setNewGroupProviders] = useState('')
  const [newGroupMode, setNewGroupMode] = useState<'all' | 'any' | 'quorum'>('all')
  const [newGroupMinimum, setNewGroupMinimum] = useState(1)
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [simulation, setSimulation] = useState<SimulationResult | null>(null)
  const [busy, setBusy] = useState<'analysis' | 'simulation' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [prometheusText, setPrometheusText] = useState('')
  const [observations, setObservations] = useState<PrometheusObservationReport | null>(null)
  const [componentLabel, setComponentLabel] = useState('impactgraph_component_id')
  const [stateMetric, setStateMetric] = useState('impactgraph_component_state')
  const [availabilityMetric, setAvailabilityMetric] = useState('up')
  const [staleAfterMs, setStaleAfterMs] = useState(300_000)
  const [mcHorizonHours, setMcHorizonHours] = useState(24)
  const [mcSampleInterval, setMcSampleInterval] = useState(5)
  const [mcTrials, setMcTrials] = useState(100)
  const [mcSeed, setMcSeed] = useState(1)
  const [mcProfileComponent, setMcProfileComponent] = useState(draft.components[0]?.id || '')
  const [mcFailureRate, setMcFailureRate] = useState(0.1)
  const [mcRepairHours, setMcRepairHours] = useState(1)
  const [mcProfiles, setMcProfiles] = useState<ComponentReliabilityProfile[]>([])
  const [mcSystemComponents, setMcSystemComponents] = useState('')
  const [mcReport, setMcReport] = useState<MonteCarloReport | null>(null)
  const [mcBusy, setMcBusy] = useState(false)

  const domains = draft.failure_domains || []
  const selectedDomain = domains.find((domain) => domain.id === selectedDomainId) || domains[0]
  const selectedComponent = draft.components.find((component) => component.id === selectedComponentId) || draft.components[0]
  const selectedGroup = draft.dependency_groups.find((group) => group.id === selectedGroupId) || draft.dependency_groups[0]
  const domainMembers = useMemo(() => {
    const result = new Map<string, string[]>()
    for (const domain of domains) result.set(domain.id, [])
    for (const component of draft.components) {
      for (const id of memberships(component)) result.get(id)?.push(component.id)
    }
    return result
  }, [draft, domains])

  const persistDraft = (next: Architecture) => {
    setDraft(next)
    setAnalysis(null)
    setSimulation(null)
    setObservations(null)
    setMcReport(null)
    setMcProfiles((current) => current.filter((profile) => next.components.some((component) => component.id === profile.component_id)))
    setError(null)
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
      setNotice('Draft saved locally in this browser. The server model remains unchanged.')
    } catch {
      setNotice('Browser storage is unavailable or full. Export the architecture JSON to keep a copy.')
    }
  }

  const updateComponent = (id: string, patch: Partial<DraftComponent>) => {
    persistDraft({
      ...draft,
      components: draft.components.map((component) => component.id === id ? { ...component, ...patch } : component),
    })
  }

  const addComponent = () => {
    const id = newComponentId.trim()
    if (!/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(id)) {
      setError('Use a valid component ID: 1–128 alphanumeric, dot, underscore, colon or hyphen characters.')
      return
    }
    if (draft.components.some((component) => component.id === id)) {
      setError('A component with that ID already exists.')
      return
    }
    const component: DraftComponent = {
      id,
      name: newComponentName.trim() || undefined,
      kind: newComponentKind as DraftComponent['kind'],
      criticality: newComponentCriticality as DraftComponent['criticality'],
      initial_state: newComponentInitialState,
      failure_domains: [],
    }
    persistDraft({ ...draft, components: [...draft.components, component] })
    setSelectedComponentId(id)
    setNewGroupConsumer(id)
    setNewComponentId('')
    setNewComponentName('')
  }

  const deleteComponent = (id: string) => {
    if (draft.components.length <= 1) {
      setError('An architecture must contain at least one component.')
      return
    }
    const referenced = draft.dependency_groups.some((group) =>
      group.consumer === id || group.providers.includes(id),
    )
    const assigned = domains.some((domain) => (domainMembers.get(domain.id) || []).includes(id))
    if (referenced || assigned) {
      setError('Remove dependency references and failure-domain memberships before deleting this component.')
      return
    }
    const next = { ...draft, components: draft.components.filter((component) => component.id !== id) }
    persistDraft(next)
    if (selectedComponentId === id) setSelectedComponentId(next.components[0]?.id || '')
  }

  const validateGroup = (group: DraftGroup) => {
    const ids = new Set(draft.components.map((component) => component.id))
    if (!/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(group.id)) throw new Error('Use a valid dependency-group ID.')
    if (!ids.has(group.consumer)) throw new Error('Select a consumer component from this architecture.')
    if (group.providers.length === 0) throw new Error('A dependency group needs at least one provider.')
    if (new Set(group.providers).size !== group.providers.length) throw new Error('Provider IDs must be unique.')
    if (group.providers.includes(group.consumer)) throw new Error('A component cannot provide its own dependency group.')
    if (group.providers.some((provider) => !ids.has(provider))) throw new Error('Every provider must exist in the architecture.')
    if (group.mode === 'quorum' && (!Number.isInteger(group.min_available) || Number(group.min_available) < 1 || Number(group.min_available) > group.providers.length)) {
      throw new Error('Quorum minimum must be between 1 and the number of providers.')
    }
  }

  const addDependencyGroup = () => {
    const providers = [...new Set(newGroupProviders.split(',').map((id) => id.trim()).filter(Boolean))]
    const group = {
      id: newGroupId.trim(),
      consumer: newGroupConsumer,
      providers,
      mode: newGroupMode,
      ...(newGroupMode === 'quorum' ? { min_available: newGroupMinimum } : {}),
    } as DraftGroup
    try {
      validateGroup(group)
      if (draft.dependency_groups.some((item) => item.id === group.id)) throw new Error('A dependency group with that ID already exists.')
      persistDraft({ ...draft, dependency_groups: [...draft.dependency_groups, group] })
      setSelectedGroupId(group.id)
      setNewGroupId('')
      setNewGroupProviders('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid dependency group.')
    }
  }

  const updateDependencyGroup = (id: string, patch: Partial<DraftGroup>) => {
    const nextGroups = draft.dependency_groups.map((group) => group.id === id ? { ...group, ...patch } : group)
    persistDraft({ ...draft, dependency_groups: nextGroups })
  }

  const deleteDependencyGroup = (id: string) => {
    const next = { ...draft, dependency_groups: draft.dependency_groups.filter((group) => group.id !== id) }
    persistDraft(next)
    if (selectedGroupId === id) setSelectedGroupId(next.dependency_groups[0]?.id || '')
  }

  const addDomain = () => {
    const id = domainId.trim()
    if (!/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(id)) {
      setError('Use 1–128 characters: letters, numbers, dot, underscore, colon or hyphen; the first character must be alphanumeric.')
      return
    }
    if (domains.some((domain) => domain.id === id)) {
      setError('A failure domain with that ID already exists.')
      return
    }
    if (domainParent && !domains.some((domain) => domain.id === domainParent)) {
      setError('Select an existing parent domain or choose no parent.')
      return
    }
    const nextDomain: FailureDomain = { id, kind: domainKind, parent_id: domainParent || null, description: domainDescription.trim() || null }
    persistDraft({ ...draft, failure_domains: [...domains, nextDomain] })
    setSelectedDomainId(id)
    setDomainId('')
    setDomainDescription('')
    setDomainParent('')
  }

  const updateDomain = (id: string, patch: Partial<FailureDomain>) => {
    if (patch.parent_id && wouldCreateCycle(domains, id, patch.parent_id)) {
      setError('That parent would create a cycle in the failure-domain hierarchy.')
      return
    }
    persistDraft({ ...draft, failure_domains: domains.map((domain) => domain.id === id ? { ...domain, ...patch } : domain) })
  }

  const deleteDomain = (id: string) => {
    const hasChildren = domains.some((domain) => domain.parent_id === id)
    const hasMembers = (domainMembers.get(id) || []).length > 0
    if (hasChildren || hasMembers) {
      setError('Reparent child domains and unassign components before deleting this domain.')
      return
    }
    persistDraft({ ...draft, failure_domains: domains.filter((domain) => domain.id !== id) })
    if (selectedDomainId === id) setSelectedDomainId(domains.find((domain) => domain.id !== id)?.id || '')
  }

  const attachComponent = () => {
    if (!selectedComponent || !selectedDomain) {
      setError('Choose both a component and a failure domain.')
      return
    }
    const nextComponents = draft.components.map((component) => component.id !== selectedComponent.id ? component : ({
      ...component,
      failure_domain: null,
      failure_domains: [...new Set([...memberships(component), selectedDomain.id])].sort(),
    }))
    persistDraft({ ...draft, components: nextComponents })
  }

  const detachComponent = (componentId: string, domainIdValue: string) => {
    const nextComponents = draft.components.map((component) => component.id !== componentId ? component : ({
      ...component,
      failure_domain: component.failure_domain === domainIdValue ? null : component.failure_domain,
      failure_domains: (component.failure_domains || []).filter((id) => id !== domainIdValue),
    }))
    persistDraft({ ...draft, components: nextComponents })
  }

  const resetDraft = () => {
    if (!window.confirm('Discard this local draft and restore the architecture currently served by the API?')) return
    const next = cloneArchitecture(architecture)
    persistDraft(next)
    setSelectedDomainId(next.failure_domains?.[0]?.id || '')
    setSelectedComponentId(next.components[0]?.id || '')
    setDomainId('')
  }

  const importDraft = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget
    const file = input.files?.[0]
    if (!file) return
    try {
      const parsed: unknown = JSON.parse(await file.text())
      if (!isArchitecture(parsed)) throw new Error('The selected JSON is not an ImpactGraph architecture model.')
      const normalized: Architecture = { ...parsed, failure_domains: parsed.failure_domains || [] }
      const response = await api.analyzeModel(normalized)
      persistDraft(normalized)
      setAnalysis(response)
      setSelectedDomainId(normalized.failure_domains?.[0]?.id || '')
      setSelectedComponentId(normalized.components[0]?.id || '')
      setNotice('Architecture imported and validated by the API. Changes remain a local draft.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not import architecture JSON.')
    } finally {
      input.value = ''
    }
  }

  const addMonteCarloProfile = () => {
    if (!mcProfileComponent || !draft.components.some((component) => component.id === mcProfileComponent)) {
      setError('Choose an existing component for the reliability profile.')
      return
    }
    if (!Number.isFinite(mcFailureRate) || mcFailureRate < 0 || mcFailureRate > 10_000
      || !Number.isFinite(mcRepairHours) || mcRepairHours <= 0 || mcRepairHours > 8_760) {
      setError('Failure rate must be between 0 and 10,000 per hour; repair time must be greater than 0 and at most 8,760 hours.')
      return
    }
    if (mcProfiles.length >= 2_000) {
      setError('The Monte Carlo model supports at most 2,000 component reliability profiles.')
      return
    }
    if (mcProfiles.length >= 2_000) {
      setError('The Monte Carlo model supports at most 2,000 component reliability profiles.')
      return
    }
    if (mcProfiles.some((profile) => profile.component_id === mcProfileComponent)) {
      setError('A reliability profile already exists for this component.')
      return
    }
    setMcProfiles((current) => [...current, {
      component_id: mcProfileComponent,
      failure_rate_per_hour: mcFailureRate,
      repair_time_hours: mcRepairHours,
    }].sort((a, b) => a.component_id.localeCompare(b.component_id)))
    setMcReport(null)
    setError(null)
  }

  const updateMonteCarloProfile = (componentId: string, patch: Partial<ComponentReliabilityProfile>) => {
    setMcProfiles((current) => current.map((profile) => profile.component_id === componentId ? { ...profile, ...patch } : profile))
    setMcReport(null)
  }

  const runMonteCarloPreview = async () => {
    if (!Number.isFinite(mcHorizonHours) || mcHorizonHours <= 0 || mcHorizonHours > 8_760) {
      setError('Horizon must be greater than 0 and no more than 8,760 hours.')
      return
    }
    if (!Number.isInteger(mcSampleInterval) || mcSampleInterval < 1 || mcSampleInterval > 60) {
      setError('Sample interval must be a whole number between 1 and 60 minutes.')
      return
    }
    if (!Number.isInteger(mcTrials) || mcTrials < 2 || mcTrials > 500) {
      setError('Trial count must be a whole number between 2 and 500.')
      return
    }
    if (!Number.isInteger(mcSeed) || mcSeed < 0 || mcSeed > 4_294_967_295) {
      setError('Random seed must be a whole number between 0 and 4,294,967,295.')
      return
    }
    if (mcProfiles.length > 2_000 || mcProfiles.some((profile) =>
      !Number.isFinite(profile.failure_rate_per_hour)
      || profile.failure_rate_per_hour < 0
      || profile.failure_rate_per_hour > 10_000
      || !Number.isFinite(profile.repair_time_hours)
      || profile.repair_time_hours <= 0
      || profile.repair_time_hours > 8_760
      || !draft.components.some((component) => component.id === profile.component_id),
    )) {
      setError('One or more reliability profiles are invalid for this architecture draft.')
      return
    }
    setMcBusy(true)
    setMcReport(null)
    setError(null)
    setNotice(null)
    try {
      const systemIds = mcSystemComponents.split(',').map((id) => id.trim()).filter(Boolean)
      const report = await api.runMonteCarlo(draft, {
        horizon_hours: mcHorizonHours,
        sample_interval_minutes: mcSampleInterval,
        trials: mcTrials,
        seed: mcSeed,
        profiles: mcProfiles,
        ...(systemIds.length ? { system_component_ids: systemIds } : {}),
      })
      setMcReport(report)
      setNotice('Monte Carlo estimate completed for this architecture draft and explicit reliability assumptions.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not run Monte Carlo simulation.')
    } finally {
      setMcBusy(false)
    }
  }

  const observeSnapshot = async () => {
    if (!prometheusText.trim()) {
      setError('Paste or import a Prometheus text snapshot first.')
      return
    }
    setBusy('analysis')
    setError(null)
    setNotice(null)
    setObservations(null)
    try {
      const observedAtMs = Date.now()
      const mapping = {
        component_label: componentLabel,
        state_metric_name: stateMetric,
        availability_metric_name: availabilityMetric,
        stale_after_ms: staleAfterMs,
        state_values: { '0': 'HEALTHY' as const, '1': 'DEGRADED' as const, '2': 'UNAVAILABLE' as const },
      }
      const requestBytes = new TextEncoder().encode(JSON.stringify({
        architecture: draft,
        exposition: prometheusText,
        observed_at_ms: observedAtMs,
        mapping,
      })).byteLength
      if (requestBytes > 2 * 1024 * 1024) {
        throw new Error('The complete observation request exceeds the API 2 MiB limit. Reduce the snapshot or model size.')
      }
      const report = await api.observePrometheus(draft, prometheusText, observedAtMs, mapping)
      setObservations(report)
      setNotice('Snapshot imported. Only fresh, unambiguous mapped states will seed the next draft simulation.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not import Prometheus snapshot.')
    } finally {
      setBusy(null)
    }
  }

  const importPrometheusFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget
    const file = input.files?.[0]
    if (!file) return
    try {
      if (file.size > 4 * 1024 * 1024) throw new Error('Prometheus text file must be no larger than 4 MiB.')
      setPrometheusText(await file.text())
      setError(null)
      setNotice('Snapshot file loaded locally. Press Import snapshot to validate and map the metrics.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not read Prometheus snapshot.')
    } finally {
      input.value = ''
    }
  }

  const analyzeDraft = async () => {
    setBusy('analysis')
    setError(null)
    setNotice(null)
    try {
      for (const group of draft.dependency_groups) validateGroup(group)
      setAnalysis(await api.analyzeModel(draft))
      setSimulation(null)
      setNotice('The API analyzed this draft model without changing its configured architecture.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not analyze the architecture draft.')
    } finally {
      setBusy(null)
    }
  }

  const simulateSelectedOutage = async () => {
    if (!selectedDomain && !selectedComponent) {
      setError('Add a failure domain or select a component before running a simulation.')
      return
    }
    const target = selectedDomain
      ? { target: selectedDomain.id, target_type: 'failure_domain' as const }
      : { target: selectedComponent.id, target_type: 'component' as const }
    setBusy('simulation')
    setError(null)
    setNotice(null)
    try {
      const scenario = {
        version: 1,
        scenario: { id: 'domain-editor-' + Date.now().toString(36), name: 'Failure-domain editor preview' },
        faults: [{ ...target, state: 'UNAVAILABLE' }],
      }
      setSimulation(await api.simulateModel(
        draft,
        scenario,
        observations ? Object.fromEntries(Object.entries(observations.components).map(([id, observation]) => [id, observation.state as State])) : undefined,
      ))
      setNotice('Simulation completed against the local architecture draft.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not simulate this architecture draft.')
    } finally {
      setBusy(null)
    }
  }

  return <div className="domain-editor">
    <section className="panel domain-editor-toolbar">
      <div><h2><Network size={16} /> Architecture draft</h2><p>Changes apply only to this browser draft. Analyze and simulate the draft directly, or export it for CLI use.</p></div>
      <div className="domain-editor-actions">
        <button className="secondary-button" onClick={analyzeDraft} disabled={busy !== null}>{busy === 'analysis' ? 'Analyzing…' : 'Analyze draft'}</button>
        <button className="secondary-button" onClick={simulateSelectedOutage} disabled={busy !== null}>{busy === 'simulation' ? 'Simulating…' : 'Simulate outage'}</button>
        <button className="secondary-button" onClick={() => downloadArchitecture(draft)}><Download size={14} /> Export JSON</button>
        <label className="secondary-button domain-import-button"><FileUp size={14} /> Import JSON<input type="file" accept="application/json,.json" onChange={importDraft} /></label>
        <button className="icon-button" aria-label="Reset local architecture draft" onClick={resetDraft}><RotateCcw size={14} /></button>
      </div>
      {notice && <p className="domain-notice" role="status">{notice}</p>}
      {error && <div className="error-banner" role="alert">{error}</div>}
    </section>

    <div className="domain-editor-grid architecture-structure-grid">
      <section className="panel domain-create">
        <div className="panel-heading"><div><h2>Components</h2><p>Create or edit nodes in the draft architecture.</p></div><span className="small-chip">{draft.components.length} nodes</span></div>
        <label>Selected component<select value={selectedComponent?.id || ''} onChange={(event) => setSelectedComponentId(event.target.value)}>{draft.components.map((component) => <option value={component.id} key={component.id}>{component.name || component.id}</option>)}</select></label>
        {selectedComponent && <>
          <label>Name<input value={selectedComponent.name || ''} maxLength={200} onChange={(event) => updateComponent(selectedComponent.id, { name: event.target.value || undefined })} /></label>
          <div className="domain-component-row">
            <label>Kind<input value={selectedComponent.kind} maxLength={64} onChange={(event) => updateComponent(selectedComponent.id, { kind: event.target.value as DraftComponent['kind'] })} /></label>
            <label>Criticality<input value={selectedComponent.criticality || 'medium'} maxLength={32} onChange={(event) => updateComponent(selectedComponent.id, { criticality: event.target.value as DraftComponent['criticality'] })} /></label>
            <label>Initial state<select value={selectedComponent.initial_state || 'HEALTHY'} onChange={(event) => updateComponent(selectedComponent.id, { initial_state: event.target.value as State })}><option value="HEALTHY">HEALTHY</option><option value="DEGRADED">DEGRADED</option><option value="UNAVAILABLE">UNAVAILABLE</option></select></label>
          </div>
          <button className="text-button danger-text" onClick={() => deleteComponent(selectedComponent.id)}><Trash2 size={13} /> Delete selected component</button>
        </>}
        <div className="domain-subform">
          <strong>Add component</strong>
          <label>Component ID<input value={newComponentId} maxLength={128} onChange={(event) => setNewComponentId(event.target.value)} placeholder="payment-worker" /></label>
          <label>Name<input value={newComponentName} maxLength={200} onChange={(event) => setNewComponentName(event.target.value)} placeholder="Payment worker" /></label>
          <div className="domain-component-row">
            <label>Kind<input value={newComponentKind} maxLength={64} onChange={(event) => setNewComponentKind(event.target.value)} /></label>
            <label>Criticality<input value={newComponentCriticality} maxLength={32} onChange={(event) => setNewComponentCriticality(event.target.value)} /></label>
            <label>Initial state<select value={newComponentInitialState} onChange={(event) => setNewComponentInitialState(event.target.value as State)}><option value="HEALTHY">HEALTHY</option><option value="DEGRADED">DEGRADED</option><option value="UNAVAILABLE">UNAVAILABLE</option></select></label>
          </div>
          <button className="primary-button" disabled={!newComponentId.trim()} onClick={addComponent}><Plus size={14} /> Add component</button>
        </div>
      </section>

      <section className="panel domain-membership">
        <div className="panel-heading"><div><h2>Dependency groups</h2><p>Model consumer-to-provider rules with all, any or quorum semantics.</p></div><span className="small-chip">{draft.dependency_groups.length} groups</span></div>
        <label>Selected group<select value={selectedGroup?.id || ''} onChange={(event) => setSelectedGroupId(event.target.value)}>{draft.dependency_groups.map((group) => <option key={group.id} value={group.id}>{group.id}</option>)}</select></label>
        {selectedGroup && <>
          <label>Consumer<select value={selectedGroup.consumer} onChange={(event) => updateDependencyGroup(selectedGroup.id, { consumer: event.target.value })}>{draft.components.map((component) => <option value={component.id} key={component.id}>{component.name || component.id}</option>)}</select></label>
          <label>Providers (comma-separated IDs)<input value={selectedGroup.providers.join(', ')} onChange={(event) => updateDependencyGroup(selectedGroup.id, { providers: [...new Set(event.target.value.split(',').map((id) => id.trim()).filter(Boolean))] })} /></label>
          <label>Policy<select value={selectedGroup.mode} onChange={(event) => updateDependencyGroup(selectedGroup.id, { mode: event.target.value as DraftGroup['mode'] })}><option value="all">all</option><option value="any">any</option><option value="quorum">quorum</option></select></label>
          {selectedGroup.mode === 'quorum' && <label>Minimum available<input type="number" min={1} max={Math.max(1, selectedGroup.providers.length)} value={selectedGroup.min_available || 1} onChange={(event) => updateDependencyGroup(selectedGroup.id, { min_available: Number(event.target.value) })} /></label>}
          <button className="text-button danger-text" onClick={() => deleteDependencyGroup(selectedGroup.id)}><Trash2 size={13} /> Delete selected group</button>
        </>}
        <div className="domain-subform">
          <strong>Add dependency group</strong>
          <label>Group ID<input value={newGroupId} maxLength={128} onChange={(event) => setNewGroupId(event.target.value)} placeholder="checkout-database" /></label>
          <label>Consumer<select value={newGroupConsumer} onChange={(event) => setNewGroupConsumer(event.target.value)}>{draft.components.map((component) => <option value={component.id} key={component.id}>{component.name || component.id}</option>)}</select></label>
          <label>Providers (comma-separated IDs)<input value={newGroupProviders} onChange={(event) => setNewGroupProviders(event.target.value)} placeholder="postgres-primary, postgres-replica" /></label>
          <label>Policy<select value={newGroupMode} onChange={(event) => setNewGroupMode(event.target.value as 'all' | 'any' | 'quorum')}><option value="all">all</option><option value="any">any</option><option value="quorum">quorum</option></select></label>
          {newGroupMode === 'quorum' && <label>Minimum available<input type="number" min={1} max={Math.max(1, newGroupProviders.split(',').filter(Boolean).length)} value={newGroupMinimum} onChange={(event) => setNewGroupMinimum(Number(event.target.value))} /></label>}
          <button className="primary-button" disabled={!newGroupId.trim() || draft.components.length === 0} onClick={addDependencyGroup}><Plus size={14} /> Add group</button>
        </div>
      </section>
    </div>

    <div className="domain-editor-grid">
      <section className="panel domain-create">
        <div className="panel-heading"><div><h2>Create failure domain</h2><p>Build a provider → region → zone → cluster/host hierarchy.</p></div></div>
        <label>Domain ID<input value={domainId} maxLength={128} placeholder="eu-west-1" onChange={(event) => setDomainId(event.target.value)} /></label>
        <label>Domain kind<select value={domainKind} onChange={(event) => setDomainKind(event.target.value as FailureDomain['kind'])}>{domainKinds.map((kind) => <option value={kind} key={kind}>{kind}</option>)}</select></label>
        <label>Parent domain<select value={domainParent} onChange={(event) => setDomainParent(event.target.value)}><option value="">No parent (root)</option>{domains.map((domain) => <option value={domain.id} key={domain.id}>{domain.id}</option>)}</select></label>
        <label>Description<textarea value={domainDescription} maxLength={1000} rows={3} onChange={(event) => setDomainDescription(event.target.value)} placeholder="Shared infrastructure or fault boundary…" /></label>
        <button className="primary-button" disabled={!domainId.trim()} onClick={addDomain}><Plus size={14} /> Add domain</button>
        <div className="domain-counts"><span>{draft.components.length} components</span><span>{draft.dependency_groups.length} dependency groups</span><span>{domains.length} domains</span></div>
      </section>

      <section className="panel domain-membership">
        <div className="panel-heading"><div><h2>Component membership</h2><p>Assign a component to one or more correlated failure domains.</p></div></div>
        <label>Component<select value={selectedComponentId} onChange={(event) => setSelectedComponentId(event.target.value)}>{draft.components.map((component) => <option value={component.id} key={component.id}>{component.name || component.id}</option>)}</select></label>
        <label>Failure domain<select value={selectedDomainId} onChange={(event) => setSelectedDomainId(event.target.value)}>{domains.map((domain) => <option value={domain.id} key={domain.id}>{domain.id}</option>)}</select></label>
        <button className="secondary-button" disabled={!selectedComponent || !selectedDomain || memberships(selectedComponent).includes(selectedDomain.id)} onClick={attachComponent}><Plus size={14} /> Assign component</button>
        {selectedComponent && <div className="domain-membership-list"><strong>Current memberships for {selectedComponent.id}</strong>{memberships(selectedComponent).length === 0 ? <p className="muted">No explicit failure-domain memberships.</p> : memberships(selectedComponent).map((id) => <span key={id}>{id}<button className="icon-button danger-icon" aria-label={'Remove ' + selectedComponent.id + ' from ' + id} onClick={() => detachComponent(selectedComponent.id, id)}><Trash2 size={12} /></button></span>)}</div>}
      </section>
    </div>

    <section className="panel domain-observability">
      <div className="panel-heading"><div><h2>Prometheus snapshot</h2><p>Import a static text exposition file or paste a snapshot. This does not connect to or poll a Prometheus server.</p></div><span className="small-chip">READ-ONLY</span></div>
      <div className="domain-observation-mapping">
        <label>Component label<input value={componentLabel} maxLength={128} onChange={(event) => { setComponentLabel(event.target.value); setObservations(null) }} /></label>
        <label>State metric<input value={stateMetric} maxLength={256} onChange={(event) => { setStateMetric(event.target.value); setObservations(null) }} /></label>
        <label>Availability metric<input value={availabilityMetric} maxLength={256} onChange={(event) => { setAvailabilityMetric(event.target.value); setObservations(null) }} /></label>
        <label>Freshness window (ms)<input type="number" min={0} max={86_400_000} value={staleAfterMs} onChange={(event) => { setStaleAfterMs(Number(event.target.value)); setObservations(null) }} /></label>
      </div>
      <textarea className="domain-prometheus-text" rows={8} spellCheck={false} value={prometheusText} onChange={(event) => { setPrometheusText(event.target.value); setObservations(null) }} placeholder={'# TYPE impactgraph_component_state gauge\nimpactgraph_component_state{impactgraph_component_id="database"} 2\nup{impactgraph_component_id="api"} 1'} />
      <div className="domain-editor-actions">
        <button className="secondary-button" onClick={observeSnapshot} disabled={busy !== null || !prometheusText.trim()}>{busy === 'analysis' ? 'Importing…' : 'Import snapshot'}</button>
        <label className="secondary-button domain-import-button"><FileUp size={14} /> Load .txt<input type="file" accept=".txt,text/plain" onChange={importPrometheusFile} /></label>
        <button className="text-button" disabled={!observations} onClick={() => setObservations(null)}>Clear observations</button>
      </div>
      {observations && <div className="domain-observation-report">
        <div className="domain-counts"><span>{observations.components_observed} states mapped</span><span>{observations.sample_count} samples parsed</span><span>{observations.samples_missing_component_label} missing component label</span><span>{observations.stale_components.length} stale</span><span>{observations.ambiguous_components.length} ambiguous</span></div>
        {Object.entries(observations.components).length > 0 && <div className="domain-observation-table"><strong>Observed component states</strong>{Object.entries(observations.components).sort(([a],[b]) => a.localeCompare(b)).map(([id, observation]) => <div key={id}><span>{id}</span><strong>{observation.state}</strong><small>{observation.metric}={observation.value} · age {observation.age_ms} ms</small></div>)}</div>}
        {observations.unmapped_components.length > 0 && <p className="form-hint">Unknown component labels: {observations.unmapped_components.join(', ')}</p>}
        {Object.keys(observations.unsupported_values).length > 0 && <p className="form-hint">Unsupported status values: {Object.entries(observations.unsupported_values).map(([id,value]) => id + '=' + value).join(', ')}</p>}
        {observations.warnings.map((warning) => <p className="form-hint" key={warning}>{warning}</p>)}
      </div>}
      <p className="timeline-local-note">The next outage simulation starts from the imported observed states. Components with missing, stale, future-dated, conflicting or unsupported samples retain their declared model baseline.</p>
    </section>

    <section className="panel domain-monte-carlo">
      <div className="panel-heading"><div><h2>Monte Carlo availability</h2><p>Estimate availability from independent exponential failure and repair profiles.</p></div><span className="small-chip">SEEDED · BOUNDED</span></div>
      <div className="domain-mc-controls">
        <label>Horizon (hours)<input type="number" min={0.01} max={8760} step={0.01} value={mcHorizonHours} onChange={(event) => { setMcHorizonHours(Number(event.target.value)); setMcReport(null) }} /></label>
        <label>Sample interval (minutes)<input type="number" min={1} max={60} value={mcSampleInterval} onChange={(event) => { setMcSampleInterval(Number(event.target.value)); setMcReport(null) }} /></label>
        <label>Trials<input type="number" min={2} max={500} step={1} value={mcTrials} onChange={(event) => { setMcTrials(Number(event.target.value)); setMcReport(null) }} /></label>
        <label>Random seed<input type="number" min={0} max={4294967295} step={1} value={mcSeed} onChange={(event) => { setMcSeed(Number(event.target.value)); setMcReport(null) }} /></label>
      </div>
      <label className="domain-system-targets">System availability components (comma-separated IDs; empty = critical components, or all if none are critical)<input value={mcSystemComponents} onChange={(event) => { setMcSystemComponents(event.target.value); setMcReport(null) }} placeholder="api, database" /></label>
      <div className="domain-mc-profile-create">
        <label>Component<select value={mcProfileComponent} onChange={(event) => setMcProfileComponent(event.target.value)}>{draft.components.map((component) => <option value={component.id} key={component.id}>{component.name || component.id}</option>)}</select></label>
        <label>Failures per hour<input type="number" min={0} max={10000} step="any" value={mcFailureRate} onChange={(event) => setMcFailureRate(Number(event.target.value))} /></label>
        <label>Mean repair time (hours)<input type="number" min={0.0001} max={8760} step="any" value={mcRepairHours} onChange={(event) => setMcRepairHours(Number(event.target.value))} /></label>
        <button className="secondary-button" onClick={addMonteCarloProfile} disabled={draft.components.length === 0 || mcProfiles.length >= 2_000}><Plus size={14} /> Add profile</button>
      </div>
      {mcProfiles.length === 0 ? <p className="form-hint">No component has a stochastic profile. Unprofiled components retain their declared baseline and have no modeled random failures.</p> : <div className="domain-mc-profiles">
        <strong>Reliability profiles</strong>
        {mcProfiles.map((profile) => <div key={profile.component_id}>
          <span>{profile.component_id}</span>
          <label>Failures/h<input type="number" min={0} max={10000} step="any" value={profile.failure_rate_per_hour} onChange={(event) => updateMonteCarloProfile(profile.component_id, { failure_rate_per_hour: Number(event.target.value) })} /></label>
          <label>Repair h<input type="number" min={0.0001} max={8760} step="any" value={profile.repair_time_hours} onChange={(event) => updateMonteCarloProfile(profile.component_id, { repair_time_hours: Number(event.target.value) })} /></label>
          <button className="icon-button danger-icon" aria-label={'Remove reliability profile ' + profile.component_id} onClick={() => { setMcProfiles((current) => current.filter((item) => item.component_id !== profile.component_id)); setMcReport(null) }}><Trash2 size={13} /></button>
        </div>)}
      </div>}
      <button className="primary-button" onClick={runMonteCarloPreview} disabled={mcBusy || !Number.isFinite(mcHorizonHours) || mcHorizonHours <= 0 || mcHorizonHours > 8_760 || !Number.isInteger(mcSampleInterval) || mcSampleInterval < 1 || mcSampleInterval > 60 || !Number.isInteger(mcTrials) || mcTrials < 2 || mcTrials > 500 || !Number.isInteger(mcSeed) || mcSeed < 0 || mcSeed > 4_294_967_295}>{mcBusy ? 'Running Monte Carlo…' : 'Run Monte Carlo estimate'}</button>
      {mcReport && <div className="domain-mc-report">
        <div className="domain-mc-system"><span>Estimated system availability</span><strong>{(mcReport.system_availability * 100).toFixed(2)}%</strong><small>95% trial-level CI: {(mcReport.system_availability_ci95.lower * 100).toFixed(2)}%–{(mcReport.system_availability_ci95.upper * 100).toFixed(2)}%</small></div>
        <p className="form-hint">{mcReport.summary.trials} trials · {mcReport.summary.samples_per_trial} samples/trial · {mcReport.summary.total_sample_steps.toLocaleString()} total sample steps · seed {mcReport.seed}</p>
        <div className="domain-mc-table"><strong>Component availability</strong>{Object.entries(mcReport.components).sort(([a],[b]) => a.localeCompare(b)).map(([id, result]) => <div key={id}><span>{id}</span><strong>{(result.mean * 100).toFixed(1)}%</strong><small>P05 {(result.p05 * 100).toFixed(1)} · P50 {(result.p50 * 100).toFixed(1)} · P95 {(result.p95 * 100).toFixed(1)} · unavailable {(result.unavailable_fraction * 100).toFixed(1)}%</small></div>)}</div>
        {mcReport.warnings.map((warning) => <p className="form-hint" key={warning}>{warning}</p>)}
      </div>}
      <p className="timeline-local-note">This is a scenario-dependent statistical estimate using independent exponential failure/repair transitions and a discrete sampling interval, not a prediction or service-level guarantee.</p>
    </section>

    <section className="panel domain-list">
      <div className="panel-heading"><div><h2>Failure-domain hierarchy</h2><p>Parent changes are checked for cycles. A domain cannot be deleted while it has children or component members.</p></div><span className="small-chip">{domains.length} domains</span></div>
      {domains.length === 0 ? <div className="empty-result"><div className="empty-icon"><Network size={22} /></div><h3>No failure domains defined</h3><p>Create a root domain, then add regions, zones, clusters or custom fault boundaries.</p></div> : <div className="domain-list-items">{domains.map((domain) => {
        const members = domainMembers.get(domain.id) || []
        const children = domains.filter((child) => child.parent_id === domain.id)
        return <article className="domain-card" key={domain.id}>
          <div className="domain-card-head"><div><strong>{domain.id}</strong><small>{domain.kind} · {members.length} component memberships · {children.length} child domains</small></div><button className="icon-button danger-icon" aria-label={'Delete domain ' + domain.id} disabled={members.length > 0 || children.length > 0} onClick={() => deleteDomain(domain.id)}><Trash2 size={14} /></button></div>
          <div className="domain-card-fields">
            <label>Kind<select value={domain.kind} onChange={(event) => updateDomain(domain.id, { kind: event.target.value as FailureDomain['kind'] })}>{domainKinds.map((kind) => <option value={kind} key={kind}>{kind}</option>)}</select></label>
            <label>Parent<select value={domain.parent_id || ''} onChange={(event) => updateDomain(domain.id, { parent_id: event.target.value || null })}><option value="">No parent</option>{domains.filter((candidate) => candidate.id !== domain.id).map((candidate) => <option value={candidate.id} key={candidate.id}>{candidate.id}</option>)}</select></label>
            <label className="domain-description-field">Description<input value={domain.description || ''} maxLength={1000} onChange={(event) => updateDomain(domain.id, { description: event.target.value || null })} placeholder="Optional description" /></label>
          </div>
          {members.length > 0 && <div className="domain-members"><span>Members:</span>{members.map((id) => <button className="text-button" key={id} onClick={() => setSelectedComponentId(id)}>{id}</button>)}</div>}
          {children.length > 0 && <div className="domain-members"><span>Children:</span>{children.map((child) => <span key={child.id}>{child.id}</span>)}</div>}
        </article>
      })}</div>}
    </section>

    {(analysis || simulation) && <section className="panel domain-preview">
      <div className="panel-heading"><div><h2>Draft validation and preview</h2><p>Results are computed against the draft, not the server's startup model.</p></div></div>
      {analysis && <div className="domain-analysis">
        <div className="domain-counts"><span>{analysis.summary.components} components</span><span>{analysis.summary.failure_domains_analyzed} failure domains analyzed</span><span>{analysis.summary.findings} findings</span></div>
        {analysis.findings.slice(0, 8).map((finding) => <div className="domain-finding" key={finding.id}><strong>{finding.severity.toUpperCase()} · {finding.title}</strong><p>{finding.description}</p></div>)}
      </div>}
      {simulation && <div className="domain-simulation-summary">
        <strong>Outage result: {simulation.summary.affected_count} affected · {simulation.summary.degraded_count} degraded · {simulation.summary.unavailable_count} unavailable</strong>
        <div className="domain-members">{simulation.unavailable_components.map((id) => <span key={id}>{id} · UNAVAILABLE</span>)}{simulation.degraded_components.map((id) => <span key={id}>{id} · DEGRADED</span>)}</div>
      </div>}
    </section>}
    <p className="timeline-local-note">Local draft only: this editor does not mutate the running service's configured model. Export the JSON draft and point your CLI/API process at it to make it the default architecture.</p>
  </div>
}
