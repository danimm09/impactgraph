export type State = 'HEALTHY' | 'DEGRADED' | 'UNAVAILABLE'

export interface Component {
  id: string
  name?: string | null
  kind: string
  criticality: string
  failure_domain?: string | null
  failure_domains: string[]
  initial_state: State
  description?: string | null
  tags: string[]
}

export interface DependencyGroup {
  id: string
  consumer: string
  providers: string[]
  mode: string
  min_available?: number | null
  on_below_threshold?: string | null
  description?: string | null
  provenance?: 'declared' | 'imported' | 'observed' | 'inferred'
  evidence?: string | null
}

export interface FailureDomain {
  id: string
  kind: 'provider' | 'region' | 'zone' | 'cluster' | 'host' | 'storage' | 'network' | 'custom'
  parent_id?: string | null
  description?: string | null
}

export interface Architecture {
  version: number
  system: { id?: string; name?: string; description?: string }
  components: Component[]
  dependency_groups: DependencyGroup[]
  failure_domains?: FailureDomain[]
}

export interface Finding {
  id: string
  severity: 'critical' | 'warning' | 'info'
  title: string
  description: string
  affected_components: string[]
  recommendation: string
}

export interface Analysis {
  simulation_supported: boolean
  analysis_complete: boolean
  analysis_limit: { max_scenarios: number; estimated_scenarios: number; exceeded: boolean }
  summary: {
    components: number
    dependency_groups: number
    capabilities: number
    critical_capabilities: number
    baseline_unavailable_critical_capabilities: number
    baseline_degraded_critical_capabilities: number
    single_component_faults_analyzed: number
    failure_domains_analyzed: number
    single_points_of_failure: number
    failure_domain_impacts: number
    findings: number
    unplaced_high_criticality_components?: number
    isolated_non_capability_components?: number
    unused_failure_domains?: number
  }
  component_counts_by_kind: Record<string, number>
  cycles: string[][]
  single_points_of_failure: Array<{ component: string; critical_capabilities_lost: string[] }>
  findings: Finding[]
  assumptions: string[]
}

export interface TraceEvent {
  event_id: string
  iteration: number
  component: string
  previous_state: State
  new_state: State
  dependency_group?: string | null
  providers: string[]
  policy: string
  explanation: string
  cause_event_ids: string[]
  root_fault_ids: string[]
  contribution_state?: State | null
}

export interface SimulationResult {
  scenario: { id: string; name: string }
  summary: {
    component_count: number
    affected_count: number
    degraded_count: number
    unavailable_count: number
    iterations: number
    trace_events: number
  }
  states: Record<string, State>
  affected_components: string[]
  degraded_components: string[]
  unavailable_components: string[]
  injected_faults: string[]
  trace: TraceEvent[]
}

export interface ArchitectureDiff {
  summary: Record<string, number>
  structural_changes: {
    components: { added: string[]; removed: string[]; changed: Array<{ id: string; before: Component; after: Component }> }
    dependency_groups: { added: string[]; removed: string[]; changed: Array<{ id: string; before: Record<string, unknown>; after: Record<string, unknown> }> }
    failure_domains: { added: string[]; removed: string[]; changed: Array<{ id: string; before: FailureDomain; after: FailureDomain }> }
  }
  resilience: {
    simulation_comparison_supported: boolean
    single_point_comparison_supported: boolean
    simulation_error: string | null
    baseline_regressions: Array<{ capability: string; before_state: State; after_state: State }>
    baseline_improvements: Array<{ capability: string; before_state: State; after_state: State }>
    compared_failure_targets: number
    compared_failure_domains: number
    uncompared_failure_domains: {
      added_in_after: string[]
      removed_from_after: string[]
    }
    compared_critical_capabilities: number
    new_single_points_of_failure: string[]
    resolved_single_points_of_failure: string[]
    regressions: Array<{ fault_target: string; capability: string; before_state: State; after_state: State }>
    improvements: Array<{ fault_target: string; capability: string; before_state: State; after_state: State }>
    failure_domain_regressions: Array<{ failure_domain: string; capability: string; before_state: State; after_state: State }>
    failure_domain_improvements: Array<{ failure_domain: string; capability: string; before_state: State; after_state: State }>
  }
}


export interface CutSetRecord {
  capability: string
  components: string[]
  order: number
}

export interface FailureImportance {
  component: string
  minimal_cut_sets: number
  critical_capabilities: string[]
  highest_observed_order: number
  capability_count: number
}

export interface CutSetReport {
  supported: boolean
  complete: boolean
  reason?: string | null
  scope?: string
  max_order: number
  max_scenarios: number
  max_combinations: number
  scenarios_evaluated: number
  combinations_considered: number
  candidate_components?: number
  critical_capabilities: string[]
  baseline_unavailable_capabilities?: string[]
  baseline_evaluable_capabilities?: string[]
  cut_sets: CutSetRecord[]
  failure_importance: FailureImportance[]
  assumptions: string[]
}


export type TemporalTargetType = 'component' | 'failure_domain' | 'dependency_edge'
export type TemporalAction = 'inject' | 'recover'

export interface TemporalEvent {
  at_ms: number
  action: TemporalAction
  target_type: TemporalTargetType
  target: string
  state?: 'DEGRADED' | 'UNAVAILABLE'
  reason?: string
}

export interface TemporalScenario {
  version: 1
  scenario: { id: string; name?: string }
  duration_ms: number
  sample_interval_ms: number
  events: TemporalEvent[]
}

export interface TemporalSample {
  at_ms: number
  states: Record<string, State>
  affected_components: string[]
  trace_events: number
  active_faults: string[]
}

export interface TemporalSimulationResult {
  scenario: { id: string; name: string }
  summary: {
    duration_ms: number
    sample_interval_ms: number
    sample_count: number
    component_count: number
  }
  samples: TemporalSample[]
  duration_by_component_ms: Record<string, Record<State, number>>
}


export interface PrometheusObservationMapping {
  component_label: string
  state_metric_name: string
  availability_metric_name: string
  stale_after_ms: number
  state_values: Record<string, State>
}

export interface ComponentObservation {
  state: State
  metric: string
  value: number
  timestamp_ms: number
  age_ms: number
}

export interface PrometheusObservationReport {
  version: number
  snapshot_time_ms: number
  sample_count: number
  components_observed: number
  samples_missing_component_label: number
  components: Record<string, ComponentObservation>
  stale_components: string[]
  ambiguous_components: string[]
  unsupported_values: Record<string, number>
  unmapped_components: string[]
  warnings: string[]
}


export interface ComponentReliabilityProfile {
  component_id: string
  failure_rate_per_hour: number
  repair_time_hours: number
}

export interface MonteCarloRequest {
  horizon_hours: number
  sample_interval_minutes: number
  trials: number
  seed: number
  profiles: ComponentReliabilityProfile[]
  system_component_ids?: string[]
}

export interface AvailabilityDistribution {
  mean: number
  p05: number
  p50: number
  p95: number
  degraded_fraction: number
  unavailable_fraction: number
}

export interface MonteCarloReport {
  version: number
  seed: number
  summary: {
    horizon_hours: number
    sample_interval_minutes: number
    trials: number
    samples_per_trial: number
    total_sample_steps: number
    system_component_ids: string[]
    modeled_component_count: number
    unmodeled_components: string[]
  }
  system_availability: number
  system_availability_ci95: { lower: number; upper: number }
  components: Record<string, AvailabilityDistribution>
  warnings: string[]
}
