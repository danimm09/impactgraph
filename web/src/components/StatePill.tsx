import type { State } from '../types'

export function StatePill({ state }: { state: State | string }) {
  return <span className={`state-pill state-${state.toLowerCase()}`}><i />{state}</span>
}
