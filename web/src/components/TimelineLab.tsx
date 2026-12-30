import { useMemo, useRef, useState } from 'react'
import { ArrowDownUp, Clock3, Download, History, Play, Save, Trash2, Upload } from 'lucide-react'
import { api } from '../lib/api'
import { parseTemporalScenarioImport, validateTemporalScenario } from '../lib/temporal'
import type {
  Architecture,
  State,
  TemporalEvent,
  TemporalScenario,
  TemporalSimulationResult,
  TemporalTargetType,
} from '../types'

const STORAGE_KEY = 'impactgraph-workspace-v1'
const MAX_SAVED_SCENARIOS = 20
const MAX_HISTORY = 20

interface SavedScenario {
  id: string
  name: string
  created_at: string
  payload: TemporalScenario
}

interface HistoryEntry {
  id: string
  scenario_name: string
  ran_at: string
  architecture_key: string
  payload: TemporalScenario
  summary: TemporalSimulationResult['summary']
  duration_by_component_ms: TemporalSimulationResult['duration_by_component_ms']
  sample_points: Array<{ at_ms: number; affected_count: number; active_faults: number }>
}

interface StoredWorkspace {
  version: 1
  saved_scenarios: SavedScenario[]
  history: HistoryEntry[]
}

interface PlannedFault {
  id: string
  target_type: TemporalTargetType
  target: string
  state: 'DEGRADED' | 'UNAVAILABLE'
  inject_at_ms: number
  recover_at_ms: number
}

function getTargetOptions(architecture: Architecture, targetType: TemporalTargetType) {
  if (targetType === 'component') {
    return architecture.components.map((component) => ({
      value: component.id,
      label: (component.name || component.id) + ' · ' + component.kind,
    }))
  }
  if (targetType === 'failure_domain') {
    const domains = new Set([
      ...(architecture.failure_domains || []).map((domain) => domain.id),
      ...architecture.components.flatMap((component) => [
        ...(component.failure_domains || []),
        ...(component.failure_domain ? [component.failure_domain] : []),
      ]),
    ])
    return [...domains].sort().map((id) => ({ value: id, label: id }))
  }
  return architecture.dependency_groups.flatMap((group) => group.providers.map((provider) => ({
    value: group.id + '::' + provider,
    label: group.id + ' → ' + provider,
  })))
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isScenario(value: unknown): value is TemporalScenario {
  if (!isRecord(value) || value.version !== 1 || !isRecord(value.scenario)) return false
  return typeof value.scenario.id === 'string'
    && typeof value.duration_ms === 'number'
    && typeof value.sample_interval_ms === 'number'
    && Array.isArray(value.events)
}

function readWorkspace(): StoredWorkspace {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return { version: 1, saved_scenarios: [], history: [] }
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed) || parsed.version !== 1) {
      return { version: 1, saved_scenarios: [], history: [] }
    }
    const saved = Array.isArray(parsed.saved_scenarios) ? parsed.saved_scenarios : []
    const history = Array.isArray(parsed.history) ? parsed.history : []
    return {
      version: 1,
      saved_scenarios: saved.filter((item): item is SavedScenario =>
        isRecord(item)
        && typeof item.id === 'string'
        && typeof item.name === 'string'
        && typeof item.created_at === 'string'
        && isScenario(item.payload),
      ).slice(0, MAX_SAVED_SCENARIOS),
      history: history.filter((item): item is HistoryEntry =>
        isRecord(item)
        && typeof item.id === 'string'
        && typeof item.scenario_name === 'string'
        && typeof item.ran_at === 'string'
        && typeof item.architecture_key === 'string'
        && isScenario(item.payload)
        && isRecord(item.summary)
        && isRecord(item.duration_by_component_ms),
      ).slice(0, MAX_HISTORY),
    }
  } catch {
    return { version: 1, saved_scenarios: [], history: [] }
  }
}

function makeArchitectureKey(architecture: Architecture): string {
  const serialized = JSON.stringify(architecture)
  let hash = 2166136261
  for (let index = 0; index < serialized.length; index += 1) {
    hash ^= serialized.charCodeAt(index)
    hash = Math.imul(hash, 16777619)
  }
  return (hash >>> 0).toString(16).padStart(8, '0')
}

