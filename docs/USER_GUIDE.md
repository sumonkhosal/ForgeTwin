# ForgeTwin User Guide

## Workspaces in ForgeTwin Studio (`/app`)

1. **Gateway (`Start`)**: Quick-launch built-in showcases (**PulseForge Energy**, **Classic 1600 Automotive**, **Survey UAV**, **Automotive Assembly**, **French-Fry Plant**) and review runtime state.
2. **Project Builder / Your Company 3D (`/project-builder`)**:
   - **Network & 3D Hall**: Shared 2D floorplan, Isometric, Perspective 3D interior (`ProductVisuals303` domain meshes, articulated robots, animated humans, connected conveyor manifolds), and All-Plants 3D network map.
   - **Auto-Plan Factory**: Parametric stage/lane spacing, multi-slot robot attachment, conveyor trunk wiring, pedestrian corridors, and AGV outfeed loops.
   - **Materials & Planning**: Live stock levels, MRP netting, nominal BOM, and supplier receipts.
   - **Logistics**: Interplant fleets, operational belt lines (`Conveyors300`), and in-transit trips.
   - **Vehicle / Unit Trace**: FIFO upstream lot genealogy from final delivery back to raw suppliers.
   - **Analysis**: Demand-vs-delivery timeline, one-click bottleneck capacity comparison, stage utilization, and energy/cost ledgers.
   - **Engineering Studies**: Live 6-DOF robot trajectory & CAM toolpath calculations tied directly to station geometry.
3. **Robotics (`/robot-workcell`, `/robot-validation`, `/heavy-robots`)**: Unified workcells, MoveJ/MoveL planning, collision screening, external axes, and heavy robot libraries.
4. **CAM & CNC (`/manufacturing`)**: STEP topology analysis, holder/clearance screening, FreeCAD handoff, and safety-gated G-code export.
5. **Analytics & Motion (`/analytics-studio`, `/motion-studio`)**: Visual node-graph ML/regression workflows and cycle-time scrubbers.
