import { useMemo, useState } from 'react'
import { flatZones } from '../ops/helpers'
import TwinScene from './TwinScene'
import { buildScene, isFloor, sortFloors } from './geometry'
import { TONES } from './tones'

/**
 * The one Digital Twin used by facility operations and by demo/uploaded analyses. Callers supply the zone tree,
 * the status of a zone, what to show for the current selection and an accessible list; the data source is theirs.
 */
export default function TwinExplorer({ siteName, zones, statusOf, markers, selection, onSelect, details, list, toolbar, legend = TONES }) {
  const [focusId, setFocusId] = useState(null)
  const [view, setView] = useState('3d')
  const all = useMemo(() => flatZones(zones), [zones])
  const byId = useMemo(() => new Map(all.map(z => [z.id, z])), [all])
  const parentOf = useMemo(() => new Map(all.flatMap(z => (z.children || []).map(c => [c.id, z.id]))), [all])
  const focus = byId.get(focusId) || null
  const scene = useMemo(() => buildScene(zones, focus), [zones, focus])
  const path = []
  for (let id = focus?.id; id; id = parentOf.get(id)) path.unshift(byId.get(id))
  const selected = selection?.type === 'zone' ? byId.get(selection.id) : null
  // Floors of the building in view: the opened or selected zone, or the building the opened floor belongs to.
  const building = [selected, focus, byId.get(parentOf.get(focus?.id))].find(z => z?.children?.some(isFloor))
  const floors = building ? sortFloors(building.children.filter(isFloor)) : []

  const select = zone => onSelect({ type: 'zone', id: zone.id })
  const open = zone => { setFocusId(zone ? zone.id : null); onSelect(zone ? { type: 'zone', id: zone.id } : null) }
  const jump = id => {
    const zone = byId.get(id)
    if (!zone) return open(null)
    setFocusId(parentOf.get(id) || null)
    select(zone)
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 justify-between">
        <nav aria-label="Location in the facility" className="flex flex-wrap items-center gap-1 text-xs">
          <button type="button" className="ops-chip" aria-pressed={!focus} onClick={() => open(null)}>{siteName}</button>
          {path.map(z => (
            <span key={z.id} className="flex items-center gap-1"><span aria-hidden="true" className="text-slate-500">/</span>
              <button type="button" className="ops-chip" aria-pressed={z.id === focus.id} onClick={() => open(z)}>{z.name}</button></span>))}
        </nav>
        <div className="flex flex-wrap items-center gap-2">
          {toolbar}
          <div role="group" aria-label="View" className="flex gap-1">
            <button type="button" className="ops-chip" aria-pressed={view === '3d'} onClick={() => setView('3d')}>3D view</button>
            <button type="button" className="ops-chip" aria-pressed={view === 'list'} onClick={() => setView('list')}>List view</button>
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        {all.length > 0 && (
          <label className="text-xs text-slate-400">Go to zone
            <select className="ops-input mt-1" style={{ maxWidth: 260 }} value={selected?.id || ''} onChange={e => jump(e.target.value)}>
              <option value="">Whole site</option>
              {all.map(z => <option key={z.id} value={z.id}>{`${'— '.repeat(z.depth)}${z.name}`}</option>)}
            </select></label>)}
        {floors.length > 0 && (
          <div role="group" aria-label={`Floors of ${building.name}`} className="flex flex-wrap gap-1">
            <button type="button" className="ops-chip" aria-pressed={focus?.id === building.id} onClick={() => open(building)}>All floors</button>
            {floors.map(f => <button key={f.id} type="button" className="ops-chip" aria-pressed={focus?.id === f.id} onClick={() => open(f)}>{f.name}</button>)}
          </div>)}
        {selected?.children?.length > 0 && focus?.id !== selected.id && (
          <button type="button" className="ops-btn" onClick={() => open(selected)}>Open {selected.name}</button>)}
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          {view === '3d' && zones.length > 0 ? (
            <>
              <TwinScene scene={scene} statusOf={statusOf} selection={selection} markers={markers} onSelect={select} onOpen={z => z.children?.length && open(z)}
                onSelectMarker={m => onSelect({ type: m.type, id: m.id })} label={`3D schematic of ${focus?.name || siteName}`} />
              <ul aria-label="Legend" className="flex flex-wrap gap-3 mt-2 text-[11px] text-slate-300">
                {Object.entries(legend).map(([key, tone]) => (
                  <li key={key} className="flex items-center gap-1"><span aria-hidden="true" className="inline-block w-3 h-3 rounded-sm" style={{ background: tone.color }} />{tone.label}</li>))}
                {legend === TONES && <li className="text-slate-400">Dashed outline in an alert colour: the alert is in a sub-zone.</li>}
              </ul>
              <p className="text-[11px] text-slate-400 mt-1">Schematic layout generated from the configured names and hierarchy. Sizes and positions are not to scale and are not a survey of the building.</p>
              {scene.shallow && <p className="text-[11px] text-amber-300 mt-1">Large level: open a zone to see what is inside it.</p>}
              {scene.omitted > 0 && <p className="text-[11px] text-amber-300 mt-1">{scene.omitted} zones are not drawn. Use “Go to zone” or List view to reach them.</p>}
            </>
          ) : list}
        </div>
        <aside aria-label="Selection details" aria-live="polite" className="glass-card p-4 min-w-0 self-start">{details}</aside>
      </div>
    </div>
  )
}
