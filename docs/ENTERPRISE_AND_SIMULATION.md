# Enterprise Planning, Multi-Plant DES & Auto-Planner

## Simulation Architecture

- **`universal_project.py`**: Multi-plant discrete-event simulator with FIFO material lot genealogy, detailed minute-level playback events, route capacity & fleet tracking, energy (`kWh`), and cost (`EUR`) ledgers.
- **`universal_factory_planner.py` & `live_solvers.py`**: Automatically calculates multi-hall clearances, parallel production lane coordinates, dock alignment, domain machinery (`ProductVisuals303` + `universal_product_catalog_v180.json`), operational conveyors, pedestrian corridors, AGV routing, and bottleneck mitigations.
- **`enterprise_mrp.py`, `enterprise_capacity.py`, `enterprise_lifecycle.py`**: Time-phased BOM & MRP netting, bottleneck counterfactuals, and opening stock valuation.

## Live Visualization Modules (`src/industrial_twin/static/`)

- **`product_visuals_v303.js`**: Renders domain-specific 3D car (`boxer_engine`, `transaxle`, spur gears, bodies), UAV (`survey_shell`, `survey_drone`, cameras), and beverage models on belts, carts, racks, and staging pedestals.
- **`living_factory_v207.js` & `conveyors_v300.js`**: Orthogonal collector/spine/distributor roller manifolds across all parallel machine lanes and input/output docks plus elevated fluid pipes.
- **`factory_showcase_v302.js` & `worker_motion_v210.js`**: Multi-slot articulated robotics and corridor-guided animated staff.
