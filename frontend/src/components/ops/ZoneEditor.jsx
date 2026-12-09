import { Plus, Trash2 } from 'lucide-react'
import { ZONE_KINDS } from './labels'
import { MAX_DEPTH, countZones } from './model'

const CHILD_KIND = { building: 'floor', floor: 'room', area: 'building' }
const OTHER = '__other__'

const zone = kind => ({ name: '', kind, children: [] })
const noun = kind => (ZONE_KINDS[kind] || kind || 'zone').toLowerCase()

function Node({ node, depth, path, onChange, onRemove }) {
  const children = node.children || []
  const known = Object.hasOwn(ZONE_KINDS, node.kind)
  const label = node.name.trim() || `unnamed ${noun(node.kind)} ${path}`
  const remove = () => {
    const inside = countZones(children)
    if (!inside || window.confirm(`Remove “${label}” and the ${inside} zone(s) inside it?`)) onRemove()
  }
  return (
    <li>
      <div className="ops-zone-row">
        <select aria-label={`Type of ${label}`} className="ops-input ops-zone-kind" value={known ? node.kind : OTHER}
          onChange={e => onChange({ ...node, kind: e.target.value === OTHER ? '' : e.target.value })}>
          {Object.entries(ZONE_KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          <option value={OTHER}>Other…</option>
        </select>
        {!known && <input aria-label={`Custom type of ${label}`} className="ops-input ops-zone-kind" maxLength={64} placeholder="Your type" value={node.kind}
          aria-invalid={!node.kind.trim()} onChange={e => onChange({ ...node, kind: e.target.value })} />}
        <input aria-label={`Name of ${noun(node.kind)} ${path}`} className="ops-input ops-zone-name" maxLength={160} placeholder={`Name this ${noun(node.kind)}`} value={node.name}
          aria-invalid={!node.name.trim()} onChange={e => onChange({ ...node, name: e.target.value })} />
        <span className="ops-zone-actions">
        {depth + 1 < MAX_DEPTH && <button type="button" className="ops-chip" aria-label={`Add inside ${label}`}
          onClick={() => onChange({ ...node, children: [...children, zone(CHILD_KIND[node.kind] || 'area')] })}><Plus className="inline w-3.5 h-3.5" aria-hidden="true" /> Add inside</button>}
        <button type="button" className="ops-chip ops-chip-danger" aria-label={`Remove ${label}`} onClick={remove}><Trash2 className="inline w-3.5 h-3.5" aria-hidden="true" /></button>
        </span>
      </div>
      {children.length > 0 && <List nodes={children} depth={depth + 1} path={path} onChange={next => onChange({ ...node, children: next })} />}
    </li>
  )
}

function List({ nodes, depth, path, onChange }) {
  return (
    <ul className={depth ? 'ops-zone-branch' : 'space-y-1'}>
      {nodes.map((node, i) => <Node key={i} node={node} depth={depth} path={path ? `${path}.${i + 1}` : `${i + 1}`}
        onChange={next => onChange(nodes.map((x, j) => (j === i ? next : x)))} onRemove={() => onChange(nodes.filter((_, j) => j !== i))} />)}
    </ul>
  )
}

/** Visual editor for the zone tree ({ name, kind, children }) sent to the server when the facility is created. */
export default function ZoneEditor({ value, onChange }) {
  return (
    <div className="space-y-3">
      {value.length === 0
        ? <p className="ops-empty">No zones yet. Add a building or an area, or continue and add them later under Assets &amp; devices.</p>
        : <List nodes={value} depth={0} path="" onChange={onChange} />}
      <div className="flex flex-wrap gap-2">
        {['building', 'area'].map(kind => <button key={kind} type="button" className="ops-btn" onClick={() => onChange([...value, zone(kind)])}>
          <Plus className="w-4 h-4" aria-hidden="true" />Add {noun(kind)}</button>)}
      </div>
    </div>
  )
}
