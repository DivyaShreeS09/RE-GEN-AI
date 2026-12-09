import { useEffect, useMemo, useRef, useState } from 'react'
import { bounds, flatten, paintOrder, project, visibleFaces } from './geometry'
import { TONES } from './tones'

const HOME = { yaw: -35, pitch: 35, zoom: 1, pan: [0, 0] }
const clamp = (value, low, high) => Math.min(high, Math.max(low, value))
const MAX_LABELS = 40
const MAX_MARKERS = 80

function move(camera, change) {
  const next = { ...camera, ...change }
  return { ...next, pitch: clamp(next.pitch, 5, 88), zoom: clamp(next.zoom, 0.4, 8) }
}

/** Zones and markers are buttons: reachable by Tab and activated by Enter or Space as well as by pointer. */
const pressable = activate => ({
  role: 'button', tabIndex: 0, style: { cursor: 'pointer' },
  onClick: event => { event.stopPropagation(); activate(event) },
  onKeyDown: event => {
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    event.stopPropagation()
    activate(event)
  },
})

function Box({ item, camera, status, selected, label, fontSize, onSelect, onOpen }) {
  const tone = TONES[status?.tone] || TONES.none
  const inside = status?.inside && TONES[status.inside]
  const faces = visibleFaces(item.box, camera)
  const top = faces[faces.length - 1].points
  const centre = [0, 1].map(axis => top.reduce((sum, p) => sum + p[axis], 0) / top.length)
  const stroke = selected ? '#ffffff' : inside ? inside.color : tone.color
  const describe = [item.zone.name, status?.label || tone.label, inside && `${inside.label} inside`].filter(Boolean).join(', ')
  return (
    <g {...pressable(event => onSelect(item.zone, event))} aria-label={describe} aria-pressed={selected} data-zone={item.zone.id}
      onDoubleClick={event => { event.stopPropagation(); onOpen(item.zone) }}>
      <title>{describe}</title>
      {faces.map(face => (
        <polygon key={face.side} points={face.points.map(p => `${p[0]},${p[1]}`).join(' ')}
          fill={tone.color} fillOpacity={face.side === 'top' ? tone.fill : tone.fill * 0.6}
          stroke={stroke} strokeOpacity={selected || inside ? 1 : 0.55}
          strokeDasharray={!selected && (inside || status?.tone === 'none') ? `${fontSize * 0.5} ${fontSize * 0.35}` : undefined}
          strokeWidth={selected ? fontSize * 0.2 : fontSize * 0.08} strokeLinejoin="round" />))}
      {label && (
        <text x={centre[0]} y={centre[1]} textAnchor="middle" dominantBaseline="middle" fontSize={fontSize} fill="#f8fafc"
          stroke="#020716" strokeWidth={fontSize * 0.18} paintOrder="stroke" style={{ pointerEvents: 'none' }}>
          {item.zone.name.length > 22 ? `${item.zone.name.slice(0, 21)}…` : item.zone.name}
        </text>)}
    </g>
  )
}

/** Assets (diamonds) and sensors (circles) standing on the zone that holds them. */
function Marker({ marker, at, size, selected, onSelect }) {
  const colour = (TONES[marker.tone] || TONES.none).color
  const [x, y] = at
  const common = { fill: colour, stroke: selected ? '#fff' : '#020716', strokeWidth: size * (selected ? 0.3 : 0.15) }
  return (
    <g {...pressable(event => onSelect(marker, event))} aria-label={`${marker.type === 'asset' ? 'Equipment' : 'Sensor'} ${marker.name}`} aria-pressed={selected}>
      <title>{marker.name}</title>
      {marker.type === 'asset'
        ? <polygon points={`${x},${y - size} ${x + size},${y} ${x},${y + size} ${x - size},${y}`} {...common} />
        : <circle cx={x} cy={y} r={size * 0.75} {...common} />}
    </g>
  )
}

/**
 * Interactive 3D view. Drag to rotate, Shift-drag or right-drag to pan, wheel or pinch to zoom;
 * the same moves are on the keyboard and on the buttons.
 */
