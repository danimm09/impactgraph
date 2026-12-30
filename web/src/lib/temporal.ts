import type {
  Architecture,
  TemporalEvent,
  TemporalScenario,
  TemporalTargetType,
} from '../types'

export interface TemporalFaultWindow {
  id: string
  target_type: TemporalTargetType
  target: string
  state: 'DEGRADED' | 'UNAVAILABLE'
  inject_at_ms: number
  recover_at_ms: number
}

const MAX_DURATION_MS = 86_400_000
const MAX_EVENTS = 500
const MAX_WINDOWS = 250
const MAX_SAMPLES = 2_000
const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_.:-]*$/

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function fail(message: string): never {
  throw new Error(message)
}

function validTarget(
  architecture: Architecture,
  targetType: TemporalTargetType,
  target: string,
): boolean {
  if (targetType === 'component') {
    return architecture.components.some((component) => component.id === target)
  }
  if (targetType === 'failure_domain') {
    const domains = new Set([
      ...(architecture.failure_domains || []).map((domain) => domain.id),
      ...architecture.components.flatMap((component) => [
        ...(component.failure_domains || []),
        ...(component.failure_domain ? [component.failure_domain] : []),
      ]),
    ])
    return domains.has(target)
  }
  const [groupId, providerId, extra] = target.split('::')
  if (!groupId || !providerId || extra !== undefined) return false
  return architecture.dependency_groups.some((group) =>
    group.id === groupId && group.providers.includes(providerId),
  )
}

