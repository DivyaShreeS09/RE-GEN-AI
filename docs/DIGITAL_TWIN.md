# Digital Twin

A schematic 3D view of a configured facility. It is not a survey, CAD or BIM model: shapes and positions show how
zones are organised, not how large they are or where they physically sit.

## What it is built from

| | Facility Operations | Demo and uploaded-file analysis |
|---|---|---|
| Zones | The site's stored zone hierarchy, any depth and any names | Zone names found in the file (one level) |
| Equipment and sensors | Registered assets and devices | None |
| Status | Active alerts and device health | Exceptions in the analysis result |
| Numbers | The facility intelligence response and device telemetry | The analysis result |
| Trends, work orders, layers, saved placement | Yes | No |

Both use the same renderer and controls (`frontend/src/components/twin/`). The adapters are
`components/ops/FacilityTwin.jsx` and `components/DigitalTwinCampus.jsx`.

In the demo, exceptions are the rows already marked in the sample files. They are not detected by the system.

## Using it

- Drag to rotate; Shift-drag or right-drag to pan; wheel, pinch or the buttons to zoom.
- Keyboard: arrows rotate, Shift+arrows pan, `+` and `-` zoom, `0` resets.
- Select a zone, then "Open" it to see what is inside. Floor buttons isolate one floor.
- "Go to zone" jumps to any zone by name.
- "List view" shows the same hierarchy without 3D, for screen readers and small screens.

## What the status colours mean

Critical alert, warning, sensors reporting, a sensor is not reporting, or no sensor. A zone's colour comes from its
own alerts and sensors. A problem in a sub-zone is flagged separately.

## Measurement resolution

- A reading belongs to the meter that took it. Nothing is added up the hierarchy or divided between zones.
- A zone without a sensor shows "Unavailable". Sensors in its sub-zones are listed separately.
- A partial period is shown as "at least" with its coverage.
- Waste recovery records belong to the whole site.

## Placement

By default every footprint is equal, floors stack (basement, ground, numbered) and rooms appear when their floor is
opened. An administrator can save a position and size for a zone, in drawing units relative to the parent's corner:

`POST /v1/zones/{zone_id}/layout` with `{"layout": {"x", "y", "width", "depth", "height"}}`, or `{"layout": null}`
to return to automatic placement. Bounds: x and y -200 to 200, width and depth 0.2 to 200, height 0.1 to 50.
No calculation reads these values.

## Limits

- At most 300 boxes are drawn at once. Large sites are drawn one level shallower, and the notice under the view says
  when zones are left to the list view.
- The view loads up to 200 active alerts and 200 work orders, and analysis for up to 500 meters. Larger facilities
  need the Alerts and Work orders sections for the complete lists.
- Layout is entered as numbers. There is no drag-and-drop editor.
- Overlapping saved placements are not detected.
- Data refreshes when the section is opened, not continuously.

## Importing client-supplied models (not implemented)

A route that keeps current identifiers and permissions:

1. Accept glTF 2.0 binary (`.glb`), one per site or building. Convert IFC or CAD files to glTF before upload.
2. Store a mapping from model node names to existing zone and asset ids. Unmapped nodes are scenery; unmapped zones
   stay in the schematic and list views.
3. Treat the file as untrusted: tenant- and site-scoped storage and download, size and triangle limits, embedded
   resources only (reject external URIs), and validation before use. Only administrators upload.
4. Render with a WebGL library such as three.js, loaded only for sites that have a model. This is a new dependency.
5. Colour and select mapped nodes through the same status and selection interface the schematic uses.
6. Label dimensions as supplied by the client, with the file name and upload date. Keep the schematic as fallback.
