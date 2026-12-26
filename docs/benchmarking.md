# Benchmarking

ImpactGraph does not publish machine-independent performance claims. Run the benchmark suite on your own hardware and preserve the environment details with results.

```bash
# Simulation and exhaustive single-failure analysis for modest graph sizes
python benchmarks/propagation.py --sizes 100,300

# Simulation-only measurements for larger graphs
python benchmarks/propagation.py --sizes 600,1000,3000 --skip-analysis
```

The benchmark includes deep dependency chains in normal and reverse-topological identifier order. It reports model size, simulation time, and (unless skipped) exhaustive isolated-failure analysis time. For the generated chain, the analysis budget is explicitly raised to the exact number of baseline plus component-fault scenarios so the measurement does not benchmark the safety-limit early exit. Exhaustive analysis repeats a graph simulation for each component and can therefore be much more expensive than one simulation.

The simulation engine evaluates an acyclic graph once in provider-first topological order, so one simulation is linear in components and dependency references. Architecture analysis performs repeated isolated component and domain outages and therefore has a higher aggregate cost.

For meaningful comparisons, record:

- Python version and operating system.
- CPU model and available memory.
- ImpactGraph commit/version.
- Component count, dependency-group count, and provider-edge count.
- Graph shape (deep chain, wide fan-out, dense, or mixed).
- Number of failure domains.
- Warm-up and repetition methodology.

Do not compare timings from different machines without controlling for environment and graph shape.