export function validateTemporalScenario(
  input: unknown,
  architecture: Architecture,
): { payload: TemporalScenario; windows: TemporalFaultWindow[] } {
  if (!isRecord(input)) fail('The JSON root must be an object.')
  if (input.version !== 1) fail('Only temporal scenario version 1 is supported.')
  if (!isRecord(input.scenario)) fail('The scenario metadata must be an object.')
  const scenarioId = input.scenario.id
  if (typeof scenarioId !== 'string' || scenarioId.length > 128 || !ID_PATTERN.test(scenarioId)) {
    fail('Scenario ID is missing or does not use the supported identifier format.')
  }
  const scenarioName = input.scenario.name
  if (scenarioName !== undefined && (typeof scenarioName !== 'string' || scenarioName.length > 256)) {
    fail('Scenario name must be a string of at most 256 characters.')
  }
  if (Object.keys(input.scenario).some((key) => key !== 'id' && key !== 'name')) {
    fail('Scenario metadata contains unsupported fields.')
  }
  const duration = input.duration_ms
  const interval = input.sample_interval_ms
  if (!Number.isSafeInteger(duration) || (duration as number) < 1 || (duration as number) > MAX_DURATION_MS) {
    fail('Duration must be a whole number between 1 ms and 86,400,000 ms.')
  }
  if (!Number.isSafeInteger(interval) || (interval as number) < 1 || (interval as number) > MAX_DURATION_MS) {
    fail('Sample interval must be a whole number between 1 ms and 86,400,000 ms.')
  }
  if (!Array.isArray(input.events) || input.events.length > MAX_EVENTS) {
    fail('Events must be an array containing no more than 500 items.')
  }

  const events: TemporalEvent[] = input.events.map((raw, index) => {
    if (!isRecord(raw)) fail('Event ' + (index + 1) + ' must be an object.')
    const at = raw.at_ms
    if (!Number.isSafeInteger(at) || (at as number) < 0 || (at as number) > (duration as number)) {
      fail('Event ' + (index + 1) + ' has an invalid timestamp.')
    }
    const action = raw.action
    if (action !== 'inject' && action !== 'recover') {
      fail('Event ' + (index + 1) + ' must use action inject or recover.')
    }
    const targetType = raw.target_type === undefined ? 'component' : raw.target_type
    if (targetType !== 'component' && targetType !== 'failure_domain' && targetType !== 'dependency_edge') {
      fail('Event ' + (index + 1) + ' has an unsupported target type.')
    }
    const target = raw.target
    if (typeof target !== 'string' || !target.trim() || target.length > 258) {
      fail('Event ' + (index + 1) + ' requires a valid target.')
    }
    if (!validTarget(architecture, targetType, target)) {
      fail('Event ' + (index + 1) + ' references a target that is not present in the current architecture.')
    }
    const reason = raw.reason === undefined ? undefined : raw.reason
    if (reason !== undefined && (typeof reason !== 'string' || !reason.trim() || reason.length > 2_000)) {
      fail('Event ' + (index + 1) + ' has an invalid reason.')
    }
    if (action === 'recover') {
      if (raw.state !== undefined) fail('Recovery events must not specify a state.')
      return {
        at_ms: at as number,
        action,
        target_type: targetType,
        target: target.trim(),
        ...(reason ? { reason } : {}),
      }
    }
    const state = raw.state === undefined ? 'UNAVAILABLE' : raw.state
    if (state !== 'DEGRADED' && state !== 'UNAVAILABLE') {
      fail('Injection event ' + (index + 1) + ' must use DEGRADED or UNAVAILABLE state.')
    }
    return {
      at_ms: at as number,
      action,
      target_type: targetType,
      target: target.trim(),
      state,
      ...(reason ? { reason } : {}),
    }
  })

  const identities = new Set<string>()
  for (const event of events) {
    const identity = event.at_ms + '|' + event.target_type + '|' + event.target
    if (identities.has(identity)) {
      fail('Only one event per target is allowed at each timestamp.')
    }
    identities.add(identity)
  }

  const regularPoints = Math.floor((duration as number) / (interval as number)) + 1
  const basePoints = regularPoints + ((duration as number) % (interval as number) === 0 ? 0 : 1)
  const extraPoints = new Set(events
    .map((event) => event.at_ms)
    .filter((at) => at !== duration && at % (interval as number) !== 0))
  if (basePoints + extraPoints.size > MAX_SAMPLES) {
    fail('The timeline exceeds 2,000 sample points. Increase the sampling interval or shorten its duration.')
  }

  const indexed = events.map((event, index) => ({ event, index }))
    .sort((left, right) => left.event.at_ms - right.event.at_ms || left.index - right.index)
  const active = new Map<string, number>()
  const windows: TemporalFaultWindow[] = []
  for (const { event } of indexed) {
    const key = event.target_type + '|' + event.target
    if (event.action === 'inject') {
      if (active.has(key)) fail('A fault is injected again before it is recovered: ' + event.target)
      active.set(key, windows.length)
      windows.push({
        id: 'imported-' + windows.length,
        target_type: event.target_type,
        target: event.target,
        state: event.state || 'UNAVAILABLE',
        inject_at_ms: event.at_ms,
        recover_at_ms: -1,
      })
    } else {
      const windowIndex = active.get(key)
      if (windowIndex === undefined) fail('A recovery event has no earlier active injection: ' + event.target)
      windows[windowIndex].recover_at_ms = event.at_ms
      active.delete(key)
    }
  }
  if (active.size > 0) {
    fail('Every fault window must include a recovery event before it can be edited in the Timeline Lab.')
  }
  if (windows.length === 0 || windows.length > MAX_WINDOWS) {
    fail('Import at least one and no more than 250 complete fault windows.')
  }

  const payload: TemporalScenario = {
    version: 1,
    scenario: {
      id: scenarioId,
      ...(typeof scenarioName === 'string' ? { name: scenarioName } : {}),
    },
    duration_ms: duration as number,
    sample_interval_ms: interval as number,
    events: indexed.map(({ event }) => event),
  }
  return { payload, windows }
}

export function parseTemporalScenarioImport(
  text: string,
  architecture: Architecture,
): { payload: TemporalScenario; windows: TemporalFaultWindow[] } {
  let parsed: unknown
  try {
    parsed = JSON.parse(text) as unknown
  } catch {
    fail('The selected file is not valid JSON.')
  }
  if (isRecord(parsed) && 'payload' in parsed) parsed = parsed.payload
  return validateTemporalScenario(parsed, architecture)
}