function makeScenarioId(name: string): string {
  const slug = name.normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9_.:-]+/g, '-')
    .replace(/^[^a-z0-9]+/, '')
    .slice(0, 90)
  return (slug || 'timeline') + '-' + Date.now().toString(36)
}

function downloadJson(filename: string, value: unknown): void {
  const blob = new Blob([JSON.stringify(value, null, 2) + '\n'], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

function formatTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function milliseconds(value: number): string {
  return value.toLocaleString() + ' ms'
}

function buildEvents(
  at: number,
  recoverAt: number,
  targetType: TemporalTargetType,
  target: string,
  state: 'DEGRADED' | 'UNAVAILABLE',
): TemporalEvent[] {
  return [
    { at_ms: at, action: 'inject', target_type: targetType, target, state, reason: 'Injected from the Timeline lab.' },
    { at_ms: recoverAt, action: 'recover', target_type: targetType, target, reason: 'Recovered from the Timeline lab.' },
  ]
}

export function TimelineLab({ architecture }: { architecture: Architecture }) {
  const initialWorkspace = useMemo(() => readWorkspace(), [])
  const [savedScenarios, setSavedScenarios] = useState(initialWorkspace.saved_scenarios)
  const [history, setHistory] = useState(initialWorkspace.history)
  const [scenarioName, setScenarioName] = useState('Payment provider recovery')
  const [durationMs, setDurationMs] = useState(60_000)
  const [sampleIntervalMs, setSampleIntervalMs] = useState(1_000)
  const [targetType, setTargetType] = useState<TemporalTargetType>('component')
  const [target, setTarget] = useState(architecture.components.find((item) => item.criticality === 'critical')?.id || architecture.components[0]?.id || '')
  const [faultState, setFaultState] = useState<'DEGRADED' | 'UNAVAILABLE'>('UNAVAILABLE')
  const [injectAt, setInjectAt] = useState(5_000)
  const [recoverAt, setRecoverAt] = useState(25_000)
  const [additionalFaults, setAdditionalFaults] = useState<PlannedFault[]>([])
  const [running, setRunning] = useState(false)
  const [currentResult, setCurrentResult] = useState<TemporalSimulationResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [compareLeftId, setCompareLeftId] = useState('')
  const [compareRightId, setCompareRightId] = useState('')
  const importInput = useRef<HTMLInputElement>(null)

  const targetOptions = useMemo(() => getTargetOptions(architecture, targetType), [architecture, targetType])

  const selectedTarget = targetOptions.some((option) => option.value === target)
    ? target
    : targetOptions[0]?.value || ''

  const comparison = useMemo(() => {
    const left = history.find((item) => item.id === compareLeftId)
    const right = history.find((item) => item.id === compareRightId)
    if (!left || !right) return null
    if (left.architecture_key !== right.architecture_key) {
      return { left, right, compatible: false, rows: [] as Array<{ id: string; left: Record<State, number>; right: Record<State, number> }> }
    }
    const ids = [...new Set([
      ...Object.keys(left.duration_by_component_ms),
      ...Object.keys(right.duration_by_component_ms),
    ])].sort()
    const rows = ids.map((id) => ({
      id,
      left: (left.duration_by_component_ms[id] || { HEALTHY: 0, DEGRADED: 0, UNAVAILABLE: 0 }) as Record<State, number>,
      right: (right.duration_by_component_ms[id] || { HEALTHY: 0, DEGRADED: 0, UNAVAILABLE: 0 }) as Record<State, number>,
    }))
    return { left, right, compatible: true, rows }
  }, [history, compareLeftId, compareRightId])

  const persistWorkspace = (nextScenarios: SavedScenario[], nextHistory: HistoryEntry[]) => {
    setSavedScenarios(nextScenarios)
    setHistory(nextHistory)
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({
        version: 1,
        saved_scenarios: nextScenarios.slice(0, MAX_SAVED_SCENARIOS),
        history: nextHistory.slice(0, MAX_HISTORY),
      } satisfies StoredWorkspace))
      setNotice('Saved locally in this browser. No workspace data was uploaded.')
    } catch {
      setNotice('Browser storage is unavailable or full. Export important scenarios to keep a copy.')
    }
  }

  const buildScenario = (): TemporalScenario => {
    const name = scenarioName.trim()
    if (!name) throw new Error('Enter a name for this scenario.')
    if (!Number.isSafeInteger(durationMs) || durationMs < 1 || durationMs > 86_400_000) {
      throw new Error('Duration must be between 1 ms and 86,400,000 ms.')
    }
    if (!Number.isSafeInteger(sampleIntervalMs) || sampleIntervalMs < 1 || sampleIntervalMs > 86_400_000) {
      throw new Error('Sampling interval must be between 1 ms and 86,400,000 ms.')
    }
    if (!Number.isSafeInteger(injectAt) || !Number.isSafeInteger(recoverAt)) {
      throw new Error('Event timestamps must be whole milliseconds.')
    }
    if (!selectedTarget) throw new Error('Select a valid target.')
    const plans: PlannedFault[] = [
      { id: 'primary', target_type: targetType, target: selectedTarget, state: faultState, inject_at_ms: injectAt, recover_at_ms: recoverAt },
      ...additionalFaults,
    ]
    if (plans.length > 250) throw new Error('A timeline can contain at most 250 fault windows in this editor.')
    const byTarget = new Map<string, PlannedFault[]>()
    for (const plan of plans) {
      const key = plan.target_type + '|' + plan.target
      byTarget.set(key, [...(byTarget.get(key) || []), plan])
    }
    for (const windows of byTarget.values()) {
      windows.sort((left, right) => left.inject_at_ms - right.inject_at_ms)
      for (let index = 1; index < windows.length; index += 1) {
        if (windows[index].inject_at_ms <= windows[index - 1].recover_at_ms) {
          throw new Error('Fault windows for the same target must not overlap or share an event timestamp.')
        }
      }
    }
    const events: TemporalEvent[] = []
    for (const plan of plans) {
      const options = getTargetOptions(architecture, plan.target_type)
      if (!options.some((option) => option.value === plan.target)) {
        throw new Error('Choose a valid target for every fault window.')
      }
      if (!Number.isSafeInteger(plan.inject_at_ms) || !Number.isSafeInteger(plan.recover_at_ms)
        || plan.inject_at_ms < 0 || plan.recover_at_ms <= plan.inject_at_ms || plan.recover_at_ms > durationMs) {
        throw new Error('Every recovery must occur after injection and no later than the end of the timeline.')
      }
      events.push(...buildEvents(plan.inject_at_ms, plan.recover_at_ms, plan.target_type, plan.target, plan.state))
    }
    const regularPoints = Math.floor(durationMs / sampleIntervalMs) + 1
    const basePoints = regularPoints + (durationMs % sampleIntervalMs === 0 ? 0 : 1)
    const eventPoints = new Set(events.map((event) => event.at_ms)
      .filter((at) => at !== durationMs && at % sampleIntervalMs !== 0))
    if (basePoints + eventPoints.size > 2_000) {
      throw new Error('The timeline exceeds 2,000 sample points. Increase the sampling interval or shorten its duration.')
    }
    return {
      version: 1,
      scenario: { id: makeScenarioId(name), name },
      duration_ms: durationMs,
      sample_interval_ms: sampleIntervalMs,
      events: events.sort((left, right) => left.at_ms - right.at_ms || left.target.localeCompare(right.target)),
    }
  }

  const applyScenario = (payload: TemporalScenario) => {
    const validated = validateTemporalScenario(payload, architecture)
    const [primary, ...additional] = validated.windows
    setScenarioName(payload.scenario.name || payload.scenario.id)
    setDurationMs(payload.duration_ms)
    setSampleIntervalMs(payload.sample_interval_ms)
    if (primary) {
      setTargetType(primary.target_type)
      setTarget(primary.target)
      setFaultState(primary.state)
      setInjectAt(primary.inject_at_ms)
      setRecoverAt(primary.recover_at_ms)
      setAdditionalFaults(additional)
    } else {
      setAdditionalFaults([])
    }
    setCurrentResult(null)
    setError(null)
  }

  const importScenarioFile = async (file: File) => {
    setError(null)
    setNotice(null)
    try {
      if (file.size > 1_000_000) throw new Error('Scenario JSON must be smaller than 1 MB.')
      const imported = parseTemporalScenarioImport(await file.text(), architecture)
      applyScenario(imported.payload)
      setNotice('Imported ' + imported.windows.length + ' fault window(s). Review the timeline, then save or run it.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not import this timeline JSON.')
    }
  }

  const saveScenario = () => {
    try {
      const payload = buildScenario()
      const entry: SavedScenario = {
        id: 'saved-' + Date.now().toString(36),
        name: payload.scenario.name || payload.scenario.id,
        created_at: new Date().toISOString(),
        payload,
      }
      persistWorkspace([entry, ...savedScenarios].slice(0, MAX_SAVED_SCENARIOS), history)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save scenario.')
    }
  }

  const runScenario = async (payload?: TemporalScenario) => {
    let selectedScenario: TemporalScenario
    try {
      selectedScenario = payload || buildScenario()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid timeline scenario.')
      return
    }
    setRunning(true)
    setError(null)
    setNotice(null)
    try {
      const result = await api.temporalSimulate(selectedScenario)
      setCurrentResult(result)
      const now = new Date().toISOString()
      const entry: HistoryEntry = {
        id: 'run-' + Date.now().toString(36),
        scenario_name: selectedScenario.scenario.name || selectedScenario.scenario.id,
        ran_at: now,
        architecture_key: makeArchitectureKey(architecture),
        payload: selectedScenario,
        summary: result.summary,
        duration_by_component_ms: result.duration_by_component_ms,
        sample_points: result.samples.slice(0, 20).map((sample) => ({
          at_ms: sample.at_ms,
          affected_count: sample.affected_components.length,
          active_faults: sample.active_faults.length,
        })),
      }
      const nextHistory = [entry, ...history].slice(0, MAX_HISTORY)
      persistWorkspace(savedScenarios, nextHistory)
      setCompareRightId(entry.id)
      if (history.length > 0) setCompareLeftId(history[0].id)
      else setCompareLeftId(entry.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Temporal simulation failed.')
    } finally {
      setRunning(false)
    }
  }

  const replayHistory = (entry: HistoryEntry) => {
    applyScenario(entry.payload)
    void runScenario(entry.payload)
  }

  const deleteSavedScenario = (id: string) => {
    persistWorkspace(savedScenarios.filter((item) => item.id !== id), history)
  }

  const deleteHistory = (id: string) => {
    const next = history.filter((item) => item.id !== id)
    persistWorkspace(savedScenarios, next)
    if (compareLeftId === id) setCompareLeftId(next[0]?.id || '')
    if (compareRightId === id) setCompareRightId(next[1]?.id || next[0]?.id || '')
  }

  const exportHistory = () => {
    downloadJson('impactgraph-timeline-history.json', {
      version: 1,
      exported_at: new Date().toISOString(),
      history,
    })
  }

  return <div className="timeline-lab">
    <div className="timeline-grid">
      <section className="panel timeline-editor">
        <div className="panel-heading"><div><h2>Timeline scenario</h2><p>One fault with an explicit recovery boundary.</p></div><span className="small-chip"><Clock3 size={13} /> 24 H MAX</span></div>
        <label>Scenario name<input value={scenarioName} maxLength={120} onChange={(event) => setScenarioName(event.target.value)} /></label>
        <div className="timeline-field-row">
          <label>Duration (ms)<input type="number" min={1} max={86_400_000} value={durationMs} onChange={(event) => setDurationMs(Number(event.target.value))} /></label>
          <label>Sample interval (ms)<input type="number" min={1} max={86_400_000} value={sampleIntervalMs} onChange={(event) => setSampleIntervalMs(Number(event.target.value))} /></label>
        </div>
        <label>Target type<select value={targetType} onChange={(event) => { setTargetType(event.target.value as TemporalTargetType); setTarget('') }}><option value="component">Component</option><option value="failure_domain">Failure domain</option><option value="dependency_edge">Dependency edge</option></select></label>
        <label>Target<select value={selectedTarget} onChange={(event) => setTarget(event.target.value)}>{targetOptions.map((option) => <option value={option.value} key={option.value}>{option.label}</option>)}</select></label>
        <label>Injected state<select value={faultState} onChange={(event) => setFaultState(event.target.value as 'DEGRADED' | 'UNAVAILABLE')}><option value="UNAVAILABLE">UNAVAILABLE</option><option value="DEGRADED">DEGRADED</option></select></label>
        <div className="timeline-field-row">
          <label>Inject at (ms)<input type="number" min={0} max={durationMs} value={injectAt} onChange={(event) => setInjectAt(Number(event.target.value))} /></label>
          <label>Recover at (ms)<input type="number" min={1} max={durationMs} value={recoverAt} onChange={(event) => setRecoverAt(Number(event.target.value))} /></label>
        </div>
        <div className="form-hint">The engine samples at regular intervals and at each exact event timestamp. Recovery restores the modeled target to its declared baseline; it does not operate a real service.</div>
        <div className="timeline-additional">
          <div className="timeline-additional-heading"><strong>Additional fault windows</strong><button className="text-button" disabled={additionalFaults.length >= 9} onClick={() => {
            const options = getTargetOptions(architecture, 'component')
            const fallback = options.find((option) => option.value !== selectedTarget)?.value || options[0]?.value || ''
            setAdditionalFaults((current) => [...current, {
              id: 'fault-' + Date.now().toString(36) + '-' + current.length,
              target_type: 'component',
              target: fallback,
              state: 'UNAVAILABLE',
              inject_at_ms: 30_000,
              recover_at_ms: 45_000,
            }])
          }}>+ Add fault window</button></div>
          {additionalFaults.length === 0 ? <p className="muted">Add more independent fault/recovery pairs to model overlapping outages.</p> : additionalFaults.map((plan, index) => {
            const options = getTargetOptions(architecture, plan.target_type)
            const selected = options.some((option) => option.value === plan.target) ? plan.target : options[0]?.value || ''
            const update = (patch: Partial<PlannedFault>) => setAdditionalFaults((current) => current.map((item) => item.id === plan.id ? { ...item, ...patch } : item))
            return <div className="timeline-additional-row" key={plan.id}>
              <div className="timeline-additional-title"><strong>Fault window {index + 2}</strong><button className="icon-button danger-icon" aria-label={'Remove fault window ' + (index + 2)} onClick={() => setAdditionalFaults((current) => current.filter((item) => item.id !== plan.id))}><Trash2 size={13} /></button></div>
              <label>Target type<select value={plan.target_type} onChange={(event) => {
                const nextType = event.target.value as TemporalTargetType
                update({ target_type: nextType, target: getTargetOptions(architecture, nextType)[0]?.value || '' })
              }}><option value="component">Component</option><option value="failure_domain">Failure domain</option><option value="dependency_edge">Dependency edge</option></select></label>
              <label>Target<select value={selected} onChange={(event) => update({ target: event.target.value })}>{options.map((option) => <option value={option.value} key={option.value}>{option.label}</option>)}</select></label>
              <div className="timeline-field-row">
                <label>State<select value={plan.state} onChange={(event) => update({ state: event.target.value as 'DEGRADED' | 'UNAVAILABLE' })}><option value="UNAVAILABLE">UNAVAILABLE</option><option value="DEGRADED">DEGRADED</option></select></label>
                <label>Inject (ms)<input type="number" min={0} value={plan.inject_at_ms} onChange={(event) => update({ inject_at_ms: Number(event.target.value) })} /></label>
                <label>Recover (ms)<input type="number" min={1} value={plan.recover_at_ms} onChange={(event) => update({ recover_at_ms: Number(event.target.value) })} /></label>
              </div>
            </div>
          })}
        </div>
        <div className="timeline-buttons">
          <button className="primary-button" disabled={running || !selectedTarget} onClick={() => void runScenario()}>{running ? <span className="spin">↻</span> : <Play size={15} />}{running ? 'Running…' : 'Run timeline'}</button>
          <button className="secondary-button" disabled={!selectedTarget} onClick={saveScenario}><Save size={15} /> Save scenario</button>
          <button className="secondary-button" disabled={!selectedTarget} onClick={() => { try { downloadJson('impactgraph-timeline.json', buildScenario()); setError(null) } catch (err) { setError(err instanceof Error ? err.message : 'Could not export scenario.') } }}><Download size={15} /> Export JSON</button>
          <label className="secondary-button timeline-import-button">
            <Download size={15} /> Import JSON
            <input type="file" accept="application/json,.json" aria-label="Import scenario JSON" onChange={async (event) => {
              const input = event.currentTarget
              const file = input.files?.[0]
              if (!file) return
              try {
                const payload: unknown = JSON.parse(await file.text())
                if (!isScenario(payload)) throw new Error('The selected file is not a supported ImpactGraph temporal scenario.')
                applyScenario(payload)
                setNotice('Scenario imported into the editor. Save it to keep a local copy.')
                setError(null)
              } catch (err) {
                setError(err instanceof Error ? err.message : 'Could not import scenario JSON.')
              } finally {
                input.value = ''
              }
            }} />
          </label>
        </div>
        {error && <div className="error-banner" role="alert">{error}</div>}
        {notice && <div className="timeline-notice" role="status">{notice}</div>}
      </section>

      <section className="panel timeline-results">
        <div className="panel-heading"><div><h2>Time in each state</h2><p>{currentResult ? currentResult.scenario.name : 'Results appear after running a scenario.'}</p></div>{currentResult && <span className="small-chip">{currentResult.summary.sample_count} samples</span>}</div>
        {!currentResult ? <div className="empty-result"><div className="empty-icon"><Clock3 size={22} /></div><h3>No timeline run yet</h3><p>Run a scenario to see exact recovery windows and component dwell time.</p></div> : <>
          <div className="timeline-summary">
            <div><span>Duration</span><strong>{milliseconds(currentResult.summary.duration_ms)}</strong></div>
            <div><span>Samples</span><strong>{currentResult.summary.sample_count}</strong></div>
            <div><span>Components</span><strong>{currentResult.summary.component_count}</strong></div>
          </div>
          <div className="timeline-table-wrap"><table className="timeline-table">
            <thead><tr><th>Component</th><th>Healthy</th><th>Degraded</th><th>Unavailable</th></tr></thead>
            <tbody>{Object.entries(currentResult.duration_by_component_ms).sort(([a],[b]) => a.localeCompare(b)).map(([id, states]) => <tr key={id}><td>{id}</td><td>{milliseconds(states.HEALTHY || 0)}</td><td>{milliseconds(states.DEGRADED || 0)}</td><td>{milliseconds(states.UNAVAILABLE || 0)}</td></tr>)}</tbody>
          </table></div>
          <div className="timeline-event-points"><strong>Sample boundaries</strong>{currentResult.samples.slice(0, 16).map((sample) => <span key={sample.at_ms}><code>{sample.at_ms} ms</code><small>{sample.affected_components.length} affected · {sample.active_faults.length} active faults</small></span>)}</div>
          {currentResult.samples.length > 16 && <p className="form-hint">Showing the first 16 of {currentResult.samples.length} sample points. The complete result is available through the API response.</p>}
        </>}
      </section>
    </div>

    <section className="panel timeline-library">
      <div className="panel-heading"><div><h2><Save size={16} /> Saved scenarios</h2><p>Stored only in this browser. Export them to move them to another device.</p></div><div className="timeline-list-actions"><span className="small-chip">{savedScenarios.length}/{MAX_SAVED_SCENARIOS}</span><button className="secondary-button" onClick={() => importInput.current?.click()}><Upload size={14} /> Import JSON</button><input ref={importInput} className="timeline-file-input" type="file" accept=".json,application/json" aria-label="Import a timeline scenario JSON file" onChange={(event) => { const selected = event.target.files?.[0]; if (selected) void importScenarioFile(selected); event.target.value = '' }} /></div></div>
      {savedScenarios.length === 0 ? <p className="muted">No saved scenarios yet.</p> : <div className="timeline-list">{savedScenarios.map((entry) => <div className="timeline-list-row" key={entry.id}><div><strong>{entry.name}</strong><small>{formatTime(entry.created_at)} · {entry.payload.events.length} events</small></div><div className="timeline-list-actions"><button className="text-button" onClick={() => applyScenario(entry.payload)}>Load</button><button className="text-button" onClick={() => void runScenario(entry.payload)}><Play size={13} /> Run</button><button className="icon-button" aria-label={'Export ' + entry.name} onClick={() => downloadJson(entry.payload.scenario.id + '.json', entry.payload)}><Download size={14} /></button><button className="icon-button danger-icon" aria-label={'Delete ' + entry.name} onClick={() => deleteSavedScenario(entry.id)}><Trash2 size={14} /></button></div></div>)}</div>}
    </section>

    <section className="panel timeline-library">
      <div className="panel-heading"><div><h2><History size={16} /> Run history</h2><p>Last {MAX_HISTORY} runs · results are compact summaries; replay to regenerate full snapshots.</p></div><div className="timeline-list-actions"><span className="small-chip">{history.length}/{MAX_HISTORY}</span><button className="secondary-button" disabled={history.length === 0} onClick={exportHistory}><Download size={14} /> Export history</button></div></div>
      {history.length === 0 ? <p className="muted">No runs stored yet.</p> : <div className="timeline-list">{history.map((entry) => <div className="timeline-list-row" key={entry.id}><div><strong>{entry.scenario_name}</strong><small>{formatTime(entry.ran_at)} · {entry.summary.sample_count} samples · {entry.summary.component_count} components</small></div><div className="timeline-list-actions"><button className="text-button" onClick={() => applyScenario(entry.payload)}>Load</button><button className="text-button" onClick={() => replayHistory(entry)}><Play size={13} /> Replay</button><button className="icon-button danger-icon" aria-label={'Delete run ' + entry.scenario_name} onClick={() => deleteHistory(entry.id)}><Trash2 size={14} /></button></div></div>)}</div>}
    </section>

    {history.length >= 2 && <section className="panel timeline-library">
      <div className="panel-heading"><div><h2><ArrowDownUp size={16} /> Compare two runs</h2><p>Differences are right-hand run minus left-hand run. Runs must use the same architecture model.</p></div></div>
      <div className="timeline-compare-controls">
        <label>Baseline run<select value={compareLeftId} onChange={(event) => setCompareLeftId(event.target.value)}>{history.map((entry) => <option value={entry.id} key={entry.id}>{entry.scenario_name} · {formatTime(entry.ran_at)}</option>)}</select></label>
        <label>Compared run<select value={compareRightId} onChange={(event) => setCompareRightId(event.target.value)}>{history.map((entry) => <option value={entry.id} key={entry.id}>{entry.scenario_name} · {formatTime(entry.ran_at)}</option>)}</select></label>
      </div>
      {comparison && (!comparison.compatible ? <div className="error-banner">These runs were produced from different architecture snapshots. Replay both against the current model before comparing them.</div> : <div className="timeline-table-wrap"><table className="timeline-table">
        <thead><tr><th>Component</th><th>State</th><th>Baseline</th><th>Compared</th><th>Delta</th></tr></thead>
        <tbody>{comparison.rows.flatMap((row) => (['HEALTHY','DEGRADED','UNAVAILABLE'] as const).map((state) => {
          const delta = row.right[state] - row.left[state]
          return <tr key={row.id + '-' + state}><td>{row.id}</td><td>{state}</td><td>{milliseconds(row.left[state])}</td><td>{milliseconds(row.right[state])}</td><td className={delta > 0 ? 'timeline-delta-positive' : delta < 0 ? 'timeline-delta-negative' : ''}>{delta > 0 ? '+' : ''}{milliseconds(delta)}</td></tr>
        }))}</tbody>
      </table></div>)}
    </section>}
    <p className="timeline-local-note">Local-first: saved scenarios and compact run history stay in browser storage. The only network request is the simulation sent to the local ImpactGraph API.</p>
  </div>
}