export default function TwinScene({ scene, statusOf, selection, markers = [], onSelect, onSelectMarker, onOpen, label }) {
  const [camera, setCamera] = useState(HOME)
  const surface = useRef(null)
  const pointers = useRef(new Map())
  const dragged = useRef(false)
  const fit = useMemo(() => bounds(scene.items), [scene])
  const boxes = useMemo(() => flatten(scene.items), [scene])
  const width = (fit.radius * 2.1) / camera.zoom
  const [cx, cy] = project(fit.centre, camera)
  const fontSize = width / 55
  const labelled = boxes.length <= MAX_LABELS

  // React registers wheel listeners as passive, which cannot stop the page scrolling while zooming.
  useEffect(() => {
    const element = surface.current
    const wheel = event => { event.preventDefault(); setCamera(c => move(c, { zoom: c.zoom * (event.deltaY < 0 ? 1.12 : 1 / 1.12) })) }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  }, [])

  const down = event => {
    dragged.current = false
    pointers.current.set(event.pointerId, [event.clientX, event.clientY])
  }
  const drag = event => {
    const previous = pointers.current.get(event.pointerId)
    if (!previous) return
    const dx = event.clientX - previous[0]
    const dy = event.clientY - previous[1]
    if (!dragged.current && Math.hypot(dx, dy) < 4) return
    // Capturing only once a drag has started keeps plain clicks on the boxes they were aimed at.
    if (!dragged.current) event.currentTarget.setPointerCapture?.(event.pointerId)
    dragged.current = true
    const others = [...pointers.current].filter(([id]) => id !== event.pointerId)
    pointers.current.set(event.pointerId, [event.clientX, event.clientY])
    const size = event.currentTarget.clientWidth || 600
    if (others.length) {
      const [ox, oy] = others[0][1]
      const ratio = Math.hypot(event.clientX - ox, event.clientY - oy) / (Math.hypot(previous[0] - ox, previous[1] - oy) || 1)
      setCamera(c => move(c, { zoom: c.zoom * ratio }))
    } else if (event.shiftKey || event.buttons === 2) {
      setCamera(c => move(c, { pan: [c.pan[0] - dx / size, c.pan[1] - dy / size] }))
    } else {
      setCamera(c => move(c, { yaw: c.yaw + dx * 0.4, pitch: c.pitch + dy * 0.3 }))
    }
  }
  const up = event => pointers.current.delete(event.pointerId)
  // The click that ends a drag is not a selection. Keyboard and assistive-technology activations report no click count.
  const endsDrag = event => dragged.current && event.detail > 0

  const actions = {
    left: c => ({ yaw: c.yaw - 15 }), right: c => ({ yaw: c.yaw + 15 }),
    up: c => ({ pitch: c.pitch + 10 }), down: c => ({ pitch: c.pitch - 10 }),
    in: c => ({ zoom: c.zoom * 1.25 }), out: c => ({ zoom: c.zoom / 1.25 }),
    panLeft: c => ({ pan: [c.pan[0] - 0.1, c.pan[1]] }), panRight: c => ({ pan: [c.pan[0] + 0.1, c.pan[1]] }),
    panUp: c => ({ pan: [c.pan[0], c.pan[1] - 0.1] }), panDown: c => ({ pan: [c.pan[0], c.pan[1] + 0.1] }),
    top: () => ({ pitch: 88, yaw: 0 }), reset: () => HOME,
  }
  const act = name => setCamera(c => move(c, actions[name](c)))
  const key = event => {
    const arrows = { ArrowLeft: ['left', 'panLeft'], ArrowRight: ['right', 'panRight'], ArrowUp: ['up', 'panUp'], ArrowDown: ['down', 'panDown'] }
    const name = arrows[event.key]?.[event.shiftKey ? 1 : 0] ?? { '+': 'in', '=': 'in', '-': 'out', 0: 'reset' }[event.key]
    if (!name) return
    event.preventDefault()
    act(name)
  }

  const draw = items => paintOrder(items, camera).map(item => (
    <g key={item.zone.id}>
      <Box item={item} camera={camera} status={statusOf(item.zone)} selected={selection?.id === item.zone.id}
        label={labelled || selection?.id === item.zone.id} fontSize={fontSize} onSelect={(z, event) => !endsDrag(event) && onSelect(z)} onOpen={onOpen} />
      {draw(item.children)}
    </g>))

  const byZone = new Map()
  for (const marker of markers) byZone.set(marker.zoneId, [...(byZone.get(marker.zoneId) || []), marker])
  const pins = boxes.flatMap(({ zone, box }) => (byZone.get(zone.id) || []).map((marker, i, all) => ({
    marker, at: project([box.x + (box.w * (i + 1)) / (all.length + 1), box.y + box.d * 0.78, box.z + box.h], camera),
  }))).slice(0, MAX_MARKERS)

  return (
    <div>
      <div role="group" aria-label="Camera controls" className="flex flex-wrap gap-1 mb-2">
        {[['left', '⟲ Rotate left'], ['right', '⟳ Rotate right'], ['up', 'Tilt up'], ['down', 'Tilt down'], ['in', 'Zoom in'], ['out', 'Zoom out'],
          ['panLeft', '← Pan'], ['panRight', 'Pan →'], ['top', 'Top view'], ['reset', 'Reset view']].map(([name, text]) => (
          <button key={name} type="button" className="ops-chip" onClick={() => act(name)}>{text}</button>))}
      </div>
      <svg ref={surface} role="group" aria-label={label} tabIndex={0} onKeyDown={key} onContextMenu={e => e.preventDefault()}
        onPointerDown={down} onPointerMove={drag} onPointerUp={up} onPointerCancel={up}
        viewBox={`${cx - width / 2 + camera.pan[0] * width} ${cy - width / 2 + camera.pan[1] * width} ${width} ${width}`}
        preserveAspectRatio="xMidYMid meet" data-yaw={Math.round(camera.yaw)} data-pitch={Math.round(camera.pitch)} data-zoom={camera.zoom.toFixed(2)}
        className="w-full rounded-lg border border-slate-700/60 focus-visible:outline-2 focus-visible:outline-cyan-400"
        style={{ height: 'min(62vh, 520px)', minHeight: 300, background: 'rgba(2,7,22,0.72)', touchAction: 'none', userSelect: 'none' }}>
        {draw(scene.items)}
        {pins.map(({ marker, at }) => (
          <Marker key={`${marker.type}-${marker.id}`} marker={marker} at={at} size={fontSize * 0.55} selected={selection?.id === marker.id}
            onSelect={(m, event) => !endsDrag(event) && onSelectMarker(m)} />))}
      </svg>
      <p className="text-[11px] text-slate-400 mt-1">
        Drag to rotate, Shift-drag to pan, scroll or pinch to zoom. Tab reaches zones and Enter selects. With the view focused: arrow keys rotate, Shift+arrows pan, + and − zoom, 0 resets.
      </p>
    </div>
  )
}
